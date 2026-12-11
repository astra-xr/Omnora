#include <QDebug>
#include <QClipboard>
#include <QDateTime>
#include <QDir>
#include <QEventLoop>
#include <QFile>
#include <QFileInfo>
#include <QFont>
#include <QFontDatabase>
#include <QApplication>
#include <QIcon>
#include <QImage>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJSValue>
#include <QDragEnterEvent>
#include <QMimeData>
#include <QMouseEvent>
#include <QMenu>
#include <QPainter>
#include <QPdfWriter>
#include <QQmlApplicationEngine>
#include <QQmlContext>
#include <QQuickItem>
#include <QQuickStyle>
#include <QQuickWindow>
#include <QScopeGuard>
#include <QSet>
#include <QSettings>
#include <QStandardPaths>
#include <QSystemTrayIcon>
#include <QSqlQuery>
#include <QTimer>
#include <QUuid>
#include <algorithm>
#include <functional>
#include <barrier>
#include <thread>
#include "controller.h"
#include "workerprotocol.h"
#ifdef Q_OS_WIN
#include "windowframe_win.h"
#include <QAbstractNativeEventFilter>
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <psapi.h>

namespace {
class PowerResumeFilter final : public QAbstractNativeEventFilter {
public:
    explicit PowerResumeFilter(std::function<void()> onResume) : m_onResume(std::move(onResume))
    {
        QCoreApplication::instance()->installNativeEventFilter(this);
    }

    bool nativeEventFilter(const QByteArray &eventType, void *message, qintptr *) override
    {
        if (eventType == "windows_generic_MSG") {
            const auto &event = *static_cast<const MSG *>(message);
            if (event.message == WM_POWERBROADCAST && event.wParam == PBT_APMRESUMEAUTOMATIC)
                m_onResume();
        }
        return false;
    }

private:
    const std::function<void()> m_onResume;
};
}
#endif

static bool invokeQml(QJSValue object, const char *method, const QJSValueList &arguments = {})
{
    const auto result = object.property(QString::fromLatin1(method)).callWithInstance(object, arguments);
    if (result.isError())
        qWarning().noquote() << method << result.toString();
    return !result.isError() && object.property(QString::fromLatin1(method)).isCallable();
}

static QFileInfo lastOutput(const Controller &controller, const QString &name)
{
    if (controller.jobs().isEmpty())
        return {};
    const auto job = controller.jobs().constLast().toMap();
    if (job.value("state").toString() != QStringLiteral("完成"))
        return {};
    return QFileInfo(QDir(job.value("directory").toString()).filePath(name));
}

static bool runTask(Controller &controller, const std::function<bool()> &start, int timeout = 8000)
{
    const auto count = controller.jobs().size();
    QEventLoop wait;
    QObject::connect(&controller, &Controller::jobsChanged, &wait, [&] {
        if (!controller.busy()) wait.quit();
    });
    QTimer::singleShot(timeout, &wait, &QEventLoop::quit);
    if (!start())
        return false;
    if (controller.busy())
        wait.exec();
    return !controller.busy() && controller.jobs().size() == count + 1 &&
           controller.jobs().constLast().toMap().value("state") == QStringLiteral("完成");
}

static bool runSuggestedWorkflow(QQmlApplicationEngine &engine, QObject *root, Controller &controller,
                                 const QString &source, const QString &destination,
                                 const QList<QPair<QString, QVariantMap>> &steps)
{
    auto window = engine.newQObject(root);
    window.setProperty("inputs", engine.toScriptValue(QVariantList{source}));
    window.setProperty("steps", engine.toScriptValue(QVariantList{}));
    root->findChild<QObject *>("outputDirectory")->setProperty("text", destination);
    const auto suggestions = window.property("suggestions");
    for (const auto &[tool, params] : steps) {
        QJSValue spec;
        for (int index = 0; index < suggestions.property("length").toInt(); ++index) {
            const auto candidate = suggestions.property(index);
            if (candidate.property("id").toString() == tool) {
                spec = candidate;
                break;
            }
        }
        if (!spec.isObject() || !invokeQml(window, "chooseTool", {spec}))
            return false;
        for (auto parameter = params.cbegin(); parameter != params.cend(); ++parameter)
            if (!invokeQml(window, "setParam", {QJSValue(parameter.key()), engine.toScriptValue(parameter.value())}))
                return false;
        if (!invokeQml(window, "addStep"))
            return false;
    }
    QVariantMap preset{
        {"steps", window.property("steps").toVariant()},
        {"suffixes", QStringList{QFileInfo(source).suffix().toLower()}},
    };
    return window.property("workflowReady").toBool() && runTask(controller, [&] {
        return invokeQml(window, "runPreset", {engine.toScriptValue(preset)});
    });
}

static bool verifyPdfEdits(QQmlApplicationEngine &engine, QObject *root, Controller &controller,
                           const QString &source, const QString &destination)
{
    const QVariantMap firstPage{{"pages", "1"}};
    if (!runSuggestedWorkflow(engine, root, controller, source, destination,
                              {{"pdf.crop", firstPage}, {"pdf.number", firstPage}, {"pdf.watermark", firstPage}}))
        return false;
    const auto outputs = controller.resultItems(controller.jobs().size() - 1);
    return outputs.size() == 1 &&
           outputs.constFirst().toMap().value("path").toString().endsWith("-watermarked.pdf") &&
           outputs.constFirst().toMap().value("canOpen").toBool();
}

static bool verifySubtitles(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    QTemporaryDir directory;
    if (!directory.isValid())
        return false;
    QFile source(directory.filePath(QStringLiteral("中文字幕 样本.srt")));
    const auto original = QStringLiteral("1\n00:00:01,100 --> 00:00:02,800\n<b>测试字幕</b>\n\n").toUtf8();
    if (!source.open(QIODevice::WriteOnly) || source.write(original) != original.size())
        return false;
    source.close();
    if (!runSuggestedWorkflow(engine, root, controller, source.fileName(), directory.filePath("output"),
                              {{"subtitle.shift", {{"offset_ms", "-600"}}},
                               {"subtitle.convert", {{"format", "vtt"}}},
                               {"subtitle.transcript", {{"timestamps", true}}}}))
        return false;
    const auto outputs = controller.resultItems(controller.jobs().size() - 1);
    if (outputs.size() != 1)
        return false;
    const auto item = outputs.constFirst().toMap();
    QFile transcript(item.value("path").toString());
    return item.value("canOpen").toBool() && transcript.open(QIODevice::ReadOnly) &&
           transcript.readAll() == QStringLiteral("[00:00:00.500]\n测试字幕\n").toUtf8() &&
           source.open(QIODevice::ReadOnly) && source.readAll() == original;
}

static bool verifyFileTools(QQmlApplicationEngine &engine, QObject *root, Controller &controller,
                            const QString &source, const QDir &directory)
{
    auto window = engine.newQObject(root);
    const auto jobIndex = controller.jobs().size() - 1;
    const auto job = controller.jobs().at(jobIndex).toMap();
    const auto files = controller.resultItems(jobIndex);
    if (files.size() != 1) {
        qWarning("Compression result list does not contain one item.");
        return false;
    }
    const auto item = files.first().toMap();
    const auto path = item.value("path").toString();
    if (!item.value("canOpen").toBool() || item.value("original_bytes").toLongLong() != QFileInfo(source).size() ||
        item.value("target_bytes").toLongLong() != 97 * 1024 || !controller.useResults(jobIndex, {source}).isEmpty()) {
        qWarning("Compression result metadata or path validation failed.");
        return false;
    }

    auto results = engine.newQObject(root->findChild<QObject *>("taskResults"));
    if (!invokeQml(results, "showJob", {QJSValue(int(jobIndex)), QJSValue(job.value("directory").toString())}) ||
        !invokeQml(results, "choose", {QJSValue(path), QJSValue(true)}) ||
        !invokeQml(results, "useSelected") ||
        window.property("inputs").toVariant().toList() != QVariantList{path}) {
        qWarning("Task results could not be reused as input.");
        return false;
    }

    const QVariantList workflow = {
        QVariantMap{{"tool", "image.resize"}, {"params", QVariantMap{{"width", "160"}, {"height", "160"}}}},
        QVariantMap{{"tool", "image.compress"}, {"params", QVariantMap{{"target_kib", "97"}}}},
        QVariantMap{{"tool", "pdf.from_images"}, {"params", QVariantMap{}}},
    };
    const auto name = QStringLiteral("测试图片工作流");
    if (!controller.saveWorkflowPreset(name, workflow, {path}).isEmpty() ||
        controller.saveWorkflowPreset(name, workflow, {path}).isEmpty())
        return false;
    const auto saved = QSettings().value("tools/presets").toList();
    if (saved.size() != 1 || saved.first().toMap().value("steps").toList().size() != 3)
        return false;
    if (!runTask(controller, [&] {
        return invokeQml(window, "runPreset", {engine.toScriptValue(saved.first())});
    }) || !lastOutput(controller, "03/images.pdf").isFile() || !controller.removePreset(name).isEmpty()) {
        qWarning("Saved three-step workflow did not finish with a PDF.");
        return false;
    }

    auto rename = engine.newQObject(root->findChild<QObject *>("renamePreview"));
    QEventLoop wait;
    QObject::connect(&controller, &Controller::renamePreviewReady, &wait, &QEventLoop::quit);
    QTimer::singleShot(8000, &wait, &QEventLoop::quit);
    if (!invokeQml(rename, "showPreview", {engine.toScriptValue(QVariantList{path, source}),
                   engine.toScriptValue(QVariantMap{{"prefix", "new-"}, {"start", "8"}, {"digits", "2"}}),
                   QJSValue(directory.filePath("rename"))}))
        return false;
    if (controller.inspecting())
        wait.exec();
    const auto rows = rename.property("rows").toVariant().toList();
    if (!rename.property("applicable").toBool() || rows.size() != 2 ||
        rows.first().toMap().value("name") != "new-08.jpg" || rows.last().toMap().value("name") != "new-09.png") {
        qWarning() << "Rename preview did not preserve the supplied order."
                   << rename.property("notice").toString() << "rows:" << rows.size()
                   << "loading:" << rename.property("loading").toBool();
        return false;
    }
    if (!runTask(controller, [&] { return invokeQml(rename, "submitPreview"); }) ||
        !lastOutput(controller, "new-08.jpg").isFile() || !lastOutput(controller, "new-09.png").isFile() ||
        !QFileInfo(source).isFile() || !QFileInfo(path).isFile())
        return false;
    const auto noisePath = directory.filePath("over-target-fixture.png");
    QImage noise(96, 96, QImage::Format_RGB32);
    quint32 bits = 17;
    for (int y = 0; y < noise.height(); ++y)
        for (int x = 0; x < noise.width(); ++x) {
            bits = bits * 1664525u + 1013904223u;
            noise.setPixel(x, y, 0xff000000u | (bits & 0x00ffffffu));
        }
    const auto resultRoot = directory.filePath("oversize-original-result");
    if (!noise.save(noisePath) || !runTask(controller, [&] {
        controller.submit("image.compress", {noisePath},
                          {{"format", "png"}, {"target_kib", "1"}, {"keep_dimensions", "true"}}, resultRoot);
        return true;
    })) return false;
    const auto overIndex = int(controller.jobs().size() - 1);
    const auto over = controller.resultItems(overIndex).value(0).toMap();
    const auto overPath = over.value("path").toString();
    const auto overBytes = QFileInfo(overPath).size();
    const auto previous = controller.jobs().last().toMap().value("directory").toString();
    root->findChild<QObject *>("outputDirectory")->setProperty("text", directory.filePath("oversize-retry"));
    if (overBytes <= 1024 || over.value("imageTargetRetry").toMap().isEmpty() ||
        !invokeQml(results, "showJob", {overIndex, previous}) ||
        !invokeQml(results, "choose", {overPath, true}) ||
        !runTask(controller, [&] { return invokeQml(results, "retryOversize"); }))
        return false;
    const auto next = controller.jobs().last().toMap();
    const QFileInfo retried(controller.resultItems(controller.jobs().size() - 1).value(0).toMap().value("path").toString());
    if (next.value("directory").toString() == previous || !retried.isFile() || retried.size() > 1024 ||
        QFileInfo(overPath).size() != overBytes || !QFileInfo(noisePath).isFile()) return false;
    qInfo("Image result shortlist passed: retry only the selected over-target original into a new result.");
    return true;
}

static bool verifyWorkbench(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    QTemporaryDir files;
    if (!files.isValid())
        return false;
    const auto pdfPath = files.filePath(QStringLiteral("样本 A.pdf"));
    const auto imagePath = files.filePath(QStringLiteral("插页 B.png"));
    {
        QPdfWriter pdf(pdfPath);
        QPainter painter(&pdf);
        if (!painter.isActive())
            return false;
        painter.drawText(100, 200, "First page");
        if (!pdf.newPage())
            return false;
        painter.drawText(100, 200, "Second page");
    }
    QImage image(320, 240, QImage::Format_RGB32);
    image.fill(Qt::red);
    if (!image.save(imagePath))
        return false;

    auto window = engine.newQObject(root);
    const auto urls = QVariantList{QUrl::fromLocalFile(pdfPath), QUrl::fromLocalFile(imagePath),
                                   QUrl::fromLocalFile(pdfPath)};
    window.setProperty("inputs", engine.toScriptValue(QVariantList{}));
    if (!invokeQml(window, "addUrls", {engine.toScriptValue(urls)}) ||
        window.property("inputs").toVariant().toList() != QVariantList{pdfPath, imagePath} ||
        window.property("suggestions").property(0).property("id").toString() != "pdf.compose")
        return false;

    const auto awaitPages = [&](const std::function<bool()> &request) {
        QEventLoop wait;
        QObject::connect(&controller, &Controller::pdfPreviewReady, &wait, &QEventLoop::quit);
        QTimer::singleShot(6000, &wait, &QEventLoop::quit);
        if (!request())
            return false;
        if (controller.inspecting())
            wait.exec();
        return !controller.inspecting();
    };
    window.setProperty("inputs", engine.toScriptValue(QVariantList{pdfPath}));
    if (!awaitPages([&] { return invokeQml(window, "openWorkbench"); }))
        return false;

    auto panel = engine.newQObject(root->findChild<QObject *>("pdfWorkbench"));
    const auto thumbnail = panel.property("pages").property(0).property("thumbnail").toVariant().toUrl().toLocalFile();
    if (panel.property("pages").property("length").toInt() != 2 || !QFileInfo(thumbnail).isFile() ||
        !awaitPages([&] { return invokeQml(panel, "importPaths", {engine.toScriptValue(QVariantList{imagePath})}); }) ||
        panel.property("pages").property("length").toInt() != 3 || !QFileInfo(thumbnail).isFile() ||
        !invokeQml(panel, "movePage", {QJSValue(2), QJSValue(0)}) ||
        !invokeQml(panel, "rotatePage") ||
        panel.property("pages").property(0).property("rotation").toInt() != 90 ||
        !invokeQml(panel, "movePage", {QJSValue(2), QJSValue(1)}) ||
        !invokeQml(panel, "removePage") ||
        panel.property("pages").property("length").toInt() != 2)
        return false;

    panel.setProperty("outputDirectory", files.filePath("results"));
    QEventLoop exportWait;
    QObject::connect(&controller, &Controller::jobsChanged, &exportWait, [&] {
        if (!controller.busy()) exportWait.quit();
    });
    QTimer::singleShot(7000, &exportWait, &QEventLoop::quit);
    if (!invokeQml(panel, "exportPdf"))
        return false;
    if (controller.busy())
        exportWait.exec();
    if (!lastOutput(controller, "workbench.pdf").isFile())
        return false;

    QEventLoop previewWait;
    QObject::connect(&controller, &Controller::pdfCompressionReady, &previewWait, &QEventLoop::quit);
    QTimer::singleShot(8000, &previewWait, &QEventLoop::quit);
    if (!invokeQml(panel, "open") || !invokeQml(panel, "previewCompression", {QJSValue(1)}))
        return false;
    if (controller.inspecting())
        previewWait.exec();
    const auto preview = panel.property("compression");
    const auto bytes = preview.property("size").toInt();
    const QUrl original = preview.property("before").toVariant().toUrl();
    const QUrl optimized = preview.property("after").toVariant().toUrl();
    QFile stagedPdf(QFileInfo(optimized.toLocalFile()).dir().filePath("compressed.pdf"));
    if (!stagedPdf.open(QIODevice::ReadOnly))
        return false;
    const auto stagedBytes = stagedPdf.readAll();
    stagedPdf.close();
    if (bytes <= 0 || !QFileInfo(original.toLocalFile()).isFile() || !QFileInfo(optimized.toLocalFile()).isFile() ||
        stagedBytes.size() != bytes || preview.property("met").toBool() != (bytes <= 1024) ||
        !invokeQml(panel, "saveCompression") || QFileInfo(optimized.toLocalFile()).exists())
        return false;
    QFile savedPdf(lastOutput(controller, "workbench.pdf").filePath());
    if (!savedPdf.open(QIODevice::ReadOnly) || savedPdf.readAll() != stagedBytes)
        return false;
    savedPdf.close();

    if (!awaitPages([&] {
            controller.previewPdf({imagePath}, 3);
            controller.clearPdfPreview();
            return true;
        }) || panel.property("notice").toString().isEmpty() || QFileInfo(thumbnail).exists())
        return false;
    panel.setProperty("pages", engine.toScriptValue(QVariantList{}));

    if (!verifyPdfEdits(engine, root, controller, pdfPath, files.filePath("pdf-edits"))) {
        qWarning("PDF editing tools did not complete from the desktop workflow.");
        return false;
    }
    window.setProperty("inputs", engine.toScriptValue(QVariantList{imagePath}));
    const auto presets = window.property("matchingPresets");
    auto photo = presets.property(0);
    if (photo.property("tool").toString() != "image.compress")
        return false;
    root->findChild<QObject *>("outputDirectory")->setProperty("text", files.filePath("preset-output"));
    const QString presetName = QStringLiteral("测试自定义预设");
    if (!controller.savePreset(presetName, "image.compress", {{"target_kib", "40"}}, {imagePath}).isEmpty())
        return false;
    const auto saved = QSettings().value("tools/presets").toList();
    if (saved.size() != 1 || saved.constFirst().toMap().value("params").toMap().value("target_kib") != "40" ||
        controller.savePreset(presetName, "image.compress", {}, {imagePath}).isEmpty() ||
        controller.savePreset("password", "pdf.encrypt", {{"password", "dummy"}}, {pdfPath}).isEmpty() ||
        !controller.removePreset(presetName).isEmpty() || !QSettings().value("tools/presets").toList().isEmpty())
        return false;
    QEventLoop presetWait;
    QObject::connect(&controller, &Controller::jobsChanged, &presetWait, [&] {
        if (!controller.busy()) presetWait.quit();
    });
    QTimer::singleShot(7000, &presetWait, &QEventLoop::quit);
    if (!invokeQml(window, "runPreset", {photo}))
        return false;
    if (controller.busy())
        presetWait.exec();
    const auto outputs = QDir(controller.jobs().constLast().toMap().value("directory").toString())
                             .entryInfoList({"*.jpg"}, QDir::Files);
    return outputs.size() == 1 && outputs.first().size() > 0 && outputs.first().size() <= 100000 &&
           verifyFileTools(engine, root, controller, imagePath, QDir(files.path()));
}

static bool verifyEngineRegistry()
{
    QTemporaryDir fixture;
    if (!fixture.isValid())
        return false;
    const QDir root(fixture.path());
    const QMap<QString, QString> bundled{
        {"FORMABOX_SOFFICE", "engines/libreoffice/program/soffice.com"},
        {"FORMABOX_FFMPEG", "engines/ffmpeg/ffmpeg.exe"},
        {"FORMABOX_TESSERACT", "engines/tesseract/tesseract.exe"},
        {"FORMABOX_WHISPER", "engines/whisper/whisper-cli.exe"},
    };
    for (const auto &relative : bundled) {
        QFile program(root.filePath(relative));
        if (!root.mkpath(QFileInfo(program).absolutePath()) || !program.open(QIODevice::WriteOnly))
            return false;
    }
    const EngineRegistry packaged(root.path());
    if (!packaged.hasBundledEngines() || packaged.options().size() != bundled.size())
        return false;

    QFile custom(root.filePath("whisper-cli.exe"));
    if (!custom.open(QIODevice::WriteOnly))
        return false;
    custom.close();
    const EngineRegistry development(root.filePath("development"));
    if (development.hasBundledEngines())
        return false;
    const QVariantMap invalid{{"whisper-cli", "whisper-cli.exe"}};
    const QVariantMap requested{{"whisper-cli", custom.fileName()}};
    QVariantMap candidates;
    if (development.validate(invalid, candidates).isEmpty() ||
        !development.validate(requested, candidates).isEmpty() || candidates != requested)
        return false;

    QProcessEnvironment inherited;
    for (auto it = bundled.cbegin(); it != bundled.cend(); ++it)
        inherited.insert(it.key(), root.filePath("stale.exe"));
    inherited.insert("TESSDATA_PREFIX", root.filePath("old-tessdata"));
    auto packagedEnvironment = inherited;
    packaged.configure(packagedEnvironment, &candidates);
    for (auto it = bundled.cbegin(); it != bundled.cend(); ++it) {
        if (packagedEnvironment.value(it.key()) != root.filePath(it.value()))
            return false;
    }
    if (packagedEnvironment.contains("TESSDATA_PREFIX"))
        return false;

    const QVariantMap wrong{{"whisper-cli", QVariantMap{{"ok", true}, {"path", root.filePath("engines/whisper/whisper-cli.exe")}}}};
    const QVariantMap verified{{"whisper-cli", QVariantMap{{"ok", true}, {"path", custom.fileName()}}}};
    if (development.saveTested(candidates, wrong).isEmpty() || !development.savedPaths().isEmpty() ||
        !development.saveTested(candidates, verified).isEmpty())
        return false;
    auto savedEnvironment = inherited;
    development.configure(savedEnvironment);
    auto automaticEnvironment = inherited;
    const QVariantMap automatic;
    development.configure(automaticEnvironment, &automatic);
    return development.savedPaths() == candidates && development.saveTested(automatic, {}).isEmpty() &&
           savedEnvironment.value("FORMABOX_WHISPER") == custom.fileName() &&
           savedEnvironment.value("TESSDATA_PREFIX") == inherited.value("TESSDATA_PREFIX") &&
           automaticEnvironment.value("FORMABOX_WHISPER") == inherited.value("FORMABOX_WHISPER");
}

static bool waitForVerification(const std::function<bool()> &condition, int timeout = 10000);

static bool verifyEngineControls(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    auto window = engine.newQObject(root);
    if (!invokeQml(window, "showSettings", {QJSValue("engines")})) return false;
    const auto *button = root->findChild<QObject *>("engineSettingsButton");
    auto *settings = root->findChild<QObject *>("engineSettings");
    if (!button || button->property("visible").toBool() == controller.hasBundledEngines())
        return false;
    auto *selfTest = root->findChild<QObject *>("bundledEngineSelfTest");
    auto *appearance = root->findChild<QObject *>("appearanceSettings");
    if (!selfTest || !appearance || !selfTest->property("visible").toBool())
        return false;
#ifndef Q_OS_WIN
    if (!QMetaObject::invokeMethod(selfTest, "clicked") ||
        !waitForVerification([&] { return !appearance->property("waitingForEngines").toBool(); }))
        return false;
    const auto bundled = engine.newQObject(appearance).property("engineResults").toVariant().toMap();
    if (bundled.size() != 4 || std::any_of(bundled.cbegin(), bundled.cend(), [](const auto &item) {
        return item.toMap().value("status") != QStringLiteral("missing");
    })) return false;
    qInfo("Bundled engine UI passed: all four absent bundles reported missing without system fallback.");
#endif
    if (!controller.hasBundledEngines()) {
        const auto dialog = engine.newQObject(settings);
        return invokeQml(dialog, "open") && dialog.property("engines").property("length").toInt() == 4 &&
               invokeQml(dialog, "close") && invokeQml(window, "showCategory", {QJSValue(QStringLiteral("常用"))});
    }
    if (settings)
        return false;

    QStringList available = {"video.frames", "image.ocr", "doc.pdf"};
    if (QFileInfo(QDir(QCoreApplication::applicationDirPath()).filePath("engines/whisper/whisper-cli.exe")).isFile())
        available.append("audio.transcribe");
    for (const auto &entry : controller.tools()) {
        const auto tool = entry.toMap();
        if (tool.value("missing_engines").toList().isEmpty())
            available.removeAll(tool.value("id").toString());
    }
    if (!available.isEmpty()) {
        qWarning().noquote() << "Bundled tools unavailable:" << available.join(", ");
        return false;
    }
    qInfo("Bundled engine settings hidden and packaged tools available.");
    return invokeQml(window, "showCategory", {QJSValue(QStringLiteral("常用"))});
}

static bool verifyToolNavigation(QJSValue window, QObject *root, const QVariantList &tools)
{
    const auto showCategory = [&](const QString &category) {
        return invokeQml(window, "showCategory", {QJSValue(category)});
    };
    const auto visibleIds = [&] {
        QStringList ids;
        for (const auto &tool : window.property("visibleTools").toVariant().toList())
            ids.append(tool.toMap().value("id").toString());
        return ids;
    };
    auto *search = root->findChild<QObject *>("toolSearch");
    const auto *workflowToggle = root->findChild<QObject *>("workflowToggle");
    const auto featured = visibleIds();
    if (!search || !workflowToggle || window.property("category").toString() != QStringLiteral("常用") ||
        window.property("workflowExpanded").toBool() || window.property("taskCenterExpanded").toBool() ||
        featured.size() != 6 || featured.first() != "doc.pdf" ||
        QSet<QString>(featured.cbegin(), featured.cend()).size() != featured.size())
        return false;

    if (!showCategory(QStringLiteral("文本与数据")) || !visibleIds().contains("data.json") ||
        !showCategory(QStringLiteral("文件管理")) || !visibleIds().contains("file.rename") ||
        !showCategory(QStringLiteral("隐私与安全")) || !visibleIds().contains("privacy.encrypt") ||
        !showCategory(QStringLiteral("音频")) ||
        !visibleIds().contains("audio.convert") || visibleIds().contains("pdf.ocr"))
        return false;

    QSet<QString> discoverable;
    const auto sections = window.property("availableSections").toVariant().toList();
    for (const auto &section : sections) {
        if (!showCategory(section.toMap().value("title").toString()) || visibleIds().isEmpty())
            return false;
        const auto ids = visibleIds();
        for (const auto &id : ids) {
            if (discoverable.contains(id)) return false;
            discoverable.insert(id);
        }
    }
    if (discoverable.size() != tools.size()) return false;

    search->setProperty("text", QStringLiteral("减小照片体积"));
    if (visibleIds().value(0) != "image.compress") return false;
    search->setProperty("text", QStringLiteral("去除拍摄位置"));
    if (visibleIds().value(0) != "image.privacy_clean") return false;
    search->setProperty("text", "shrink photo");
    if (visibleIds().value(0) != "image.compress") return false;
    search->setProperty("text", "image conevrt");
    if (visibleIds().value(0) != "image.convert") return false;
    search->setProperty("text", " PDF.OCR ");
    if (visibleIds() != QStringList{"pdf.ocr", "pdf.ocr_layout"} || !showCategory(QStringLiteral("全部工具")) ||
        !search->property("text").toString().isEmpty() || visibleIds().isEmpty() || visibleIds().size() >= tools.size())
        return false;

    const auto theme = window.property("themeMode");
    window.setProperty("themeMode", "dark");
    const bool darkButton = workflowToggle->property("dark").toBool();
    window.setProperty("themeMode", "light");
    const bool lightButton = !workflowToggle->property("dark").toBool();
    window.setProperty("themeMode", theme);
    return darkButton && lightButton && showCategory(QStringLiteral("常用")) && visibleIds() == featured;
}

static bool verifyCommandPalette(QQmlApplicationEngine &engine, QObject *root)
{
    auto *palette = root->findChild<QObject *>("commandPalette");
    auto *window = qobject_cast<QQuickWindow *>(root);
    if (!palette || !window)
        return false;

    const auto panel = engine.newQObject(palette);
    const auto sendKey = [window](Qt::Key key) {
        QKeyEvent press(QEvent::KeyPress, key, Qt::NoModifier);
        QCoreApplication::sendEvent(window, &press);
    };
    if (!invokeQml(panel, "show", {QJSValue("pdf.ocr")}))
        return false;
    QEventLoop opening;
    QObject::connect(palette, SIGNAL(opened()), &opening, SLOT(quit()));
    QTimer::singleShot(1500, &opening, &QEventLoop::quit);
    if (!palette->property("opened").toBool())
        opening.exec();
    auto *results = palette->findChild<QObject *>("commandResults");
    if (!palette->property("opened").toBool() || !results || results->property("count").toInt() != 2)
        return false;
    sendKey(Qt::Key_Down);
    if (results->property("currentIndex").toInt() != 1)
        return false;
    sendKey(Qt::Key_Return);
    const auto rootObject = engine.newQObject(root);
    return rootObject.property("selected").property("id").toString() == "pdf.ocr_layout" &&
           rootObject.property("inspectorVisible").toBool();
}

static bool verifyStudio(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    auto *popup = root->findChild<QObject *>("studioPreview");
    QTemporaryDir sample;
    if (!popup || !sample.isValid())
        return false;
    const auto source = sample.filePath(QStringLiteral("报名照片.png"));
    QImage image(400, 360, QImage::Format_RGB32);
    image.fill(Qt::darkCyan);
    if (!image.save(source))
        return false;
    QVariantMap spec;
    for (const auto &entry : controller.tools())
        if (entry.toMap().value("id").toString() == "image.id_photo")
            spec = entry.toMap();
    auto window = engine.newQObject(root);
    if (spec.isEmpty() || !controller.setFavorites({"image.id_photo", "folder.batch"}) ||
        window.property("visibleTools").property("length").toInt() != 2 ||
        !controller.setFavorites({}))
        return false;

    auto dialog = engine.newQObject(popup);
    const auto wait = [&](const std::function<bool()> &start, const QString &field) {
        QEventLoop loop;
        QVariantMap result;
        QString error;
        QObject::connect(&controller, &Controller::studioPreviewReady, &loop,
                         [&](const QVariantMap &reply, const QString &reason) {
            result = reply;
            error = reason;
            loop.quit();
        });
        QTimer::singleShot(6500, &loop, &QEventLoop::quit);
        if (!start()) return false;
        loop.exec();
        if (!error.isEmpty()) qWarning().noquote() << error;
        return error.isEmpty() && result.contains(field);
    };
    const bool loaded = wait([&] {
        return invokeQml(dialog, "show", {engine.toScriptValue(spec), engine.toScriptValue(QVariantList{source}),
                                         engine.toScriptValue(QVariantMap{}), QJSValue(sample.path())});
    }, "image");
    const bool evaluated = loaded && wait([&] { return invokeQml(dialog, "request", {QJSValue("evaluate")}); },
                                          "photoSize");
    return invokeQml(dialog, "close") && evaluated;
}

static bool verifyReadingAndImageWorkbenches(QQmlApplicationEngine &engine, QObject *root,
                                            Controller &controller)
{
    QTemporaryDir files;
    auto *imageDialog = root->findChild<QObject *>("imageWorkbench");
    auto *readerDialog = root->findChild<QObject *>("pdfReader");
    if (!files.isValid() || !imageDialog || !readerDialog)
        return false;

    const auto png = files.filePath(QStringLiteral("原图 样本.png"));
    const auto pdf = files.filePath(QStringLiteral("阅读 样本.pdf"));
    QImage image(240, 160, QImage::Format_ARGB32);
    image.fill(QColor(30, 100, 210, 95));
    if (!image.save(png))
        return false;
    {
        QPdfWriter writer(pdf);
        QPainter painter(&writer);
        if (!painter.isActive())
            return false;
        painter.drawText(800, 600, "Omnora workbench test");
        if (!writer.newPage())
            return false;
        painter.drawText(800, 600, "Second page");
    }
    const auto contents = [](const QString &path) {
        QFile file(path);
        return file.open(QIODevice::ReadOnly) ? file.readAll() : QByteArray{};
    };
    const auto initialPng = contents(png);
    const auto initialPdf = contents(pdf);
    const auto waitUntil = [](const std::function<bool()> &ready) {
        if (ready())
            return true;
        QEventLoop loop;
        QTimer check;
        QObject::connect(&check, &QTimer::timeout, &loop, [&] { if (ready()) loop.quit(); });
        check.start(25);
        QTimer::singleShot(8000, &loop, &QEventLoop::quit);
        loop.exec();
        return ready();
    };
    auto window = engine.newQObject(root);
    auto editor = engine.newQObject(imageDialog);
    auto reader = engine.newQObject(readerDialog);
    root->findChild<QObject *>("outputDirectory")->setProperty("text", files.filePath("exports"));
    window.setProperty("inputs", engine.toScriptValue(QVariantList{png}));
    if (!invokeQml(window, "openImageWorkbench") ||
        !waitUntil([&] { return editor.property("currentPreview").toBool(); }))
        return false;
    editor.setProperty("rotation", 90);
    if (!invokeQml(editor, "change") || editor.property("currentPreview").toBool() ||
        !waitUntil([&] { return editor.property("currentPreview").toBool(); }))
        return false;

    const auto preview = editor.property("preview");
    const auto after = preview.property("after").toVariant().toUrl().toLocalFile();
    const auto encoded = contents(QFileInfo(after).dir().filePath("edited.png"));
    if (encoded.isEmpty() || preview.property("width").toInt() != 160 ||
        !invokeQml(editor, "exportImage") ||
        contents(lastOutput(controller, "edited.png").filePath()) != encoded ||
        contents(png) != initialPng || !invokeQml(editor, "close"))
        return false;

    window.setProperty("inputs", engine.toScriptValue(QVariantList{pdf}));
    QVariantList firstRendered;
    const auto observeFirstPage = QObject::connect(&controller, &Controller::pdfReaderReady, &controller,
        [&](const QString &action, const QVariantMap &result, const QString &reason) {
            if (action == "pages" && reason.isEmpty() && firstRendered.isEmpty())
                firstRendered = result.value("pages").toList();
        });
    const bool firstPageReady = invokeQml(window, "openPdfReader") && waitUntil([&] {
        const auto imageFile = reader.property("images").property(0).toVariant().toUrl().toLocalFile();
        return !controller.inspecting() && QFileInfo(imageFile).isFile();
    });
    QObject::disconnect(observeFirstPage);
    if (!firstPageReady || firstRendered.size() != 1 ||
        firstRendered.constFirst().toMap().value("page").toInt() != 0)
        return false;
    QString error;
    const auto logFailure = QObject::connect(&controller, &Controller::pdfReaderReady, &controller,
        [&](const QString &, const QVariantMap &, const QString &reason) { if (!reason.isEmpty()) error = reason; });
    readerDialog->findChild<QObject *>("pdfSearchTerm")->setProperty("text", "workbench");
    const bool passed = invokeQml(reader, "searchDocument") &&
        waitUntil([&] { return reader.property("matches").property("length").toInt() == 1; }) &&
        invokeQml(reader, "markSearchHit") && reader.property("dirty").toBool() &&
        invokeQml(reader, "exportPdf") &&
        waitUntil([&] { return !reader.property("dirty").toBool() && lastOutput(controller, "annotated.pdf").isFile(); }) &&
        contents(pdf) == initialPdf;
    QObject::disconnect(logFailure);
    if (!error.isEmpty())
        qWarning().noquote() << error;
    if (!passed)
        return false;

    const auto markedPdf = lastOutput(controller, "annotated.pdf").filePath();
    const auto initialMarked = contents(markedPdf);
    const auto originalMarks = [&] { return reader.property("originalAnnotations").property(0); };
    if (!invokeQml(reader, "openDocument", {QJSValue(markedPdf)}) ||
        !waitUntil([&] { return !controller.inspecting() && originalMarks().property("length").toInt() > 0; }) ||
        !invokeQml(reader, "showOriginal", {QJSValue(0), originalMarks().property(0)}) ||
        !invokeQml(reader, "changeOriginal", {QJSValue("remove")}) ||
        !invokeQml(reader, "exportPdf") ||
        !waitUntil([&] {
            const auto output = lastOutput(controller, "annotated.pdf");
            return !reader.property("dirty").toBool() && output.isFile() && output.filePath() != markedPdf;
        }) || contents(markedPdf) != initialMarked || !invokeQml(reader, "leave") ||
        !waitUntil([&] { return !controller.inspecting() && !readerDialog->property("visible").toBool(); }))
        return false;
    qInfo("PDF reader checks passed: export original annotation removal to a new copy.");

    auto *workspaceObject = root->findChild<QObject *>("toolWorkspace");
    auto *studioObject = root->findChild<QObject *>("studioPreview");
    if (!workspaceObject || !studioObject)
        return false;
    auto workspace = engine.newQObject(workspaceObject);
    auto studio = engine.newQObject(studioObject);
    window.setProperty("inputs", engine.toScriptValue(QVariantList{}));
    const QList<QPair<QString, QString>> entries{{"pdf", "pdf.docx"}, {"video", "video.timeline"},
                                                 {"audio", "audio.timeline"}, {"data", "data.convert"},
                                                 {"files", "file.dedupe_collection"}, {"privacy", "privacy.doc_metadata"},
                                                 {"documents", "doc.markdown"}};
    for (const auto &[category, first] : entries) {
        if (!invokeQml(window, "openToolWorkspace", {QJSValue(category)}) ||
            workspace.property("selected").property("id").toString() != first) {
            qWarning() << "Workspace catalogue verification failed:" << category << first;
            return false;
        }
    }
    if (!invokeQml(workspace, "runOperation") ||
        !waitUntil([&] { return !controller.inspecting() && studio.property("ready").toBool(); })) {
        qWarning("Markdown preview did not open from the document workspace.");
        return false;
    }
    studio.setProperty("documentDraft", QStringLiteral("# 万象工作台\n\n<script>literal</script>"));
    if (!invokeQml(studio, "request", {QJSValue("evaluate")}) ||
        !waitUntil([&] { return !controller.inspecting() && studio.property("documentHtml").toString().contains("<h1>"); }) ||
        !runTask(controller, [&] { return invokeQml(studio, "saveResult"); }))
        return false;
    const auto html = QString::fromUtf8(contents(lastOutput(controller, QStringLiteral("文档.html")).filePath()));
    if (!html.contains(QStringLiteral("<h1>万象工作台</h1>")) || !html.contains("&lt;script&gt;") ||
        html.contains("<script>"))
        return false;

    auto *projectObject = root->findChild<QObject *>("projectWorkbench");
    if (!projectObject)
        return false;
    const auto otherText = files.filePath(QStringLiteral("其他项目.txt"));
    {
        QFile other(otherText);
        if (!other.open(QIODevice::WriteOnly) || other.write("Second page") != 11)
            return false;
    }
    const auto saved = controller.saveProject({}, QStringLiteral("项目样本"), {png, pdf});
    const auto projectId = saved.value("id").toString();
    if (!saved.value("error").toString().isEmpty() || !controller.activateProject(projectId) ||
        !runTask(controller, [&] {
            controller.submit("file.hash", {pdf}, {}, files.filePath("project-out"));
            return true;
        }) || !controller.reloadProjects().isEmpty())
        return false;
    const auto projects = controller.projects();
    if (projects.size() != 1)
        return false;
    const auto project = projects.constFirst().toMap();
    const auto tasks = project.value("tasks").toList();
    if (tasks.size() != 1)
        return false;
    const auto outputs = tasks.constFirst().toMap().value("outputs").toList();
    const auto taskId = tasks.constFirst().toMap().value("taskId").toString();
    const auto firstTrace = controller.projectTaskTrace(projectId, taskId);
    const auto firstSources = firstTrace.value("sources").toList();
    if (!firstTrace.value("sourcesKnown").toBool() || firstSources.size() != 1 ||
        firstSources.constFirst().toMap().value("kind") != "projectInput" ||
        firstSources.constFirst().toMap().value("pathAtUse").toString() != pdf)
        return false;
    const auto originalAssetId = firstSources.constFirst().toMap().value("assetId").toString();
    if (originalAssetId.size() != 32 || firstTrace.value("outputs").toList().size() != 1)
        return false;
    const auto outputAssetId = firstTrace.value("outputs").toList().constFirst().toMap().value("assetId").toString();
    if (outputAssetId.size() != 32 || outputAssetId == originalAssetId)
        return false;
    const auto hashed = lastOutput(controller, "hashes.json").absoluteFilePath();
    auto projectView = engine.newQObject(projectObject);
    const auto other = controller.saveProject({}, QStringLiteral("其他项目"), {otherText});
    const auto otherId = other.value("id").toString();
    if (project.value("inputs").toStringList() != QStringList{QDir::fromNativeSeparators(png), QDir::fromNativeSeparators(pdf)} ||
        outputs.size() != 1 || outputs.constFirst().toMap().value("path").toString() != hashed ||
        otherId.isEmpty() || !other.value("error").toString().isEmpty() ||
        !invokeQml(projectView, "show", {engine.toScriptValue(QVariantList{png})}) ||
        projectView.property("selectedId").toString() != projectId)
        return false;

    const auto search = [&](const QString &query) {
        projectView.setProperty("showSearch", true);
        return invokeQml(projectView, "searchText", {QJSValue(query)}) &&
               waitUntil([&] { return !controller.inspecting() && !projectView.property("searchPending").toBool(); });
    };
    if (!search("sha256") || projectView.property("searchResults").property("length").toInt() != 1 ||
        QDir::fromNativeSeparators(projectView.property("searchResults").property(0).property("path").toString()) != hashed)
        return false;
    const auto counts = [&](const QString &prefix) {
        return projectView.property("searchMessage").toString().startsWith(prefix);
    };
    if (!counts(QStringLiteral("已读取 2 份")) ||
        !invokeQml(projectView, "setIndexEnabled", {QJSValue(true)}) ||
        !search("sha256") || !counts(QStringLiteral("复用 0 份 · 提取 2 份")) ||
        !search("Second page") || !counts(QStringLiteral("复用 2 份 · 提取 0 份")) ||
        projectView.property("searchResults").property("length").toInt() != 1) {
        qWarning() << "Project index search failed:" << projectView.property("searchMessage").toString();
        return false;
    }
    const auto hit = projectView.property("searchResults").property(0);
    if (QDir::fromNativeSeparators(hit.property("path").toString()) != pdf || hit.property("page").toInt() != 2 ||
        !invokeQml(projectView, "openSearchHit", {hit}) ||
        !waitUntil([&] {
            return !controller.inspecting() && reader.property("visible").toBool() &&
                   reader.property("shownDocument").toBool() && reader.property("currentPage").toInt() == 1 &&
                   QDir::fromNativeSeparators(reader.property("sourcePath").toString()) == pdf;
        }) ||
        !invokeQml(reader, "close"))
        return false;

    const auto moved = files.filePath(QStringLiteral("迁移 后.pdf"));
    if (!QFile::rename(pdf, moved) || controller.isCurrentProjectHit(hit.toVariant().toMap()) ||
        !invokeQml(projectView, "show", {engine.toScriptValue(QVariantList{})}) ||
        !search("Second page") || projectView.property("searchResults").property("length").toInt() != 0 ||
        projectView.property("searchIssues").property("length").toInt() != 1 ||
        controller.relocateProjectInput(projectId, pdf, QUrl::fromLocalFile(png)).value("error").toString().isEmpty() ||
        !invokeQml(projectView, "beginRelocation", {QJSValue(pdf)}) ||
        !invokeQml(projectView, "relocate", {engine.toScriptValue(QUrl::fromLocalFile(moved))}) ||
        !controller.reloadProjects().isEmpty() || !search("Second page"))
        return false;
    const auto relocated = controller.projects().constFirst().toMap();
    if (relocated.value("inputs").toStringList() != QStringList{QDir::fromNativeSeparators(png), QDir::fromNativeSeparators(moved)} ||
        relocated.value("tasks").toList() != tasks || contents(moved) != initialPdf ||
        projectView.property("searchResults").property("length").toInt() != 1 ||
        QDir::fromNativeSeparators(projectView.property("searchResults").property(0).property("path").toString()) != moved ||
        !controller.removeProject(otherId).isEmpty())
        return false;
    qInfo("Project checks passed: scoped inputs and outputs, PDF page jump, missing reference and relocation with history preserved.");
    if (!counts(QStringLiteral("复用 1 份 · 提取 1 份")) ||
        !invokeQml(projectView, "setIndexEnabled", {QJSValue(false)}) ||
        !search("Second page") || !counts(QStringLiteral("已读取 2 份")) ||
        !invokeQml(projectView, "setIndexEnabled", {QJSValue(true)}) ||
        !search("Second page") || !counts(QStringLiteral("复用 0 份 · 提取 2 份"))) {
        qWarning() << "Project index reset failed:" << projectView.property("searchMessage").toString();
        return false;
    }
    qInfo("Project index checks passed: opt-in, cold and warm searches, relocation, clear and rebuild.");

    const auto traceFailure = [](const char *stage) {
        qWarning("Project provenance verification failed at %s.", stage);
        return false;
    };
    auto *traceObject = root->findChild<QObject *>("projectTaskTrace");
    if (!traceObject || !invokeQml(projectView, "showTaskTrace", {QJSValue(taskId)}))
        return traceFailure("opening the source view");
    const auto tracedInput = projectView.property("taskTrace").property("sources").property(0);
    if (!traceObject->property("visible").toBool() || tracedInput.property("assetId").toString() != originalAssetId ||
        tracedInput.property("pathAtUse").toString() != pdf || tracedInput.property("currentPath").toString() != moved ||
        !tracedInput.property("available").toBool() || !invokeQml(engine.newQObject(traceObject), "close") ||
        !invokeQml(projectView, "close") || !controller.projectTaskTrace(otherId, taskId).contains("error"))
        return traceFailure("showing original and current locations");
    const auto runHash = [&](const QString &path, const QString &folder) {
        return runTask(controller, [&] {
            controller.submit("file.hash", {path}, {}, files.filePath(folder));
            return true;
        });
    };
    if (!runHash(hashed, "follow-up"))
        return traceFailure("using the generated file");
    const auto chainedId = controller.jobs().constLast().toMap().value("taskId").toString();
    const auto chained = controller.projectTaskTrace(projectId, chainedId).value("sources").toList();
    if (chained.size() != 1 || chained.constFirst().toMap().value("kind") != "artifact" ||
        chained.constFirst().toMap().value("producerTaskId").toString() != taskId ||
        chained.constFirst().toMap().value("assetId").toString() != outputAssetId)
        return traceFailure("matching the generating task");
    {
        QFile altered(hashed);
        if (!altered.open(QIODevice::Append) || altered.write(" ") != 1)
            return traceFailure("preparing a changed artifact");
    }
    if (!runHash(hashed, "after-edit"))
        return traceFailure("using the changed artifact");
    const auto alteredId = controller.jobs().constLast().toMap().value("taskId").toString();
    const auto unlinked = controller.projectTaskTrace(projectId, alteredId).value("sources").toList();
    if (unlinked.size() != 1 || unlinked.constFirst().toMap().value("kind") != "submission" ||
        unlinked.constFirst().toMap().contains("producerTaskId"))
        return traceFailure("rejecting the changed artifact link");

    window.setProperty("inputs", engine.toScriptValue(QVariantList{png}));
    if (!invokeQml(window, "openImageWorkbench") ||
        !waitUntil([&] { return editor.property("currentPreview").toBool(); }) ||
        !runTask(controller, [&] { return invokeQml(editor, "exportImage"); }) ||
        !invokeQml(editor, "close"))
        return traceFailure("exporting the image workbench preview");
    const auto imageTaskId = controller.jobs().constLast().toMap().value("taskId").toString();
    const auto imageSources = controller.projectTaskTrace(projectId, imageTaskId).value("sources").toList();
    if (imageSources.size() != 1 || imageSources.constFirst().toMap().value("pathAtUse").toString() != png ||
        !controller.projectTaskTrace(projectId, imageTaskId).value("sourcesKnown").toBool())
        return traceFailure("recording the workbench input");

    const auto secret = QUuid::createUuid().toString(QUuid::WithoutBraces);
    const auto secretPath = files.filePath(secret + ".txt");
    {
        QFile sensitive(secretPath);
        if (!sensitive.open(QIODevice::WriteOnly) || sensitive.write("fixture") != 7)
            return traceFailure("creating the protected fixture");
    }
    if (!runTask(controller, [&] {
            controller.submit("privacy.encrypt", {secretPath}, {{"password", secret}}, files.filePath("protected"));
            return true;
        }) || !controller.reloadProjects().isEmpty())
        return traceFailure("running the protected request");
    const auto protectedTask = controller.jobs().constLast().toMap();
    if (protectedTask.value("state") != QStringLiteral("完成") ||
        controller.projectTaskTrace(projectId, protectedTask.value("taskId").toString()).value("sourcesKnown").toBool() ||
        QJsonDocument::fromVariant(controller.projects()).toJson(QJsonDocument::Compact).contains(secret.toUtf8()))
        return traceFailure("omitting protected source metadata");
    qInfo("Project provenance checks passed: stable original ID after relocation, linked generated input, changed artifact rejection, workbench export, protected request omission.");
    return controller.removeProject(projectId).isEmpty() && controller.activeProject().isEmpty() &&
           QFileInfo::exists(hashed) && contents(moved) == initialPdf && contents(png) == initialPng;
}


static bool verifyLibraries(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    QTemporaryDir files;
    auto *projectObject = root->findChild<QObject *>("projectWorkbench");
    auto *libraryObject = root->findChild<QObject *>("libraryWorkbench");
    if (!files.isValid() || !projectObject || !libraryObject) return false;
    auto projects = engine.newQObject(projectObject);
    auto view = engine.newQObject(libraryObject);
    const auto fail = [&](const char *stage) {
        qWarning() << "Library verification failed:" << stage << view.property("message").toString();
        return false;
    };
    const auto note = files.filePath(QStringLiteral("共享原件.txt"));
    const auto extra = files.filePath(QStringLiteral("乙库独有.txt"));
    const auto moved = files.filePath(QStringLiteral("新位置.txt"));
    for (const auto &path : {note, extra}) {
        QFile file(path);
        if (!file.open(QIODevice::NewOnly | QIODevice::WriteOnly) || file.write("library sample") != 14)
            return fail("write fixture");
    }
    auto window = engine.newQObject(root);
    if (!invokeQml(window, "openWorkspace", {QJSValue("projects")}) ||
        !invokeQml(projects, "openLibraries", {QJSValue(""), QJSValue(""), QJSValue("")}) ||
        !libraryObject->property("visible").toBool()) return fail("open library manager");
    const auto call = [&](const char *name, const QJSValueList &args) {
        return view.property(QString::fromLatin1(name)).callWithInstance(view, args).toBool();
    };
    const auto add = [&](const QStringList &paths, const QString &project = {}, const QString &task = {}) {
        return call("add", {engine.toScriptValue(paths), QJSValue(project), QJSValue(task)});
    };
    const auto members = [&] { return view.property("selected").property("members"); };
    if (!call("create", {QJSValue("Library A")}) || !add({note})) return fail("first file reference");
    const auto first = view.property("selectedId").toString();
    const auto personal = QStringLiteral("甲库自用");
    const auto review = QStringLiteral("待复习");
    const auto firstAsset = members().property(0).property("assetId").toString();
    if (!controller.changeMemberTag(first, firstAsset, personal, true).isEmpty()) return fail("tag standalone reference");
    const auto saved = controller.saveProject({}, QStringLiteral("资料库来源"), {note});
    const auto owner = saved.value("id").toString();
    if (!saved.value("error").toString().isEmpty() || !controller.activateProject(owner) ||
        !runTask(controller, [&] { controller.submit("file.hash", {note}, {}, files.filePath("result")); return true; }))
        return fail("produce real artifact");
    const auto task = controller.jobs().constLast().toMap().value("taskId").toString();
    const auto trace = controller.projectTaskTrace(owner, task);
    const auto inputId = trace.value("sources").toList().value(0).toMap().value("assetId").toString();
    const auto output = trace.value("outputs").toList().value(0).toMap();
    const auto outputPath = output.value("path").toString();
    auto *join = libraryObject->findChild<QObject *>("addSelectedLibrarySource");
    if (inputId.size() != 32 || output.value("assetId").toString().size() != 32 ||
        !call("create", {QJSValue("Library B")}) || !add({note}, owner) || !add({note, extra}) ||
        !invokeQml(view, "close") || !invokeQml(projects, "openLibraries", {owner, task, outputPath}) ||
        !join || !join->property("visible").toBool() || !QMetaObject::invokeMethod(join, "clicked"))
        return fail("project inputs and artifact to second library");
    const auto second = view.property("selectedId").toString();
    if (members().property("length").toInt() != 3 ||
        members().property(0).property("assetId").toString() != inputId ||
        members().property(2).property("assetId").toString() != output.value("assetId").toString())
        return fail("existing asset IDs and duplicate prevention");
    const auto artifactId = output.value("assetId").toString();
    const auto extraId = members().property(1).property("assetId").toString();
    if (!runTask(controller, [&] { controller.submit("file.hash", {outputPath}, {}, files.filePath("reuse")); return true; }))
        return fail("reuse library artifact in downstream task");
    const auto downstream = controller.jobs().constLast().toMap().value("taskId").toString();
    const auto origin = controller.projectTaskTrace(owner, downstream).value("sources").toList().value(0).toMap();
    if (origin.value("assetId") != artifactId || origin.value("producerTaskId") != task ||
        members().property(2).property("taskId").toString() != task) return fail("match downstream provenance");
    auto *tagEditor = libraryObject->findChild<QObject *>("libraryTagEditor");
    auto *tagInput = libraryObject->findChild<QObject *>("libraryTagInput");
    auto *addTag = libraryObject->findChild<QObject *>("libraryAddTag");
    auto *sourceFilter = libraryObject->findChild<QObject *>("librarySourceFilter");
    auto *tagFilter = libraryObject->findChild<QObject *>("libraryTagFilter");
    if (!tagEditor || !tagInput || !addTag || !sourceFilter || !tagFilter) return fail("tag controls");
    const auto tagMember = [&](const QString &id) {
        if (!invokeQml(view, "editTags", {id}) || !tagEditor->property("visible").toBool()) return false;
        tagInput->setProperty("text", " " + review + " ");
        if (!QMetaObject::invokeMethod(addTag, "clicked") ||
            !call("changeTag", {review, true}) || !invokeQml(engine.newQObject(tagEditor), "close")) return false;
        return true;
    };
    const auto shownIds = [&] {
        QStringList ids;
        for (const auto &row : view.property("shownMembers").toVariant().toList())
            ids.append(row.toMap().value("assetId").toString());
        return ids;
    };
    const auto choose = [](QObject *control, int index) {
        return QMetaObject::invokeMethod(control, "activated", Q_ARG(int, index));
    };
    if (members().property(0).property("tags").property("length").toInt() != 0 ||
        !tagMember(inputId) || !tagMember(artifactId) ||
        members().property(2).property("tags").toVariant().toStringList() != QStringList{review} ||
        controller.changeMemberTag(second, inputId, "a\nb", true).isEmpty())
        return fail("edit and deduplicate local tags");
    if (!choose(tagFilter, 1) || shownIds() != QStringList{extraId} ||
        !choose(sourceFilter, 3) || shownIds() != QStringList{extraId} ||
        !choose(tagFilter, 2) || !shownIds().isEmpty() ||
        !choose(sourceFilter, 0) || shownIds() != QStringList{inputId, artifactId} ||
        !choose(sourceFilter, 1) || shownIds() != QStringList{inputId} ||
        !choose(sourceFilter, 2) || shownIds() != QStringList{artifactId})
        return fail("source, untagged, tag and combined filters");
    if (!controller.changeMemberTag(second, artifactId, review, false).isEmpty() ||
        call("useMembers", {QJSValue(""), QJSValue(false)}) || !shownIds().isEmpty() ||
        !libraryObject->property("visible").toBool() ||
        !tagMember(artifactId) || shownIds() != QStringList{artifactId} ||
        !call("useMembers", {QJSValue(""), QJSValue(false)}) ||
        window.property("inputs").toVariant().toStringList() != QStringList{outputPath} ||
        !invokeQml(window, "openWorkspace", {QJSValue("projects")}) ||
        !invokeQml(projects, "openLibraries", {QJSValue(""), QJSValue(""), QJSValue("")}))
        return fail("recheck external tag edit and load only matches");
    view.setProperty("selectedId", first);
    if (members().property("length").toInt() != 1 || members().property(0).property("assetId").toString() != inputId ||
        members().property(0).property("tags").toVariant().toStringList() != QStringList{personal} ||
        add({extra, files.filePath("missing.txt")}) || members().property("length").toInt() != 1)
        return fail("independent scope and atomic add");
    if (!QFile::rename(note, moved) ||
        !controller.relocateProjectInput(owner, note, QUrl::fromLocalFile(moved)).value("error").toString().isEmpty() ||
        !controller.removeProject(owner).isEmpty() || !invokeQml(view, "close") ||
        !invokeQml(projects, "openLibraries", {QJSValue(""), QJSValue(""), QJSValue("")}))
        return fail("relocate then reopen after source project removal");
    if (members().property(0).property("path").toString() != moved ||
        members().property(0).property("originalPath").toString() != note ||
        !choose(sourceFilter, 1) || !choose(tagFilter, 2) || shownIds() != QStringList{inputId} ||
        !call("removeMember", {QJSValue(inputId)}) || members().property("length").toInt() != 0 ||
        !shownIds().isEmpty() || !add({moved}) || !shownIds().isEmpty() ||
        !members().property(0).property("tags").toVariant().toStringList().isEmpty() ||
        !call("removeLibrary", {QJSValue(first)}) || view.property("selectedId").toString() != second ||
        members().property("length").toInt() != 3 || members().property(0).property("path").toString() != moved ||
        members().property(0).property("tags").toVariant().toStringList() != QStringList{review} ||
        !choose(sourceFilter, 2) || !choose(tagFilter, 2) || shownIds() != QStringList{artifactId})
        return fail("remove only first library membership and list");
    view.property("resetFilters").callWithInstance(view);
    auto *preview = root->findChild<QObject *>("studioPreview");
    if (!preview || !call("useMembers", {QJSValue(inputId), QJSValue(true)}) ||
        !waitForVerification([&] { return !controller.inspecting() && preview->property("ready").toBool(); }) ||
        engine.newQObject(preview).property("paths").property(0).toString() != moved ||
        !invokeQml(engine.newQObject(preview), "close") || !invokeQml(window, "openWorkspace", {QJSValue("projects")}) ||
        !invokeQml(projects, "openLibraries", {QJSValue(""), QJSValue(""), QJSValue("")}))
        return fail("preview relocated member");
    if (!call("useMembers", {QJSValue(""), QJSValue(false)}) ||
        window.property("inputs").toVariant().toStringList() != QStringList{moved, extra, outputPath})
        return fail("load remaining library into workspace");
    {
        QFile changed(outputPath);
        if (!changed.open(QIODevice::Append) || changed.write(" ") != 1) return false;
    }
    auto *searchObject = root->findChild<QObject *>("libraryBodySearch");
    if (!searchObject || !invokeQml(window, "openWorkspace", {QJSValue("projects")}) ||
        !invokeQml(projects, "openLibraries", {QJSValue(""), QJSValue(""), QJSValue("")}) ||
        !call("openBodySearch", {})) return fail("open search with changed artifact");
    auto bodySearch = engine.newQObject(searchObject);
    if (!bodySearch.property("search").callWithInstance(bodySearch, {QJSValue("library sample")}).toBool() ||
        !waitForVerification([&] { return !controller.inspecting() && !bodySearch.property("pending").toBool(); }) ||
        bodySearch.property("hits").property("length").toInt() != 2 ||
        bodySearch.property("issues").property("length").toInt() != 1 ||
        QDir::fromNativeSeparators(bodySearch.property("issues").property(0).property("path").toString()) != outputPath ||
        !invokeQml(bodySearch, "close") || !invokeQml(view, "close") || !invokeQml(projects, "close"))
        return fail("exclude changed artifact and keep valid members searchable");
    if (!controller.libraryInputs(second, {}).contains("error") ||
        controller.libraryInputs(second, inputId).value("paths").toStringList() != QStringList{moved} ||
        !controller.removeLibrary(second).isEmpty() || !controller.libraryView().value("libraries").toList().isEmpty())
        return fail("changed artifact and final removal");
    QFile original(moved);
    if (!original.open(QIODevice::ReadOnly) || original.readAll() != "library sample" ||
        !QFileInfo::exists(extra) || !QFileInfo::exists(outputPath)) return fail("retain original files");
    qInfo("Library checks passed: shared asset ID, independent members, disk reopen, relocation, artifact validation, workspace load and non-destructive removal.");
    qInfo("Library tag checks passed: per-library labels, identity promotion, combined filters, downstream provenance, stale results, filtered load and membership cleanup.");
    return true;
}

static bool verifyLibrarySearch(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    QTemporaryDir files;
    auto *projectObject = root->findChild<QObject *>("projectWorkbench");
    auto *libraryObject = root->findChild<QObject *>("libraryWorkbench");
    auto *searchObject = root->findChild<QObject *>("libraryBodySearch");
    auto *openButton = root->findChild<QObject *>("openLibraryBodySearch");
    auto *queryInput = root->findChild<QObject *>("libraryBodyQuery");
    auto *runButton = root->findChild<QObject *>("runLibraryBodySearch");
    auto *readerObject = root->findChild<QObject *>("pdfReader");
    if (!files.isValid() || !projectObject || !libraryObject || !searchObject || !openButton ||
        !queryInput || !runButton || !readerObject) return false;
    auto window = engine.newQObject(root);
    auto projects = engine.newQObject(projectObject);
    auto library = engine.newQObject(libraryObject);
    auto search = engine.newQObject(searchObject);
    auto reader = engine.newQObject(readerObject);
    const auto fail = [&](const char *stage) {
        qWarning() << "Library body search failed:" << stage << search.property("notice").toString();
        return false;
    };
    const auto write = [](const QString &path, const QByteArray &body) {
        QFile file(path);
        return file.open(QIODevice::WriteOnly | QIODevice::Truncate) && file.write(body) == body.size();
    };
    const auto pdf = files.filePath(QStringLiteral("两页资料.pdf"));
    const auto moved = files.filePath(QStringLiteral("迁移资料.pdf"));
    const auto note = files.filePath(QStringLiteral("甲库.txt"));
    const auto folder = files.filePath(QStringLiteral("乙库"));
    const auto other = QDir(folder).filePath(QStringLiteral("笔记.md"));
    if (!QDir().mkpath(folder) || !write(note, "library needle in A") || !write(other, "library needle in B")) return false;
    {
        QPdfWriter writer(pdf);
        QPainter painter(&writer);
        if (!painter.isActive()) return false;
        painter.drawText(800, 600, "cover");
        if (!writer.newPage()) return false;
        painter.drawText(800, 600, "library needle in PDF");
    }
    const auto project = controller.saveProject({}, QStringLiteral("库内正文验收"), {pdf}).value("id").toString();
    const auto first = controller.createLibrary("Search A").value("id").toString();
    const auto second = controller.createLibrary("Search B").value("id").toString();
    if (project.isEmpty() || first.isEmpty() || second.isEmpty() ||
        !controller.addLibraryMembers(first, {pdf}, project, {}).isEmpty() ||
        !controller.addLibraryMembers(first, {note}, {}, {}).isEmpty() ||
        !controller.addLibraryMembers(second, {folder}, {}, {}).isEmpty()) return fail("fixtures");
    const auto openLibrary = [&](const QString &id) {
        if (!invokeQml(window, "openWorkspace", {QJSValue("projects")}) ||
            !invokeQml(projects, "openLibraries", {QJSValue(""), QJSValue(""), QJSValue("")})) return false;
        library.setProperty("selectedId", id);
        return library.property("selectedId").toString() == id;
    };
    const auto showSearch = [&] {
        return openButton->property("enabled").toBool() && QMetaObject::invokeMethod(openButton, "clicked") &&
               search.property("visible").toBool();
    };
    const auto start = [&](const QString &term) {
        return search.property("search").callWithInstance(search, {QJSValue(term)}).toBool();
    };
    const auto done = [&] {
        return waitForVerification([&] { return !controller.inspecting() && !search.property("pending").toBool(); });
    };
    const auto run = [&](const QString &term) { return start(term) && done(); };
    const auto hits = [&] { return search.property("hits"); };
    const auto openHit = [&](const QJSValue &hit) {
        return search.property("openHit").callWithInstance(search, {hit}).toBool();
    };
    const auto hitPath = [](const QJSValue &hit) { return QDir::fromNativeSeparators(hit.property("path").toString()); };
    if (!openLibrary(first)) return fail("select library");
    const auto members = library.property("shownMembers");
    const auto pdfId = members.property(0).property("assetId").toString();
    const auto noteId = members.property(1).property("assetId").toString();
    if (!controller.changeMemberTag(first, pdfId, "review", true).isEmpty() ||
        !controller.changeMemberTag(first, noteId, "review", true).isEmpty() || !showSearch()) return fail("tagged fixtures");
    queryInput->setProperty("text", "library needle");
    if (!runButton->property("enabled").toBool() || !QMetaObject::invokeMethod(runButton, "clicked") ||
        !done() || hits().property("length").toInt() != 2)
        return fail("whole library");
    QSet<QString> hitPaths{hitPath(hits().property(0)), hitPath(hits().property(1))};
    if (hitPaths != QSet<QString>{pdf, note}) return fail("exclude other library");
    const auto changeIndex = [&](bool enabled, bool clear) {
        return search.property("changeIndex").callWithInstance(search, {QJSValue(enabled), QJSValue(clear)}).toBool();
    };
    const auto counts = [&](const QString &prefix) { return search.property("notice").toString().startsWith(prefix); };
    if (!changeIndex(true, false) || !run("library needle") || !counts(QStringLiteral("复用 0 份 · 提取 2 份")) ||
        !run("library needle") || !counts(QStringLiteral("复用 2 份 · 提取 0 份")) ||
        !changeIndex(true, true) || !run("library needle") || !counts(QStringLiteral("复用 0 份 · 提取 2 份")))
        return fail("FTS5 index cold, warm and rebuild");
    library.setProperty("tagFilter", "review");
    library.setProperty("sourceFilter", "projectInput");
    if (search.property("visible").toBool() || hits().property("length").toInt() ||
        !queryInput->property("text").toString().isEmpty() || !showSearch() ||
        !run("library needle") || hits().property("length").toInt() != 1 ||
        !run("library needle") || !counts(QStringLiteral("复用 1 份 · 提取 0 份")) ||
        hits().property(0).property("page").toInt() != 2 || !openHit(hits().property(0)) ||
        !waitForVerification([&] {
            return !controller.inspecting() && reader.property("visible").toBool() &&
                   reader.property("shownDocument").toBool() && reader.property("currentPage").toInt() == 1 &&
                   QDir::fromNativeSeparators(reader.property("sourcePath").toString()) == pdf;
        }) || !invokeQml(reader, "close")) return fail("combined filter and real PDF page");
    if (!openLibrary(first) || !QFile::rename(pdf, moved) || !showSearch() || !changeIndex(false, false) ||
        !run("library needle") || !counts(QStringLiteral("已读取 1 份")) ||
        hits().property("length").toInt() != 1 || hitPath(hits().property(0)) != note ||
        search.property("issues").property("length").toInt() != 1) return fail("skip moved reference");
    const auto oldHit = hits().property(0);
    if (!write(note, "updated content") || openHit(oldHit) || !run("library needle") || hits().property("length").toInt() ||
        !run("updated content") || hitPath(hits().property(0)) != note) return fail("stale hit and fresh read");
    if (!controller.relocateProjectInput(project, pdf, QUrl::fromLocalFile(moved)).value("error").toString().isEmpty() ||
        !run("library needle") || hits().property("length").toInt() != 1 || hitPath(hits().property(0)) != moved)
        return fail("relocation");
    if (!start("library needle") || !controller.removeLibraryMember(first, pdfId).isEmpty() || !done() ||
        hits().property("length").toInt() || !search.property("notice").toString().contains(QStringLiteral("已变化")))
        return fail("remove during search");
    if (!invokeQml(search, "close") || !showSearch() || !run("updated content") ||
        hits().property("length").toInt() != 1 || !controller.removeLibraryMember(first, noteId).isEmpty() ||
        openHit(hits().property(0)) || !invokeQml(search, "close") || !invokeQml(library, "refresh"))
        return fail("remove before preview");
    library.setProperty("tagFilter", "review");
    if (openButton->property("enabled").toBool() || controller.searchLibrary(first, {{"tag","review"}}, {}, "library").isEmpty())
        return fail("empty scope");
    library.setProperty("selectedId", second);
    if (!showSearch() || !run("library needle") || hits().property("length").toInt() != 1 || hitPath(hits().property(0)) != other ||
        !openHit(hits().property(0))) return fail("folder member in second library");
    auto *preview = root->findChild<QObject *>("studioPreview");
    if (!preview || !waitForVerification([&] { return !controller.inspecting() && preview->property("ready").toBool(); }) ||
        QDir::fromNativeSeparators(engine.newQObject(preview).property("paths").property(0).toString()) != other ||
        !invokeQml(engine.newQObject(preview), "close") || !controller.removeLibrary(first).isEmpty() ||
        !controller.removeLibrary(second).isEmpty() || !controller.removeProject(project).isEmpty()) return fail("text preview and cleanup");
    qInfo("Library body search passed: two libraries, folder member, combined filters, PDF page 2, relocation, changed text, stale membership and empty scope.");
    qInfo("Library FTS5 checks passed: opt in, cold and warm searches, filtered PDF page hit, rebuild and disable.");
    return true;
}

static bool verifyLibraryFileSearch(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    QTemporaryDir files;
    const auto folderA = files.filePath(QStringLiteral("讲座甲"));
    const auto folderB = files.filePath(QStringLiteral("讲座乙"));
    const auto movedFolder = files.filePath(QStringLiteral("归档"));
    for (const auto &dir : {folderA, folderB, movedFolder})
        if (!QDir().mkpath(dir)) return false;
    const auto name = QStringLiteral("讲义.TxT");
    const auto first = QDir(folderA).filePath(name);
    const auto sameName = QDir(folderB).filePath(name);
    const auto outside = files.filePath(name);
    const auto moved = QDir(movedFolder).filePath(name);
    const auto readme = QDir(folderB).filePath("README");
    for (const auto &path : {first, sameName, readme, outside}) {
        const auto date = path == first ? QDate(2024, 6, 1) : QDate(2024, 6, 2);
        QFile file(path);
        if (!file.open(QIODevice::WriteOnly) ||
            (path != readme && file.write(path.toUtf8()) != path.toUtf8().size()) ||
            !file.flush() || !file.setFileTime(QDateTime(date, QTime(12, 0)), QFileDevice::FileModificationTime)) return false;
    }
    const auto projectId = controller.saveProject({}, "Metadata source", {first}).value("id").toString();
    const auto libraryId = controller.createLibrary("Metadata A").value("id").toString();
    const auto otherId = controller.createLibrary("Metadata B").value("id").toString();
    if (projectId.isEmpty() || libraryId.isEmpty() || otherId.isEmpty() ||
        !controller.addLibraryMembers(libraryId, {first}, projectId, {}).isEmpty() ||
        !controller.addLibraryMembers(libraryId, {folderB}, {}, {}).isEmpty() ||
        !controller.addLibraryMembers(otherId, {outside}, {}, {}).isEmpty()) return false;

    const auto child = [&](const char *name) { return root->findChild<QObject *>(name); };
    auto *libraryObject = child("libraryWorkbench"), *searchObject = child("libraryBodySearch");
    auto *open = child("openLibraryFileSearch"), *submit = child("runLibraryBodySearch");
    auto *fileName = child("libraryFindName"), *pathText = child("libraryFindPath");
    auto *extension = child("libraryFindExtension"), *noExtension = child("libraryFindNoExtension");
    auto *preview = child("studioPreview"), *projects = child("projectWorkbench");
    auto *minBytes = child("libraryFindMinBytes"), *maxBytes = child("libraryFindMaxBytes");
    auto *startDate = child("libraryFindStartDate"), *endDate = child("libraryFindEndDate");
    auto *saveFind = child("openSaveLibraryQuery"), *saveName = child("savedLibraryQueryName");
    auto *saveConfirm = child("confirmSaveLibraryQuery"), *queryPicker = child("savedLibraryQueryPicker");
    auto *replay = child("replaySavedLibraryQuery");
    if (!libraryObject || !searchObject || !open || !submit || !fileName || !pathText ||
        !extension || !noExtension || !preview || !projects || !minBytes || !maxBytes || !startDate || !endDate ||
        !saveFind || !saveName || !saveConfirm || !queryPicker || !replay) return false;
    auto library = engine.newQObject(libraryObject);
    auto search = engine.newQObject(searchObject);
    const auto fail = [&](const char *stage) {
        qWarning() << "Library metadata verification failed:" << stage << search.property("notice").toString();
        return false;
    };
    const auto showLibrary = [&](const QString &id) {
        if (!invokeQml(engine.newQObject(root), "openWorkspace", {QJSValue("projects")}) ||
            !invokeQml(engine.newQObject(projects), "openLibraries", {QJSValue(""), QJSValue(""), QJSValue("")})) return false;
        library.setProperty("selectedId", id);
        return library.property("selectedId").toString() == id;
    };
    const auto click = [](QObject *control) {
        return control->property("enabled").toBool() && QMetaObject::invokeMethod(control, "clicked");
    };
    const auto submitFind = [&] {
        return click(submit) && waitForVerification([&] { return !controller.inspecting() && !search.property("pending").toBool(); });
    };
    const auto openFind = [&] { return click(open) && search.property("visible").toBool() && search.property("metadata").toBool(); };
    const auto find = [&](const QString &fragment, const QString &location, const QString &suffix, bool noSuffix = false) {
        fileName->setProperty("text", fragment);
        pathText->setProperty("text", location);
        extension->setProperty("text", suffix);
        noExtension->setProperty("checked", noSuffix);
        return submitFind() &&
               search.property("notice").toString().startsWith(QStringLiteral("已检查"));
    };
    const auto paths = [&] {
        QStringList result;
        for (const auto &hit : search.property("hits").toVariant().toList())
            result.append(QDir::fromNativeSeparators(hit.toMap().value("path").toString()));
        result.sort();
        return result;
    };
    const auto openHit = [&](const QJSValue &hit) { return search.property("openHit").callWithInstance(search, {hit}).toBool(); };
    if (!showLibrary(libraryId)) return fail("library selection");
    const auto members = library.property("selected").property("members");
    const auto fileId = members.property(0).property("assetId").toString();
    const auto folderId = members.property(1).property("assetId").toString();
    if (!controller.changeMemberTag(libraryId, fileId, "review", true).isEmpty() ||
        !controller.changeMemberTag(libraryId, folderId, "review", true).isEmpty() || !openFind() ||
        submit->property("enabled").toBool()) return fail("empty conditions");
    QStringList both{first, sameName};
    both.sort();
    if (!find(QStringLiteral("讲义"), {}, ".tXt") || paths() != both ||
        !find({}, {}, {}, true) || paths() != QStringList{readme} ||
        !find(QStringLiteral("不存在"), {}, {}) || !paths().isEmpty()) return fail("names, suffix, extensionless and no matches");
    maxBytes->setProperty("text", "0");
    if (!find({}, {}, {}) || paths() != QStringList{readme}) return fail("zero-byte upper bound");
    minBytes->setProperty("text", "1");
    if (!submitFind() || !search.property("notice").toString().contains(QStringLiteral("最小文件大小")) || !paths().isEmpty())
        return fail("invalid reversed byte bounds");
    minBytes->setProperty("text", QString{});
    maxBytes->setProperty("text", QString{});
    startDate->setProperty("text", "2024-06-02");
    endDate->setProperty("text", "2024-06-02");
    if (!find(QStringLiteral("讲义"), QStringLiteral("讲座乙/讲"), "TXT") || paths() != QStringList{sameName} ||
        !openHit(search.property("hits").property(0)) ||
        !waitForVerification([&] { return !controller.inspecting() && preview->property("ready").toBool(); }) ||
        QDir::fromNativeSeparators(engine.newQObject(preview).property("paths").property(0).toString()) != sameName ||
        !invokeQml(engine.newQObject(preview), "close") || !showLibrary(libraryId)) return fail("exact preview");
    library.setProperty("tagFilter", "review");
    library.setProperty("sourceFilter", "projectInput");
    if (!openFind()) return fail("open filtered search");
    minBytes->setProperty("text", QString::number(QFileInfo(first).size()));
    endDate->setProperty("text", "2024-06-01");
    if (!find({}, {}, "txt") || paths() != QStringList{first}) return fail("member, size and date filters");
    if (!click(saveFind)) return fail("open saved query dialog");
    saveName->setProperty("text", QStringLiteral("六月讲义"));
    if (!click(saveConfirm)) return fail("save current conditions");
    const auto queryId = search.property("selectedQueryId").toString();
    if (queryId.size() != 32 || !invokeQml(search, "close")) return fail("saved query ID");
    library.setProperty("sourceFilter", "file");
    library.setProperty("tagFilter", "missing tag");
    auto *openCollection = child("openLibraryDynamicCollection"), *collectionObject = child("libraryDynamicCollection");
    auto *refreshCollection = child("refreshDynamicCollection"), *recentDays = child("dynamicCollectionRecentDays");
    if (!openCollection || !collectionObject || !refreshCollection || !recentDays) return fail("dynamic collection controls");
    auto collection = engine.newQObject(collectionObject);
    const auto collectionDone = [&] { return waitForVerification([&] {
        return !controller.inspecting() && !collection.property("pending").toBool();
    }); };
    const auto collectionMatchesFirst = [&] {
        const auto hits = collection.property("hits").toVariant().toList();
        return hits.size() == 1 && QDir::fromNativeSeparators(hits[0].toMap().value("path").toString()) == first;
    };
    if (!click(openCollection) || !collectionDone() || !collectionMatchesFirst() ||
        library.property("sourceFilter").toString() != "file" ||
        library.property("tagFilter").toString() != "missing tag")
        return fail("collection keeps main filter and executes saved query");
    recentDays->setProperty("value", 1);
    if (!click(refreshCollection) || !collectionDone() || !collection.property("hits").toVariant().toList().isEmpty() ||
        !collection.property("notice").toString().contains(QStringLiteral("没有交集")))
        return fail("rolling window intersects saved date");
    recentDays->setProperty("value", 0);
    if (!controller.changeMemberTag(libraryId, fileId, "review", false).isEmpty() ||
        !click(refreshCollection) || !collectionDone() || !collection.property("hits").toVariant().toList().isEmpty() ||
        !collection.property("notice").toString().contains(QStringLiteral("集合暂无")) ||
        !controller.changeMemberTag(libraryId, fileId, "review", true).isEmpty() ||
        !click(refreshCollection) || !collectionDone() || !collectionMatchesFirst() ||
        controller.openLibraryCollection(otherId, queryId, 0).isEmpty() ||
        !invokeQml(collection, "close"))
        return fail("collection refresh uses current members and never crosses libraries");
    qInfo("Dynamic library collections passed: actual saved query, live scope, local rolling bounds, and isolation.");
    if (!openFind() || !QMetaObject::invokeMethod(queryPicker, "activated", Q_ARG(int, 0)) || !click(replay) ||
        !waitForVerification([&] { return !controller.inspecting(); }) || paths() != QStringList{first} ||
        library.property("sourceFilter").toString() != "projectInput" || library.property("tagFilter").toString() != "review" ||
        minBytes->property("text").toString() != QString::number(QFileInfo(first).size()) ||
        endDate->property("text").toString() != "2024-06-01") return fail("reopen and replay saved metadata and member filters");
    if (!controller.changeMemberTag(libraryId, fileId, "review", false).isEmpty() ||
        !click(replay) || !paths().isEmpty() || controller.inspecting() ||
        !search.property("notice").toString().contains(QStringLiteral("当前范围没有可搜索的成员")) ||
        !controller.changeMemberTag(libraryId, fileId, "review", true).isEmpty() || !click(replay) ||
        !waitForVerification([&] { return !controller.inspecting(); }) || paths() != QStringList{first})
        return fail("replay reads current library memberships and tags");
    const auto oldHit = search.property("hits").property(0);
    if (!QFile::rename(first, moved) ||
        !controller.relocateProjectInput(projectId, first, QUrl::fromLocalFile(moved)).value("error").toString().isEmpty() ||
        openHit(oldHit) || !find({}, QStringLiteral("讲座甲"), "txt") || !paths().isEmpty() ||
        !find({}, QStringLiteral("归档"), "txt") || paths() != QStringList{moved} || !click(replay) ||
        !waitForVerification([&] { return !controller.inspecting(); }) ||
        paths() != QStringList{moved}) return fail("replay after relocation");
    const auto relocatedHit = search.property("hits").property(0);
    if (!controller.removeLibraryMember(libraryId, fileId).isEmpty() || openHit(relocatedHit) ||
        !invokeQml(search, "close") || !invokeQml(library, "refresh") || !openFind() ||
        !QMetaObject::invokeMethod(queryPicker, "activated", Q_ARG(int, 0)) || !click(replay) ||
        !paths().isEmpty() || controller.inspecting() ||
        controller.removeLibraryQuery(otherId, queryId).isEmpty() ||
        !search.property("deleteQuery").callWithInstance(search, {QJSValue(queryId)}).toBool() ||
        open->property("enabled").toBool())
        return fail("removed membership");
    library.setProperty("selectedId", otherId);
    if (!openFind() || !find(QStringLiteral("讲义"), {}, {}) || paths() != QStringList{outside} ||
        !invokeQml(search, "close") || !invokeQml(library, "close") || !invokeQml(engine.newQObject(projects), "close") ||
        !controller.removeLibrary(libraryId).isEmpty() || !controller.removeLibrary(otherId).isEmpty() ||
        !controller.removeProject(projectId).isEmpty()) return fail("other library and cleanup");
    qInfo("Library metadata checks passed: duplicate names, Unicode paths, extensions, exact preview, scoped filters, relocation and removal.");
    qInfo("Library metadata ranges passed: zero bytes, reversed bounds, inclusive local date and filters combined.");
    qInfo("Saved library query checks passed: UI save and reopen, restored bounds and filters, fresh membership and tags, scoped deletion.");
    return true;
}

static bool verifyLibraryOrigins(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    QTemporaryDir files;
    auto *projectObject = root->findChild<QObject *>("projectWorkbench");
    auto *libraryObject = root->findChild<QObject *>("libraryWorkbench");
    auto *searchObject = root->findChild<QObject *>("libraryBodySearch");
    auto *readerObject = root->findChild<QObject *>("pdfReader");
    auto *previewObject = root->findChild<QObject *>("studioPreview");
    if (!files.isValid() || !projectObject || !libraryObject || !searchObject || !readerObject || !previewObject) return false;
    auto projects = engine.newQObject(projectObject);
    auto library = engine.newQObject(libraryObject);
    auto search = engine.newQObject(searchObject);
    auto reader = engine.newQObject(readerObject);
    auto preview = engine.newQObject(previewObject);
    const auto fail = [&](const char *step) {
        qWarning() << "Library origin checks failed:" << step << search.property("notice").toString();
        return false;
    };
    const auto pdf = files.filePath(QStringLiteral("扫描原件.pdf"));
    const auto moved = files.filePath(QStringLiteral("原件移动后.pdf"));
    const auto scanFixture = qEnvironmentVariable("FORMABOX_VERIFY_ORIGIN_SCAN");
    if (scanFixture.isEmpty()) {
        QPdfWriter writer(pdf);
        QPainter painter(&writer);
        if (!painter.isActive()) return false;
        painter.drawText(800, 600, "Cover page");
        if (!writer.newPage()) return false;
        painter.drawText(800, 600, "ARCHIVE TARGET 402");
    } else if (!QFile::copy(scanFixture, pdf)) return fail("copy real scanned PDF fixture");

    const auto audioFixture = qEnvironmentVariable("FORMABOX_VERIFY_ORIGIN_AUDIO");
    const auto audio = files.filePath(QStringLiteral("原始录音.wav"));
    QVariantList inputs{pdf};
    if (!audioFixture.isEmpty()) {
        if (!QFile::copy(audioFixture, audio)) return fail("copy real speech fixture");
        inputs.append(audio);
    }
    const auto projectId = controller.saveProject({}, "Origin verification", inputs).value("id").toString();
    const auto libraryId = controller.createLibrary("Origin artifacts").value("id").toString();
    if (projectId.isEmpty() || libraryId.isEmpty() || !controller.activateProject(projectId)) return fail("new project and library");
    const auto addOutput = [&](const QString &expectedSuffix) {
        const auto job = controller.jobs().constLast().toMap();
        for (const auto &entry : job.value("outputs").toList()) {
            const auto item = entry.toMap();
            const auto path = item.value("path").toString();
            if (QFileInfo(path).suffix() == expectedSuffix && item.contains("searchOrigin") &&
                controller.addLibraryMembers(libraryId, {path}, projectId, job.value("taskId").toString()).isEmpty())
                return path;
        }
        return QString{};
    };
    if (!runTask(controller, [&] { controller.submit("pdf.ocr", {pdf}, {{"language", "eng"}}, files.filePath("ocr")); return true; },
                 90000)) return fail("run PDF OCR");
    const auto derivative = addOutput("pdf");
    if (derivative.isEmpty()) return fail("record OCR origin");

    const auto openSearch = [&] {
        if (!invokeQml(engine.newQObject(root), "openWorkspace", {QJSValue("projects")}) ||
            !invokeQml(projects, "openLibraries", {QJSValue(""), QJSValue(""), QJSValue("")})) return false;
        library.setProperty("selectedId", libraryId);
        return library.property("openBodySearch").callWithInstance(library).toBool();
    };
    const auto query = [&](const char *term) {
        return search.property("search").callWithInstance(search, {QJSValue(QString::fromLatin1(term))}).toBool() &&
               waitForVerification([&] { return !controller.inspecting() && !search.property("pending").toBool(); });
    };
    const auto firstHit = [&] { return search.property("hits").property(0); };
    const auto origin = [&] { return search.property("openOrigin").callWithInstance(search, {firstHit()}).toBool(); };
    const auto openedPage = [&](const QString &path) {
        return waitForVerification([&] {
            return !controller.inspecting() && reader.property("shownDocument").toBool() &&
                   reader.property("currentPage").toInt() == 1 &&
                   QDir::fromNativeSeparators(reader.property("sourcePath").toString()) == QDir::fromNativeSeparators(path);
        });
    };
    if (!openSearch() || !query("archive target") || firstHit().property("originKind").toString() != "pdf" ||
        !origin() || !openedPage(pdf) || !invokeQml(reader, "close")) return fail("follow OCR hit to original page 2");
    if (!QFile::rename(pdf, moved) ||
        !controller.relocateProjectInput(projectId, pdf, QUrl::fromLocalFile(moved)).value("error").toString().isEmpty() ||
        !openSearch() || !query("archive target") || !origin() || !openedPage(moved) ||
        !invokeQml(reader, "close")) return fail("follow relocated original");
    {
        QFile changed(moved);
        if (!changed.open(QIODevice::Append) || changed.write(" ") != 1) return false;
    }
    if (!openSearch() || !query("archive target") || origin() ||
        !search.property("notice").toString().contains(QStringLiteral("原件已移动或修改")) ||
        !search.property("openHit").callWithInstance(search, {firstHit()}).toBool() ||
        !openedPage(derivative) || !invokeQml(reader, "close")) return fail("reject stale original and preview derivative");

    if (!audioFixture.isEmpty()) {
        if (!runTask(controller, [&] { controller.submit("audio.transcribe", {audio}, {{"language", "en"}}, files.filePath("speech")); return true; },
                     90000) || addOutput("srt").isEmpty()) return fail("transcribe real speech and register subtitle");
        if (!openSearch() || !query("country") || firstHit().property("originKind").toString() != "transcript")
            return fail("find timed subtitle");
        const auto start = firstHit().property("start_ms").toNumber() / 1000;
        const auto end = firstHit().property("end_ms").toNumber() / 1000;
        if (!(start >= 0 && end > start) || !origin()) return fail("follow original audio hit");
        if (!waitForVerification([&] { return !controller.inspecting() && preview.property("ready").toBool(); })) {
            qWarning() << "Original audio could not be previewed:" << preview.property("note").toString();
            return fail("prepare original audio selection");
        }
        if (preview.property("toolId").toString() != "audio.timeline" ||
            QDir::fromNativeSeparators(preview.property("paths").property(0).toString()) != audio ||
            qAbs(preview.property("options").property("start").toNumber() - start) > 0.001 ||
            qAbs(preview.property("options").property("end").toNumber() - qMin(end, preview.property("mediaDuration").toNumber())) > 0.001 ||
            !invokeQml(preview, "close")) return fail("open original audio and select actual cue interval");
        qInfo("Library timed origin passed: real transcription, subtitle cue and original audio selection.");
    }
    if (!controller.removeLibrary(libraryId).isEmpty() || !controller.removeProject(projectId).isEmpty())
        return fail("cleanup verification catalog");
    qInfo("Library OCR origin passed: original PDF page 2, relocation, stale source and derivative preview.");
    return true;
}

static bool verifyExtensions(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    QTemporaryDir files;
    auto *object = root->findChild<QObject *>("extensionManager");
    if (!files.isValid() || !object) return false;
    auto pane = engine.newQObject(object);
    const auto fail = [&](const char *stage) {
        qWarning() << "Declarative extension verification failed:" << stage << pane.property("notice").toString();
        return false;
    };
    const auto id = QStringLiteral("qa.text-audit");
    const auto source = files.filePath(QStringLiteral("待清理.txt"));
    const QByteArray original("alpha\nalpha\n\nbeta\n");
    {
        QFile file(source);
        if (!file.open(QIODevice::WriteOnly) || file.write(original) != original.size()) return false;
    }
    QJsonObject manifest{{"api", 1}, {"id", id}, {"version", "1.0.0"}, {"name", "Text cleanup audit"},
        {"description", "Remove blank and repeated lines then count the cleaned text."}, {"author", "Test author"},
        {"license", "MIT"}, {"permissions", QJsonArray{"input.read", "output.write"}},
        {"steps", QJsonArray{QJsonObject{{"tool", "text.clean"}, {"params", QJsonObject{{"dedup", true}, {"blank", true}}}},
                              QJsonObject{{"tool", "text.stats"}, {"params", QJsonObject{}}}}}};
    const auto fixture = [&](const QString &label, const QJsonObject &data) {
        QFile file(files.filePath(label + ".omnora-plugin.json"));
        const auto bytes = QJsonDocument(data).toJson(QJsonDocument::Compact);
        return file.open(QIODevice::WriteOnly) && file.write(bytes) == bytes.size() ? QUrl::fromLocalFile(file.fileName()) : QUrl{};
    };
    const auto destination = files.filePath("out");
    const auto show = [&] { return invokeQml(pane, "show", {engine.toScriptValue(QVariantList{source}), QJSValue(destination)}); };
    const auto call = [&](const char *method, const QJSValueList &args = {}) {
        return pane.property(QString::fromLatin1(method)).callWithInstance(pane, args).toBool();
    };
    auto bad = manifest;
    bad["api"] = 2;
    if (controller.installExtension(fixture("unsupported", bad)).isEmpty()) return fail("unsupported API");
    bad = manifest;
    bad["permissions"] = QJsonArray{"input.read", "output.write", "network"};
    if (controller.installExtension(fixture("permissions", bad)).isEmpty()) return fail("ungranted permission");
    bad = manifest;
    bad["steps"] = QJsonArray{QJsonObject{{"tool", "file.hash"}, {"params", QJsonObject{{"output", files.path()}}}}};
    if (controller.installExtension(fixture("params", bad)).isEmpty()) return fail("arbitrary parameter");
    bad["steps"] = QJsonArray{QJsonObject{{"tool", "folder.batch"}, {"params", QJsonObject{}}}};
    if (controller.installExtension(fixture("tool", bad)).isEmpty()) return fail("non-allowlisted tool");
    const auto url = fixture("author", manifest);
    if (!show() || !call("install", {engine.toScriptValue(url)}) ||
        controller.installExtension(url).isEmpty() || pane.property("selectedId").toString() != id ||
        pane.property("selected").property("enabled").toBool() ||
        controller.runExtension(id, {source}, destination).isEmpty()) return fail("install disabled with duplicate guard");
    if (!call("setEnabled", {QJSValue(true)}) || !invokeQml(pane, "close") || !show() ||
        !pane.property("selected").property("enabled").toBool() ||
        !runTask(controller, [&] { return call("run"); })) return fail("persist enable and execute tool recipe");
    const auto lastJob = controller.jobs().constLast().toMap();
    if (!lastJob.value("title").toString().contains("Text cleanup audit (1.0.0)"))
        return fail("plugin identity in task history");
    QFile statistics;
    for (const auto &item : lastJob.value("outputs").toList()) {
        const auto path = item.toMap().value("path").toString();
        if (QFileInfo(path).fileName() == "statistics.json") statistics.setFileName(path);
    }
    if (!statistics.exists() || !statistics.open(QIODevice::ReadOnly) ||
        QJsonDocument::fromJson(statistics.readAll()).array().at(0).toObject().value("lines") != QJsonValue(2))
        return fail("verify derived statistics");
    QFile input(source);
    if (!input.open(QIODevice::ReadOnly) || input.readAll() != original || !show() ||
        !call("setEnabled", {QJSValue(false)}) || controller.runExtension(id, {source}, destination).isEmpty() ||
        !call("uninstall", {QJSValue(id)}) || !controller.extensions().value("plugins").toList().isEmpty() ||
        controller.runExtension(id, {source}, destination).isEmpty() ||
        !QFileInfo::exists(statistics.fileName()) || !invokeQml(pane, "close"))
        return fail("disable and uninstall preserve originals and results");
    qInfo("Extension checks passed: manifest API, permissions and tool validation, install, enable, real two-step job, disable and uninstall.");
    return true;
}

static bool verifyNativePlugins(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    const auto location = qEnvironmentVariable("FORMABOX_VERIFY_NATIVE_FIXTURES");
    if (location.isEmpty()) {
        qInfo("Desktop signed-plugin fixture not supplied; signed lifecycle check skipped.");
        return true;
    }
    const QDir fixtures(location);
    QTemporaryDir files;
    auto *native = root->findChild<QObject *>("nativeExtensionManager");
    auto *extension = root->findChild<QObject *>("extensionManager");
    auto *taskHistory = root->findChild<QObject *>("taskHistory");
    if (!files.isValid() || !native || !extension || !taskHistory) return false;
    const auto localData = qgetenv("LOCALAPPDATA");
    const auto restoreData = qScopeGuard([&] {
        if (localData.isNull()) qunsetenv("LOCALAPPDATA");
        else qputenv("LOCALAPPDATA", localData);
    });
    if (!qputenv("LOCALAPPDATA", QFile::encodeName(files.path()))) return false;
    auto pane = engine.newQObject(native);
    auto declarative = engine.newQObject(extension);
    auto history = engine.newQObject(taskHistory);
    const auto fail = [&](const char *stage) {
        qWarning() << "Desktop signed plugin check failed:" << stage << pane.property("notice").toString()
                   << controller.jobs().value(controller.jobs().size() - 1).toMap().value("message").toString();
        return false;
    };
    const auto source = files.filePath(QStringLiteral("选中的原件.txt"));
    const auto destination = files.filePath(QStringLiteral("选择的输出"));
    const auto outputName = QStringLiteral("转换产物.txt");
    const QByteArray original("Example ascii 123\n");
    {
        QFile file(source);
        if (!file.open(QIODevice::WriteOnly) || file.write(original) != original.size()) return false;
    }
    const auto key = QUrl::fromLocalFile(fixtures.filePath("publisher.pem"));
    const auto call = [&](const char *method, const QJSValueList &args = {}) {
        const auto answer = pane.property(QString::fromLatin1(method)).callWithInstance(pane, args);
        if (answer.isError()) qWarning() << method << answer.toString();
        return answer.toBool();
    };
    const auto idle = [&] {
        return waitForVerification([&] { return !controller.inspecting() && pane.property("pending").toString().isEmpty(); });
    };
    const auto show = [&] {
        return invokeQml(declarative, "show", {engine.toScriptValue(QVariantList{source}), QJSValue(destination)}) &&
            invokeQml(declarative, "openNativePlugins") && idle() && pane.property("visible").toBool();
    };
    const auto selectedEnabled = [&] { return pane.property("selected").property("enabled").toBool(); };
    const auto install = [&](const QString &name) {
        const auto package = QUrl::fromLocalFile(fixtures.filePath(name + ".omnora-native.zip"));
        if (!call("verifyPackage", {engine.toScriptValue(package), engine.toScriptValue(key)}) || !idle()) return false;
        const auto preview = pane.property("review");
        const auto signer = preview.property("signer_sha256").toString();
        const auto id = "example.native-" + name;
        if (signer.size() != 64 || preview.property("id").toString() != id ||
            call("installReviewed", {QJSValue(QString(64, QLatin1Char('0')))}) ||
            !call("installReviewed", {QJSValue(signer)}) || !idle() ||
            pane.property("selectedId").toString() != id || selectedEnabled() || call("run"))
            return false;
        return call("setEnabled", {QJSValue(true)}) && idle() && selectedEnabled();
    };
    if (!show() || !install("uppercase")) return fail("open signed plugin panel, review fingerprint and enable");
    pane.setProperty("artifactName", outputName);
    if (!runTask(controller, [&] { return call("run"); })) return fail("submit real signed extension through task center");
    const auto completed = controller.jobs().constLast().toMap();
    const auto id = completed.value("taskId").toString();
    const auto artifact = lastOutput(controller, outputName);
    QFile result(artifact.filePath());
    if (completed.value("toolId") != "native_plugin" || !result.open(QIODevice::ReadOnly) ||
        result.readAll() != original.toUpper() ||
        !invokeQml(history, "showTask", {QJSValue(id), QJSValue(completed.value("title").toString())}) ||
        history.property("records").property("length").toInt() < 3 || !invokeQml(history, "close"))
        return fail("open persisted task history and verify committed output");
    result.close();

    if (QFileInfo::exists(fixtures.filePath("uppercase-update.omnora-native.zip"))) {
        const auto pluginId = QStringLiteral("example.native-uppercase");
        const auto blockerId = QStringLiteral("example.native-slow");
        const auto oldPackage = pane.property("selected").property("package_sha256").toString();
        const auto oldGrant = pane.property("selected").property("grant_id").toString();
        const auto update = engine.toScriptValue(QUrl::fromLocalFile(fixtures.filePath("uppercase-update.omnora-native.zip")));
        const auto preview = [&] { return call("previewUpdate", {QJSValue(pluginId), update}) && idle(); };
        const auto outputMatches = [&](int index, const QByteArray &expected) {
            const auto directory = controller.jobs().value(index).toMap().value("directory").toString();
            QFile file(QDir(directory).filePath(outputName));
            return file.open(QIODevice::ReadOnly) && file.readAll() == expected;
        };
        if (!show() || !install("slow"))
            return fail("install the queue fixture");
        const auto slowPackage = pane.property("selected").property("package_sha256").toString();
        const auto slowGrant = pane.property("selected").property("grant_id").toString();
        if (!controller.runNativePlugin(blockerId, slowPackage, {source}, destination, outputName, slowGrant).isEmpty())
            return fail("start an exclusive signed task");
        const auto blocker = controller.jobs().size() - 1;
        if (!controller.runNativePlugin(pluginId, oldPackage, {source}, destination, outputName, oldGrant).isEmpty())
            return fail("queue a task pinned to the currently installed package");
        const auto staleIndex = controller.jobs().size() - 1;
        const auto staleJob = [&] { return controller.jobs().value(staleIndex).toMap(); };
        if (staleJob().value("state") != QStringLiteral("等待"))
            return fail("hold the old package request in the queue");
        controller.pauseQueued(staleIndex, true);
        pane.setProperty("selectedId", QJSValue(pluginId));
        if (!preview() ||
            pane.property("updateReview").property("current_version").toString() != "1.0.0" ||
            pane.property("updateReview").property("version").toString() != "1.10.0" ||
            !call("applyUpdate") || !idle() || !selectedEnabled() ||
            pane.property("selected").property("rollback").property("package_sha256").toString() != oldPackage)
            return fail("review signed update and retain the old snapshot");
        controller.cancel(blocker);
        controller.pauseQueued(staleIndex, false);
        if (!waitForVerification([&] { return !controller.busy(); }) ||
            staleJob().value("state") != QStringLiteral("失败") || !staleJob().value("outputs").toList().isEmpty() ||
            !staleJob().value("message").toString().contains(QStringLiteral("版本已变化")))
            return fail("reject a stale task without generating an artifact");
        pane.setProperty("artifactName", outputName);
        if (!runTask(controller, [&] { return call("run"); }) ||
            !outputMatches(controller.jobs().size() - 1, original.toLower()))
            return fail("run the updated signed executable");
        if (!show() || !call("prepareRollback") ||
            pane.property("rollbackReview").property("version").toString() != "1.0.0" ||
            !call("applyRollback") || !idle() || !selectedEnabled() ||
            pane.property("selected").property("package_sha256").toString() != oldPackage ||
            pane.property("selected").property("rollback").isObject())
            return fail("confirm rollback to the signed previous version");
        controller.retry(staleIndex);
        if (!waitForVerification([&] { return !controller.busy(); }) ||
            staleJob().value("state") != QStringLiteral("完成") || !outputMatches(staleIndex, original.toUpper()))
            return fail("retry pinned task after its exact package has been restored");
        if (!preview() || !pane.property("notice").toString().contains(QStringLiteral("最高版本 1.10.0")) ||
            pane.property("updateReview").isObject())
            return fail("block same-version reinstall after rollback");
        if (!call("uninstall", {QJSValue(blockerId)}) || !idle())
            return fail("remove the queue fixture");
        qInfo("Desktop signed plugin update passed: reviewed update, changed native output, stale task rejection, confirmed rollback and pinned retry.");
    }

    if (!show() || !call("setEnabled", {QJSValue(false)}) || !idle() || selectedEnabled() || call("run") ||
        !call("uninstall", {QJSValue("example.native-uppercase")}) || !idle())
        return fail("disable and uninstall a signed plugin");
    if (!install("slow") || !call("run")) return fail("start cancellable signed plugin");
    const int running = controller.jobs().size() - 1;
    const auto job = [&] { return controller.jobs().value(running).toMap(); };
    const auto isolatedWorkspaces = [] {
        return QDir(QDir::tempPath()).entryList({"omnora-extension-*"}, QDir::Dirs | QDir::NoDotAndDotDot);
    };
    if (!waitForVerification([&] {
        return job().value("message") == QStringLiteral("正在隔离运行插件") && !isolatedWorkspaces().isEmpty();
    })) return fail("wait until isolated workspace is active");
    controller.cancel(running);
    if (!waitForVerification([&] { return !controller.busy(); }) ||
        job().value("state") != QStringLiteral("已取消") || job().value("errorCode") != "cancelled" ||
        !job().value("outputs").toList().isEmpty() || !isolatedWorkspaces().isEmpty())
        return fail("cooperative cancellation and cleanup");

    if (!show()) return fail("open permissions for an enabled plugin");
    const auto slow = pane.property("selected");
    const auto slowId = slow.property("id").toString();
    const auto slowDigest = slow.property("package_sha256").toString();
    const auto slowGrant = slow.property("grant_id").toString();
    const auto submitSlow = [&] {
        return controller.runNativePlugin(slowId, slowDigest, {source}, destination, outputName, slowGrant).isEmpty();
    };
    if (slowId != "example.native-slow" || slowGrant.size() != 32 || !submitSlow())
        return fail("start a task using its current grant");
    const auto live = int(controller.jobs().size() - 1);
    if (!waitForVerification([&] { return !isolatedWorkspaces().isEmpty(); }) || !submitSlow())
        return fail("hold a second task in the queue");
    const auto queued = int(controller.jobs().size() - 1);
    const auto rowFor = [&](int index) { return controller.jobs().value(index).toMap(); };
    const auto permissionFailed = [&](int index) {
        const auto row = rowFor(index);
        return row.value("state") == QStringLiteral("失败") && row.value("errorCode") == "permission_denied" &&
               row.value("outputs").toList().isEmpty();
    };
    if (rowFor(queued).value("state") != QStringLiteral("等待") ||
        !call("showPermissions") || !call("applyPermissions", {QJSValue("")}) || !idle() ||
        !waitForVerification([&] { return !controller.busy(); }) ||
        !permissionFailed(live) || !permissionFailed(queued) || !isolatedWorkspaces().isEmpty() ||
        !pane.property("selected").property("revoked").toBool())
        return fail("revoke a running and a queued task without publishing artifacts");
    if (!call("showPermissions") || call("applyPermissions", {QJSValue(QString(64, QLatin1Char('0')))}) ||
        !call("applyPermissions", {QJSValue(slow.property("signer_sha256").toString())}) ||
        !idle() || selectedEnabled() || !call("setEnabled", {QJSValue(true)}) || !idle() || !selectedEnabled())
        return fail("require confirmed reauthorization and separate enable");
    controller.retry(queued);
    if (!waitForVerification([&] { return !controller.busy(); }) || !permissionFailed(queued))
        return fail("block retries with the revoked grant after reauthorization");
    qInfo("Desktop signed plugin permissions passed: running and queued revocation, explicit reauthorization and stale-retry rejection.");

    if (!show() || !call("uninstall", {QJSValue("example.native-slow")}) || !idle() ||
        !install("failure") || !call("run") || !waitForVerification([&] { return !controller.busy(); }))
        return fail("run plugin that exits with an error");
    const auto failed = controller.jobs().constLast().toMap();
    QFile unchanged(source);
    if (failed.value("state") != QStringLiteral("失败") || failed.value("errorCode") != "engine_failed" ||
        !failed.value("outputs").toList().isEmpty() || !isolatedWorkspaces().isEmpty() ||
        !QDir(destination).entryList({".formabox-*"}, QDir::Dirs | QDir::Hidden).isEmpty() ||
        !unchanged.open(QIODevice::ReadOnly) || unchanged.readAll() != original || !artifact.exists() ||
        !show() || !call("uninstall", {QJSValue("example.native-failure")}) || !idle() ||
        pane.property("plugins").property("length").toInt() != 0 ||
        !invokeQml(pane, "close") || !invokeQml(declarative, "close"))
        return fail("failed task preserves previous results and removes staging");
    qInfo("Desktop signed plugins passed: fingerprint review, lifecycle, real task history, cooperative cancellation and failed-output cleanup.");
    if (QFileInfo::exists(fixtures.filePath("community.json"))) {
        auto *catalog = root->findChild<QObject *>("nativePluginCatalog");
        QFile trust(fixtures.filePath("community-fingerprints.txt"));
        if (!catalog || !trust.open(QIODevice::ReadOnly | QIODevice::Text) || !show())
            return fail("open signed community catalog fixtures");
        const auto anchors = QString::fromUtf8(trust.readAll()).split('\n', Qt::SkipEmptyParts);
        if (anchors.size() != 2) return fail("read independently generated trust fingerprints");
        auto page = engine.newQObject(catalog);
        const auto catalogCall = [&](const char *name, const QJSValueList &args) {
            const auto reply = page.property(name).callWithInstance(page, args);
            if (reply.isError()) qWarning() << name << reply.toString();
            return reply.toBool();
        };
        const auto url = [&](const QString &name) { return engine.toScriptValue(QUrl::fromLocalFile(fixtures.filePath(name))); };
        const auto load = [&](const QString &signer) {
            return catalogCall("loadCatalog", {url("community.json"), url("community.sig"),
                               url("curator.pem"), QJSValue(signer)}) && idle();
        };
        if (!invokeQml(page, "open") || !load(QString(64, QLatin1Char('0'))) ||
            page.property("catalog").isObject() || page.property("notice").toString().isEmpty() ||
            !load(anchors[0]) || page.property("matches").property("length").toInt() != 1 ||
            pane.property("plugins").property("length").toInt() != 0)
            return fail("verify curator independently and browse without installing");
        if (!catalogCall("reviewPackage", {url("uppercase.omnora-native.zip"), url("publisher.pem")}) ||
            !idle() || page.property("review").property("signer_sha256").toString() != anchors[1] ||
            catalogCall("installReviewed", {QJSValue(anchors[0])}) ||
            !catalogCall("installReviewed", {QJSValue(anchors[1])}) || !idle() ||
            pane.property("plugins").property("length").toInt() != 1 || selectedEnabled())
            return fail("review exact package and confirm publisher before disabled installation");
        if (!invokeQml(page, "close") || !call("uninstall", {QJSValue("example.native-uppercase")}) ||
            !idle() || !invokeQml(pane, "close") || !invokeQml(declarative, "close"))
            return fail("close community catalog and remove the test installation");
        qInfo("Offline signed community catalog passed: independent curator and publisher checks, browsing and manual disabled installation.");
    }
    return true;
}

static bool verifyImagePrivacy(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    QTemporaryDir files;
    auto *dialog = root->findChild<QObject *>("imagePrivacy");
    auto *taskResults = root->findChild<QObject *>("taskResults");
    auto *workbench = root->findChild<QObject *>("toolWorkspace");
    auto *operations = root->findChild<QObject *>("workspaceOperations");
    if (!files.isValid() || !dialog || !taskResults || !workbench || !operations) return false;
    auto pane = engine.newQObject(dialog);
    const auto fail = [&](const char *stage) {
        qWarning() << "Image privacy check failed:" << stage << pane.property("notice").toString()
                   << controller.jobs().value(controller.jobs().size() - 1).toMap().value("message").toString();
        return false;
    };
    const auto source = files.filePath(QStringLiteral("带有作者的图片.png"));
    const auto bad = files.filePath(QStringLiteral("损坏的图片.png"));
    const auto destination = files.filePath("privacy-output");
    constexpr auto Marker = "Verifier Only Private Author";
    QImage input(27, 18, QImage::Format_ARGB32);
    input.fill(qRgba(20, 110, 210, 173));
    input.setText("Author", Marker);
    if (!input.save(source)) return fail("create PNG metadata fixture");
    QFile broken(bad);
    if (!broken.open(QIODevice::WriteOnly) || broken.write("invalid image") != 13) return false;
    broken.close();
    const auto waitForPreview = [&] {
        return waitForVerification([&] { return !controller.inspecting() && pane.property("preview").isObject(); });
    };
    const auto show = [&](const QVariantList &paths) {
        return invokeQml(pane, "show", {engine.toScriptValue(paths), QJSValue(destination)}) && waitForPreview();
    };
    auto workspace = engine.newQObject(workbench);
    if (!invokeQml(engine.newQObject(root), "openToolWorkspace", {QJSValue("privacy")}) ||
        !operations->setProperty("currentIndex", 1) ||
        workspace.property("selected").property("id").toString() != "image.privacy_clean")
        return fail("find image privacy in the privacy workspace");
    workspace.setProperty("paths", engine.toScriptValue(QVariantList{source, bad}));
    if (!invokeQml(workspace, "runOperation") || !dialog->property("visible").toBool())
        return fail("open image privacy from the privacy workspace");
    pane.setProperty("outputDirectory", QJSValue(destination));
    if (!waitForPreview() || pane.property("preview").property("count").toInt() < 1 ||
        pane.property("preview").property("sensitive").property(0).toString() != "identity")
        return fail("inspect private author in an actual PNG");
    if (!runTask(controller, [&] { return pane.property("run").callWithInstance(pane).toBool(); }))
        return fail("submit privacy batch through queue");
    const int index = controller.jobs().size() - 1;
    const auto job = controller.jobs().constLast().toMap();
    QString reportPath, imagePath;
    for (const auto &value : controller.resultItems(index)) {
        const auto item = value.toMap();
        if (item.contains("imagePrivacy")) reportPath = item.value("path").toString();
        else if (QFileInfo(item.value("path").toString()).suffix() == "png") imagePath = item.value("path").toString();
    }
    if (reportPath.isEmpty() || imagePath.isEmpty()) return fail("find verified PNG and report in task results");
    auto results = engine.newQObject(taskResults);
    if (!invokeQml(results, "showJob", {QJSValue(index), QJSValue(job.value("directory").toString())}) ||
        !invokeQml(results, "openPrivacyReport", {QJSValue(reportPath)}) ||
        !waitForVerification([&] { return pane.property("reportData").isObject(); }))
        return fail("open validation report in task results");
    const auto counts = pane.property("reportData").property("counts");
    const QImage output(imagePath);
    QFile report(reportPath);
    if (counts.property("success").toInt() != 1 || counts.property("failed").toInt() != 1 ||
        output.isNull() || output.size() != input.size() || !output.text("Author").isEmpty() ||
        output.pixel(0, 0) != input.pixel(0, 0) || !report.open(QIODevice::ReadOnly) ||
        report.readAll().contains(Marker) || QImage(source).text("Author") != Marker)
        return fail("verify pixel identity, independent batch failure and redacted report");
    if (!invokeQml(pane, "close")) return false;
#ifdef Q_OS_WIN
    if (!show({source}) || !pane.property("replaceSelected").callWithInstance(pane, {QJSValue(false)}).toBool() ||
        !waitForVerification([&] { return !controller.inspecting() && pane.property("replacement").isObject() &&
                                     pane.property("preview").isObject(); }))
        return fail("confirm and atomically replace a single verified fixture");
    const auto backup = pane.property("replacement").property("backup").toString();
    if (!QImage(source).text("Author").isEmpty() || QImage(backup).text("Author") != Marker ||
        !pane.property("replaceSelected").callWithInstance(pane, {QJSValue(true)}).toBool() ||
        !waitForVerification([&] { return !controller.inspecting() && pane.property("replacement").isNull() &&
                                     pane.property("preview").isObject(); }) ||
        QImage(source).text("Author") != Marker || !invokeQml(pane, "close"))
        return fail("restore original and preserve the recovery backup");
#endif
    qInfo("Image privacy checks passed: inspection, queued mixed batch, verified report and original preservation.");
    return true;
}

static bool verifyLegacyProjectTrace()
{
    QTemporaryDir directory;
    if (!directory.isValid()) return false;
    const auto projectId = TaskStore::newId();
    const auto oldTaskId = TaskStore::newId();
    const auto original = directory.filePath(QStringLiteral("旧项目.txt"));
    const auto moved = directory.filePath(QStringLiteral("新位置.txt"));
    {
        QFile file(original);
        if (!file.open(QIODevice::WriteOnly) || file.write("fixture") != 7) return false;
    }
    const QVariantMap legacyTask{{"taskId", oldTaskId}, {"title", "legacy"}, {"state", "完成"},
                                 {"outputs", QVariantList{QVariantMap{{"path", original}}}}};
    const QVariantMap project{{"id", projectId}, {"name", "legacy"}, {"inputs", QVariantList{original}},
                              {"tasks", QVariantList{legacyTask}}};
    const auto before = QJsonDocument::fromVariant(QVariantMap{{"version", 1}, {"projects", QVariantList{project}}}).toJson();
    {
        QFile catalogFile(directory.filePath("projects.json"));
        if (!catalogFile.open(QIODevice::WriteOnly) || catalogFile.write(before) != before.size()) return false;
    }
    ProjectCatalog catalog(directory.path());
    const auto legacy = catalog.taskTrace(projectId, oldTaskId, {});
    if (legacy.contains("error") || legacy.value("sourcesKnown").toBool() || legacy.value("outputs").toList().size() != 1)
        return false;

    const auto newTaskId = TaskStore::newId();
    const QVariantMap newTask{{"taskId", newTaskId}, {"projectId", projectId}, {"title", "new"}, {"state", "等待"}};
    QVariantList records;
    if (!catalog.record(newTask, QStringList{original}, records).isEmpty()) return false;
    const auto captured = catalog.taskTrace(projectId, newTaskId, {}).value("sources").toList();
    if (captured.size() != 1) return false;
    const auto capturedId = captured.first().toMap().value("assetId").toString();
    ProjectCatalog otherWindow(directory.path());
    const auto collection = otherWindow.createLibrary("legacy inputs").value("id").toString();
    if (collection.isEmpty() || !catalog.addLibraryMembers(collection, {original}, {}, {}).isEmpty() ||
        otherWindow.libraryInputs(collection, capturedId).value("paths").toStringList() != QStringList{original})
        return false;
    const auto format = [&] {
        QFile file(directory.filePath("projects.json"));
        return file.open(QIODevice::ReadOnly) ? QJsonDocument::fromJson(file.readAll()).object().value("version").toInt() : 0;
    };
    if (format() != 2 || !catalog.changeMemberTag(collection, capturedId, "one", true).isEmpty() ||
        format() != 3 || !otherWindow.changeMemberTag(collection, capturedId, "two", true).isEmpty())
        return false;
    const auto savedLabels = ProjectCatalog(directory.path()).libraryView().value("libraries").toList().value(0).toMap()
        .value("members").toList().value(0).toMap().value("tags").toStringList();
    const auto firstQuery = catalog.saveLibraryQuery(collection, "Review", {{"source", "projectInput"}, {"tag", ""}},
                                                     {{"extension", ".txt"}, {"maxBytes", "0"}});
    const auto secondQuery = otherWindow.saveLibraryQuery(collection, "Any TXT", {{"source", ""}}, {{"extension", "txt"}});
    const auto restoredQueries = ProjectCatalog(directory.path()).libraryView().value("libraries").toList().value(0).toMap()
        .value("savedQueries").toList();
    if (savedLabels != QStringList{"one", "two"} || !firstQuery.contains("id") || !secondQuery.contains("id") ||
        format() != 4 || restoredQueries.size() != 2 ||
        restoredQueries[0].toMap().value("filter").toMap().value("tag").toString() != "" ||
        !restoredQueries[0].toMap().value("filter").toMap().contains("tag") ||
        restoredQueries[1].toMap().value("filter").toMap().contains("tag") ||
        catalog.saveLibraryQuery(collection, "review", {{"source", ""}}, {{"extension", "pdf"}}).contains("id") ||
        catalog.saveLibraryQuery(collection, "Bad range", {{"source", ""}}, {{"minBytes", "2"}, {"maxBytes", "1"}}).contains("id") ||
        !catalog.removeLibraryQuery(collection, firstQuery.value("id").toString()).isEmpty() ||
        !otherWindow.removeLibraryQuery(collection, secondQuery.value("id").toString()).isEmpty() || format() != 3 ||
        !catalog.changeMemberTag(collection, capturedId, "one", false).isEmpty() ||
        !otherWindow.changeMemberTag(collection, capturedId, "two", false).isEmpty() || format() != 2)
        return false;
    qInfo("Library tag and query storage passed: two catalog instances, all/untagged, reopen and format 2 to 3 to 4 to 3 to 2.");
    auto replacement = moved;
    if (capturedId.size() != 32 || !QFile::rename(original, moved) ||
        !catalog.relocateInput(projectId, original, replacement, records).isEmpty()) return false;
    const auto reopened = ProjectCatalog(directory.path()).taskTrace(projectId, newTaskId, {}).value("sources").toList();
    if (reopened.size() != 1 || reopened.first().toMap().value("assetId").toString() != capturedId ||
        reopened.first().toMap().value("currentPath").toString() != moved) return false;

    auto editedId = projectId;
    if (!catalog.save(editedId, "legacy", {}, records).isEmpty()) return false;
    const auto removedInput = catalog.taskTrace(projectId, newTaskId, {}).value("sources").toList();
    if (removedInput.size() != 1 || !removedInput.first().toMap().value("currentPath").toString().isEmpty() ||
        removedInput.first().toMap().value("pathAtUse").toString() != original || !QFileInfo::exists(moved)) return false;
    qInfo("Legacy project check passed: no inferred sources, ID survives reopen and relocation, removed reference preserves history.");
    if (!catalog.setIndexEnabled(projectId, true, records).isEmpty()) return false;
    const auto path = catalog.indexPath(projectId);
    {
        QFile fixture(path);
        if (!fixture.open(QIODevice::NewOnly | QIODevice::WriteOnly) || fixture.write("fixture") != 7) return false;
    }
    {
        auto busy = catalog.lockIndex(projectId);
        if (!busy || catalog.remove(projectId, records).isEmpty() ||
            catalog.setIndexEnabled(projectId, false, records).isEmpty() || !QFileInfo::exists(path)) return false;
    }
    if (!catalog.remove(projectId, records).isEmpty() || QFileInfo::exists(path) || !QFileInfo::exists(moved)) return false;
    qInfo("Project index cleanup passed: locked index retained; removing the project removed its cache and preserved the source.");
    if (ProjectCatalog(directory.path()).libraryInputs(collection, capturedId).value("paths").toStringList() != QStringList{moved} ||
        !otherWindow.removeLibrary(collection).isEmpty()) return false;
    QFile stored(directory.filePath("projects.json"));
    if (!stored.open(QIODevice::ReadOnly)) return false;
    const auto cleaned = QJsonDocument::fromJson(stored.readAll()).object();
    if (cleaned.value("version").toInt() != 1 || cleaned.contains("libraryAssets") || !QFileInfo::exists(moved)) return false;
    qInfo("Legacy library migration passed: independent catalog instances retained the original asset ID and last known location.");
    return true;
}

static bool verifyAutomation(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    QTemporaryDir fixture;
    auto *editorObject = root->findChild<QObject *>("flowEditor");
    if (!fixture.isValid() || !editorObject)
        return false;
    auto editor = engine.newQObject(editorObject);
    if (!invokeQml(editor, "template") || editor.property("nodes").property("length").toInt() != 4)
        return false;
    const auto templateNodes = editor.property("nodes");
    const auto first = templateNodes.property(0).property("id");
    const auto last = templateNodes.property(3).property("id");
    const auto wire = editor.property("wire");
    if (!wire.callWithInstance(editor, {first, last}).toBool() ||
        wire.callWithInstance(editor, {last, first}).toBool())
        return false;
    editor.setProperty("chosenId", first);
    if (!invokeQml(editor, "update", {engine.toScriptValue(QVariantMap{{"group", "QA"}})}) ||
        editor.property("groupBounds").callWithInstance(editor).property("length").toInt() != 1)
        return false;

    const QVariantList nodes{QVariantMap{{"id", "text"}, {"kind", "filter"}, {"from", QStringList{"input"}},
                                         {"extensions", QStringList{"txt"}}},
                             QVariantMap{{"id", "hash"}, {"kind", "tool"}, {"tool", "file.hash"},
                                         {"from", QStringList{"text"}}}};
    const QVariantMap workflow{{"version", 1}, {"nodes", nodes}};
    const auto source = fixture.filePath("source");
    const auto output = fixture.filePath("results");
    const auto database = fixture.filePath("scheduler");
    if (!QDir().mkpath(source))
        return false;
    const auto path = QDir(source).filePath("input.txt");
    QFile sample(path);
    if (!sample.open(QIODevice::WriteOnly) || sample.write("data") != 4)
        return false;
    sample.close();
    if (!runTask(controller, [&] { return controller.submitGraph(workflow, {path}, output).isEmpty(); }))
        return false;
    const auto job = controller.jobs().constLast().toMap();
    const auto report = job.value("outputs").toList();
    if (report.size() != 1 || report.first().toMap().value("name") != "hashes.json")
        return false;
    const auto steps = controller.flowNodes(job.value("taskId").toString());
    if (steps.size() != 2 || steps.last().toMap().value("state") != "done" ||
        !steps.last().toMap().contains("elapsed_ms") || steps.last().toMap().value("files").toList().size() != 1)
        return false;

    QEventLoop preview;
    QVariantList previewNodes;
    QObject::connect(&controller, &Controller::flowPreviewReady, &preview,
                     [&](const QVariantMap &result, const QString &error) {
        if (error.isEmpty()) previewNodes = result.value("nodes").toList();
        QTimer::singleShot(0, &preview, &QEventLoop::quit);
    });
    QTimer::singleShot(6000, &preview, &QEventLoop::quit);
    controller.previewGraph(workflow, {path});
    preview.exec();
    if (previewNodes.size() != 2 || previewNodes.first().toMap().value("matched").toInt() != 1)
        return false;

    if (!QDir().mkpath(database))
        return false;
    const auto now = QDateTime::currentMSecsSinceEpoch() + 1000;
    const QVariantMap config{{"source", source}, {"output", output}, {"mode", "folder"},
                             {"minutes", 10}, {"settle", 3}, {"workflow", workflow}};
    const QFileInfo original(path);
    const auto stamp = QString::number(original.size()) + ':' + QString::number(original.lastModified().toMSecsSinceEpoch());
    const auto legacy = QJsonDocument(QJsonObject{{"version", 1}, {"configuration", QJsonObject::fromVariantMap(config)},
                                                  {"seen", QJsonObject{{"input.txt", stamp}}}}).toJson();
    QFile state(QDir(database).filePath("flow-automation.json"));
    if (!state.open(QIODevice::WriteOnly) || state.write(legacy) != legacy.size())
        return false;
    state.close();
    int count = 0;
    const FlowSchedule::Submit observe = [&](const auto &plan, const auto &paths, const auto &target, const auto &id) -> QString {
        if (QJsonObject::fromVariantMap(plan) != QJsonObject::fromVariantMap(workflow) ||
            paths != QVariantList{path} || target != output || id.isEmpty())
            return "Invalid automated request";
        ++count;
        return {};
    };
    {
        FlowSchedule schedule(database);
        const auto rules = schedule.settings().value("rules").toList();
        if (rules.size() != 1 || rules.first().toMap().value("id") != "legacy" ||
            !schedule.poll(observe, now).isEmpty() || count != 0)
            return false;
        auto watcher = config;
        watcher["id"] = "legacy";
        auto interval = config;
        interval["mode"] = "interval";
        interval["name"] = "Interval fixture";
        auto paused = config;
        paused["name"] = "Manual fixture";
        paused["enabled"] = false;
        paused["days"] = QVariantList{QDateTime::fromMSecsSinceEpoch(now).date().addDays(1).dayOfWeek()};
        if (!schedule.configure(watcher).isEmpty() || !schedule.configure(interval).isEmpty() ||
            !schedule.configure(paused).isEmpty() || !sample.open(QIODevice::Append) || !sample.resize(64 * 1024 * 1024))
            return false;
        if (!schedule.poll(observe, now + 3000).isEmpty() || !schedule.poll(observe, now + 6000).isEmpty())
            return false;
#ifdef Q_OS_WIN
        if (count != 0)
            return false;
#endif
        sample.close();
        const auto beforeWake = count;
        if (!schedule.poll(observe, now + 45'000).isEmpty() || count != beforeWake ||
            !schedule.poll(observe, now + 48'000).isEmpty() || count != 1 ||
            !schedule.poll(observe, now + 601'000).isEmpty() || count != 1 ||
            !schedule.poll(observe, now + 604'000).isEmpty() || count != 2)
            return false;
        const auto id = schedule.settings().value("rules").toList().last().toMap().value("id").toString();
        if (id.isEmpty() || !schedule.action(id, "run").isEmpty() ||
            !schedule.poll(observe, now + 607'000).isEmpty() || count != 2 ||
            !schedule.poll(observe, now + 610'000).isEmpty() || count != 3 ||
            !schedule.poll(observe, now + 613'000).isEmpty() || count != 3 ||
            !schedule.action(id, "remove").isEmpty())
            return false;
    }
    FlowSchedule reopened(database);
    if (reopened.settings().value("rules").toList().size() != 2 ||
        !reopened.poll(observe, now + 1'905'000).isEmpty() || count != 3)
        return false;

#ifdef Q_OS_WIN
    if (QGuiApplication::platformName() == "windows") {
        FlowSchedule resumeSchedule(fixture.filePath("short-resume"));
        PowerResumeFilter filter([&] { resumeSchedule.resetObservations(); });
        const auto hwnd = reinterpret_cast<HWND>(qobject_cast<QQuickWindow *>(root)->winId());
        QString pending;
        const FlowSchedule::Submit defer = [&](const auto &, const auto &, const auto &, const QString &id) {
            pending = id;
            return QStringLiteral("fixture: queue unavailable");
        };
        if (!resumeSchedule.configure(config).isEmpty() || !resumeSchedule.poll(defer, now).isEmpty())
            return false;
        SendMessageW(hwnd, WM_POWERBROADCAST, PBT_APMRESUMEAUTOMATIC, 0);
        if (!resumeSchedule.poll(defer, now + 5000).isEmpty() || !pending.isEmpty() ||
            resumeSchedule.poll(defer, now + 8000).isEmpty() || pending.isEmpty())
            return false;

        const FlowSchedule::Submit retry = [&](const auto &plan, const auto &paths, const auto &target, const QString &id) {
            return id == pending ? observe(plan, paths, target, id) : QStringLiteral("fixture: task identifier changed");
        };
        SendMessageW(hwnd, WM_POWERBROADCAST, PBT_APMRESUMEAUTOMATIC, 0);
        if (!resumeSchedule.poll(retry, now + 11'000).isEmpty() || count != 3 ||
            !resumeSchedule.poll(retry, now + 14'000).isEmpty() || count != 4 ||
            !resumeSchedule.poll(retry, now + 17'000).isEmpty() || count != 4)
            return false;
        qInfo("Windows power resume checks passed: restart settling and retry the same pending task once.");
    }
#endif
    return true;
}

static bool verifyAutomationBacklog()
{
    QTemporaryDir fixture;
    if (!fixture.isValid() || !QDir().mkpath(fixture.filePath("files")))
        return false;
    const auto source = fixture.filePath("files");
    const auto output = fixture.filePath("out");
    const auto database = fixture.filePath("schedule");
    const auto originalName = QStringLiteral("file-0000.txt");
    const auto original = QDir(source).filePath(originalName);
    const auto createFixture = [](const QString &path, const QByteArray &contents) {
        QFile file(path);
        return file.open(QIODevice::WriteOnly) && file.write(contents) == contents.size() && file.flush();
    };
    for (int index = 0; index < 1001; ++index) {
        const auto name = QStringLiteral("file-%1.txt").arg(index, 4, 10, QChar('0'));
        if (!createFixture(QDir(source).filePath(name), "data"))
            return false;
    }
    const QVariantList nodes{QVariantMap{{"id", "hash"}, {"kind", "tool"}, {"tool", "file.hash"},
                                         {"from", QStringList{"input"}}}};
    const QVariantMap config{{"source", source}, {"output", output}, {"mode", "folder"}, {"settle", 3},
                             {"workflow", QVariantMap{{"version", 1}, {"nodes", nodes}}}};
    const auto now = QDateTime::currentMSecsSinceEpoch();
    QString uncommitted;
    {
        FlowSchedule schedule(database);
        if (!schedule.configure(config).isEmpty())
            return false;
        const FlowSchedule::Submit defer = [&](const auto &, const auto &files, const auto &, const auto &task) {
            if (files.size() == 1000)
                uncommitted = task;
            return QStringLiteral("fixture: queue unavailable");
        };
        if (!schedule.poll(defer, now).isEmpty() || schedule.poll(defer, now + 3000).isEmpty() ||
            uncommitted.isEmpty() || !createFixture(original, "updated"))
            return false;
    }
    FlowSchedule reopened(database);
    QSet<QString> seen;
    QList<qsizetype> batches;
    const FlowSchedule::Submit record = [&](const auto &, const auto &files, const auto &target, const auto &id) -> QString {
        if (id.isEmpty() || id == uncommitted || target != output)
            return QStringLiteral("fixture: stale pending task");
        for (const auto &item : files) {
            if (seen.contains(item.toString()))
                return QStringLiteral("fixture: repeated file");
            seen.insert(item.toString());
        }
        batches.append(files.size());
        return {};
    };
    return reopened.poll(record, now + 60'000).isEmpty() && batches.isEmpty() &&
           reopened.poll(record, now + 63'000).isEmpty() && batches.isEmpty() &&
           reopened.poll(record, now + 66'000).isEmpty() && batches == QList<qsizetype>{1000} &&
           reopened.poll(record, now + 69'000).isEmpty() && batches == QList<qsizetype>{1000, 1} &&
           reopened.poll(record, now + 72'000).isEmpty() && batches.size() == 2 && seen.size() == 1001;
}

static bool verifyToolCatalogueReload(Controller &controller, const QVariantList &initialTools)
{
    QEventLoop wait;
    int updates = 0;
    bool sameTools = true;
    QObject::connect(&controller, &Controller::toolsChanged, &wait, [&] {
        sameTools = sameTools && controller.tools() == initialTools;
        if (++updates == 2)
            wait.quit();
    });
    QTimer::singleShot(8000, &wait, &QEventLoop::quit);
    controller.reload();
    controller.reload();
    controller.reload();
    wait.exec();
    return sameTools && updates == 2;
}

static bool verifyWorkerFailure(Controller &controller)
{
    if (!WorkerProtocol::supportsVersion({}) || !WorkerProtocol::supportsVersion({{"protocol_version", 1}}) ||
        WorkerProtocol::supportsVersion({{"protocol_version", 2}}) ||
        WorkerProtocol::supportsVersion({{"protocol_version", true}}))
        return false;
    QTemporaryDir fixture;
    if (!fixture.isValid())
        return false;
    const auto count = controller.jobs().size();
    QEventLoop wait;
    QObject::connect(&controller, &Controller::jobsChanged, &wait, [&] {
        if (!controller.busy())
            wait.quit();
    });
    QTimer::singleShot(6500, &wait, &QEventLoop::quit);
    const auto privateName = QStringLiteral("private-diagnostic-marker.mp4");
    controller.submit("video.convert", {fixture.filePath(privateName)}, {}, fixture.filePath("out"));
    if (controller.busy())
        wait.exec();
    if (controller.busy() || controller.jobs().size() != count + 1)
        return false;
    const auto job = controller.jobs().constLast().toMap();
    const auto id = job.value("taskId").toString();
    const auto safeReport = controller.taskDiagnostic(id);
    const auto report = QJsonDocument::fromJson(safeReport.toUtf8()).object();
    const auto task = report.value("task").toObject();
    const auto events = task.value("events").toArray();
    const auto destination = QUrl::fromLocalFile(fixture.filePath("diagnostic.json"));
    if (job.value("state") != QStringLiteral("失败") || job.value("errorCode") != "file_not_found" ||
        !job.value("canRetry").toBool() || QFileInfo(fixture.filePath("out")).exists() ||
        !job.value("message").toString().contains(privateName) || safeReport.contains(privateName) ||
        safeReport.contains(fixture.path()) || report.value("application_version").toString() != QCoreApplication::applicationVersion() ||
        !report.value("catalogue_engine_availability_at_export").toObject().contains("ffmpeg") ||
        task.value("error_code") != "file_not_found" || task.value("phase") != "failed" || events.size() != 3 ||
        events.first().toObject().value("phase") != "queued" ||
        events.last().toObject().value("phase") != "failed" ||
        !controller.exportTaskDiagnostic(id, destination).isEmpty() ||
        controller.exportTaskDiagnostic(id, destination).isEmpty())
        return false;
    QFile json(destination.toLocalFile());
    if (!json.open(QIODevice::ReadOnly) || json.readAll() != safeReport.toUtf8())
        return false;
    qInfo("Task diagnostic export verified: version, engine, events, redaction and overwrite refusal.");
    return true;
}

static bool verifyTaskStorage(const QString &directory)
{
    const QDir root(directory);
    const auto batch = TaskStore::newId();
    const QJsonObject request{{"tool", "image.convert"}, {"inputs", QJsonArray{root.filePath("missing.png")}},
                              {"output", root.filePath("out")}};
    QSettings settings;
    settings.setValue("jobs", QVariantList{QVariantMap{{"title", "Legacy result"}, {"state", QStringLiteral("完成")}}});
    settings.setValue("resume/" + batch,
                      QVariantMap{{"tool", "folder.batch"}, {"inputs", QVariantList{directory}},
                                  {"output", root.filePath("batch")}, {"params", QVariantMap{{"session", batch}}}});
    settings.sync();
    QString legacyId;
    {
        Controller migrated(directory);
        const auto jobs = migrated.jobs();
        if (!migrated.historyWarning().isEmpty() || jobs.size() != 2 ||
            jobs.first().toMap().value("title") != "Legacy result" || !jobs.last().toMap().value("canResume").toBool())
            return false;
        legacyId = jobs.first().toMap().value("taskId").toString();
        const auto events = migrated.taskEvents(legacyId);
        if (legacyId.isEmpty() || events.size() != 1 || events.first().toMap().value("attempt").toInt() != 0 ||
            events.first().toMap().value("timestamp").toLongLong() != 0)
            return false;
    }
    const auto interruptedId = TaskStore::newId();
    const auto protectedId = TaskStore::newId();
    const auto password = QUuid::createUuid().toString(QUuid::WithoutBraces);
    {
        TaskStore running(directory);
        const TaskStore::Record job{{{"taskId", interruptedId}, {"title", "Active task"},
                                     {"state", QStringLiteral("运行中")}}, request};
        const QJsonObject protectedStep{{"tool", "pdf.decrypt"}, {"params", QJsonObject{{"password", password}}}};
        const QJsonObject protectedRequest{{"steps", QJsonArray{protectedStep}}};
        const TaskStore::Record queued{{{"taskId", protectedId}, {"title", "Protected task"},
                                        {"state", QStringLiteral("等待")}, {"message", password}}, protectedRequest};
        auto initial = job;
        initial.view["state"] = QStringLiteral("等待");
        if (!running.save(initial, true) || !running.save(job, true) || !running.save(job, true) || !running.save(queued, true))
            return false;
        TaskStore concurrent(directory);
        if (!concurrent.available() || concurrent.load().size() != 2 || concurrent.save(job, true))
            return false;
    }
    {
        Controller reopened(directory);
        const auto jobs = reopened.jobs();
        if (!reopened.historyWarning().isEmpty() || jobs.size() != 4 ||
            jobs.first().toMap().value("taskId") != legacyId)
            return false;
        const auto ordinary = jobs.at(2).toMap();
        const auto protectedJob = jobs.at(3).toMap();
        if (ordinary.value("taskId") != interruptedId || ordinary.value("errorCode") != "interrupted" ||
            !ordinary.value("canRetry").toBool() || protectedJob.value("taskId") != protectedId ||
            protectedJob.value("errorCode") != "interrupted" || protectedJob.value("canRetry").toBool())
            return false;
        const auto interrupted = reopened.taskEvents(interruptedId);
        if (interrupted.size() != 3 || interrupted.first().toMap().value("errorCode") != "interrupted" ||
            interrupted.at(1).toMap().value("state") != QStringLiteral("运行中"))
            return false;
        QEventLoop wait;
        QObject::connect(&reopened, &Controller::jobsChanged, &wait, [&] {
            if (!reopened.busy()) wait.quit();
        });
        QTimer::singleShot(6500, &wait, &QEventLoop::quit);
        reopened.retry(2);
        if (reopened.busy()) wait.exec();
        const auto retried = reopened.jobs().at(2).toMap();
        if (reopened.busy() || retried.value("taskId") != interruptedId || retried.value("errorCode") != "file_not_found")
            return false;
    }
    QFile database(root.filePath("tasks.sqlite"));
    if (!database.open(QIODevice::ReadOnly) || database.readAll().contains(password.toUtf8()))
        return false;
    database.close();
    {
        Controller reopened(directory);
        const auto events = reopened.taskEvents(interruptedId);
        if (reopened.jobs().size() != 4 || reopened.jobs().at(2).toMap().value("errorCode") != "file_not_found" ||
            events.size() != 6 || events.first().toMap().value("attempt").toInt() != 2 ||
            events.first().toMap().value("errorCode") != "file_not_found" ||
            events.first().toMap().value("timestamp").toLongLong() <= 0 ||
            events.at(1).toMap().value("state") != QStringLiteral("运行中") ||
            events.at(2).toMap().value("state") != QStringLiteral("等待"))
            return false;
        reopened.clearHistory();
        if (!reopened.jobs().isEmpty() || !reopened.historyWarning().isEmpty())
            return false;
    }
    Controller cleared(directory);
    return cleared.jobs().isEmpty() && cleared.historyWarning().isEmpty() && cleared.taskEvents(interruptedId).isEmpty();
}

static bool verifyTaskEventMigration(const QString &directory)
{
    if (!QDir().mkpath(directory))
        return false;
    const auto connection = TaskStore::newId();
    const auto id = TaskStore::newId();
    bool seeded = false;
    {
        auto database = QSqlDatabase::addDatabase("QSQLITE", connection);
        database.setDatabaseName(QDir(directory).filePath("tasks.sqlite"));
        if (database.open()) {
            QSqlQuery query(database);
            if (query.exec("CREATE TABLE tasks (sequence INTEGER PRIMARY KEY, id TEXT UNIQUE NOT NULL, "
                           "owner TEXT, snapshot BLOB NOT NULL, request BLOB)") &&
                query.exec("PRAGMA user_version=1") && query.prepare("INSERT INTO tasks(id, snapshot) VALUES(?, ?)")) {
                query.addBindValue(id);
                query.addBindValue(QJsonDocument(QJsonObject{{"state", QStringLiteral("失败")},
                    {"errorCode", "file_not_found"}}).toJson(QJsonDocument::Compact));
                seeded = query.exec();
            }
        }
    }
    QSqlDatabase::removeDatabase(connection);
    if (!seeded)
        return false;
    TaskStore upgraded(directory);
    const auto events = upgraded.events(id);
    return upgraded.available() && upgraded.load().size() == 1 && events.size() == 1 &&
           events.first().toMap().value("timestamp").toLongLong() == 0 &&
           events.first().toMap().value("errorCode") == "file_not_found";
}

static bool verifyTaskArtifacts(const QString &directory)
{
    const QDir root(directory);
    auto output = root.filePath("输出");
#ifdef Q_OS_WIN
    while (output.size() < 222)
        output += '/' + QStringLiteral("含空格的长路径 测试目录");
#endif
    const auto source = root.filePath("source.png");
    const auto legacy = root.filePath("旧图片.png");
    const auto legacyId = TaskStore::newId();
    if (!QDir().mkpath(directory))
        return false;
    const auto connection = TaskStore::newId();
    const auto databasePath = root.filePath("tasks.sqlite");
    const auto withDatabase = [&](const auto &action) {
        bool ok = false;
        {
            auto database = QSqlDatabase::addDatabase("QSQLITE", connection);
            database.setDatabaseName(databasePath);
            ok = database.open() && action(database);
        }
        QSqlDatabase::removeDatabase(connection);
        return ok;
    };
    if (!withDatabase([&](const QSqlDatabase &database) {
            QSqlQuery query(database);
            if (!query.exec("CREATE TABLE tasks (sequence INTEGER PRIMARY KEY, id TEXT UNIQUE NOT NULL, "
                            "owner TEXT, snapshot BLOB NOT NULL, request BLOB)") ||
                !query.exec("CREATE TABLE task_events (sequence INTEGER PRIMARY KEY, task_id TEXT NOT NULL "
                            "REFERENCES tasks(id) ON DELETE CASCADE, attempt INTEGER NOT NULL, state TEXT NOT NULL, "
                            "occurred_at INTEGER, message TEXT, error_code TEXT)") ||
                !query.exec("CREATE TABLE task_meta (key TEXT PRIMARY KEY)") ||
                !query.exec("INSERT INTO task_meta(key) VALUES('qsettings-history')") ||
                !query.exec("PRAGMA user_version=2"))
                return false;
            const QVariantMap file{{"path", legacy}, {"name", QFileInfo(legacy).fileName()}, {"bytes", 160}};
            const QVariantMap snapshot{{"state", QStringLiteral("完成")}, {"directory", root.path()},
                                       {"outputs", QVariantList{file}}};
            query.prepare("INSERT INTO tasks(id, snapshot) VALUES(?, ?)");
            query.addBindValue(legacyId);
            query.addBindValue(QJsonDocument::fromVariant(snapshot).toJson(QJsonDocument::Compact));
            if (!query.exec())
                return false;
            query.prepare("INSERT INTO task_events(task_id, attempt, state) VALUES(?, 1, ?)");
            query.addBindValue(legacyId);
            query.addBindValue(snapshot.value("state"));
            return query.exec();
        }))
        return false;

    std::barrier startMigration(3);
    bool migrated[2]{};
    auto migrate = [&](int index) {
        startMigration.arrive_and_wait();
        TaskStore store(directory);
        migrated[index] = store.available() && store.load().size() == 1;
    };
    std::jthread first(migrate, 0);
    std::jthread second(migrate, 1);
    startMigration.arrive_and_wait();
    first.join();
    second.join();
    if (!migrated[0] || !migrated[1])
        return false;

    QString taskId;
    QString resultPath;
    {
        Controller controller(directory);
        if (!controller.historyWarning().isEmpty() || controller.jobs().size() != 1)
            return false;
        const auto imported = controller.resultItems(0);
        if (imported.size() != 1 || imported.first().toMap().value("path") != legacy ||
            imported.first().toMap().value("available").toBool())
            return false;
        {
            QEventLoop wait;
            QObject::connect(&controller, &Controller::jobsChanged, &wait, [&] {
                if (!controller.busy()) wait.quit();
            });
            QTimer::singleShot(6500, &wait, &QEventLoop::quit);
            controller.submit("image.convert", {source}, {}, output);
            if (controller.busy()) wait.exec();
        }
        if (controller.busy() || controller.jobs().size() != 2 || !controller.resultItems(1).isEmpty())
            return false;
        const auto failed = controller.jobs().last().toMap();
        if (failed.value("errorCode") != "file_not_found")
            return false;
        taskId = failed.value("taskId").toString();
        QImage image(24, 12, QImage::Format_RGB32);
        image.fill(Qt::blue);
        if (!image.save(source))
            return false;
        QEventLoop wait;
        QObject::connect(&controller, &Controller::jobsChanged, &wait, [&] {
            if (!controller.busy()) wait.quit();
        });
        QTimer::singleShot(6500, &wait, &QEventLoop::quit);
        controller.retry(1);
        if (controller.busy()) wait.exec();
        const auto produced = controller.resultItems(1);
        if (controller.busy() || produced.size() != 1 || !produced.first().toMap().value("available").toBool())
            return false;
        resultPath = produced.first().toMap().value("path").toString();
        if (QFileInfo::exists(QFileInfo(resultPath).dir().filePath(".omnora-commit.json")))
            return false;
    }

    if (!withDatabase([&](const QSqlDatabase &database) {
            QSqlQuery query(database);
            return query.exec("SELECT attempt FROM task_artifacts JOIN task_events "
                              "ON task_artifacts.completion=task_events.sequence ORDER BY attempt") &&
                   query.next() && query.value(0).toInt() == 1 && query.next() && query.value(0).toInt() == 2 && !query.next();
        }))
        return false;
    QFile result(resultPath);
    if (!result.open(QIODevice::Append) || result.write("x", 1) != 1)
        return false;
    result.close();
    {
        Controller reopened(directory);
        const auto jobs = reopened.jobs();
        if (jobs.size() != 2 || jobs.last().toMap().value("taskId") != taskId)
            return false;
        const auto item = reopened.resultItems(1).value(0).toMap();
        if (item.value("path") != resultPath || !item.value("available").toBool() || !item.value("sizeChanged").toBool())
            return false;
        reopened.clearHistory();
    }
    return QFileInfo::exists(resultPath) && QFileInfo::exists(source) && withDatabase([](const QSqlDatabase &database) {
        QSqlQuery query(database);
        return query.exec("SELECT COUNT(*) FROM task_artifacts") && query.next() && query.value(0).toInt() == 0;
    });
}

static bool verifyCommittedRecovery(const QString &directory)
{
    QDir root(directory);
    const QString immediate = TaskStore::newId(), late = TaskStore::newId(), invalid = TaskStore::newId();
    const auto outputName = [](const QString &id) { return "Omnora-" + id; };
    {
        TaskStore active(directory);
        for (const auto &id : {immediate, late, invalid}) {
            const QVariantMap row{{"taskId", id}, {"title", "Recovery sample"},
                                  {"state", QStringLiteral("运行中")}, {"commitRoot", directory}};
            if (!active.save({row, QJsonObject{{"output", directory}}}, true))
                return false;
            const QDir output(root.filePath(id == late ? ".staging" : outputName(id)));
            if (!QDir().mkpath(output.path()))
                return false;
            QImage image(12, 8, QImage::Format_RGB32);
            image.fill(Qt::cyan);
            const auto file = output.filePath(QStringLiteral("样本.png"));
            if (!image.save(file))
                return false;
            QFile receipt(output.filePath(".omnora-commit.json"));
            const auto size = QFileInfo(file).size();
            const QJsonObject entry{{"path", QStringLiteral("样本.png")}, {"folder", false},
                                    {"bytes", id == invalid ? size + 1 : size}};
            const auto bytes = QJsonDocument(QJsonObject{{"version", 1}, {"task_id", id},
                                                         {"outputs", QJsonArray{entry}}}).toJson(QJsonDocument::Compact);
            if (!receipt.open(QIODevice::WriteOnly) || receipt.write(bytes) != bytes.size())
                return false;
        }
    }
    {
        TaskStore reopened(directory);
        const auto rows = reopened.load();
        if (rows.size() != 3 || rows[0].view.value("state") != QStringLiteral("完成") ||
            !rows[0].request.isEmpty() || rows[0].view.value("outputs").toList().size() != 1 ||
            rows[1].view.value("state") != QStringLiteral("已中断") || rows[2].view.value("state") != QStringLiteral("已中断"))
            return false;
    }
    if (!root.rename(".staging", outputName(late)))
        return false;
    TaskStore reopened(directory);
    const auto rows = reopened.load();
    if (rows.size() != 3 || rows[1].view.value("state") != QStringLiteral("完成") ||
        !rows[1].request.isEmpty() || rows[1].view.value("outputs").toList().size() != 1)
        return false;
    const auto events = reopened.events(late);
    return !QFileInfo::exists(root.filePath(outputName(immediate) + "/.omnora-commit.json")) &&
           !QFileInfo::exists(root.filePath(outputName(late) + "/.omnora-commit.json")) &&
           QFileInfo::exists(root.filePath(outputName(invalid) + "/.omnora-commit.json")) &&
           events.size() == 3 && events[1].toMap().value("errorCode") == "interrupted" &&
           events[0].toMap().value("attempt").toInt() == 1;
}

#ifdef Q_OS_WIN
static bool verifyWorkerProcessTrees()
{
    auto python = qEnvironmentVariable("FORMABOX_PYTHON");
    if (python.isEmpty()) {
        const auto bundled = QDir(QCoreApplication::applicationDirPath()).filePath("python/python.exe");
        const auto development = QDir(QCoreApplication::applicationDirPath()).filePath("../.venv/Scripts/python.exe");
        python = QFileInfo::exists(bundled) ? bundled :
                 QFileInfo::exists(development) ? development : QStandardPaths::findExecutable("python.exe");
    }
    const auto startFixture = [&](WorkerProcess &process) -> HANDLE {
        process.setProgram(python);
        process.setArguments({"-c", "import subprocess, sys; "
            "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
            "print(child.pid, flush=True); sys.stdin.read(1)"});
        process.startManaged();
        if (!process.waitForStarted(5000) ||
            (!process.canReadLine() && !process.waitForReadyRead(5000)))
            return nullptr;
        bool valid = false;
        const auto child = process.readLine().trimmed().toULong(&valid);
        return valid ? OpenProcess(SYNCHRONIZE, FALSE, child) : nullptr;
    };
    WorkerProcess cancelled;
    WorkerProcess completed;
    const auto first = startFixture(cancelled);
    const auto second = startFixture(completed);
    bool passed = first && second;
    if (passed) {
        cancelled.killTree();
        passed = cancelled.waitForFinished(5000) && WaitForSingleObject(first, 5000) == WAIT_OBJECT_0 &&
                 WaitForSingleObject(second, 0) == WAIT_TIMEOUT;
        completed.closeWriteChannel();
        passed = completed.waitForFinished(5000) && completed.exitCode() == 0 &&
                 WaitForSingleObject(second, 5000) == WAIT_OBJECT_0 && passed;
    }
    if (first) CloseHandle(first);
    if (second) CloseHandle(second);
    auto destroyed = std::make_unique<WorkerProcess>();
    const auto third = startFixture(*destroyed);
    destroyed.reset();
    if (!third)
        return false;
    const auto closed = WaitForSingleObject(third, 5000);
    CloseHandle(third);
    return passed && closed == WAIT_OBJECT_0;
}
#endif

static bool verifyQueue(Controller &controller)
{
    QTemporaryDir fixtures;
    QFile input(fixtures.filePath("queue.txt"));
    if (!fixtures.isValid() || !input.open(QIODevice::WriteOnly) || input.write("a\nb\n") != 4)
        return false;
    input.close();
    const QVariantList inputs{input.fileName()};
    const auto output = fixtures.filePath("out");
    const auto initial = controller.jobs().size();
    const auto state = [&](qsizetype offset) {
        return controller.jobs().value(initial + offset).toMap().value("state").toString();
    };
    bool ranTogether = false;
    bool ranWhilePaused = false;
    QEventLoop wait;
    QObject::connect(&controller, &Controller::jobsChanged, &wait, [&] {
        ranTogether |= state(0) == QStringLiteral("运行中") && state(1) == QStringLiteral("运行中");
        ranWhilePaused |= state(2) == QStringLiteral("运行中");
        if (state(0) == QStringLiteral("完成") && state(1) == QStringLiteral("完成"))
            wait.quit();
    });
    controller.submit("file.hash", inputs, {}, output);
    controller.submit("file.identify", inputs, {}, output);
    controller.submit("file.split", inputs, {}, output);
    if (controller.jobs().size() != initial + 3 || state(2) != QStringLiteral("等待"))
        return false;
    controller.pauseQueued(initial + 2, true);
    if (!controller.jobs().constLast().toMap().value("paused").toBool())
        return false;
    QTimer deadline;
    deadline.setSingleShot(true);
    QObject::connect(&deadline, &QTimer::timeout, &wait, &QEventLoop::quit);
    deadline.start(8000);
    wait.exec();
    if (!ranTogether || ranWhilePaused || controller.busy() || state(2) != QStringLiteral("等待"))
        return false;
    QObject::disconnect(&controller, nullptr, &wait, nullptr);
    QObject::connect(&controller, &Controller::jobsChanged, &wait, [&] {
        if (!controller.busy() && state(2) != QStringLiteral("等待"))
            wait.quit();
    });
    controller.pauseQueued(initial + 2, false);
    deadline.start(8000);
    wait.exec();
    return state(2) == QStringLiteral("完成") && input.exists();
}

static bool verifyScanLibrary(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    QTemporaryDir files;
    auto *taskResults = root->findChild<QObject *>("taskResults");
    auto *studioPreview = root->findChild<QObject *>("studioPreview");
    auto *pdfReader = root->findChild<QObject *>("pdfReader");
    auto *library = root->findChild<QObject *>("libraryWorkbench");
    if (!files.isValid() || !taskResults || !studioPreview || !pdfReader || !library)
        return false;
    const auto fail = [&](const char *stage) {
        qWarning() << "Scan retry verification failed:" << stage
                   << taskResults->property("notice").toString()
                   << controller.jobs().value(controller.jobs().size() - 1).toMap().value("message").toString();
        return false;
    };
    const auto good = files.filePath(QStringLiteral("资料 甲.pdf"));
    const auto bad = files.filePath(QStringLiteral("资料 乙.pdf"));
    const auto output = files.filePath("library");
    {
        QPdfWriter writer(good);
        QPainter painter(&writer);
        if (!painter.isActive())
            return false;
        painter.drawText(800, 600, "First catalogue sheet");
        if (!writer.newPage())
            return false;
        painter.drawText(800, 600, "Second searchable library sheet");
    }
    QFile broken(bad);
    if (!broken.open(QIODevice::WriteOnly) || broken.write("%PDF-1.7\ninvalid") < 0)
        return false;
    broken.close();
    const auto projectId = controller.saveProject({}, "Scan retry verification", {good, bad}).value("id").toString();
    const auto libraryId = controller.createLibrary("Retried scans").value("id").toString();
    if (projectId.isEmpty() || libraryId.isEmpty() || !controller.activateProject(projectId))
        return fail("create project and library");
    root->findChild<QObject *>("outputDirectory")->setProperty("text", output);
    if (!runTask(controller, [&] {
        controller.submit("pdf.scan_library", {good, bad}, {}, output);
        return true;
    }))
        return fail("process initial scan batch");

    const int job = controller.jobs().size() - 1;
    const auto items = controller.resultItems(job);
    const auto record = items.value(1).toMap();
    const auto reportPath = record.value("path").toString();
    if (items.size() != 3 || !items[0].toMap().value("scanIndex").toBool() ||
        record.value("scanFailures").toList().size() != 1 ||
        record.value("scanReportSha256").toString().size() != 64 ||
        record.value("scanSources").toStringList().size() != 1 ||
        controller.submitScanRetry(job, reportPath, {good}, output).isEmpty())
        return fail("read stored report and restrict the selected PDF");
    const auto showResults = [&] {
        return invokeQml(engine.newQObject(taskResults), "showJob",
            {QJSValue(job), QJSValue(controller.jobs()[job].toMap().value("directory").toString())});
    };
    auto results = engine.newQObject(taskResults);
    auto studio = engine.newQObject(studioPreview);
    auto reader = engine.newQObject(pdfReader);
    const auto waitUntil = [](const std::function<bool()> &ready) {
        if (ready())
            return true;
        QEventLoop loop;
        QTimer timer;
        QObject::connect(&timer, &QTimer::timeout, &loop, [&] { if (ready()) loop.quit(); });
        timer.start(25);
        QTimer::singleShot(8000, &loop, &QEventLoop::quit);
        loop.exec();
        return ready();
    };
    if (!showResults() || !invokeQml(results, "searchScan", {QJSValue(items[0].toMap().value("path").toString())}) ||
        !invokeQml(studio, "setOption", {QJSValue("query"), QJSValue("searchable library")}) ||
        !invokeQml(studio, "searchIndex") ||
        !waitUntil([&] { return !controller.inspecting() && studio.property("ready").toBool(); }))
        return fail("search scan index");
    const auto match = studio.property("rows").property(0);
    if (match.property("page").toInt() != 2 ||
        !invokeQml(studio, "openIndexedPage", {match}) ||
        !waitUntil([&] { return !controller.inspecting() && reader.property("currentPage").toInt() == 1 &&
                              reader.property("sizes").property("length").toInt() == 2; }) ||
        !invokeQml(reader, "leave") ||
        !waitUntil([&] { return !controller.inspecting() && !pdfReader->property("visible").toBool(); }))
        return fail("open indexed page");

    const auto retryFromResults = [&] {
        return showResults() && invokeQml(results, "reviewRetry", {engine.toScriptValue(record)}) &&
            invokeQml(results, "submitRetry");
    };
    QFile report(reportPath);
    if (!report.open(QIODevice::ReadWrite)) return fail("open report to replace it");
    const auto saved = report.readAll();
    auto replaced = saved;
    replaced.replace("\"layout\": \"6\"", "\"layout\": \"3\"");
    if (replaced == saved || !report.seek(0) || report.write(replaced) != replaced.size()) return fail("replace report");
    report.close();
    if (!QFile::remove(bad) || !QFile::copy(good, bad) || runTask(controller, retryFromResults))
        return fail("submit retry with replaced report");
    const auto rejected = controller.jobs().constLast().toMap();
    if (rejected.value("state") != QStringLiteral("失败") ||
        !rejected.value("message").toString().contains(QStringLiteral("扫描入库记录已变化")) ||
        !rejected.value("outputs").toList().isEmpty() ||
        !report.open(QIODevice::WriteOnly | QIODevice::Truncate) || report.write(saved) != saved.size())
        return fail("assert rejection and restore original report");
    report.close();
    if (!runTask(controller, retryFromResults)) return fail("retry with restored report");

    const auto retried = controller.resultItems(controller.jobs().size() - 1);
    if (retried.size() != 4 || !retried[0].toMap().value("scanIndex").toBool() ||
        retried[1].toMap().value("scanSucceeded").toInt() != 2 ||
        !retried[1].toMap().value("scanFailures").toList().isEmpty()) return fail("read successful retry output");
    const auto taskId = controller.jobs().constLast().toMap().value("taskId").toString();
    auto view = engine.newQObject(library);
    auto *selectPdfs = taskResults->findChild<QObject *>("selectScanPdfs");
    auto *openLibrary = taskResults->findChild<QObject *>("openLibraryForTaskResults");
    auto *addResults = library->findChild<QObject *>("addLibraryTaskResults");
    auto *intake = library->findChild<QObject *>("libraryIntakePreview");
    auto *confirmIntake = library->findChild<QObject *>("confirmLibraryIntake");
    auto *batchTags = library->findChild<QObject *>("libraryBatchTags");
    auto *tagEditor = library->findChild<QObject *>("libraryTagEditor");
    auto *tagInput = library->findChild<QObject *>("libraryTagInput");
    auto *addTag = library->findChild<QObject *>("libraryAddTag");
    auto *removeTag = library->findChild<QObject *>("libraryBatchRemoveTag");
    const QStringList paths{retried[2].toMap().value("path").toString(), retried[3].toMap().value("path").toString()};
    const auto members = [&] { return view.property("shownMembers").toVariant().toList(); };
    const auto click = [](QObject *control) {
        return control && control->property("visible").toBool() && control->property("enabled").toBool() &&
            QMetaObject::invokeMethod(control, "clicked");
    };
    const auto openResultLibrary = [&] {
        if (!invokeQml(results, "showJob", {QJSValue(int(controller.jobs().size() - 1)),
                   QJSValue(controller.jobs().constLast().toMap().value("directory").toString())}))
            return fail("open completed scan result");
        if (!click(selectPdfs)) return fail("click the scan PDF shortcut");
        if (results.property("selected").toVariant().toStringList() != paths)
            return fail("shortlist PDFs without sidecar files");
        if (!click(openLibrary)) return fail("click the result-to-library button");
        if (!library->property("visible").toBool()) return fail("show library from task result");
        view.setProperty("selectedId", libraryId);
        return view.property("selectedId").toString() == libraryId && view.property("resultTask").toString() == taskId;
    };
    if (!openResultLibrary() || !members().isEmpty() ||
        controller.addTaskResultsToLibrary(libraryId, taskId, {paths[0], good}).isEmpty())
        return fail("open library from selected scan PDFs, reject unrelated path");
    const auto moved = paths[1] + ".moved";
    if (!intake || !confirmIntake) return fail("find import preview controls");
    auto intakeWindow = engine.newQObject(intake);
    const auto ready = [&] { return waitUntil([&] { return intake->property("ready").toBool(); }); };
    if (!click(addResults) || !ready() || intakeWindow.property("addPaths").property("length").toInt() != 2 ||
        !members().isEmpty() || !QFile::rename(paths[1], moved) || !click(confirmIntake) ||
        !intake->property("needsRefresh").toBool() || !invokeQml(view, "refresh") || !members().isEmpty() ||
        !invokeQml(intakeWindow, "scan") || !ready() || intake->property("unavailable").toInt() != 1 ||
        !QFile::rename(moved, paths[1]) || !invokeQml(intakeWindow, "scan") || !ready() ||
        !click(confirmIntake) || members().size() != 2 || !invokeQml(view, "close") || !openResultLibrary() ||
        !click(addResults) || !ready() || confirmIntake->property("enabled").toBool() || members().size() != 2 ||
        !invokeQml(intakeWindow, "close"))
        return fail("verify previews, atomic import, retry and deduplication");
    QStringList shown;
    for (const auto &member : members()) {
        const auto ref = member.toMap();
        if (ref.value("taskId") != taskId || ref.value("projectId") != projectId || ref.value("kind") != "artifact")
            return fail("preserve task and project provenance");
        shown.append(ref.value("assetId").toString());
    }
    for (const auto &asset : shown)
        if (!invokeQml(view, "selectMember", {asset, true})) return fail("select library members");
    const auto batchLabel = QStringLiteral("复习资料");
    if (!tagInput || !tagEditor || !click(batchTags) ||
        controller.changeMemberTags(libraryId, {shown[0], "absent"}, batchLabel, true).isEmpty() ||
        !invokeQml(view, "refresh") || members().size() != 2 || !members().value(0).toMap().value("tags").toStringList().isEmpty())
        return fail("reject stale batch without saving");
    tagInput->setProperty("text", batchLabel);
    if (!click(addTag) || members().value(0).toMap().value("tags").toStringList() != QStringList{batchLabel} ||
        members().value(1).toMap().value("tags").toStringList() != QStringList{batchLabel})
        return fail("add tag to selected members");
    tagInput->setProperty("text", batchLabel);
    if (!click(removeTag) || members().size() != 2 || !members().value(0).toMap().value("tags").toStringList().isEmpty() ||
        !members().value(1).toMap().value("tags").toStringList().isEmpty() ||
        !invokeQml(engine.newQObject(tagEditor), "close") || !invokeQml(view, "close"))
        return fail("remove tag from selected members");
    for (int i = 2; i < retried.size(); ++i) {
        const auto copy = retried[i].toMap();
        const auto path = copy.value("path").toString();
        const QVariantMap hit{{"path", path}, {"bytes", copy.value("bytes")},
                              {"modified_ms", copy.value("modifiedMs")}, {"page", 2}};
        const auto origin = controller.libraryHitOrigin(libraryId, {}, shown, hit);
        if (origin.value("path").toString() != (i == 2 ? good : bad) || origin.value("page").toInt() != 2) {
            qWarning() << "Retried scan source could not be resolved:" << origin;
            return false;
        }
    }
    if (!controller.activateProject({}) || !runTask(controller, [&] {
        controller.submit("pdf.scan_library", {good}, {}, output);
        return true;
    })) return fail("scan without an active project");
    const auto standalone = controller.jobs().constLast().toMap();
    const auto standaloneCopy = standalone.value("outputs").toList().value(2).toMap();
    const auto standalonePath = standaloneCopy.value("path").toString();
    if (!controller.addTaskResultsToLibrary(libraryId, standalone.value("taskId").toString(), {standalonePath}).isEmpty() ||
        !invokeQml(view, "refresh") || members().size() != 3) return fail("import a standalone task result");
    shown.append(members().constLast().toMap().value("assetId").toString());
    const QVariantMap standaloneHit{{"path", standalonePath}, {"bytes", standaloneCopy.value("bytes")},
                                    {"modified_ms", standaloneCopy.value("modifiedMs")}, {"page", 2}};
    const auto standaloneOrigin = controller.libraryHitOrigin(libraryId, {}, shown, standaloneHit);
    if (standaloneOrigin.value("path").toString() != good || standaloneOrigin.value("page").toInt() != 2)
        return fail("resolve source page from a standalone task");
    if (!controller.removeLibrary(libraryId).isEmpty() || !controller.removeProject(projectId).isEmpty()) return false;
    qInfo("Scan retry origin passed: changed report rejected, restored report retried, both library copies resolve original page 2.");
    qInfo("Task-to-library intake passed: PDF shortlist, atomic imports, no duplicate references, bulk tags, standalone origins.");
    return true;
}

static bool waitForVerification(const std::function<bool()> &condition, int timeout)
{
    if (condition()) return true;
    QEventLoop loop;
    QTimer poll;
    QObject::connect(&poll, &QTimer::timeout, &loop, [&] { if (condition()) loop.quit(); });
    poll.start(25);
    QTimer::singleShot(timeout, &loop, &QEventLoop::quit);
    loop.exec();
    return condition();
}

static bool verifyFlowApproval(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    QTemporaryDir fixture;
    auto *editor = root->findChild<QObject *>("flowEditor");
    if (!fixture.isValid() || !editor || !invokeQml(engine.newQObject(editor), "load",
            {QJSValue(controller.flowTemplate("redaction"))})) return false;
    QFile source(fixture.filePath("review.txt"));
    if (!source.open(QIODevice::WriteOnly) || source.write("Omnora review") != 13) return false;
    source.close();
    const QVariantList steps{QVariantMap{{"id", "hash"}, {"kind", "tool"}, {"tool", "file.hash"},
                                         {"from", QVariantList{"input"}}},
                             QVariantMap{{"id", "review"}, {"kind", "approval"},
                                         {"from", QVariantList{"hash"}}}};
    const auto submitted = controller.submitGraph({{"version", 1}, {"nodes", steps}}, {source.fileName()}, fixture.filePath("out"));
    if (!submitted.isEmpty() || !waitForVerification([&] { return !controller.busy(); })) {
        qWarning() << "Approval fixture could not be submitted:" << submitted;
        return false;
    }
    const auto task = controller.jobs().constLast().toMap();
    if (task.value("state") != QStringLiteral("待人工确认") || task.value("canRetry").toBool() ||
        !task.value("directory").toString().isEmpty()) {
        qWarning() << "Approval fixture did not pause:" << task.value("state") << task.value("message");
        return false;
    }
    const auto id = task.value("taskId").toString();
    const auto nodes = controller.flowNodes(id);
    if (nodes.size() != 2) {
        qWarning() << "Expected two review fixture nodes, got" << nodes.size();
        return false;
    }
    const auto review = nodes.constLast().toMap();
    const auto token = review.value("review_token").toString();
    const auto invalid = controller.approveFlow(id, "review", "bad-token");
    const auto approved = controller.approveFlow(id, "review", token);
    if (review.value("state") != "approval_required" || token.isEmpty() || invalid.isEmpty() ||
        !approved.isEmpty() || !waitForVerification([&] { return !controller.busy(); })) {
        qWarning() << "Approval fixture did not resume:" << review.value("state") << approved;
        return false;
    }
    const auto after = controller.jobs().constLast().toMap();
    const auto originalOutput = lastOutput(controller, "hash/0001/files/hashes.json");
    if (after.value("taskId") != id || after.value("state") != QStringLiteral("完成") ||
        !originalOutput.isFile() || !controller.hasFlowReport(id)) {
        qWarning() << "Approval fixture did not produce its report:" << after.value("state") << after.value("message");
        return false;
    }
    const auto originalDirectory = after.value("directory").toString();
    const QVariantMap graph{{"version", 1}, {"nodes", steps}};
    const auto beforeSamples = controller.jobs().size();
    if (controller.submitGraphSample(graph, {source.fileName(), source.fileName()}).isEmpty() ||
        controller.jobs().size() != beforeSamples ||
        !controller.submitGraphSample(graph, {source.fileName()}).isEmpty() ||
        !waitForVerification([&] { return !controller.busy(); }))
        return false;
    const auto sample = controller.jobs().constLast().toMap();
    const auto sampleId = sample.value("taskId").toString();
    const auto sampleReview = controller.flowNodes(sampleId).constLast().toMap();
    if (sampleId == id || sample.value("state") != QStringLiteral("待人工确认") ||
        sampleReview.value("state") != "approval_required" ||
        !controller.approveFlow(sampleId, "review", sampleReview.value("review_token").toString()).isEmpty() ||
        !waitForVerification([&] { return !controller.busy(); }))
        return false;
    const auto sampleDone = controller.jobs().constLast().toMap();
    const auto sampleOutput = lastOutput(controller, "hash/0001/files/hashes.json");
    if (sampleDone.value("state") != QStringLiteral("完成") || !sampleOutput.isFile() ||
        !sampleOutput.absoluteFilePath().contains("Omnora-workflow-sample-") ||
        sampleOutput.absoluteFilePath().startsWith(originalDirectory + "/") ||
        !source.open(QIODevice::ReadOnly) || source.readAll() != "Omnora review")
        return false;
    const auto diagnostic = controller.taskDiagnosticBatch({id, sampleId});
    const auto parsedTasks = QJsonDocument::fromJson(diagnostic.toUtf8()).object().value("tasks").toArray();
    const auto destination = QUrl::fromLocalFile(fixture.filePath("selected-diagnostics.json"));
    if (parsedTasks.size() != 2 || parsedTasks[0].toObject().value("id").toString() != id ||
        parsedTasks[1].toObject().value("id").toString() != sampleId ||
        diagnostic.contains(source.fileName()) || diagnostic.contains("review.txt") ||
        diagnostic.contains("hashes.json") || diagnostic.contains("review_token") ||
        !controller.taskDiagnosticBatch({id, id}).isEmpty() ||
        !controller.taskDiagnosticBatch({QString(32, '0')}).isEmpty() ||
        !controller.exportTaskDiagnosticBatch({id, sampleId}, destination).isEmpty() ||
        controller.exportTaskDiagnosticBatch({id, sampleId}, destination).isEmpty())
        return false;
    QFile report(destination.toLocalFile());
    if (!report.open(QIODevice::ReadOnly) || report.readAll() != diagnostic.toUtf8()) return false;
    qInfo("Sample workflow used a separate output, retained approval, and two selected diagnostics exported without private fields.");
    auto *resultDialog = root->findChild<QObject *>("taskResults");
    auto *compareButton = root->findChild<QObject *>("openTaskComparison");
    auto *compareDialog = root->findChild<QObject *>("taskComparison");
    if (!resultDialog || !compareButton || !compareDialog) return false;
    const auto resultUi = engine.newQObject(resultDialog);
    const auto scanPdf = fixture.filePath("scan-check.pdf");
    {
        QPdfWriter pdf(scanPdf);
        QPainter painter(&pdf);
        if (!painter.isActive()) return false;
        painter.drawText(600, 800, QStringLiteral("Cover"));
        if (!pdf.newPage()) return false;
    }
    if (!runTask(controller, [&] {
        controller.submit("pdf.scan_quality", {scanPdf}, {}, fixture.filePath("scan-out"));
        return true;
    })) return false;
    const auto scanIndex = controller.jobs().size() - 1;
    const auto scanTask = controller.jobs().constLast().toMap();
    const auto scanReport = lastOutput(controller, "scan-quality.json").absoluteFilePath();
    const auto scanPages = controller.scanQualityPages(scanIndex, scanReport);
    auto *pagePicker = root->findChild<QObject *>("scanQualityPagePicker");
    auto *reader = root->findChild<QObject *>("pdfReader");
    if (scanPages.value("pages").toList().size() != 2 || !pagePicker || !reader ||
        !invokeQml(resultUi, "showJob", {QJSValue(int(scanIndex)), QJSValue(scanTask.value("directory").toString())}) ||
        !QMetaObject::invokeMethod(compareButton, "clicked") ||
        !engine.newQObject(compareDialog).property("comparison").property("comparable").toBool() ||
        !invokeQml(engine.newQObject(compareDialog), "close") ||
        !invokeQml(resultUi, "reviewScanQuality", {QJSValue(scanReport)}) ||
        !pagePicker->setProperty("currentIndex", 1) || !invokeQml(resultUi, "jumpToScanQualityPage") ||
        !waitForVerification([&] { return !controller.inspecting() && reader->property("currentPage").toInt() == 1; }) ||
        !invokeQml(engine.newQObject(reader), "close"))
        return false;
    QFile scanModified(scanPdf);
    if (!scanModified.open(QIODevice::Append) || scanModified.write("\n") != 1) return false;
    scanModified.close();
    if (!controller.scanQualityPages(scanIndex, scanReport).isEmpty()) return false;
    qInfo("Task comparison and scan page jump passed, including changed source rejection.");
    QDir sampleWorkspace = QFileInfo(sampleDone.value("directory").toString()).absoluteDir();
    if (!sampleWorkspace.cdUp() || !sampleWorkspace.dirName().startsWith("Omnora-workflow-sample-") ||
        !QFileInfo::exists(sampleWorkspace.filePath("0/review.txt")))
        return false;
    source.close();
    controller.clearHistory();
    if (!controller.jobs().isEmpty() || QFileInfo::exists(sampleWorkspace.absolutePath()) ||
        QFileInfo::exists(sampleOutput.absoluteFilePath()) || !QFileInfo::exists(originalOutput.absoluteFilePath()) ||
        !source.open(QIODevice::ReadOnly) || source.readAll() != "Omnora review") {
        qWarning("Sample workspace cleanup did not preserve the source and regular output while clearing history.");
        return false;
    }
    qInfo("Sample history cleanup passed: snapshots and sample output removed; source and regular output preserved.");
    qInfo("Workflow approval checks passed: pending state, stale credential rejection, and same-task resume.");
    return true;
}

#ifdef Q_OS_WIN
static bool verifyPdfSoak(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    QTemporaryDir fixture;
    auto *object = root->findChild<QObject *>("pdfReader");
    auto *listObject = root->findChild<QObject *>("pdfPageList");
    if (!fixture.isValid() || !object || !listObject) return false;
    const auto path = fixture.filePath("soak.pdf");
    {
        QPdfWriter pdf(path);
        QPainter painter(&pdf);
        QImage scan(700, 900, QImage::Format_RGB32);
        scan.fill(Qt::white);
        if (!painter.isActive()) return false;
        for (int page = 0; page < 240; ++page) {
            if (page && !pdf.newPage()) return false;
            painter.drawImage(0, 0, scan);
            painter.drawText(500, 850, QStringLiteral("Omnora reading test – %1").arg(page + 1));
        }
    }
    auto reader = engine.newQObject(object);
    auto list = engine.newQObject(listObject);
    const auto itemAt = list.property("itemAtIndex");
    QList<qreal> privateMiB;

    constexpr int rounds = 20;
    const auto readMemory = [&] {
        PROCESS_MEMORY_COUNTERS_EX counters{};
        counters.cb = sizeof(counters);
        if (!K32GetProcessMemoryInfo(GetCurrentProcess(), reinterpret_cast<PROCESS_MEMORY_COUNTERS *>(&counters),
                                     sizeof(counters))) return false;
        privateMiB.append(qreal(counters.PrivateUsage) / (1024 * 1024));
        return true;
    };
    const auto readAndClose = [&](int round) {
        const int targets[] = {0, 119, 239};
        const int index = targets[round % 3];
        QString preview;
        if (!invokeQml(reader, "open") || !invokeQml(reader, "openDocumentAt", {QJSValue(path), QJSValue(index)}) ||
            !waitForVerification([&] {
                preview = reader.property("images").property(index).toVariant().toUrl().toLocalFile();
                const auto image = itemAt.callWithInstance(list, {QJSValue(index)});
                return reader.property("sizes").property("length").toInt() == 240 &&
                       !controller.inspecting() && QFileInfo(preview).isFile() && image.property("imageReady").toBool();
            })) {
            qWarning() << "PDF soak preview not ready at round" << round << "page" << index
                       << reader.property("message").toString();
            return false;
        }
        if (!invokeQml(reader, "leave") || !waitForVerification([&] {
                return !object->property("visible").toBool() && !controller.inspecting() && !QFileInfo::exists(preview);
            })) {
            qWarning() << "PDF soak document or preview did not close at round" << round;
            return false;
        }
        return true;
    };

    QEventLoop loop;
    QTimer cycle;
    cycle.setSingleShot(true);
    int completed = 0;
    QObject::connect(&cycle, &QTimer::timeout, &loop, [&] {
        if (completed && !readMemory()) {
            loop.exit(1);
            return;
        }
        if (completed == rounds) {
            loop.quit();
            return;
        }
        if (!readAndClose(completed)) {
            loop.exit(1);
            return;
        }
        ++completed;
        // Let the event loop destroy closed QML delegates and their textures before sampling.
        cycle.start(100);
    });
    cycle.start(0);
    if (loop.exec() != 0 || privateMiB.size() != rounds) return false;
    qInfo() << "PDF reader, 240 pages, 20 open/render/close cycles, desktop private MiB:" << privateMiB;
    const auto warm = std::max_element(privateMiB.cbegin() + 4, privateMiB.cbegin() + 9);
    const auto end = std::max_element(privateMiB.cend() - 5, privateMiB.cend());
    constexpr qreal maxGrowthMiB = 64;
    if (*end - *warm > maxGrowthMiB) {
        qWarning() << "PDF reader private memory increased after warm-up by" << *end - *warm << "MiB";
        return false;
    }
    return true;
}
#endif

static bool verifyWorkspaceUi(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    auto *view = qobject_cast<QQuickWindow *>(root);
    auto window = engine.newQObject(root);
    QTemporaryDir files;
    if (!view || !files.isValid()) return false;
    const auto reportFailure = [](const char *step) {
        qWarning() << "Workspace UI check failed:" << step;
        return false;
    };
    const auto captureFolder = qEnvironmentVariable("FORMABOX_VERIFY_UI_CAPTURES");
    const auto capture = [&](const QString &name) {
        if (captureFolder.isEmpty()) return true;
        QEventLoop settle;
        QTimer::singleShot(160, &settle, &QEventLoop::quit);
        settle.exec();
        const auto screenshot = view->grabWindow();
        return !screenshot.isNull() &&
               screenshot.save(QDir(captureFolder).filePath(name + ".png"));
    };
    const auto go = [&](const char *method, const QString &section) {
        return invokeQml(window, method, {QJSValue(section)});
    };
    const auto write = [&](const char *property, const QString &value) {
        window.setProperty(property, QJSValue(value));
    };
    QDir().mkpath(captureFolder.isEmpty() ? files.path() : captureFolder);
    write("motionMode", "reduce");
    write("themeMode", "light");
    if (!verifyToolNavigation(window, root, controller.tools()) || !capture("01-home-light"))
        return reportFailure("home favourites, category coverage or screenshot");
    write("themeMode", "dark");
    if (!capture("02-home-dark")) return reportFailure("dark home screenshot");

    auto *dropArea = root->findChild<QQuickItem *>("homeFileDrop");
    auto *run = root->findChild<QQuickItem *>("runSelectedTool");
    auto *advanced = root->findChild<QQuickItem *>("advancedOptions");
    auto *output = root->findChild<QObject *>("outputDirectory");
    if (!dropArea || !run || !advanced || !output) return reportFailure("workbench controls");
    const auto first = files.filePath(QStringLiteral("学习资料照片与较长的原始文件名 [样本 01].png"));
    const auto second = files.filePath(QStringLiteral("照片样本 02.png"));
    const auto unknown = files.filePath("unrecognised.omnora-ui-test");
    QImage photo(80, 56, QImage::Format_RGB32);
    photo.fill(QColor("#8364B1"));
    if (qEnvironmentVariableIntValue("OMNORA_VERIFY_TEST_CLIPBOARD") == 1) {
        auto *button = dropArea->findChild<QObject *>("pasteClipboardButton");
        auto *clipboard = QGuiApplication::clipboard();
        if (!button || !clipboard || !go("showCategory", QStringLiteral("常用")))
            return reportFailure("clipboard input controls");
        const auto cleanup = qScopeGuard([&] { clipboard->clear(); window.setProperty("inputs", engine.toScriptValue(QVariantList{})); });
        window.setProperty("inputs", engine.toScriptValue(QVariantList{}));
        const auto before = controller.jobs().size();
        const auto sample = QStringLiteral("剪贴板测试：纯文本");
        clipboard->setText(sample);
        if (!QMetaObject::invokeMethod(button, "clicked")) return reportFailure("paste clipboard text");
        const auto pastedText = window.property("inputs").toVariant().toList();
        QFile pasted(pastedText.value(0).toString());
        if (pastedText.size() != 1 || !pasted.open(QIODevice::ReadOnly) || pasted.readAll() != sample.toUtf8())
            return reportFailure("check UTF-8 clipboard copy");
        clipboard->setImage(photo);
        if (!QMetaObject::invokeMethod(button, "clicked")) return reportFailure("paste clipboard image");
        const auto pastedFiles = window.property("inputs").toVariant().toList();
        const QImage pastedImage(pastedFiles.value(1).toString());
        if (pastedFiles.size() != 2 || pastedImage.size() != photo.size() ||
            pastedImage.pixelColor(0, 0) != photo.pixelColor(0, 0) || controller.jobs().size() != before)
            return reportFailure("verify PNG clipboard copy without running a task");
        qInfo("Clipboard UI checks passed: explicit paste of UTF-8 and PNG as temporary inputs.");
    }
    if (!photo.save(first) || !photo.save(second)) return reportFailure("write PNG fixtures");
    QFile other(unknown);
    if (!other.open(QIODevice::WriteOnly) || other.write("unrecognised") != 12)
        return reportFailure("write unknown-format fixture");
    other.close();
    const auto drop = [&](const QList<QUrl> &urls) {
        QMimeData selection;
        selection.setUrls(urls);
        const auto point = dropArea->mapToScene(QPointF(dropArea->width() / 2, dropArea->height() / 2));
        QDragEnterEvent enter(point.toPoint(), Qt::CopyAction, &selection, Qt::LeftButton, Qt::NoModifier);
        QCoreApplication::sendEvent(view, &enter);
        QDropEvent deliver(point, Qt::CopyAction, &selection, Qt::LeftButton, Qt::NoModifier);
        QCoreApplication::sendEvent(view, &deliver);
        return deliver.isAccepted();
    };
    if (!drop({QUrl::fromLocalFile(unknown)}) || window.property("suggestions").property("length").toInt() != 0)
        return reportFailure("drop unsupported input");
    window.setProperty("inputs", engine.toScriptValue(QVariantList{}));
    if (!drop({QUrl::fromLocalFile(first), QUrl::fromLocalFile(second)}) ||
        window.property("inputs").toVariant().toList().size() != 2 ||
        window.property("suggestions").property(0).property("id").toString() != "image.compress" ||
        !capture("03-imported-images"))
        return reportFailure("drop two images and show tailored operations");
    if (!go("activateSearch", QStringLiteral("改图片格式")) ||
        window.property("selected").property("id").toString() != "image.convert" ||
        window.property("advancedExpanded").toBool() || !run->isVisible() ||
        !go("previewInput", first))
        return reportFailure("open tool directly from a search and preview an input");
    auto studio = engine.newQObject(root->findChild<QObject *>("studioPreview"));
    if (!waitForVerification([&] { return !controller.inspecting() && studio.property("ready").toBool(); }) ||
        !invokeQml(studio, "close"))
        return reportFailure("inspect image input");
    if (advanced->isVisible() && (!QMetaObject::invokeMethod(advanced, "clicked") ||
                                 !window.property("advancedExpanded").toBool()))
        return reportFailure("expand advanced parameters");
    auto *preflight = root->findChild<QObject *>("jobPreflightButton");
    auto *preflightSummary = root->findChild<QObject *>("jobPreflightSummary");
    const auto beforePreflight = controller.jobs().size();
    output->setProperty("text", first); // Existing file, not an output directory.
    if (!preflight || !preflightSummary || !preflight->property("enabled").toBool() ||
        !QMetaObject::invokeMethod(preflight, "clicked") ||
        window.property("currentJobPreflight").property("error").toVariant().toString().isEmpty() ||
        !QMetaObject::invokeMethod(run, "clicked") || controller.jobs().size() != beforePreflight)
        return reportFailure("job preflight rejects a file as destination without creating a job");
    const auto destination = files.filePath("output");
    output->setProperty("text", destination);
    if (preflightSummary->property("visible").toBool() ||
        !QMetaObject::invokeMethod(preflight, "clicked") ||
        !window.property("currentJobPreflight").property("error").toVariant().toString().isEmpty() ||
        !window.property("currentJobPreflight").property("estimateKnown").toBool() ||
        QFileInfo::exists(destination) || controller.jobs().size() != beforePreflight)
        return reportFailure("job preflight refresh is read-only and sums known inputs");
    if (!invokeQml(window, "setParam", {QJSValue("format"), QJSValue("jpg")}) ||
        !capture("04-convert-workbench") || !runTask(controller, [&] {
            return run->isEnabled() && QMetaObject::invokeMethod(run, "clicked");
        }))
        return reportFailure("process two images from the main action button");
    const auto task = controller.jobs().constLast().toMap();
    if (task.value("outputs").toList().size() != 2 || window.property("page").toString() != "tasks" ||
        !capture("05-history"))
        return reportFailure("completed task appears in history");
    for (const auto &entry : task.value("outputs").toList()) {
        const auto path = entry.toMap().value("path").toString();
        if (QFileInfo(path).suffix() != "jpg" || QImage(path).size() != photo.size())
            return reportFailure("verify converted JPEG output");
    }
    auto results = engine.newQObject(root->findChild<QObject *>("taskResults"));
    const auto resultIndex = controller.jobs().size() - 1;
    const auto firstResult = task.value("outputs").toList().value(0).toMap().value("path").toString();
    if (!invokeQml(results, "showJob", {QJSValue(int(resultIndex)), QJSValue(task.value("directory").toString())}) ||
        !invokeQml(results, "choose", {QJSValue(firstResult), QJSValue(true)}) ||
        !invokeQml(results, "useSelected") || window.property("page").toString() != "home" ||
        window.property("inputs").property("length").toInt() != 1)
        return reportFailure("reuse verified output as input");

    if (!go("showCategory", QStringLiteral("图片")) || !capture("06-catalogue-grid"))
        return reportFailure("show image category");
    write("toolViewMode", "list");
    if (!capture("07-catalogue-list") || !go("showCategory", QStringLiteral("收藏")))
        return reportFailure("switch catalog modes");
    auto editor = engine.newQObject(root->findChild<QObject *>("favoriteEditor"));
    auto entries = engine.newQObject(root->findChild<QObject *>("favoriteEntries"));
    auto *save = root->findChild<QObject *>("saveFavorites");
    if (!save || !invokeQml(editor, "open") ||
        !waitForVerification([&] { return entries.property("count").toInt() >= 2 && editor.property("opened").toBool(); }))
        return reportFailure("open favourites editor");
    // Offscreen windows need one polished frame before synthetic pointer delivery.
    QEventLoop settleFavoritePopup;
    QTimer::singleShot(60, &settleFavoritePopup, &QEventLoop::quit);
    settleFavoritePopup.exec();
    const auto item = entries.property("itemAtIndex").callWithInstance(entries, {QJSValue(0)});
    auto *handle = qobject_cast<QQuickItem *>(item.property("dragHandle").toQObject());
    const auto usage = editor.property("usageLabel").callWithInstance(editor, {QJSValue("toolId"), QJSValue("image.convert")});
    if (!handle || usage.isError() || !usage.toString().contains(QStringLiteral("条完成记录"))) {
        qWarning().noquote() << "Favourite usage fixture:" << usage.toString() << task.value("toolId").toString();
        return reportFailure("find favourite drag handle and recorded successful conversion");
    }
    if (!waitForVerification([&] { return handle->isVisible() && handle->width() > 20 && handle->height() > 20; }))
        return reportFailure("layout favourite drag handle");
    const auto start = handle->mapToScene(QPointF(handle->width() / 2, handle->height() / 2));
    const auto sendMouse = [&](QEvent::Type type, QPointF point, Qt::MouseButton button, Qt::MouseButtons buttons) {
        QMouseEvent event(type, point, view->mapToGlobal(point), button, buttons, Qt::NoModifier);
        QCoreApplication::sendEvent(view, &event);
    };
    sendMouse(QEvent::MouseButtonPress, start, Qt::LeftButton, Qt::LeftButton);
    auto *grab = handle->findChild<QObject *>("favoriteReorderPointer");
    if (!grab || !grab->property("pressed").toBool())
        return reportFailure("favourite drag handle did not receive synthetic press");
    for (int offset : {10, 20, 32, 42})
        sendMouse(QEvent::MouseMove, start + QPointF{0, qreal(offset)}, Qt::NoButton, Qt::LeftButton);
    sendMouse(QEvent::MouseButtonRelease, start + QPointF{0, 42}, Qt::LeftButton, Qt::NoButton);
    if (editor.property("order").property(1).toString() != "doc.pdf") {
        qWarning() << "Favourite drop at" << start << "with order" << editor.property("order").toVariant();
        return reportFailure("drag favourites to a new position");
    }
    if (!QMetaObject::invokeMethod(save, "clicked") || controller.favorites().value(1) != "doc.pdf")
        return reportFailure("reorder and persist favourites");

    if (!invokeQml(window, "showAutomation") || !capture("08-automation"))
        return reportFailure("open automation page");
    auto flow = engine.newQObject(root->findChild<QObject *>("flowEditor"));
    if (!invokeQml(flow, "showTemplate", {window.property("inputs"), QJSValue(output->property("text").toString()), QJSValue("study")}) ||
        flow.property("nodes").property("length").toInt() < 3 || !capture("09-workflow") || !invokeQml(flow, "close"))
        return reportFailure("open workflow template and canvas");
    auto rules = engine.newQObject(root->findChild<QObject *>("flowRules"));
    if (!invokeQml(flow, "showRules", {window.property("inputs"), QJSValue(output->property("text").toString())}) ||
        !waitForVerification([&] { return rules.property("opened").toBool(); }) ||
        !invokeQml(rules, "close") || !invokeQml(flow, "close"))
        return reportFailure("open local automation rules");

    view->resize(688, 525);
    write("themeMode", "light");
    if (!go("showSettings", "appearance") || !capture("10-settings-compact"))
        return reportFailure("settings at small size");
    auto settings = engine.newQObject(root->findChild<QObject *>("appearanceSettings"));
    const auto preferred = files.filePath("preferred");
    if (!go("showSettings", "output") || !invokeQml(settings, "outputSelected", {QJSValue(preferred)}) ||
        output->property("text").toString() != preferred || !go("showCategory", QStringLiteral("常用")) ||
        !capture("11-home-compact") || !verifyCommandPalette(engine, root) || !capture("12-tool-compact"))
        return reportFailure("settings apply, compact window and keyboard command");
    qInfo() << "Workspace UI passed: categories, file drop, image conversion, history, favourites, workflow and settings at device scale"
            << view->devicePixelRatio();
    return true;
}

static bool verifyLibraryReferenceRepair(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    QTemporaryDir files;
    auto *project = root->findChild<QObject *>("projectWorkbench");
    auto *library = root->findChild<QObject *>("libraryWorkbench");
    auto *checkButton = root->findChild<QObject *>("openLibraryReferenceCheck");
    auto *check = root->findChild<QObject *>("libraryReferenceCheck");
    auto *relink = root->findChild<QObject *>("libraryReferenceRelink");
    auto *confirm = root->findChild<QObject *>("confirmLibraryReferenceRelink");
    if (!files.isValid() || !project || !library || !checkButton || !check || !relink || !confirm) return false;
    const auto fail = [&](const char *step) {
        qWarning() << "Library reference repair failed:" << step << check->property("notice") << relink->property("notice");
        return false;
    };
    const auto original = files.filePath(QStringLiteral("原笔记.txt"));
    const auto replacement = files.filePath(QStringLiteral("移动的笔记.txt"));
    const auto folder = files.filePath(QStringLiteral("附件目录"));
    QFile note(original);
    if (!note.open(QIODevice::WriteOnly) || note.write("reference repair") != 16 || !QDir().mkpath(folder))
        return fail("create local files");
    note.close();
    const auto projectId = controller.saveProject({}, QStringLiteral("引用修复验收"), {original}).value("id").toString();
    const auto first = controller.createLibrary(QStringLiteral("引用检查甲")).value("id").toString();
    const auto second = controller.createLibrary(QStringLiteral("引用检查乙")).value("id").toString();
    if (projectId.isEmpty() || first.isEmpty() || second.isEmpty() || !controller.activateProject(projectId) ||
        !controller.addLibraryMembers(first, {original}, projectId, {}).isEmpty() ||
        !controller.addLibraryMembers(second, {original}, projectId, {}).isEmpty() ||
        !controller.addLibraryMembers(first, {folder}, {}, {}).isEmpty() ||
        !runTask(controller, [&] {
            controller.submit("file.hash", {original}, {}, files.filePath("output"));
            return true;
        })) return fail("prepare shared reference and task output");
    const auto task = controller.jobs().constLast().toMap();
    const auto artifact = task.value("outputs").toList().value(0).toMap().value("path").toString();
    if (artifact.isEmpty() || !controller.addTaskResultsToLibrary(first, task.value("taskId").toString(), {artifact}).isEmpty())
        return fail("register task output");

    const auto row = [&](const QString &id) {
        for (const auto &value : controller.libraryView().value("libraries").toList())
            if (value.toMap().value("id") == id) return value.toMap();
        return QVariantMap{};
    };
    const auto memberId = [&](const QString &path) {
        for (const auto &value : row(first).value("members").toList())
            if (value.toMap().value("path") == path) return value.toMap().value("assetId").toString();
        return QString{};
    };
    const auto asset = memberId(original);
    const auto directoryAsset = memberId(folder);
    const auto artifactAsset = memberId(artifact);
    const auto tag = QStringLiteral("阅读");
    if (asset.isEmpty() || directoryAsset.isEmpty() || artifactAsset.isEmpty() ||
        !controller.changeMemberTag(first, asset, tag, true).isEmpty() ||
        !controller.changeMemberTag(second, asset, "shared", true).isEmpty() ||
        !controller.saveLibraryQuery(first, "notes", {{"source", "projectInput"}, {"tag", tag}},
            {{"extension", "txt"}}).value("error").toString().isEmpty()) return fail("save tags and query");

    QFile output(artifact);
    if (!output.open(QIODevice::Append) || output.write("changed") != 7 ||
        !QFile::rename(original, replacement) || !QDir().rmdir(folder)) return fail("change artifact and move inputs");
    output.close();
    auto view = engine.newQObject(library);
    auto checks = engine.newQObject(check);
    if (!invokeQml(engine.newQObject(root), "openWorkspace", {QJSValue("projects")}) ||
        !invokeQml(engine.newQObject(project), "openLibraries", {QJSValue(""), QJSValue(""), QJSValue("")}))
        return fail("open library");
    view.setProperty("selectedId", first);
    const auto waited = [&] { return waitForVerification([&] { return !check->property("pending").toBool(); }); };
    if (!QMetaObject::invokeMethod(checkButton, "clicked") || !check->property("visible").toBool() || !waited())
        return fail("start the async check");
    const auto issues = checks.property("issues").toVariant().toList();
    const auto lookup = [&](const QString &key) {
        for (const auto &issue : issues)
            if (issue.toMap().value("assetId") == key) return issue.toMap();
        return QVariantMap{};
    };
    if (issues.size() != 3 || lookup(asset).value("issue") != "missing" ||
        lookup(directoryAsset).value("issue") != "missing" || lookup(artifactAsset).value("issue") != "changed")
        return fail("differentiate missing files, missing folders and changed outputs");
    if (controller.relinkLibraryReference(first, artifactAsset, artifact, QUrl::fromLocalFile(replacement)).isEmpty() ||
        !invokeQml(checks, "reviewRelink", {engine.toScriptValue(lookup(asset))}))
        return fail("reject replacement for changed artifact and review valid relink");
    relink->setProperty("replacement", QUrl::fromLocalFile(replacement));
    if (!QMetaObject::invokeMethod(confirm, "clicked") || !waited() ||
        memberId(replacement) != asset ||
        controller.libraryInputs(second, asset).value("paths").toStringList() != QStringList{replacement} ||
        row(first).value("members").toList().value(0).toMap().value("tags").toStringList() != QStringList{tag} ||
        row(second).value("members").toList().value(0).toMap().value("tags").toStringList() != QStringList{"shared"} ||
        row(first).value("savedQueries").toList().size() != 1)
        return fail("relink in both libraries with existing tags and saved query");

    if (!QDir().mkpath(folder) ||
        controller.removeCheckedLibraryMembers(first, {{directoryAsset, folder}, {artifactAsset, artifact}}).isEmpty() ||
        row(first).value("members").toList().size() != 3 || !QDir().rmdir(folder))
        return fail("reject stale removals atomically");
    checks.setProperty("selected", engine.toScriptValue(QStringList{directoryAsset, artifactAsset}));
    if (!invokeQml(checks, "removeSelected") || !waited() ||
        row(first).value("members").toList().size() != 1 || !QFileInfo::exists(artifact) ||
        !QFileInfo::exists(replacement) || checks.property("issues").property("length").toInt() != 0 ||
        !invokeQml(checks, "close") || !invokeQml(view, "close") || !invokeQml(engine.newQObject(project), "close") ||
        !controller.removeLibrary(first).isEmpty() || !controller.removeLibrary(second).isEmpty() ||
        !controller.removeProject(projectId).isEmpty())
        return fail("remove checked references without removing disk files");
    qInfo("Library reference repair passed: asynchronous checks, shared relocation, tags and query retained, stale removal rejected, disk files preserved.");
    return true;
}

static bool verifyLibraryBatchRelocation(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    QTemporaryDir files;
    auto *project = root->findChild<QObject *>("projectWorkbench");
    auto *library = root->findChild<QObject *>("libraryWorkbench");
    auto *checkButton = root->findChild<QObject *>("openLibraryReferenceCheck");
    auto *check = root->findChild<QObject *>("libraryReferenceCheck");
    auto *open = root->findChild<QObject *>("openLibraryBatchRelocation");
    auto *batch = root->findChild<QObject *>("libraryBatchRelocation");
    auto *preview = root->findChild<QObject *>("previewLibraryBatchRelocation");
    auto *commit = root->findChild<QObject *>("commitLibraryBatchRelocation");
    auto *checkReport = root->findChild<QObject *>("exportLibraryCheckReport");
    auto *previewReport = root->findChild<QObject *>("exportLibraryPreviewReport");
    auto *committedReport = root->findChild<QObject *>("exportLibraryCommittedReport");
    auto *reportDialog = root->findChild<QObject *>("libraryMaintenanceReport");
    if (!files.isValid() || !project || !library || !checkButton || !check || !open || !batch || !preview || !commit ||
        !checkReport || !previewReport || !committedReport || !reportDialog)
        return false;
    const auto fail = [&](const char *step) {
        qWarning() << "Library batch relocation failed:" << step << batch->property("notice");
        return false;
    };
    const auto oldRoot = files.filePath(QStringLiteral("旧资料"));
    const auto newRoot = files.filePath(QStringLiteral("迁移后的资料"));
    const auto nested = QStringLiteral("笔记");
    const auto otherNested = QStringLiteral("笔记副本");
    const auto firstName = nested + QStringLiteral("/甲.txt");
    const auto secondName = otherNested + QStringLiteral("/甲.txt");
    const auto missingName = QStringLiteral("遗漏.txt");
    const auto duplicateName = QStringLiteral("重名.txt");
    const auto outside = files.filePath(QStringLiteral("旧资料旁.txt"));
    const QStringList relative{firstName, secondName, missingName, duplicateName};
    QVariantList originals;
    if (!QDir().mkpath(QDir(oldRoot).filePath(nested)) || !QDir().mkpath(QDir(oldRoot).filePath(otherNested)))
        return fail("create the original directories");
    const auto write = [](const QString &path, QIODevice::OpenMode mode = QIODevice::WriteOnly) {
        QFile file(path);
        return file.open(mode) && file.write("relocation data") == 15;
    };
    for (const auto &name : relative) {
        const auto path = QDir(oldRoot).filePath(name);
        if (!write(path)) return fail("write the original members");
        originals.append(path);
    }
    const auto firstPath = originals[0].toString();
    const auto secondPath = originals[1].toString();
    const auto projectId = controller.saveProject({}, QStringLiteral("批量关联验收"), originals).value("id").toString();
    const auto first = controller.createLibrary(QStringLiteral("搬迁资料甲")).value("id").toString();
    const auto second = controller.createLibrary(QStringLiteral("搬迁资料乙")).value("id").toString();
    if (projectId.isEmpty() || first.isEmpty() || second.isEmpty() || !controller.activateProject(projectId) ||
        !controller.addLibraryMembers(first, {firstPath, secondPath, originals[2].toString(), originals[3].toString()},
            projectId, {}).isEmpty() ||
        !controller.addLibraryMembers(second, {firstPath}, projectId, {}).isEmpty() ||
        !write(outside) || !controller.addLibraryMembers(first, {outside}, {}, {}).isEmpty() ||
        !runTask(controller, [&] {
            controller.submit("file.hash", {firstPath}, {}, QDir(oldRoot).filePath("output"));
            return true;
        })) return fail("prepare project references and an artifact");
    const auto task = controller.jobs().constLast().toMap();
    const auto artifact = task.value("outputs").toList().value(0).toMap().value("path").toString();
    if (artifact.isEmpty() || !controller.addTaskResultsToLibrary(first, task.value("taskId").toString(), {artifact}).isEmpty())
        return fail("register artifact");
    const auto shared = controller.libraryInputs(second, {}).value("paths").toStringList();
    if (shared != QStringList{firstPath}) return fail("check the original shared path");
    const auto movedArtifact = QDir(newRoot).filePath(QDir(oldRoot).relativeFilePath(artifact));
    const auto firstTarget = QDir(newRoot).filePath(firstName);
    const auto secondTarget = QDir(newRoot).filePath(secondName);
    if (!QDir().rename(oldRoot, newRoot) || !QFile::remove(QDir(newRoot).filePath(missingName)) ||
        !write(movedArtifact, QIODevice::Append) ||
        !controller.addLibraryMembers(first, {QDir(newRoot).filePath(duplicateName)}, {}, {}).isEmpty())
        return fail("move the directory and introduce unavailable or conflicting candidates");

    auto view = engine.newQObject(library);
    auto window = engine.newQObject(batch);
    if (!invokeQml(engine.newQObject(root), "openWorkspace", {QJSValue("projects")}) ||
        !invokeQml(engine.newQObject(project), "openLibraries", {QJSValue(""), QJSValue(""), QJSValue("")}))
        return fail("open the library");
    view.setProperty("selectedId", first);
    const auto click = [](QObject *control) {
        return control->property("enabled").toBool() && QMetaObject::invokeMethod(control, "clicked");
    };
    auto report = engine.newQObject(reportDialog);
    const auto saveReport = [&](const QString &name) {
        return invokeQml(report, "save", {engine.toScriptValue(QUrl::fromLocalFile(files.filePath(name)))});
    };
    const auto contents = [&](const QString &name) {
        QFile file(files.filePath(name));
        return file.open(QIODevice::ReadOnly) ? file.readAll() : QByteArray{};
    };
    const auto redacted = [&](const QByteArray &data) {
        const auto document = QJsonDocument::fromJson(data).object();
        return document.value("paths_included") == QJsonValue(false) && !data.contains(files.path().toUtf8()) &&
            !data.contains(QStringLiteral("甲.txt").toUtf8()) && !data.contains("assetId") && !data.contains("stamp");
    };
    if (!click(checkButton) || !waitForVerification([&] { return !check->property("pending").toBool(); }) ||
        !click(checkReport) || !reportDialog->property("visible").toBool() || !saveReport("check.json"))
        return fail("export the reference check summary");
    const auto checkBytes = contents("check.json");
    const auto checkJson = QJsonDocument::fromJson(checkBytes).object();
    if (!redacted(checkBytes) || checkJson.value("report") != QJsonValue("reference_check") ||
        checkJson.value("counts").toObject().value("checked") != QJsonValue(7) ||
        checkJson.value("issue_counts").toObject().value("missing") != QJsonValue(5))
        return fail("validate path-free check summary");
    reportDialog->setProperty("includePaths", true);
    if (!saveReport("check.json") || contents("check.json") != checkBytes ||
        !saveReport(QStringLiteral("检查详情.json")))
        return fail("refuse an overwrite and save an explicit detailed report");
    const auto detail = QJsonDocument::fromJson(contents(QStringLiteral("检查详情.json"))).object();
    const auto detailedEntries = detail.value("entries").toArray();
    if (detail.value("paths_included") != QJsonValue(true) || detailedEntries.size() != 5 ||
        detailedEntries.at(0).toObject().value("path") != QJsonValue(firstPath) ||
        detailedEntries.at(1).toObject().value("path") != QJsonValue(secondPath) ||
        !invokeQml(report, "close") || !click(open) || !batch->property("visible").toBool())
        return fail("distinguish Chinese same-name source files then open batch relocation");
    batch->setProperty("oldRoot", oldRoot);
    batch->setProperty("newRoot", QUrl::fromLocalFile(newRoot));
    const auto runPreview = [&] {
        return click(preview) && waitForVerification([&] { return !batch->property("pending").toBool(); }) &&
            batch->property("hasPreview").toBool();
    };
    if (!runPreview()) return fail("preview candidates");
    QHash<QString, QVariantMap> rows;
    for (const auto &value : window.property("rows").toVariant().toList())
        rows.insert(value.toMap().value("path").toString(), value.toMap());
    if (rows.size() != 5 || rows.value(firstPath).value("replacement") != firstTarget ||
        rows.value(secondPath).value("replacement") != secondTarget ||
        rows.value(originals[2].toString()).value("issue") != "missing" ||
        rows.value(originals[3].toString()).value("error").toString().isEmpty() ||
        rows.value(artifact).value("issue") != "changed" ||
        window.property("available").toVariant().toStringList().size() != 2 ||
        view.property("shownMembers").property("length").toInt() != 7)
        return fail("relative paths, missing file, copied artifact, duplicates and scope");
    const auto sharedAsset = rows.value(firstPath).value("assetId").toString();
    const auto secondAsset = rows.value(secondPath).value("assetId").toString();
    const auto tag = QStringLiteral("待整理");
    if (sharedAsset.isEmpty() || secondAsset.isEmpty() ||
        !controller.changeMemberTag(second, sharedAsset, tag, true).isEmpty() ||
        !controller.saveLibraryQuery(second, "notes", {{"source", "projectInput"}, {"tag", tag}},
            {{"extension", "txt"}}).value("error").toString().isEmpty())
        return fail("prepare shared tags and saved query");
    const auto select = [&] { window.setProperty("selected", window.property("available")); };
    select();
    if (!click(previewReport) || !reportDialog->property("visible").toBool() || !saveReport("preview.json"))
        return fail("export selected preview rows");
    const auto previewBytes = contents("preview.json");
    const auto previewJson = QJsonDocument::fromJson(previewBytes).object();
    const auto previewCounts = previewJson.value("counts").toObject();
    if (!redacted(previewBytes) || previewJson.value("report") != QJsonValue("relocation_preview") ||
        previewCounts.value("selected") != QJsonValue(2) || previewCounts.value("applied") != QJsonValue(0) ||
        previewCounts.value("blocked") != QJsonValue(3) || !invokeQml(report, "close"))
        return fail("distinguish a selected preview from applied results");
    if (!write(secondTarget, QIODevice::Append) || !click(commit) || batch->property("notice").toString().isEmpty() ||
        !batch->property("visible").toBool() || !engine.newQObject(check).property("lastRelocation").isNull() ||
        !controller.libraryInputs(second, sharedAsset).value("paths").toStringList().isEmpty())
        return fail("reject changed candidate without partial commit");
    if (!runPreview()) return fail("refresh candidates");
    select();
    if (!click(commit) || batch->property("visible").toBool() ||
        !waitForVerification([&] { return !check->property("pending").toBool(); }) ||
        controller.libraryInputs(first, secondAsset).value("paths").toStringList() != QStringList{secondTarget} ||
        controller.libraryInputs(second, sharedAsset).value("paths").toStringList() != QStringList{firstTarget} ||
        !QFileInfo::exists(movedArtifact) || !QFileInfo::exists(outside))
        return fail("commit the selected rows and retain original disk data");
    if (!click(committedReport) || !reportDialog->property("visible").toBool() || !saveReport("commit.json"))
        return fail("export committed rows after the follow-up scan");
    const auto committedBytes = contents("commit.json");
    const auto committedJson = QJsonDocument::fromJson(committedBytes).object();
    const auto committedCounts = committedJson.value("counts").toObject();
    if (!redacted(committedBytes) || committedJson.value("report") != QJsonValue("relocation_commit") ||
        committedCounts.value("applied") != QJsonValue(2) || committedCounts.value("blocked") != QJsonValue(3) ||
        !invokeQml(report, "close"))
        return fail("validate committed report counts and redaction");
    bool retained = false;
    for (const auto &value : controller.libraryView().value("libraries").toList()) {
        const auto row = value.toMap();
        if (row.value("id") != second) continue;
        retained = row.value("savedQueries").toList().size() == 1 &&
            row.value("members").toList().value(0).toMap().value("tags").toStringList() == QStringList{tag};
    }
    if (!retained || !invokeQml(engine.newQObject(check), "close") || !invokeQml(view, "close") ||
        !invokeQml(engine.newQObject(project), "close") || !controller.removeLibrary(first).isEmpty() ||
        !controller.removeLibrary(second).isEmpty() || !controller.removeProject(projectId).isEmpty())
        return fail("retain the shared label and query");
    qInfo("Library batch relocation passed: nested paths, blocked candidates, stale preview rollback, shared references and tags.");
    qInfo("Library reports passed: path-free summaries, explicit Chinese paths, distinct same-name files, no overwrite, preview versus commit.");
    return true;
}

static bool verifyLibraryFileIntake(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    QTemporaryDir files;
    auto *projects = root->findChild<QObject *>("projectWorkbench");
    auto *library = root->findChild<QObject *>("libraryWorkbench");
    auto *intake = root->findChild<QObject *>("libraryIntakePreview");
    auto *confirm = root->findChild<QObject *>("confirmLibraryIntake");
    if (!files.isValid() || !projects || !library || !intake || !confirm) return false;
    const auto fail = [&](const char *step) {
        qWarning() << "Library file intake failed:" << step << intake->property("notice");
        return false;
    };
    const auto first = files.filePath(QStringLiteral("甲/笔记.txt"));
    const auto second = files.filePath(QStringLiteral("乙/笔记.txt"));
    const auto already = files.filePath(QStringLiteral("已收藏.txt"));
    const auto missing = files.filePath(QStringLiteral("缺失.txt"));
    for (const auto &path : {first, second, already}) {
        QFile file(path);
        if (!QDir().mkpath(QFileInfo(path).absolutePath()) ||
            !file.open(QIODevice::WriteOnly) || file.write("material") != 8) return fail("create Unicode fixtures");
    }
    const auto id = controller.createLibrary(QStringLiteral("导入夹具")).value("id").toString();
    if (id.isEmpty() || !controller.addLibraryMembers(id, {already}, {}, {}).isEmpty())
        return fail("prepare a library with an existing member");
    const auto row = [&] {
        for (const auto &entry : controller.libraryView().value("libraries").toList())
            if (entry.toMap().value("id") == id) return entry.toMap();
        return QVariantMap{};
    };
    const auto asset = row().value("members").toList().value(0).toMap().value("assetId").toString();
    const auto tag = QStringLiteral("收藏");
    if (asset.isEmpty() || !controller.changeMemberTag(id, asset, tag, true).isEmpty() ||
        !controller.saveLibraryQuery(id, "notes", {{"source", "file"}, {"tag", tag}}, {{"extension", "txt"}})
            .value("error").toString().isEmpty())
        return fail("prepare a tag and saved query");
    auto pane = engine.newQObject(library);
    auto preview = engine.newQObject(intake);
    if (!invokeQml(engine.newQObject(projects), "openLibraries", {QJSValue(""), QJSValue(""), QJSValue("")}))
        return fail("open the library");
    pane.setProperty("selectedId", id);
    if (!invokeQml(pane, "previewImport", {engine.toScriptValue(QStringList{first, already, first, missing, second}), QJSValue("")}) ||
        !intake->property("visible").toBool() || !waitForVerification([&] { return intake->property("ready").toBool(); }))
        return fail("preview a mixed file batch");
    const auto rows = preview.property("rows").toVariant().toList();
    if (rows.size() != 5 || rows.value(0).toMap().value("status") != "add" ||
        rows.value(1).toMap().value("status") != "existing" || rows.value(2).toMap().value("status") != "duplicate" ||
        rows.value(3).toMap().value("status") != "unavailable" || rows.value(4).toMap().value("status") != "add" ||
        row().value("members").toList().size() != 1) return fail("verify per-row status and read-only preview");
    preview.setProperty("picked", engine.toScriptValue(QStringList{second}));
    if (!confirm->property("enabled").toBool() || !QMetaObject::invokeMethod(confirm, "clicked") ||
        intake->property("visible").toBool() || controller.libraryInputs(id, {}).value("paths").toStringList() !=
            QStringList{already, second} ||
        row().value("members").toList().value(0).toMap().value("tags").toStringList() != QStringList{tag} ||
        row().value("savedQueries").toList().size() != 1 || !QFileInfo::exists(first))
        return fail("commit only the selected path, retaining labels and queries");
    if (!invokeQml(pane, "close") || !controller.removeLibrary(id).isEmpty()) return fail("close fixture library");
    qInfo("Library file intake passed: mixed statuses, same names, selected subset, unchanged tags and saved query.");
    return true;
}

static bool verifySelectedLibraryInputs(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    QTemporaryDir files;
    auto *projectView = root->findChild<QObject *>("projectWorkbench");
    auto *library = root->findChild<QObject *>("libraryWorkbench");
    auto *load = root->findChild<QObject *>("loadSelectedLibraryMembers");
    auto *run = root->findChild<QObject *>("runSelectedTool");
    auto *output = root->findChild<QObject *>("outputDirectory");
    if (!files.isValid() || !projectView || !library || !load || !run || !output) return false;
    const auto fail = [&](const char *step) {
        qWarning() << "Selected library inputs failed:" << step << library->property("message");
        return false;
    };
    const auto one = files.filePath(QStringLiteral("资料甲.pdf"));
    const auto two = files.filePath(QStringLiteral("资料乙.pdf"));
    const auto three = files.filePath(QStringLiteral("资料丙.pdf"));
    const auto moved = files.filePath(QStringLiteral("移走的资料丙.pdf"));
    for (const auto &path : {one, two, three}) {
        QPdfWriter pdf(path);
        QPainter painter(&pdf);
        if (!painter.isActive()) return fail("write Unicode PDF samples");
        painter.drawText(600, 800, QFileInfo(path).baseName());
    }
    const auto owner = controller.saveProject({}, "Selected inputs", {one, two, three}).value("id").toString();
    const auto first = controller.createLibrary("Selection A").value("id").toString();
    const auto second = controller.createLibrary("Selection B").value("id").toString();
    if (owner.isEmpty() || first.isEmpty() || second.isEmpty() ||
        !controller.addLibraryMembers(first, {one, two, three}, owner, {}).isEmpty() ||
        !controller.addLibraryMembers(second, {one}, owner, {}).isEmpty()) return fail("create overlapping libraries");
    auto window = engine.newQObject(root);
    auto view = engine.newQObject(library);
    const auto open = [&] {
        return invokeQml(engine.newQObject(projectView), "openLibraries", {QJSValue(""), QJSValue(""), QJSValue("")});
    };
    const auto click = [](QObject *control) {
        return control->property("enabled").toBool() && QMetaObject::invokeMethod(control, "clicked");
    };
    const auto pick = [&](const QString &asset) { return invokeQml(view, "selectMember", {asset, true}); };
    const auto memberId = [&](int index) {
        return view.property("selected").property("members").property(index).property("assetId").toString();
    };
    QVariantMap tool;
    for (const auto &entry : controller.tools())
        if (entry.toMap().value("id") == "pdf.merge") tool = entry.toMap();
    if (tool.isEmpty() || !invokeQml(window, "chooseTool", {engine.toScriptValue(tool)}) || !open())
        return fail("open the PDF merging tool and library");
    view.setProperty("selectedId", first);
    const auto firstAsset = memberId(0);
    const auto secondAsset = memberId(1);
    const auto thirdAsset = memberId(2);
    const auto tag = QStringLiteral("待合并");
    if (firstAsset.isEmpty() || secondAsset.isEmpty() || thirdAsset.isEmpty() ||
        !controller.changeMemberTags(first, {firstAsset, secondAsset, thirdAsset}, tag, true).isEmpty() ||
        !invokeQml(view, "refresh") || !pick(firstAsset) || !load->property("enabled").toBool())
        return fail("tag a subset and select a member");
    view.setProperty("selectedId", second);
    if (load->property("enabled").toBool()) return fail("clear selection even when the next library shares its asset");
    view.setProperty("selectedId", first);
    if (!pick(firstAsset)) return fail("select in the original library");
    view.setProperty("tagFilter", tag);
    if (load->property("enabled").toBool() || !pick(thirdAsset) || !pick(firstAsset))
        return fail("clear selection on a filter change then select a subset");
    const auto previousInputs = window.property("inputs").toVariant().toStringList();
    if (!QFile::rename(three, moved) || !click(load) || !library->property("visible").toBool() ||
        !library->property("message").toString().contains(three) ||
        window.property("inputs").toVariant().toStringList() != previousInputs)
        return fail("report a missing selected path without changing inputs");
    if (!pick(thirdAsset) ||
        !controller.relocateProjectInput(owner, three, QUrl::fromLocalFile(moved)).value("error").toString().isEmpty() ||
        !invokeQml(view, "refresh") || !click(load) ||
        !library->property("message").toString().contains(moved) ||
        window.property("inputs").toVariant().toStringList() != previousInputs)
        return fail("reject a selected reference pointing to a different location");
    if (!pick(thirdAsset) || !pick(firstAsset) || !click(load) || library->property("visible").toBool() ||
        window.property("inputs").toVariant().toStringList() != QStringList{one, moved} ||
        window.property("selected").property("id").toString() != "pdf.merge")
        return fail("load just selected PDFs in library order into the existing tool");
    output->setProperty("text", files.filePath("merge"));
    if (!waitForVerification([&] { return run->property("enabled").toBool(); }, 2000) ||
        !runTask(controller, [&] { return click(run); }, 20000)) {
        const auto job = controller.jobs().constLast().toMap();
        qWarning() << "Selected merge state:" << run->property("enabled") << root->property("selectedReady")
                   << root->property("inputCountValid") << controller.busy() << controller.status()
                   << job.value("title") << job.value("state") << job.value("message");
        return fail("run PDF merge with the selected inputs");
    }
    const auto finished = controller.jobs().constLast().toMap();
    const auto artifact = finished.value("outputs").toList().value(0).toMap().value("path").toString();
    QFile result(artifact);
    if (!result.open(QIODevice::ReadOnly) || result.read(5) != "%PDF-") return fail("read the merged PDF");
    result.close();
    if (!controller.addTaskResultsToLibrary(first, finished.value("taskId").toString(), {artifact}).isEmpty() || !open())
        return fail("include the real merge artifact in the library");
    view.setProperty("selectedId", first);
    const auto artifactId = memberId(3);
    if (artifactId.isEmpty() || !pick(firstAsset) || !pick(artifactId) ||
        !result.open(QIODevice::Append) || result.write("changed") != 7)
        return fail("modify a selected generated output");
    result.close();
    if (!click(load) || !library->property("visible").toBool() ||
        !library->property("message").toString().contains(artifact) ||
        !library->property("message").toString().contains(QStringLiteral("任务产物已变化")) ||
        window.property("inputs").toVariant().toStringList() != QStringList{one, moved} ||
        !invokeQml(view, "close") || !controller.removeLibrary(first).isEmpty() ||
        !controller.removeLibrary(second).isEmpty() || !controller.removeProject(owner).isEmpty())
        return fail("reject a changed artifact without loading the other selected member");
    qInfo("Selected library inputs passed: subset merge, scope resets, moved files, retargeted references and changed artifacts.");
    return true;
}

static bool verifyLibraryWorkflow(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    QTemporaryDir files;
    auto *projects = root->findChild<QObject *>("projectWorkbench");
    auto *library = root->findChild<QObject *>("libraryWorkbench");
    auto *preview = root->findChild<QObject *>("libraryFlowPreview");
    auto *run = preview ? preview->findChild<QObject *>("runLibraryWorkflow") : nullptr;
    auto *results = root->findChild<QObject *>("taskResults");
    auto *intake = root->findChild<QObject *>("libraryIntakePreview");
    auto *review = root->findChild<QObject *>("addLibraryTaskResults");
    auto *confirm = root->findChild<QObject *>("confirmLibraryIntake");
    if (!files.isValid() || !projects || !library || !preview || !run || !results || !intake || !review || !confirm)
        return false;
    const auto fail = [&](const char *step) {
        qWarning() << "Library workflow failed:" << step << preview->property("notice") << library->property("message");
        return false;
    };
    const auto image = files.filePath(QStringLiteral("入库照片.png"));
    const auto notes = files.filePath(QStringLiteral("资料笔记.txt"));
    const auto excluded = files.filePath(QStringLiteral("未选择.png"));
    const auto moved = files.filePath("moved.png");
    const auto destination = files.filePath("results");
    const auto plan = QUrl::fromLocalFile(files.filePath(QStringLiteral("图文分支.json")));
    QImage photo(24, 18, QImage::Format_RGB32);
    photo.fill(QColor("#7570aa"));
    QFile text(notes);
    if (!photo.save(image) || !photo.save(excluded) || !text.open(QIODevice::WriteOnly) ||
        text.write("entry\nentry\n") != 12) return fail("create input files");
    text.close();
    const QString graph = R"({
      "version":1,
      "nodes":[
        {"id":"pictures","kind":"filter","from":["input"],"extensions":["png"]},
        {"id":"convert","kind":"tool","from":["pictures"],"tool":"image.convert","mode":"each","params":{"format":"jpg"}},
        {"id":"notes","kind":"filter","from":["input"],"extensions":["txt"]},
        {"id":"clean","kind":"tool","from":["notes"],"tool":"text.clean","mode":"each","params":{}}
      ]
    })";
    const auto id = controller.createLibrary(QStringLiteral("工作流资料")).value("id").toString();
    if (id.isEmpty() || !controller.writeWorkflow(plan, graph) ||
        !controller.addLibraryMembers(id, {image, notes, excluded}, {}, {}).isEmpty() ||
        !invokeQml(engine.newQObject(projects), "openLibraries", {QJSValue(""), QJSValue(""), QJSValue("")}))
        return fail("save a graph and open its source library");
    auto view = engine.newQObject(library);
    auto previewView = engine.newQObject(preview);
    view.setProperty("selectedId", id);
    const auto members = [&] { return view.property("shownMembers").toVariant().toList(); };
    for (int i : {0, 1}) {
        const auto asset = members().value(i).toMap().value("assetId").toString();
        if (asset.isEmpty() || !invokeQml(view, "selectMember", {asset, true})) return fail("select input subset");
    }
    root->findChild<QObject *>("outputDirectory")->setProperty("text", destination);
    const auto jobsBefore = controller.jobs().size();
    const auto ready = [&] { return waitForVerification([&] { return preview->property("ready").toBool(); }); };
    const auto scope = view.property("selectedScope").callWithInstance(view);
    if (!invokeQml(view, "previewSavedWorkflow", {engine.toScriptValue(plan), scope}) ||
        !preview->property("visible").toBool() || !ready() || controller.jobs().size() != jobsBefore ||
        QFileInfo::exists(destination)) return fail("preview the saved graph without submitting or writing output");
    auto *summary = preview->findChild<QObject *>("workflowPreviewSummary");
    if (!summary || !summary->property("visible").toBool() ||
        previewView.property("summary").property("routed").toInt() != 2 ||
        previewView.property("summary").property("no_tool_route").toInt() != 0 ||
        previewView.property("summary").property("uncertain").toInt() != 0)
        return fail("show exact source counts above the node details");
    QHash<QString, QVariantMap> rows;
    for (const auto &item : previewView.property("rows").toVariant().toList())
        rows.insert(item.toMap().value("id").toString(), item.toMap());
    const auto pathsIn = [&](const QString &node, const QString &field) {
        auto paths = rows.value(node).value(field).toStringList();
        for (auto &path : paths) path = QDir::fromNativeSeparators(path);
        return paths;
    };
    if (rows.size() != 4 || rows.value("pictures").value("incoming").toInt() != 2 ||
        pathsIn("pictures", "files") != QStringList{image} || pathsIn("convert", "input_files") != QStringList{image} ||
        pathsIn("notes", "files") != QStringList{notes} || pathsIn("clean", "input_files") != QStringList{notes})
        return fail("verify node input ranges and file type branches");
    const auto click = [](QObject *control) {
        return control->property("enabled").toBool() && QMetaObject::invokeMethod(control, "clicked");
    };
    auto *remember = preview->findChild<QObject *>("rememberLibraryWorkflow");
    const auto filePath = plan.toLocalFile();
    const auto favoritePath = QDir::fromNativeSeparators(filePath);
    const auto other = controller.createLibrary(QStringLiteral("另一资料库")).value("id").toString();
    if (!remember || !click(remember) || !preview->property("remembered").toBool() || other.isEmpty() ||
        controller.libraryWorkflow(id, favoritePath).contains("error") ||
        !controller.libraryWorkflow(other, favoritePath).contains("error") ||
        controller.jobs().size() != jobsBefore || !invokeQml(previewView, "close"))
        return fail("remember the previewed file in its library only");
    const auto notesAsset = members().value(1).toMap().value("assetId").toString();
    auto *favoritesButton = library->findChild<QObject *>("openLibraryFavoriteWorkflows");
    auto *favoritesDialog = library->findChild<QObject *>("libraryFavoriteWorkflows");
    if (!invokeQml(view, "selectMember", {notesAsset, false}) || !favoritesButton || !favoritesDialog ||
        !click(favoritesButton) || !favoritesDialog->property("visible").toBool() ||
        !invokeQml(view, "openFavoriteWorkflow", {favoritePath}) || !ready() ||
        previewView.property("files").property("length").toInt() != 1 ||
        previewView.property("summary").property("routed").toInt() != 1 || controller.jobs().size() != jobsBefore)
        return fail("favorite and summary use current selection and do not submit");
    QFile changedPlan(filePath);
    if (!changedPlan.open(QIODevice::Append) || changedPlan.write(" ") != 1)
        return fail("modify the saved workflow after preview");
    changedPlan.close();
    if (!click(run) || preview->property("ready").toBool() ||
        !preview->property("notice").toString().contains(QStringLiteral("已变化")) ||
        controller.jobs().size() != jobsBefore || !invokeQml(previewView, "scan") || !ready())
        return fail("require a new preview when the saved file changes");
    const auto relocatedPath = QDir::fromNativeSeparators(files.filePath(QStringLiteral("转存 工作流.json")));
    const auto relocatedUrl = QUrl::fromLocalFile(relocatedPath);
    const auto wrongUrl = QUrl::fromLocalFile(files.filePath(QStringLiteral("另一工作流.json")));
    auto wrongGraph = graph;
    wrongGraph.replace(QStringLiteral("jpg"), QStringLiteral("png"));
    if (!controller.rememberLibraryWorkflow(other, plan).isEmpty() || !controller.writeWorkflow(wrongUrl, wrongGraph) ||
        !QFile::rename(filePath, relocatedPath) || !click(run) || preview->property("ready").toBool() ||
        !preview->property("notice").toString().contains(favoritePath) || controller.jobs().size() != jobsBefore ||
        !controller.libraryWorkflow(id, favoritePath).contains("error") || !invokeQml(previewView, "close") ||
        !click(favoritesButton)) return fail("missing favorite blocks execution");
    // Editing a per-library display label must also work for a missing file.
    auto *labelDialog = library->findChild<QObject *>("libraryFavoriteLabelEditor");
    auto *labelInput = library->findChild<QObject *>("libraryFavoriteLabelInput");
    auto *saveLabel = library->findChild<QObject *>("saveLibraryFavoriteLabel");
    const auto displayName = [&](const QString &path) {
        return view.property("favoriteDisplayName").callWithInstance(view, {path}).toString();
    };
    const auto rename = [&](const QString &path, const QString &value) {
        if (!labelDialog || !labelInput || !saveLabel || !invokeQml(view, "openFavoriteLabel", {path}) ||
            !labelDialog->property("visible").toBool() || !labelInput->setProperty("text", value)) return false;
        return click(saveLabel) && !labelDialog->property("visible").toBool();
    };
    const auto alias = QStringLiteral("学习资料整理");
    if (displayName(favoritePath) != QFileInfo(favoritePath).fileName() ||
        !rename(favoritePath, alias) || displayName(favoritePath) != alias ||
        QFileInfo::exists(filePath) || controller.jobs().size() != jobsBefore)
        return fail("edit a missing favorite label without moving or executing the file");
    const auto relocate = [&](const QString &libraryId, const QUrl &candidate) {
        const auto result = view.property("finishRelocateWorkflow").callWithInstance(view,
            {libraryId, favoritePath, engine.toScriptValue(candidate)});
        return !result.isError() && result.toBool();
    };
    if (relocate(other, relocatedUrl) || relocate(id, wrongUrl) ||
        !library->property("message").toString().contains(QStringLiteral("不一致")) ||
        !view.property("savedWorkflows").toVariant().toStringList().contains(favoritePath) ||
        controller.jobs().size() != jobsBefore || QFileInfo::exists(destination))
        return fail("reject a stale library or unrelated graph without altering the favorite or running it");
    if (!relocate(id, relocatedUrl) || controller.libraryWorkflow(id, relocatedPath).contains("error") ||
        !controller.libraryWorkflow(id, favoritePath).contains("error") ||
        !controller.forgetLibraryWorkflow(other, favoritePath).isEmpty() ||
        preview->property("visible").toBool() || controller.jobs().size() != jobsBefore || QFileInfo::exists(destination))
        return fail("repair in place, preserve another library and never preview or run implicitly");
    if (displayName(relocatedPath) != alias || !rename(relocatedPath, {}) ||
        displayName(relocatedPath) != QFileInfo(relocatedPath).fileName() || controller.jobs().size() != jobsBefore)
        return fail("preserve a label on relocation, then restore the new filename");
    if (!invokeQml(view, "selectMember", {notesAsset, true}) ||
        !invokeQml(view, "openFavoriteWorkflow", {relocatedPath}) || !ready())
        return fail("explicitly reopen relocated favorite with both selected members");
    if (!QFile::rename(image, moved) || !click(run)) return fail("move an input and attempt to run");
    if (preview->property("ready").toBool() || !preview->property("notice").toString().contains(image) ||
        controller.jobs().size() != jobsBefore) return fail("reject the stale selection before creating a task");
    if (!QFile::rename(moved, image) || !invokeQml(previewView, "scan") || !ready())
        return fail("preview after restoring the file");
    if (!runTask(controller, [&] { return click(run); }, 25000)) return fail("execute the previewed workflow");
    const int index = int(controller.jobs().size() - 1);
    const auto task = controller.jobs().constLast().toMap();
    auto resultView = engine.newQObject(results);
    if (!invokeQml(resultView, "showJob", {QJSValue(index), task.value("directory").toString()}))
        return fail("open task outputs");
    int picked = 0;
    for (const auto &item : controller.resultItems(index)) {
        const auto path = item.toMap().value("path").toString();
        const auto suffix = QFileInfo(path).suffix();
        if (suffix != "jpg" && suffix != "txt") continue;
        if (suffix == "jpg" && QImage(path).size() != photo.size()) return fail("read the converted image");
        if (suffix == "txt") {
            QFile clean(path);
            if (!clean.open(QIODevice::ReadOnly) || clean.readAll().trimmed() != "entry")
                return fail("read the cleaned text");
        }
        if (!invokeQml(resultView, "choose", {path, true})) return fail("select a produced artifact");
        ++picked;
    }
    if (picked != 2 || !invokeQml(resultView, "openLibrary")) return fail("send only generated outputs to the library");
    view.setProperty("selectedId", id);
    if (!click(review) || !waitForVerification([&] { return intake->property("ready").toBool(); }) ||
        !click(confirm) || members().size() != 5) return fail("confirm artifact intake");
    for (int i : {3, 4}) {
        const auto item = members().value(i).toMap();
        if (item.value("kind") != "artifact" || item.value("taskId") != task.value("taskId"))
            return fail("preserve workflow task provenance");
    }
    auto *palette = root->findChild<QObject *>("commandPalette");
    if (!palette || !invokeQml(view, "close") ||
        !controller.setLibraryWorkflowLabel(id, relocatedPath, alias).isEmpty())
        return fail("prepare named workflow command");
    auto paletteView = engine.newQObject(palette);
    const auto findFavorite = [&](const QString &query) {
        if (!invokeQml(paletteView, "show", {query})) return false;
        const auto match = paletteView.property("matches").property(0);
        if (match.property("kind").toString() != "workflowFavorite" || match.property("libraryId").toString() != id ||
            match.property("path").toString() != relocatedPath || !invokeQml(paletteView, "activate")) return false;
        return view.property("selectedId").toString() == id && favoritesDialog->property("visible").toBool() &&
            favoritesDialog->property("highlightedPath").toString() == relocatedPath &&
            !preview->property("visible").toBool() && controller.jobs().size() == jobsBefore + 1;
    };
    if (!findFavorite(alias) || !invokeQml(view, "close") ||
        !findFavorite(QFileInfo(relocatedPath).completeBaseName()))
        return fail("open the exact library favorite by alias or basename without previewing or starting a task");
    auto *comparison = library->findChild<QObject *>("libraryComparison");
    if (!comparison || !controller.addLibraryMembers(other, {image}, {}, {}).isEmpty())
        return fail("prepare real library comparison");
    auto comparisonView = engine.newQObject(comparison);
    if (!invokeQml(engine.newQObject(favoritesDialog), "close") ||
        !invokeQml(comparisonView, "open") ||
        !invokeQml(comparisonView, "reviewReferences", {other}) ||
        comparisonView.property("comparisonResult").property("intersection").toInt() != 1 ||
        comparisonView.property("samples").property("length").toInt() != 5 ||
        !invokeQml(comparisonView, "close") || controller.jobs().size() != jobsBefore + 1)
        return fail("view intersection and differences without submitting work");
    if (!invokeQml(view, "close") || !controller.removeLibrary(id).isEmpty() || !controller.removeLibrary(other).isEmpty())
        return fail("finish the library workflow fixture");
    qInfo("Library workflow passed: command palette, summary, labels, relocation, actual outputs, artifact intake and reference comparison.");
    return true;
}

static bool verifyDesktop(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    if (root->property("title").toString() != QStringLiteral("万象 · Omnora"))
        return false;
    const auto tools = controller.tools();
    if (!verifyToolCatalogueReload(controller, tools)) {
        qWarning("Tool catalogue refresh changed the list or lost a pending refresh.");
        return false;
    }
    const auto findTool = [&](const QString &id) {
        for (const auto &tool : tools) {
            const auto spec = tool.toMap();
            if (spec.value("id").toString() == id)
                return spec;
        }
        return QVariantMap{};
    };
    const auto converter = findTool(QStringLiteral("image.convert"));
    const auto compare = findTool(QStringLiteral("text.diff"));
    if (converter.isEmpty() || compare.isEmpty())
        return false;
    if (!verifyEngineRegistry() || !verifyEngineControls(engine, root, controller)) {
        qWarning("Engine controls or bundled engine verification failed.");
        return false;
    }

    auto window = engine.newQObject(root);
#ifdef Q_OS_WIN
    if (!window.property("immersiveFrame").toBool() || !verifyWindowFrame(*qobject_cast<QQuickWindow *>(root))) {
        qWarning("Immersive window frame verification failed.");
        return false;
    }
#endif
    if (!verifyToolNavigation(window, root, tools)) {
        qWarning("Tool navigation, search, or button theme verification failed.");
        return false;
    }
    if (!verifyCommandPalette(engine, root)) {
        qWarning("Command palette keyboard navigation verification failed.");
        return false;
    }
    if (!verifyStudio(engine, root, controller)) {
        qWarning("Studio preview or favorites verification failed.");
        return false;
    }
    if (!verifyLegacyProjectTrace() || !verifyReadingAndImageWorkbenches(engine, root, controller)) {
        qWarning("Image workbench or PDF reading, search and annotation export failed.");
        return false;
    }
    if (!verifyScanLibrary(engine, root, controller)) {
        qWarning("Scan library import, search page or isolated retry failed.");
        return false;
    }
    if (!verifyLibraries(engine, root, controller)) return false;
    if (!verifyLibraryFileIntake(engine, root, controller)) return false;
    if (!verifySelectedLibraryInputs(engine, root, controller)) return false;
    if (!verifyLibraryWorkflow(engine, root, controller)) return false;
    if (!verifyLibraryReferenceRepair(engine, root, controller)) return false;
    if (!verifyLibraryBatchRelocation(engine, root, controller)) return false;
    if (!verifyLibrarySearch(engine, root, controller)) return false;
    if (!verifyLibraryFileSearch(engine, root, controller)) return false;
    if (!verifyLibraryOrigins(engine, root, controller)) return false;
    if (!verifyExtensions(engine, root, controller)) return false;
    if (!verifyNativePlugins(engine, root, controller)) return false;
    if (!verifyImagePrivacy(engine, root, controller)) return false;
    const auto call = [&](const char *method, const QJSValueList &arguments = {}) {
        return invokeQml(window, method, arguments);
    };
    const auto imageTool = engine.toScriptValue(converter);
    if (!call("chooseTool", {imageTool}) ||
        !call("setParam", {QJSValue(QStringLiteral("format")), QJSValue(QStringLiteral("webp"))}) ||
        !call("chooseTool", {imageTool}) ||
        window.property("params").property("format").toString() != QStringLiteral("webp"))
        return false;

    window.setProperty("inputs", engine.toScriptValue(QVariantList{QStringLiteral("one.txt")}));
    if (!call("chooseTool", {engine.toScriptValue(compare)}) || !call("addStep") ||
        window.property("workflowReady").toBool() || !window.property("workflowExpanded").toBool())
        return false;

    window.setProperty("inputs", engine.toScriptValue(
        QVariantList{QStringLiteral("one.txt"), QStringLiteral("two.txt")}));
    const bool ready = window.property("workflowReady").toBool() &&
                       verifyWorkbench(engine, root, controller) && verifySubtitles(engine, root, controller) &&
                       verifyWorkerFailure(controller);
    if (!ready)
        return false;
    auto history = engine.newQObject(root->findChild<QObject *>("taskHistory"));
    const auto job = controller.jobs().constLast().toMap();
    auto diagnosticReview = engine.newQObject(root->findChild<QObject *>("taskDiagnosticReview"));
    const bool historyWorks = invokeQml(history, "showTask", {QJSValue(job.value("taskId").toString()),
                                                              QJSValue(job.value("title").toString())}) &&
                              history.property("records").property("length").toInt() == 3 &&
                              history.property("canExportDiagnostic").toBool() && invokeQml(history, "showDiagnostic") &&
                              history.property("diagnosticText").toString().contains("file_not_found") &&
                              diagnosticReview.property("visible").toBool() && invokeQml(diagnosticReview, "close") &&
                              invokeQml(history, "close");
    if (!historyWorks || !verifyAutomation(engine, root, controller) || !verifyAutomationBacklog()) {
        qWarning("Task history or file automation verification failed.");
        return false;
    }
    if (!verifyFlowApproval(engine, root, controller)) {
        qWarning("Desktop workflow approval verification failed.");
        return false;
    }
    qInfo("Desktop checks passed: task history, workflow editor, folder and interval triggers.");
    return true;
}

int main(int argc, char **argv)
{
    QApplication app(argc, argv);
    // Keep the existing QSettings location for preferences and history migration.
    app.setOrganizationName("FormaBox");
    app.setApplicationName("FormaBox");
    app.setApplicationDisplayName(QStringLiteral("万象 · Omnora"));
    app.setApplicationVersion(QStringLiteral(OMNORA_VERSION));
    app.setWindowIcon(QIcon(QStringLiteral(":/branding/formabox.png")));
#ifdef Q_OS_WIN
    auto font = app.font();
    for (const auto &family : {QStringLiteral("Microsoft YaHei UI"), QStringLiteral("Microsoft YaHei"), QStringLiteral("Segoe UI")}) {
        if (QFontDatabase::hasFamily(family)) {
            font.setFamily(family);
            break;
        }
    }
    app.setFont(font);
#endif
    QQuickStyle::setStyle("Fusion");

    auto arguments = app.arguments();
    const bool verifyImport = arguments.removeAll("--verify-send-to") > 0;
    const bool verifyQuick = arguments.removeAll("--verify-quick") > 0;
    const bool verifyPresets = arguments.removeAll("--verify-presets") > 0;
    const auto sendTo = arguments.indexOf("--send-to");
    const auto options = sendTo < 0 ? arguments : arguments.first(sendTo);
    const bool verifyInstall = options.contains("--verify-install");
    const bool verifyRuntime = options.contains("--verify-runtime");
    const bool verifyNativeMode = options.contains("--verify-native-plugins");
    const bool verifyImagePrivacyMode = options.contains("--verify-image-privacy");
    const bool verifyUiMode = options.contains("--verify-ui");
    const bool verifyLibraryWorkflowMode = options.contains("--verify-library-workflow");
    const bool verifyTaskQueue = options.contains("--verify-queue");
    const bool verifyTray = options.contains("--verify-tray");
#ifdef Q_OS_WIN
    const bool verifyReadingSoak = options.contains("--verify-pdf-soak");
#else
    const bool verifyReadingSoak = false;
#endif
    const bool showPresets = options.contains("--quick-presets");
    const bool verify = verifyQuick || verifyPresets || verifyImport || verifyInstall || verifyRuntime ||
                        verifyNativeMode || verifyImagePrivacyMode || verifyUiMode || verifyLibraryWorkflowMode ||
                        verifyTaskQueue || verifyReadingSoak || verifyTray;
    const QString quickTool = options.contains("--quick-office") ? "doc.pdf" :
                              options.contains("--quick-photo") ? "image.compress" :
                              options.contains("--quick-pdf") ? "pdf.merge" :
                              options.contains("--quick-webp") ? "image.convert" : "";
    QVariantList launchedFiles;
    if (sendTo >= 0) {
        for (const auto &path : arguments.sliced(sendTo + 1)) {
            const QFileInfo file(path);
            if (file.isAbsolute() && (file.isFile() || file.isDir()) && !file.isSymLink() &&
                !launchedFiles.contains(file.absoluteFilePath()))
                launchedFiles.append(file.absoluteFilePath());
        }
    }
    std::unique_ptr<QTemporaryDir> verificationSettings;
    if (verify) {
        verificationSettings = std::make_unique<QTemporaryDir>();
        if (!verificationSettings->isValid())
            return 2;
        QSettings::setDefaultFormat(QSettings::IniFormat);
        QSettings::setPath(QSettings::IniFormat, QSettings::UserScope, verificationSettings->path());
        if (verifyRuntime &&
            (!verifyTaskStorage(verificationSettings->filePath("storage-check")) ||
             !verifyTaskEventMigration(verificationSettings->filePath("storage-v1")) ||
             !verifyTaskArtifacts(verificationSettings->filePath("storage-v2")) ||
             !verifyCommittedRecovery(verificationSettings->filePath("commit-recovery")))) {
            qWarning("Task storage migration, recovery, artifact records, or password protection failed.");
            return 3;
        }
#ifdef Q_OS_WIN
        if (verifyRuntime && !verifyWorkerProcessTrees()) {
            qWarning("Windows worker process-tree cleanup failed.");
            return 6;
        }
#endif
    }
    const auto localData = QStandardPaths::writableLocation(QStandardPaths::GenericDataLocation);
    const auto taskDirectory = verify ? verificationSettings->filePath("history") :
                               localData.isEmpty() ? QString{} : QDir(localData).filePath("Omnora");
    Controller controller(taskDirectory);
#ifdef Q_OS_WIN
    PowerResumeFilter powerResume([&] { controller.resetFlowObservations(); });
#endif
    QQmlApplicationEngine engine;
    QMenu trayMenu;
    QSystemTrayIcon tray(app.windowIcon());
    tray.setToolTip(QStringLiteral("万象 · 自动触发规则正在后台运行"));
    tray.setContextMenu(&trayMenu);
    engine.rootContext()->setContextProperty("trayAvailable", (!verify || verifyTray) && QSystemTrayIcon::isSystemTrayAvailable());
    engine.rootContext()->setContextProperty("backend", &controller);
    engine.rootContext()->setContextProperty("launchFiles", launchedFiles);
    engine.rootContext()->setContextProperty("desktopFontFamily", app.font().family());
#ifdef Q_OS_WIN
    engine.rootContext()->setContextProperty("windowsFrameSupported", true);
    BOOL animateClientArea = TRUE;
    SystemParametersInfoW(SPI_GETCLIENTAREAANIMATION, 0, &animateClientArea, 0);
    engine.rootContext()->setContextProperty("systemReducesMotion", !animateClientArea);
#else
    engine.rootContext()->setContextProperty("windowsFrameSupported", false);
    engine.rootContext()->setContextProperty("systemReducesMotion", false);
#endif
    QObject::connect(&engine, &QQmlApplicationEngine::objectCreationFailed,
                     &app, [] { QCoreApplication::exit(1); }, Qt::QueuedConnection);
    engine.loadFromModule("Omnora", "Main");
    if (!engine.rootObjects().isEmpty()) {
        auto *window = qobject_cast<QQuickWindow *>(engine.rootObjects().constFirst());
        const auto restoreWindow = [window, &tray] {
            tray.hide();
            if (window->windowState() == Qt::WindowMinimized) window->showNormal();
            else window->show();
            window->raise();
            window->requestActivate();
        };
        trayMenu.addAction(QStringLiteral("打开万象"), window, restoreWindow);
        trayMenu.addAction(QStringLiteral("退出万象"), window, [window, &tray, &controller, restoreWindow] {
            if (controller.busy() || controller.inspecting()) {
                restoreWindow();
                window->setProperty("workflowNotice", QStringLiteral("请先取消或等待当前任务结束再退出"));
                return;
            }
            window->setProperty("closingFromTray", true);
            if (window->close()) QCoreApplication::quit();
            else restoreWindow();
            window->setProperty("closingFromTray", false);
        });
        QObject::connect(&tray, &QSystemTrayIcon::activated, window, [restoreWindow](QSystemTrayIcon::ActivationReason reason) {
            if (reason == QSystemTrayIcon::Trigger || reason == QSystemTrayIcon::DoubleClick) restoreWindow();
        });
        QObject::connect(window, &QWindow::visibleChanged, &tray, [window, &tray, &controller](bool visible) {
            if (!visible && !window->property("closingFromTray").toBool() && controller.keepInTray() &&
                controller.flowRule().value("writable").toBool() && QSystemTrayIcon::isSystemTrayAvailable())
                tray.show();
            else tray.hide();
        });
#ifdef Q_OS_WIN
        window->setProperty("immersiveFrame", installWindowFrame(*window));
#endif
        if (!verifyInstall)
            window->show();
        if (showPresets && !launchedFiles.isEmpty())
            QTimer::singleShot(0, window, [window] { QMetaObject::invokeMethod(window, "openPresets"); });
    }

    if (!quickTool.isEmpty() || verifyQuick) {
        bool submitted = false;
        const auto submit = [&] {
            if (submitted || controller.tools().isEmpty() || engine.rootObjects().isEmpty()) return;
            submitted = true;
            const QStringList formats = quickTool == "pdf.merge" ? QStringList{"pdf"} : quickTool == "doc.pdf"
                ? QStringList{"doc", "docx", "odt", "rtf", "xls", "xlsx", "ppt", "pptx"}
                : QStringList{"png", "jpg", "jpeg", "webp", "bmp", "tif", "tiff", "avif"};
            const auto suffixes = controller.inputSuffixes(launchedFiles);
            if (quickTool.isEmpty() || suffixes.isEmpty() || (quickTool == "pdf.merge" && suffixes.size() < 2) ||
                std::any_of(suffixes.cbegin(), suffixes.cend(), [&](const QString &suffix) { return !formats.contains(suffix); })) {
                if (verifyQuick) app.exit(3);
                else engine.rootObjects().constFirst()->setProperty("workflowNotice", QStringLiteral("所选文件与右键快捷操作不匹配"));
                return;
            }
            const auto destination = verifyQuick ? verificationSettings->filePath("quick-output") : controller.outputDefault();
            const QVariantMap params = quickTool == "image.compress"
                ? QVariantMap{{"format", "jpg"}, {"target_kib", "100"}} : quickTool == "image.convert"
                ? QVariantMap{{"format", "webp"}} : QVariantMap{};
            controller.submit(quickTool, launchedFiles, params, destination);
        };
        QObject::connect(&controller, &Controller::toolsChanged, &app, [&app, submit] {
            QTimer::singleShot(0, &app, submit);
        });
        if (verifyQuick) {
            QObject::connect(&controller, &Controller::jobsChanged, &app, [&] {
                if (controller.busy() || controller.jobs().isEmpty()) return;
                const auto job = controller.jobs().constLast().toMap();
                const auto outputs = job.value("outputs").toList();
                const auto count = quickTool == "pdf.merge" ? 1 : launchedFiles.size();
                if (job.value("state").toString() != QStringLiteral("完成") || outputs.size() != count) {
                    app.exit(4);
                    return;
                }
                const bool passed = std::all_of(outputs.cbegin(), outputs.cend(), [&](const QVariant &value) {
                    const QFileInfo file(value.toMap().value("path").toString());
                    return file.isFile() && (quickTool == "doc.pdf" || quickTool == "pdf.merge" ? file.suffix() == "pdf" :
                                             quickTool == "image.convert" ? file.suffix() == "webp" :
                                             file.suffix() == "jpg" && file.size() <= 100*1024);
                });
                app.exit(passed ? 0 : 5);
            });
            QTimer::singleShot(45'000, &app, [&] { app.exit(2); });
        }
        return app.exec();
    }

    bool verificationStarted = false;
    if (verify) {
        const auto exitWhenReady = [&] {
            if (verificationStarted || engine.rootObjects().isEmpty() || controller.tools().isEmpty())
                return;
            verificationStarted = true;
            if (verifyInstall) {
                app.exit(controller.historyWarning().isEmpty() ? 0 : 3);
                return;
            }
            auto *root = engine.rootObjects().constFirst();
            if (verifyLibraryWorkflowMode) {
                app.exit(verifyLibraryWorkflow(engine, root, controller) ? 0 : 14);
                return;
            }
            if (verifyUiMode) {
                app.exit(verifyWorkspaceUi(engine, root, controller) ? 0 : 13);
                return;
            }
            if (verifyImagePrivacyMode) {
                app.exit(verifyImagePrivacy(engine, root, controller) ? 0 : 12);
                return;
            }
            if (verifyNativeMode) {
                if (qEnvironmentVariableIsEmpty("FORMABOX_VERIFY_NATIVE_FIXTURES")) {
                    qWarning("Signed fixture directory is required for --verify-native-plugins.");
                    app.exit(11);
                } else {
                    app.exit(verifyNativePlugins(engine, root, controller) ? 0 : 11);
                }
                return;
            }
            if (verifyTray) {
                auto *window = qobject_cast<QQuickWindow *>(root);
                if (!QSystemTrayIcon::isSystemTrayAvailable() || !window) {
                    qWarning("No Windows notification area in the current session.");
                    app.exit(10);
                    return;
                }
                controller.setKeepInTray(true);
                window->close();
                const bool hidden = waitForVerification([&] { return !window->isVisible() && tray.isVisible(); });
                trayMenu.actions().first()->trigger();
                const bool restored = window->isVisible() && !tray.isVisible();
                if (hidden && restored) qInfo("System tray checks passed: close to tray and restore main window.");
                app.exit(hidden && restored ? 0 : 10);
                return;
            }
#ifdef Q_OS_WIN
            if (verifyReadingSoak) {
                app.exit(verifyPdfSoak(engine, root, controller) ? 0 : 9);
                return;
            }
#endif
            if (verifyTaskQueue) {
                app.exit(verifyQueue(controller) ? 0 : 7);
                return;
            }
            if (verifyPresets) {
                auto *manager = root->findChild<QObject *>("presetManager");
                const bool ready = showPresets && !launchedFiles.isEmpty() && manager && manager->property("visible").toBool() &&
                    engine.newQObject(root).property("inputs").toVariant().toList() == launchedFiles;
                app.exit(ready ? 0 : 8);
                return;
            }
            const bool checkImport = verifyImport || sendTo >= 0;
            const bool launchPassed = !checkImport ||
                (sendTo >= 0 && !launchedFiles.isEmpty() &&
                 (!verifyImport || launchedFiles.size() == 2) &&
                 launchedFiles.size() == arguments.size() - sendTo - 1 &&
                 engine.newQObject(root).property("inputs").toVariant().toList() == launchedFiles);
            if (!launchPassed)
                qWarning("Send To file import verification failed.");
            const bool passed = launchPassed && verifyDesktop(engine, root, controller);
            if (!passed)
                qWarning("Desktop regression checks failed.");
            app.exit(passed ? 0 : 3);
        };
        // Give the header and its native hit targets a layout pass before testing.
        const auto scheduleVerification = [&app, exitWhenReady] { QTimer::singleShot(100, &app, exitWhenReady); };
        QObject::connect(&controller, &Controller::toolsChanged, &app, scheduleVerification);
        scheduleVerification();
        QTimer::singleShot(45'000, &app, [&] {
            if (!verificationStarted)
                app.exit(2);
        });
    }
    return app.exec();
}
