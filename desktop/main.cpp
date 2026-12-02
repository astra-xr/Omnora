#include <QDebug>
#include <QDateTime>
#include <QDir>
#include <QEventLoop>
#include <QFile>
#include <QFileInfo>
#include <QApplication>
#include <QIcon>
#include <QImage>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJSValue>
#include <QMouseEvent>
#include <QMenu>
#include <QPainter>
#include <QPdfWriter>
#include <QQmlApplicationEngine>
#include <QQmlContext>
#include <QQuickItem>
#include <QQuickStyle>
#include <QQuickWindow>
#include <QSet>
#include <QSettings>
#include <QStandardPaths>
#include <QSystemTrayIcon>
#include <QSqlQuery>
#include <QTimer>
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

static bool runTask(Controller &controller, const std::function<bool()> &start)
{
    const auto count = controller.jobs().size();
    QEventLoop wait;
    QObject::connect(&controller, &Controller::jobsChanged, &wait, [&] {
        if (!controller.busy()) wait.quit();
    });
    QTimer::singleShot(8000, &wait, &QEventLoop::quit);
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
    return runTask(controller, [&] { return invokeQml(rename, "submitPreview"); }) &&
           lastOutput(controller, "new-08.jpg").isFile() && lastOutput(controller, "new-09.png").isFile() &&
           QFileInfo(source).isFile() && QFileInfo(path).isFile();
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

static bool verifyEngineControls(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    const auto *button = root->findChild<QObject *>("engineSettingsButton");
    auto *settings = root->findChild<QObject *>("engineSettings");
    if (!button || button->property("visible").toBool() == controller.hasBundledEngines())
        return false;
    if (!controller.hasBundledEngines()) {
        const auto dialog = engine.newQObject(settings);
        return invokeQml(dialog, "open") && dialog.property("engines").property("length").toInt() == 4 &&
               invokeQml(dialog, "close");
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
    return true;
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
        featured.size() != 12 || featured.first() != "doc.pdf" ||
        QSet<QString>(featured.cbegin(), featured.cend()).size() != featured.size())
        return false;

    if (!showCategory(QStringLiteral("文档与数据")) || !visibleIds().contains("data.json") ||
        !showCategory(QStringLiteral("文件与隐私")) || !visibleIds().contains("file.rename") ||
        !visibleIds().contains("privacy.encrypt") || !showCategory(QStringLiteral("音频")) ||
        !visibleIds().contains("audio.convert") || visibleIds().contains("pdf.ocr"))
        return false;

    search->setProperty("text", " PDF.OCR ");
    if (visibleIds() != QStringList{"pdf.ocr", "pdf.ocr_layout"} || !showCategory(QStringLiteral("全部工具")) ||
        !search->property("text").toString().isEmpty() || visibleIds().size() != tools.size())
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
    const auto saved = controller.saveProject({}, QStringLiteral("项目样本"), {png});
    const auto projectId = saved.value("id").toString();
    if (!saved.value("error").toString().isEmpty() || !controller.activateProject(projectId) ||
        !runTask(controller, [&] {
            controller.submit("file.hash", {png}, {}, files.filePath("project-out"));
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
    const auto hashed = lastOutput(controller, "hashes.json").absoluteFilePath();
    auto projectView = engine.newQObject(projectObject);
    if (project.value("inputs").toStringList() != QStringList{QDir::fromNativeSeparators(png)} ||
        outputs.size() != 1 || outputs.constFirst().toMap().value("path").toString() != hashed ||
        !invokeQml(projectView, "show", {engine.toScriptValue(QVariantList{png})}) ||
        projectView.property("selectedId").toString() != projectId ||
        !invokeQml(projectView, "close"))
        return false;
    return controller.removeProject(projectId).isEmpty() && controller.activeProject().isEmpty() &&
           QFileInfo::exists(hashed) && contents(png) == initialPng;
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
    controller.submit("image.convert", {fixture.filePath("missing.png")}, {}, fixture.filePath("out"));
    if (controller.busy())
        wait.exec();
    if (controller.busy() || controller.jobs().size() != count + 1)
        return false;
    const auto job = controller.jobs().constLast().toMap();
    return job.value("state") == QStringLiteral("失败") && job.value("errorCode") == "file_not_found" &&
           job.value("canRetry").toBool() && !QFileInfo(fixture.filePath("out")).exists();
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
    const QString password = "test-only-password-do-not-store-3bb93f";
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
    if (!files.isValid() || !taskResults || !studioPreview || !pdfReader)
        return false;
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
    root->findChild<QObject *>("outputDirectory")->setProperty("text", output);
    if (!runTask(controller, [&] {
        controller.submit("pdf.scan_library", {good, bad}, {}, output);
        return true;
    }))
        return false;

    const int job = controller.jobs().size() - 1;
    const auto items = controller.resultItems(job);
    if (items.size() != 3 || !items[0].toMap().value("scanIndex").toBool() ||
        items[1].toMap().value("scanFailures").toList().size() != 1)
        return false;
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
        return false;
    const auto match = studio.property("rows").property(0);
    if (match.property("page").toInt() != 2 ||
        !invokeQml(studio, "openIndexedPage", {match}) ||
        !waitUntil([&] { return !controller.inspecting() && reader.property("currentPage").toInt() == 1 &&
                              reader.property("sizes").property("length").toInt() == 2; }) ||
        !invokeQml(reader, "leave") ||
        !waitUntil([&] { return !controller.inspecting() && !pdfReader->property("visible").toBool(); }))
        return false;

    if (!QFile::remove(bad) || !QFile::copy(good, bad) || !showResults() ||
        !invokeQml(results, "reviewRetry", {engine.toScriptValue(items[1])}) ||
        !runTask(controller, [&] { return invokeQml(results, "submitRetry"); }))
        return false;
    const auto retried = controller.resultItems(controller.jobs().size() - 1);
    return retried.size() == 4 && retried[0].toMap().value("scanIndex").toBool() &&
        retried[1].toMap().value("scanSucceeded").toInt() == 2 &&
        retried[1].toMap().value("scanFailures").toList().isEmpty();
}

static bool waitForVerification(const std::function<bool()> &condition, int timeout = 10000)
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
    if (after.value("taskId") != id || after.value("state") != QStringLiteral("完成") ||
        !lastOutput(controller, "hash/0001/files/hashes.json").isFile() || !controller.hasFlowReport(id)) {
        qWarning() << "Approval fixture did not produce its report:" << after.value("state") << after.value("message");
        return false;
    }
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
    if (!verifyReadingAndImageWorkbenches(engine, root, controller)) {
        qWarning("Image workbench or PDF reading, search and annotation export failed.");
        return false;
    }
    if (!verifyScanLibrary(engine, root, controller)) {
        qWarning("Scan library import, search page or isolated retry failed.");
        return false;
    }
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
    const bool historyWorks = invokeQml(history, "showTask", {QJSValue(job.value("taskId").toString()),
                                                              QJSValue(job.value("title").toString())}) &&
                              history.property("records").property("length").toInt() == 3 && invokeQml(history, "close");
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
    QQuickStyle::setStyle("Fusion");

    auto arguments = app.arguments();
    const bool verifyImport = arguments.removeAll("--verify-send-to") > 0;
    const bool verifyQuick = arguments.removeAll("--verify-quick") > 0;
    const bool verifyPresets = arguments.removeAll("--verify-presets") > 0;
    const auto sendTo = arguments.indexOf("--send-to");
    const auto options = sendTo < 0 ? arguments : arguments.first(sendTo);
    const bool verifyInstall = options.contains("--verify-install");
    const bool verifyRuntime = options.contains("--verify-runtime");
    const bool verifyTaskQueue = options.contains("--verify-queue");
    const bool verifyTray = options.contains("--verify-tray");
#ifdef Q_OS_WIN
    const bool verifyReadingSoak = options.contains("--verify-pdf-soak");
#else
    const bool verifyReadingSoak = false;
#endif
    const bool showPresets = options.contains("--quick-presets");
    const bool verify = verifyQuick || verifyPresets || verifyImport || verifyInstall || verifyRuntime ||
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
#ifdef Q_OS_WIN
    engine.rootContext()->setContextProperty("windowsFrameSupported", true);
#else
    engine.rootContext()->setContextProperty("windowsFrameSupported", false);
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
