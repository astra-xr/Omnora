#include <QDebug>
#include <QClipboard>
#include <QDateTime>
#include <QDir>
#include <QEventLoop>
#include <QElapsedTimer>
#include <QFile>
#include <QFileInfo>
#include <QFont>
#include <QFontDatabase>
#include <QApplication>
#include <QIcon>
#include <QImage>
#include <QInputMethodEvent>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJSValue>
#include <QDragEnterEvent>
#include <QMimeData>
#include <QMouseEvent>
#include <QMenu>
#include <QPageLayout>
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
#include "desktopselftest.h"
#include "desktopselftest_helpers.h"
#include "selftestclipboard.h"
#ifdef Q_OS_WIN
#include "powerresumefilter_win.h"
#include "windowframe_win.h"
#include <psapi.h>
#endif

namespace SelfTest {
bool invokeQml(QJSValue object, const char *method, const QJSValueList &arguments)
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

bool runTask(Controller &controller, const std::function<bool()> &start, int timeout)
{
    const auto count = controller.jobs().size();
    if (!start())
        return false;
    // Read-only admission precedes job insertion. Do not mistake its first
    // idle event-loop turn for the end of the real user operation.
    if (!waitForVerification([&] { return controller.jobs().size() > count && !controller.busy(); }, timeout))
        return false;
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

    const QVariantList originalQueue{source};
    window.setProperty("inputs", engine.toScriptValue(originalQueue));
    auto results = engine.newQObject(root->findChild<QObject *>("taskResults"));
    auto *replace = root->findChild<QObject *>("replaceWithResultInputs");
    if (!replace || !invokeQml(results, "showJob", {QJSValue(int(jobIndex)), QJSValue(job.value("directory").toString())}) ||
        !invokeQml(results, "choose", {QJSValue(path), QJSValue(true)}) || !invokeQml(results, "useSelected") ||
        window.property("inputs").toVariant().toList() != originalQueue || !replace->property("enabled").toBool() ||
        !QMetaObject::invokeMethod(replace, "clicked") || window.property("page").toString() != "catalog" ||
        window.property("inputs").toVariant().toList() != QVariantList{path}) {
        qWarning("Explicit reuse of the verified task result failed or changed inputs before confirmation.");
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
        // Packaged previews stage the selected file and start a new AppContainer.
        QTimer::singleShot(30000, &wait, &QEventLoop::quit);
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
    if (!runTask(controller, [&] { return invokeQml(window, "runPreset", {photo}); }, 12000))
        return false;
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
    const auto rootObject = engine.newQObject(root);
    // These are Qt preedit events, not a claim about a particular OS input
    // method. Candidate navigation must not open another tool behind it.
    const auto preedit = [](QQuickItem *edit, const QString &text) {
        QInputMethodEvent event(text, {});
        QCoreApplication::sendEvent(edit, &event);
        return edit->property("inputMethodComposing").toBool() == !text.isEmpty();
    };
    for (const auto &[section, field] : {qMakePair(QStringLiteral("常用"), "homeToolSearch"),
                                         qMakePair(QStringLiteral("全部工具"), "toolSearch")}) {
        auto *edit = root->findChild<QQuickItem *>(field);
        if (!invokeQml(rootObject, "showCategory", {section}) || !edit || !edit->isVisible())
            return false;
        edit->forceActiveFocus();
        for (const auto key : {Qt::Key_Down, Qt::Key_Return}) {
            if (!preedit(edit, QStringLiteral("wen"))) return false;
            sendKey(key);
            if (palette->property("visible").toBool() || !preedit(edit, {})) return false;
        }
        // The same key, outside composition, is still a real entry point.
        sendKey(Qt::Key_Down);
        if (!waitForVerification([&] { return palette->property("opened").toBool(); }, 1800) ||
            !invokeQml(panel, "close") || !waitForVerification([&] { return !palette->property("visible").toBool(); }, 1800))
            return false;
    }
    if (!invokeQml(panel, "show", {QJSValue("")}))
        return false;
    QEventLoop opening;
    QObject::connect(palette, SIGNAL(opened()), &opening, SLOT(quit()));
    QTimer::singleShot(1500, &opening, &QEventLoop::quit);
    if (!palette->property("opened").toBool())
        opening.exec();
    auto *results = palette->findChild<QObject *>("commandResults");
    if (!palette->property("opened").toBool() || !results || results->property("count").toInt() < 2)
        return false;
    auto *input = palette->findChild<QQuickItem *>("commandInput");
    if (!input || !input->hasActiveFocus()) return false;
    for (const auto key : {Qt::Key_Down, Qt::Key_Return}) {
        if (!preedit(input, QStringLiteral("pin"))) return false;
        sendKey(key);
        if (results->property("currentIndex").toInt() != 0 || !palette->property("visible").toBool() ||
            !preedit(input, {})) return false;
    }
    QInputMethodEvent commit;
    commit.setCommitString(QStringLiteral("pdf.ocr"));
    QCoreApplication::sendEvent(input, &commit);
    if (input->property("text").toString() != "pdf.ocr" || results->property("count").toInt() != 2)
        return false;
    sendKey(Qt::Key_Down);
    if (results->property("currentIndex").toInt() != 1)
        return false;
    sendKey(Qt::Key_Return);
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
    if (spec.isEmpty() || !invokeQml(window, "showCategory", {QJSValue(QStringLiteral("收藏"))}) ||
        !controller.setFavorites({"image.id_photo", "folder.batch"}) ||
        window.property("visibleTools").property("length").toInt() != 2 ||
        !controller.setFavorites({})) {
        qWarning() << "Studio test favourites:" << spec.isEmpty()
                   << window.property("visibleTools").property("length").toInt()
                   << window.property("page").toString();
        return false;
    }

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
        QTimer::singleShot(12000, &loop, &QEventLoop::quit);
        if (!start()) return false;
        loop.exec();
        if (!error.isEmpty()) qWarning().noquote() << error;
        if (error.isEmpty() && !result.contains(field)) qWarning() << "Studio preview timed out:" << field << result.keys();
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

// Six real PDF pages. The preface uses i/ii and both chapters restart at 1.
static QByteArray pageLabelFixture(bool malformed)
{
    QList<QByteArray> objects{
        "<< /Type /Catalog /Pages 2 0 R /PageLabels << /Nums [0 << /S /r >> "
        "2 << /S /D >> 4 << /S /D >>] >> >>",
        "<< /Type /Pages /Count 6 /Kids [3 0 R 4 0 R 5 0 R 6 0 R 7 0 R 8 0 R] >>"};
    if (malformed)
        objects.first().replace("/S /r", "/S /Q");
    for (int i = 0; i < 6; ++i)
        objects.append("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 250 400] /Resources << >> >>");
    QByteArray pdf("%PDF-1.5\n"), xref("xref\n0 9\n0000000000 65535 f \n");
    int number = 1;
    for (const auto &body : objects) {
        xref += QByteArray::number(pdf.size()).rightJustified(10, '0') + " 00000 n \n";
        pdf += QByteArray::number(number++) + " 0 obj\n" + body + "\nendobj\n";
    }
    return pdf + xref + "trailer\n<< /Size 9 /Root 1 0 R >>\nstartxref\n"
         + QByteArray::number(pdf.size()) + "\n%%EOF\n";
}

bool verifyReadingAndImageWorkbenches(QQmlApplicationEngine &engine, QObject *root,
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
        if (!writer.newPage())
            return false;
        painter.drawText(800, 600, "Third page");
        for (int page = 3; page < 32; ++page) {
            if (!writer.newPage())
                return false;
            if (page < 31)
                painter.drawText(800, 600, QStringLiteral("Additional page %1").arg(page + 1));
        }
    }
    const auto contents = [](const QString &path) {
        QFile file(path);
        return file.open(QIODevice::ReadOnly) ? file.readAll() : QByteArray{};
    };
    const auto initialPng = contents(png);
    const auto initialPdf = contents(pdf);
    const auto waitUntil = [](const std::function<bool()> &ready, int timeout = 30000) {
        if (ready())
            return true;
        QEventLoop loop;
        QTimer check;
        QObject::connect(&check, &QTimer::timeout, &loop, [&] { if (ready()) loop.quit(); });
        check.start(25);
        // A new document needs both an isolated metadata read and a page render.
        QTimer::singleShot(timeout, &loop, &QEventLoop::quit);
        loop.exec();
        return ready();
    };
    auto window = engine.newQObject(root);
    auto editor = engine.newQObject(imageDialog);
    auto reader = engine.newQObject(readerDialog);
    root->findChild<QObject *>("outputDirectory")->setProperty("text", files.filePath("exports"));
    window.setProperty("inputs", engine.toScriptValue(QVariantList{png}));
    if (!invokeQml(window, "openImageWorkbench") ||
        !waitUntil([&] { return editor.property("currentPreview").toBool(); }, 8000))
        return false;
    editor.setProperty("rotation", 90);
    if (!invokeQml(editor, "change") || editor.property("currentPreview").toBool() ||
        !waitUntil([&] { return editor.property("currentPreview").toBool(); }, 8000))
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
            if ((action == "pages" || action == "open") && reason.isEmpty() && firstRendered.isEmpty())
                firstRendered = result.value("pages").toList();
        });
    // Inject a late reply before the real worker's first event. Old
    // failures or duplicates must not complete this request or show an error.
    const bool opened = invokeQml(window, "openPdfReader");
    const auto pending = reader.property("pendingRequest").property("id").toString();
    const bool staleIgnored = opened && !pending.isEmpty() &&
        QMetaObject::invokeMethod(&controller, "pdfReaderReady", Qt::DirectConnection,
            QString("open"), QVariantMap{}, QString("stale reader error"), QString("obsolete-id")) &&
        reader.property("pendingRequest").property("id").toString() == pending &&
        reader.property("action").toString() == "open" && reader.property("message").toString().isEmpty();
    if (staleIgnored)
        qInfo("PDF reader ignored a stale reply without completing the current document request.");
    else
        qWarning("PDF reader accepted a stale reply while a different document request was pending.");
    const bool firstPageReady = staleIgnored && waitUntil([&] {
        const auto imageFile = reader.property("images").property(0).toVariant().toUrl().toLocalFile();
        return !controller.inspecting() && QFileInfo(imageFile).isFile();
    });
    QObject::disconnect(observeFirstPage);
    if (!firstPageReady || firstRendered.size() != 1 ||
        firstRendered.constFirst().toMap().value("page").toInt() != 0)
        return false;
    int rejected = 0;
    const auto observeRejected = QObject::connect(&controller, &Controller::pdfReaderReady, &controller,
        [&](const QString &action, const QVariantMap &result, const QString &reason, const QString &id) {
            if (action == "pages" && result.isEmpty() && !reason.isEmpty() && id.startsWith("foreign-"))
                ++rejected;
        });
    const auto path = reader.property("sourcePath").toString();
    const auto signature = reader.property("signature").toString();
    controller.previewPdfReader({{"action", "pages"}, {"path", path + ".other.pdf"},
        {"signature", signature}, {"requestId", "foreign-path"}, {"pages", QVariantList{0}}});
    controller.previewPdfReader({{"action", "pages"}, {"path", path},
        {"signature", signature + "-different"}, {"requestId", "foreign-signature"}, {"pages", QVariantList{0}}});
    QObject::disconnect(observeRejected);
    if (rejected != 2 || controller.inspecting() || !reader.property("message").toString().isEmpty() ||
        !QFileInfo(reader.property("images").property(0).toVariant().toUrl().toLocalFile()).isFile()) {
        qWarning("PDF reader did not isolate mismatched document path/signature from the live page cache.");
        return false;
    }
    qInfo("PDF reader rejected mismatched path and signature without starting a worker or clearing the cache.");
    auto *jumpBack = readerDialog->findChild<QObject *>("pdfJumpBack");
    auto *jumpForward = readerDialog->findChild<QObject *>("pdfJumpForward");
    const auto readingAt = [&](int page) {
        return waitUntil([&] {
            const auto imageFile = reader.property("images").property(page).toVariant().toUrl().toLocalFile();
            return !controller.inspecting() && reader.property("currentPage").toInt() == page &&
                   QFileInfo(imageFile).isFile();
        });
    };
    if (!jumpBack || !jumpForward || jumpBack->property("enabled").toBool() ||
        jumpForward->property("enabled").toBool() ||
        !invokeQml(reader, "jumpToPage", {QJSValue(2)}) || !readingAt(2) ||
        !jumpBack->property("enabled").toBool() || !QMetaObject::invokeMethod(jumpBack, "clicked") ||
        !readingAt(0) || !jumpForward->property("enabled").toBool() ||
        !QMetaObject::invokeMethod(jumpForward, "clicked") || !readingAt(2)) {
        qWarning("PDF jump history failed rendered-page/back/forward checks.");
        return false;
    }
    qInfo("PDF jump history passed rendered-page/back/forward checks.");
    auto *mainZoom = readerDialog->findChild<QObject *>("pdfMainZoom");
    auto *readingViewport = readerDialog->findChild<QQuickItem *>("pdfPageList");
    auto *keyWindow = qobject_cast<QQuickWindow *>(root);
    const auto readingKey = [&](int key, Qt::KeyboardModifiers modifiers = Qt::NoModifier) {
        readingViewport->forceActiveFocus();
        if (!readingViewport->property("ownsReadingFocus").toBool())
            return false;
        QKeyEvent press(QEvent::KeyPress, key, modifiers);
        QCoreApplication::sendEvent(keyWindow, &press);
        return true;
    };
    const auto historyBeforeZoom = reader.property("jumpPast").toVariant();
    if (!mainZoom || !readingViewport || !keyWindow ||
        !invokeQml(reader, "setPageZoom", {QJSValue(7)}) ||
        !readingAt(2) || !readingViewport->property("fitFullPage").toBool() ||
        mainZoom->property("currentIndex").toInt() != 7 ||
        reader.property("jumpPast").toVariant() != historyBeforeZoom ||
        !readingKey(Qt::Key_End) || !readingAt(31) ||
        !readingKey(Qt::Key_Home) || !readingAt(0) ||
        !readingKey(Qt::Key_PageDown) || !readingAt(1) ||
        !readingKey(Qt::Key_PageUp) || !readingAt(0) ||
        !invokeQml(reader, "goToPage", {QJSValue(2)}) || !readingAt(2) ||
        !invokeQml(reader, "setPageZoom", {QJSValue(0)}) || !readingAt(2) ||
        readingViewport->property("fitFullPage").toBool()) {
        qWarning() << "PDF fit-page or viewport-scoped navigation failed."
                   << reader.property("pageZoomIndex").toInt() << reader.property("currentPage").toInt();
        return false;
    }
    qInfo("PDF main display passed: fit-page keeps page/history; focused viewport Home/End/PageDown/PageUp navigate.");

    auto *pinPage = readerDialog->findChild<QObject *>("pdfPinPage");
    auto *clearPin = readerDialog->findChild<QObject *>("pdfClearPin");
    auto *pinnedImage = readerDialog->findChild<QObject *>("pdfPinnedImage");
    const auto retained = [&](int page) {
        return pinnedImage && reader.property("pinnedPage").toInt() == page &&
               pinnedImage->property("status").toInt() == 1 &&
               pinnedImage->property("paintedWidth").toReal() > 20;
    };
    if (!pinPage || !clearPin || !pinnedImage || !pinPage->property("enabled").toBool() ||
        !QMetaObject::invokeMethod(pinPage, "clicked") || !waitUntil([&] { return retained(2) && reader.property("currentPage").toInt() == 2; })) {
        qWarning() << "PDF pin could not display the rendered third page."
                   << readerDialog->property("width") << readerDialog->property("canPin")
                   << readerDialog->property("pinnedPage") << readerDialog->property("currentPage")
                   << readerDialog->property("message")
                   << (pinnedImage ? pinnedImage->property("status") : QVariant())
                   << (pinnedImage ? pinnedImage->property("paintedWidth") : QVariant());
        return false;
    }
    auto *fitPin = readerDialog->findChild<QObject *>("pdfPinFit");
    auto *zoomPin150 = readerDialog->findChild<QObject *>("pdfPinZoom150");
    auto *zoomPin200 = readerDialog->findChild<QObject *>("pdfPinZoom200");
    auto *pinViewport = readerDialog->findChild<QObject *>("pdfPinViewport");
    auto *mainPageList = readerDialog->findChild<QObject *>("pdfPageList");
    if (!fitPin || !zoomPin150 || !zoomPin200 || !pinViewport || !mainPageList)
        return false;
    const auto mainWidth = mainPageList->property("width").toReal();
    const auto fitWidth = pinnedImage->property("paintedWidth").toReal();
    const auto zoomed = [&](double scale) {
        return waitUntil([&] {
            return qFuzzyCompare(reader.property("referenceZoom").toNumber(), scale) &&
                   qAbs(pinnedImage->property("paintedWidth").toReal() - fitWidth * scale) < 4 &&
                   retained(2) && reader.property("currentPage").toInt() == 2 &&
                   qFuzzyCompare(mainPageList->property("width").toReal(), mainWidth);
        });
    };
    if (!QMetaObject::invokeMethod(zoomPin150, "clicked") || !zoomed(1.5) ||
        !QMetaObject::invokeMethod(fitPin, "clicked") || !zoomed(1.0) ||
        !QMetaObject::invokeMethod(zoomPin200, "clicked") || !zoomed(2.0)) {
        qWarning("PDF reference zoom changed the main page or did not resize the pinned preview.");
        return false;
    }
    const auto xLimit = pinViewport->property("contentWidth").toReal() - pinViewport->property("width").toReal();
    if (xLimit < 4 || !pinViewport->setProperty("contentX", xLimit / 2) ||
        !waitUntil([&] { return pinViewport->property("contentX").toReal() > 1; }) ||
        reader.property("currentPage").toInt() != 2) {
        qWarning("PDF reference horizontal pan could not move independently.");
        return false;
    }
    const auto originalPreview = reader.property("images").property(2).toVariant().toUrl().toLocalFile();
    for (int page : {5, 9, 13, 17, 21, 25, 29, 31}) {
        if (!invokeQml(reader, "jumpToPage", {QJSValue(page)}) || !readingAt(page) || !retained(2)) {
            qWarning("PDF pin did not survive a deliberate jump or its preview refresh.");
            return false;
        }
    }
    auto *swapPin = readerDialog->findChild<QObject *>("pdfSwapReference");
    if (!swapPin || QFileInfo::exists(originalPreview) || !retained(2) ||
        !qFuzzyCompare(reader.property("referenceZoom").toNumber(), 2.0) ||
        !swapPin->property("enabled").toBool()) {
        qWarning("PDF reference was not available for swap after ordinary cache eviction.");
        return false;
    }

    // Force a real Qt Image decode error without deleting anything. Only
    // the candidate fails; the evicted old reference must remain visible.
    const auto livePreviews = reader.property("images");
    auto missingPreview = engine.toScriptValue(livePreviews.toVariant().toMap());
    missingPreview.setProperty("31", QUrl::fromLocalFile(files.filePath("missing-preview.png")).toString());
    const auto historyBefore = reader.property("jumpPast").toVariant();
    reader.setProperty("images", missingPreview);
    if (!QMetaObject::invokeMethod(swapPin, "clicked") || !retained(2) ||
        !qFuzzyCompare(reader.property("referenceZoom").toNumber(), 2.0) ||
        reader.property("currentPage").toInt() != 31 ||
        reader.property("jumpPast").toVariant() != historyBefore ||
        reader.property("referenceError").toString().isEmpty()) {
        qWarning("PDF failed swap lost the old reference, page position, or history.");
        return false;
    }
    reader.setProperty("images", livePreviews);
    if (!QMetaObject::invokeMethod(swapPin, "clicked") || !readingAt(2) || !retained(31) ||
        !qFuzzyCompare(reader.property("referenceZoom").toNumber(), 1.0) ||
        !QMetaObject::invokeMethod(jumpBack, "clicked") || !readingAt(31) || !retained(31) ||
        swapPin->property("enabled").toBool() ||
        !QMetaObject::invokeMethod(jumpForward, "clicked") || !readingAt(2) || !retained(31) ||
        !QMetaObject::invokeMethod(clearPin, "clicked") ||
        !waitUntil([&] { return reader.property("pinnedPage").toInt() == -1; }) ||
        contents(pdf) != initialPdf) {
        qWarning("PDF swap, history, clearing or source preservation failed.");
        return false;
    }
    qInfo("PDF reference passed: zoom/pan, cache eviction, failed-swap retention, swap/back/forward and source preservation.");
    const auto closeReader = [&] {
        return invokeQml(reader, "leave") && waitUntil([&] {
            return !reader.property("visible").toBool() && reader.property("sourcePath").toString().isEmpty();
        });
    };
    const auto resumeFile = [&](const QString &path, int page) {
        window.setProperty("inputs", engine.toScriptValue(QVariantList{path}));
        return invokeQml(window, "openPdfReader") && readingAt(page) &&
               !jumpBack->property("enabled").toBool() && !jumpForward->property("enabled").toBool() &&
               reader.property("pinnedPage").toInt() == -1;
    };
    auto *locate = readerDialog->findChild<QObject *>("pdfLocatePage");
    auto *locator = readerDialog->findChild<QObject *>("pdfPageJump");
    auto *query = readerDialog->findChild<QObject *>("pdfLocateQuery");
    auto *choices = readerDialog->findChild<QObject *>("pdfLocateChoices");
    auto *go = readerDialog->findChild<QObject *>("pdfLocateGo");
    const auto openLocator = [&] {
        return waitUntil([&] { return locate->property("enabled").toBool(); }) &&
               QMetaObject::invokeMethod(locate, "clicked") && waitUntil([&] {
                   return locator->property("visible").toBool() && !controller.inspecting() &&
                          (locator->property("ready").toBool() ||
                           !locator->property("lookupError").toString().isEmpty());
               });
    };
    const auto labeledPdf = files.filePath(QStringLiteral("分章标签.pdf"));
    const auto invalidPdf = files.filePath(QStringLiteral("损坏标签.pdf"));
    const auto saveFixture = [](const QString &path, const QByteArray &data) {
        QFile file(path);
        return file.open(QIODevice::WriteOnly | QIODevice::NewOnly) && file.write(data) == data.size();
    };
    if (!locate || !locator || !query || !choices || !go ||
        !saveFixture(labeledPdf, pageLabelFixture(false)) || !saveFixture(invalidPdf, pageLabelFixture(true)) ||
        !openLocator() || !locator->property("physical").toBool() ||
        !query->setProperty("text", "33") || go->property("enabled").toBool() ||
        !query->setProperty("text", "3") || !go->property("enabled").toBool() ||
        !QMetaObject::invokeMethod(go, "clicked") || !readingAt(2) || !closeReader() ||
        !resumeFile(labeledPdf, 0) || !openLocator() || locator->property("physical").toBool() ||
        !query->property("text").toString().isEmpty() || !query->setProperty("text", "I") ||
        go->property("enabled").toBool() || !query->setProperty("text", "1") ||
        !choices->property("visible").toBool() || choices->property("count").toInt() != 2 ||
        go->property("enabled").toBool() || !QMetaObject::invokeMethod(query, "accepted") ||
        !locator->property("visible").toBool() || reader.property("currentPage").toInt() != 0 ||
        !QMetaObject::invokeMethod(choices, "activated", Q_ARG(int, 1)) ||
        !go->property("enabled").toBool() || !query->setProperty("text", "2") ||
        go->property("enabled").toBool() || !QMetaObject::invokeMethod(choices, "activated", Q_ARG(int, 1)) ||
        !QMetaObject::invokeMethod(go, "clicked") || !readingAt(5) ||
        !openLocator() || !query->setProperty("text", "ii") || !QMetaObject::invokeMethod(query, "accepted") ||
        !readingAt(1) || !QMetaObject::invokeMethod(jumpBack, "clicked") || !readingAt(5) ||
        !QMetaObject::invokeMethod(jumpForward, "clicked") || !readingAt(1) || !closeReader() ||
        !resumeFile(invalidPdf, 0) || !openLocator() || locator->property("lookupError").toString().isEmpty() ||
        go->property("enabled").toBool() || !invokeQml(engine.newQObject(locator), "reject") ||
        !invokeQml(reader, "jumpToPage", {QJSValue(2)}) || !readingAt(2) || !closeReader() ||
        contents(labeledPdf) != pageLabelFixture(false) || contents(invalidPdf) != pageLabelFixture(true) ||
        !resumeFile(pdf, 2)) {
        qWarning("PDF label lookup, duplicate choice, history, physical fallback or source check failed.");
        return false;
    }
    qInfo("PDF labels passed: i/ii, duplicate disambiguation, changed query, physical fallback, malformed catalog, jump history and unchanged originals.");
    const auto otherPdf = files.filePath(QStringLiteral("续读隔离.pdf"));
    if (!QFile::copy(pdf, otherPdf) ||
        !invokeQml(reader, "jumpToPage", {QJSValue(13)}) || !readingAt(13) ||
        !QMetaObject::invokeMethod(pinPage, "clicked") || !retained(13) ||
        !closeReader() || !resumeFile(otherPdf, 0) ||
        !invokeQml(reader, "jumpToPage", {QJSValue(21)}) || !readingAt(21) ||
        !closeReader() || !resumeFile(pdf, 13) || !closeReader() ||
        !resumeFile(otherPdf, 21)) {
        qWarning("PDF resume did not isolate documents or restored unrelated reader state.");
        return false;
    }

    // Explicit asset/scan links (including first page) outrank ordinary
    // resume. Test a real changed file with different size and revision.
    const auto oldRevision = reader.property("signature").toString();
    if (!closeReader() || !invokeQml(reader, "open") ||
        !invokeQml(reader, "openDocumentAt", {QJSValue(otherPdf), QJSValue(0)}) || !readingAt(0) ||
        !invokeQml(reader, "jumpToPage", {QJSValue(13)}) || !readingAt(13) || !closeReader()) {
        qWarning("Explicit PDF first-page link did not override resume.");
        return false;
    }
    {
        QFile edited(otherPdf);
        if (!edited.open(QIODevice::Append) || edited.write("\n% revision fixture\n") != 20)
            return false;
    }
    if (!resumeFile(otherPdf, 0) || oldRevision == reader.property("signature").toString() ||
        !closeReader() || !resumeFile(pdf, 13) || contents(pdf) != initialPdf) {
        qWarning("PDF resume accepted a stale source revision or lost an unrelated document's position.");
        return false;
    }
    qInfo("PDF resume passed: ordinary reopen, file isolation, explicit first page, changed revision, no restored pin/history and source preservation.");
    auto *recoverySettings = readerDialog->findChild<QObject *>("pdfRecoveryStore");
    auto *restoreSnapshot = readerDialog->findChild<QObject *>("pdfRestoreRecovery");
    const auto recoveredBookmarks = engine.evaluate(QStringLiteral("[{title:'本机恢复样本', page:13}]"));
    const auto emptyDraftList = engine.evaluate("[]");
    auto verifyRecovery = [&](bool ok, const char *stage) {
        if (!ok)
            qWarning() << "PDF recovery failed at" << stage << "dirty" << reader.property("dirty").toBool()
                       << "bookmarks" << reader.property("bookmarks").property("length").toInt()
                       << "snapshot chars" << (recoverySettings ? recoverySettings->property("snapshot").toString().size() : -1)
                       << "identity chars" << reader.property("draftIdentity").toString().size();
        return ok;
    };
    if (!verifyRecovery(recoverySettings && restoreSnapshot &&
            !recoverySettings->property("recoveryEnabled").toBool() &&
            recoverySettings->property("snapshot").toString().isEmpty(), "default off") ||
        !verifyRecovery(recoverySettings->setProperty("recoveryEnabled", true) &&
            invokeQml(reader, "installRestoredDraft", {emptyDraftList, recoveredBookmarks, emptyDraftList}) &&
            reader.property("dirty").toBool(), "opt-in/draft") ||
        !verifyRecovery(invokeQml(reader, "persistDraft") &&
            !recoverySettings->property("snapshot").toString().isEmpty() &&
            !recoverySettings->property("snapshot").toString().contains(files.path()), "bounded snapshot without path") ||
        !verifyRecovery(invokeQml(reader, "close") && waitUntil([&] {
            return !readerDialog->property("visible").toBool() && reader.property("sourcePath").toString().isEmpty();
        }) && invokeQml(reader, "open") &&
            invokeQml(reader, "openDocumentAt", {QJSValue(pdf), QJSValue(13)}) && readingAt(13), "close and reopen")) {
        return false;
    }
    if (!verifyRecovery(!reader.property("dirty").toBool() &&
            waitUntil([&] { return restoreSnapshot->property("visible").toBool() &&
                                  restoreSnapshot->property("enabled").toBool(); }), "offered, not auto restored") ||
        !verifyRecovery(QMetaObject::invokeMethod(restoreSnapshot, "clicked") &&
            reader.property("dirty").toBool() &&
            reader.property("bookmarks").property(0).property("title").toString() == QStringLiteral("本机恢复样本"),
            "explicit restore") ||
        !verifyRecovery(invokeQml(reader, "clearRecoverySnapshot", {QJSValue(false)}) &&
            recoverySettings->property("snapshot").toString().isEmpty() &&
            recoverySettings->setProperty("recoveryEnabled", false), "cleared") ||
        !verifyRecovery(invokeQml(reader, "resetDocument") &&
            invokeQml(reader, "openDocumentAt", {QJSValue(pdf), QJSValue(13)}) && readingAt(13), "cleanup reopen")) {
        return false;
    }
    qInfo("PDF recovery passed: disabled by default, genuine QSettings snapshot, no auto restore, explicit action and clear.");


    auto *sidebarMode = readerDialog->findChild<QObject *>("pdfSidebarMode");
    auto *readText = readerDialog->findChild<QObject *>("pdfReadPageText");
    auto *copyQuote = readerDialog->findChild<QObject *>("pdfCopyPageQuote");
    auto *textView = readerDialog->findChild<QObject *>("pdfPageTextView");
    qInfo() << "PDF clipboard check: Qt platform" << QGuiApplication::platformName();
#ifdef Q_OS_WIN
    // A hidden Qt window is not necessarily a non-interactive window station.
    // Log evidence only: the same write and readback assertions apply in either case.
    USEROBJECTFLAGS stationFlags{};
    BOOL inputDesktop = FALSE;
    const auto station = GetProcessWindowStation();
    const auto desktop = GetThreadDesktop(GetCurrentThreadId());
    const bool stationKnown = station && GetUserObjectInformationW(
        station, UOI_FLAGS, &stationFlags, sizeof(stationFlags), nullptr);
    const bool desktopKnown = desktop && GetUserObjectInformationW(
        desktop, UOI_IO, &inputDesktop, sizeof(inputDesktop), nullptr);
    qInfo() << "PDF clipboard environment: station-visible"
            << (!stationKnown ? "unknown" : (stationFlags.dwFlags & WSF_VISIBLE) ? "yes" : "no")
            << "desktop-receiving-input" << (!desktopKnown ? "unknown" : inputDesktop ? "yes" : "no");
#endif
    const auto copyAndCheck = [&](QObject *button, const char *stage, const auto &matches) {
        if (!button || !button->property("enabled").toBool()) {
            qWarning() << "PDF clipboard action unavailable:" << stage;
            return false;
        }
        return ExcerptClipboard::verify(stage, [&] {
            auto *clipboard = QGuiApplication::clipboard();
            if (!clipboard) {
                qWarning() << "PDF clipboard unavailable or action disabled:" << stage;
                return false;
            }
            reader.setProperty("message", QString{});
            if (!QMetaObject::invokeMethod(button, "clicked") ||
                !reader.property("message").toString().startsWith(QStringLiteral("已复制"))) {
                qWarning() << "PDF clipboard action/write not confirmed:" << stage;
                return false;
            }
            // Verify the real clipboard, not the Qt status message or a cached copy.
            // One snapshot per click; don't log the contents, even on mismatch.
            const auto actual = clipboard->text(QClipboard::Clipboard);
            if (!matches(actual)) {
                qWarning() << (actual.isEmpty() ? "PDF clipboard unreadable or empty:"
                                                : "PDF clipboard content mismatch:") << stage;
                return false;
            }
#ifdef Q_OS_WIN
            // These two simulated user clicks otherwise run back to back in one
            // call stack. Let Windows clipboard listeners finish after the first
            // read. Never retry a failed write or skip the exact readback.
            if (QLatin1StringView(stage) == QLatin1StringView("full-page")) {
                QElapsedTimer betweenClicks;
                betweenClicks.start();
                if (!waitUntil([&] {
                        return betweenClicks.elapsed() >= 300 && !reader.property("busy").toBool()
                               && button->property("enabled").toBool();
                    })) {
                    qWarning() << "PDF excerpt action did not become ready after full-page copy";
                    return false;
                }
            }
#endif
            return true;
        });
    };
    const auto textAt = [&](int page) {
        return waitUntil([&] {
            return !controller.inspecting() && reader.property("textPage").toInt() == page;
        });
    };
    const auto citation = QStringLiteral("来源：阅读 样本.pdf，第 14 页");
    if (!sidebarMode || !readText || !copyQuote || !textView ||
        !sidebarMode->setProperty("currentIndex", 3) ||
        !QMetaObject::invokeMethod(readText, "clicked") || !textAt(13) ||
        !textView->property("text").toString().contains("Additional page 14") ||
        !copyAndCheck(copyQuote, "full-page", [&](const QString &actual) {
            return actual.contains("Additional page 14") && actual.endsWith(citation) &&
                   !actual.contains(files.path());
        }) ||
        !QMetaObject::invokeMethod(textView, "select", Q_ARG(int, 0), Q_ARG(int, 10)) ||
        !copyAndCheck(copyQuote, "selected-text", [&](const QString &actual) {
            return actual == QStringLiteral("Additional\n\n") + citation;
        }) ||
        !invokeQml(reader, "jumpToPage", {QJSValue(31)}) || !readingAt(31) ||
        copyQuote->property("enabled").toBool() ||
        !QMetaObject::invokeMethod(readText, "clicked") || !textAt(31) ||
        !textView->property("text").toString().isEmpty() ||
        !reader.property("textError").toString().isEmpty() ||
        copyQuote->property("enabled").toBool() || contents(pdf) != initialPdf) {
        qWarning("PDF excerpt failed real page-text, citation, selection, blank-page or source checks.");
        return false;
    }
    qInfo("PDF excerpt passed: page-verified text, blank page and source preservation; clipboard checks reported separately.");
    auto *offerOcr = readerDialog->findChild<QObject *>("pdfOfferOcr");
    if (!offerOcr || !offerOcr->property("visible").toBool()) {
        qWarning("PDF textless page did not offer the existing OCR engine.");
        return false;
    }
    if (offerOcr->property("enabled").toBool()) {
        auto *prompt = readerDialog->findChild<QObject *>("pdfOcrPrompt");
        const auto beforeOcr = controller.jobs().size();
        if (!prompt || !QMetaObject::invokeMethod(offerOcr, "clicked") ||
            !waitUntil([&] { return prompt->property("opened").toBool(); }) ||
            controller.jobs().size() != beforeOcr ||
            !invokeQml(engine.newQObject(prompt), "reject") ||
            !waitUntil([&] { return !prompt->property("visible").toBool(); }) ||
            controller.jobs().size() != beforeOcr) {
            qWarning("PDF OCR offered work without explicit confirmation or could not cancel.");
            return false;
        }
    }
    qInfo("PDF reader OCR offer passed for textless page; it did not auto-start.");


    auto *searchEdit = readerDialog->findChild<QQuickItem *>("pdfSearchTerm");
    auto *searchStatus = readerDialog->findChild<QObject *>("pdfSearchStatus");
    auto *previousMatch = readerDialog->findChild<QObject *>("pdfSearchPrev");
    auto *resultsList = readerDialog->findChild<QObject *>("pdfSearchResults");
    auto *readerWindow = qobject_cast<QQuickWindow *>(root);
    int searchRuns = 0;
    const auto observeSearch = QObject::connect(&controller, &Controller::pdfReaderReady, &controller,
        [&](const QString &action, const QVariantMap &, const QString &) { if (action == "search") ++searchRuns; });
    const auto searchEnter = [&](Qt::KeyboardModifiers modifiers) {
        if (!searchEdit || !readerWindow)
            return false;
        searchEdit->forceActiveFocus();
        if (!searchEdit->hasActiveFocus())
            return false;
        QKeyEvent press(QEvent::KeyPress, Qt::Key_Return, modifiers, QStringLiteral("\r"));
        QKeyEvent release(QEvent::KeyRelease, Qt::Key_Return, modifiers, QStringLiteral("\r"));
        QCoreApplication::sendEvent(readerWindow, &press);
        QCoreApplication::sendEvent(readerWindow, &release);
        return true;
    };
    const bool keyboardPassed = searchEdit && searchStatus && previousMatch && resultsList &&
        searchEdit->setProperty("text", "Additional") && searchEnter(Qt::NoModifier) &&
        waitUntil([&] { return reader.property("matches").property("length").toInt() == 28; }) &&
        readingAt(3) && searchStatus->property("text").toString().contains("1/28") &&
        searchEnter(Qt::ShiftModifier) && readingAt(30) &&
        searchStatus->property("text").toString().contains(QStringLiteral("28/28 · 第 31 页")) &&
        resultsList->property("currentIndex").toInt() == 27 && searchRuns == 1 &&
        searchEnter(Qt::NoModifier) && readingAt(3) && searchRuns == 1 &&
        searchEdit->setProperty("text", "Not submitted") &&
        !previousMatch->property("enabled").toBool() &&
        resultsList->property("count").toInt() == 0 && searchStatus->property("text").toString().contains(QStringLiteral("更新搜索"));
    QObject::disconnect(observeSearch);
    if (!keyboardPassed) {
        qWarning() << "PDF search keyboard did not navigate verified matches or clear stale actions."
                   << searchRuns << reader.property("currentPage").toInt()
                   << (searchStatus ? searchStatus->property("text") : QVariant());
        return false;
    }
    qInfo("PDF search passed: real Enter/Shift+Enter keys wrap matches without running search again; changed query hides old actions.");

    auto *scopeButton = readerDialog->findChild<QObject *>("pdfSearchScope");
    auto *scopeDialog = readerDialog->findChild<QObject *>("pdfSearchScopeDialog");
    auto *rangeStart = readerDialog->findChild<QObject *>("pdfSearchScopeStart");
    auto *rangeEnd = readerDialog->findChild<QObject *>("pdfSearchScopeEnd");
    auto *rangeApply = readerDialog->findChild<QObject *>("pdfSearchScopeApply");
    auto *rangeReset = readerDialog->findChild<QObject *>("pdfSearchScopeAll");
    auto *wholeWords = readerDialog->findChild<QObject *>("pdfSearchScopeWholeWord");
    const auto openScope = [&] {
        return scopeButton && scopeDialog && waitUntil([&] { return scopeButton->property("enabled").toBool(); }) &&
               QMetaObject::invokeMethod(scopeButton, "clicked") &&
               waitUntil([&] { return scopeDialog->property("opened").toBool(); });
    };
    const auto finishScope = [&](QObject *control, int first, int last) {
        return control && control->property("enabled").toBool() && QMetaObject::invokeMethod(control, "clicked") &&
               waitUntil([&] { return !scopeDialog->property("visible").toBool() && !controller.inspecting() &&
                   reader.property("searchScopeStart").toInt() == first && reader.property("searchScopeEnd").toInt() == last; });
    };
    if (!rangeStart || !rangeEnd || !rangeApply || !rangeReset || !wholeWords ||
        !openScope() || !rangeStart->setProperty("value", 8) || !rangeEnd->setProperty("value", 6) ||
        rangeApply->property("enabled").toBool() || !rangeStart->setProperty("value", 6) ||
        !rangeEnd->setProperty("value", 8) || !finishScope(rangeApply, 5, 7) ||
        !searchEdit->setProperty("text", "ditional") || !searchEnter(Qt::NoModifier) ||
        !waitUntil([&] { return reader.property("matches").property("length").toInt() == 3; }) ||
        !readingAt(5) || reader.property("matches").property(2).property("page").toInt() != 7 ||
        !openScope() || !wholeWords->setProperty("checked", true) || !finishScope(rangeApply, 5, 7) ||
        previousMatch->property("enabled").toBool() || !searchEnter(Qt::NoModifier) ||
        !waitUntil([&] { return !controller.inspecting() && reader.property("searchComplete").toBool() &&
                                reader.property("matches").property("length").toInt() == 0; }) ||
        !openScope() || !wholeWords->setProperty("checked", false) || !finishScope(rangeReset, -1, -1) ||
        !searchEdit->setProperty("text", "Additional") || !searchEnter(Qt::NoModifier) ||
        !waitUntil([&] { return reader.property("matches").property("length").toInt() == 28; }) ||
        !readingAt(3)) {
        qWarning() << "PDF real search scopes/whole words failed."
                   << reader.property("searchScopeStart").toInt() << reader.property("searchScopeEnd").toInt()
                   << reader.property("searchWholeWord").toBool() << reader.property("currentPage").toInt()
                   << (searchStatus ? searchStatus->property("text") : QVariant());
        return false;
    }
    qInfo("PDF scoped search passed: reversed range blocked, inclusive PDF pages 6-8, whole-word excludes substrings, restore 28 full-document hits.");
    auto *copyContext = readerDialog->findChild<QObject *>("pdfCopyMatchContext");
    if (!copyAndCheck(copyContext, "search-context", [&](const QString &actual) {
            return actual.contains("Additional page 4") && actual.endsWith(QStringLiteral("第 4 页")) &&
                   !actual.contains(QFileInfo(pdf).fileName());
        })) {
        qWarning("PDF search context copy omitted the real excerpt or exposed source identity.");
        return false;
    }


    QString error;
    const auto logFailure = QObject::connect(&controller, &Controller::pdfReaderReady, &controller,
        [&](const QString &, const QVariantMap &, const QString &reason) { if (!reason.isEmpty()) error = reason; });
    auto *reviewButton = readerDialog->findChild<QObject *>("pdfExportPreflight");
    auto *review = readerDialog->findChild<QObject *>("pdfExportReview");
    auto *reviewSummary = readerDialog->findChild<QObject *>("pdfExportReviewSummary");
    const auto triesPreflight = [&](const char *field, int expected) {
        const auto jobs = controller.jobs().size();
        if (!reviewButton || !review || !reviewSummary || !waitUntil([&] { return reviewButton->property("enabled").toBool(); }) ||
            !QMetaObject::invokeMethod(reviewButton, "clicked") ||
            !waitUntil([&] { return review->property("visible").toBool(); }) ||
            reader.property("exportReport").property(field).toInt() != expected ||
            reviewSummary->property("text").toString().isEmpty() ||
            controller.jobs().size() != jobs || !reader.property("dirty").toBool()) {
            qWarning("PDF preflight did not report the expected changes without publishing a copy.");
            return false;
        }
        return invokeQml(engine.newQObject(review), "close") && waitUntil([&] {
            return !review->property("visible").toBool() && !controller.inspecting();
        });
    };
    if (!reviewButton || reviewButton->property("enabled").toBool() ||
        !searchEdit->setProperty("text", "Additional") ||
        !invokeQml(reader, "markSearchHit") || !reader.property("dirty").toBool())
        return false;
    const auto countAtPageFour = reader.property("annotations").property("length").toInt();
    searchEdit->setProperty("text", "workbench");
    if (!invokeQml(reader, "searchDocument") ||
        !waitUntil([&] { return reader.property("matches").property("length").toInt() == 1; }) ||
        !readingAt(0) || !invokeQml(reader, "markSearchHit")) {
        qWarning("PDF organizer could not create test annotations on two pages.");
        return false;
    }
    auto *onlyCurrent = readerDialog->findChild<QObject *>("pdfAnnotationsCurrentOnly");
    auto *userNotes = readerDialog->findChild<QObject *>("pdfUserNotes");
    auto *removeNote = readerDialog->findChild<QObject *>("pdfRemoveUserNote");
    auto *restoreNote = readerDialog->findChild<QObject *>("pdfRestoreNote");
    const auto countAll = reader.property("annotations").property("length").toInt();
    const auto countHere = countAll - countAtPageFour;
    if (countAtPageFour < 1 || countHere < 1 || !onlyCurrent || !userNotes || !removeNote || !restoreNote ||
        !sidebarMode->setProperty("currentIndex", 1) ||
        !readerDialog->setProperty("annotationsCurrentOnly", true) || !onlyCurrent->property("checked").toBool() ||
        !waitUntil([&] { return userNotes->property("count").toInt() == countHere; }) ||
        !invokeQml(reader, "selectUserRow", {QJSValue(false), reader.property("annotationRows").property(0)}) ||
        !removeNote->property("enabled").toBool() || !QMetaObject::invokeMethod(removeNote, "clicked") ||
        !waitUntil([&] { return userNotes->property("count").toInt() == countHere - 1; }) ||
        reader.property("annotations").property(0).property("page").toInt() != 3 ||
        !restoreNote->property("enabled").toBool() ||
        !QMetaObject::invokeMethod(restoreNote, "clicked") ||
        !waitUntil([&] { return userNotes->property("count").toInt() == countHere; }) ||
        reader.property("annotations").property("length").toInt() != countAll) {
        qWarning("PDF organization did not filter the visible page or safely restore the removed annotation.");
        return false;
    }
    qInfo("PDF organizing passed: two pages, filtered selection maps to the right annotation, deletion/restore leaves the other page alone.");
    auto *undo = readerDialog->findChild<QObject *>("pdfUndoDraft");
    auto *redo = readerDialog->findChild<QObject *>("pdfRedoDraft");
    if (!undo || !redo || !undo->property("enabled").toBool() ||
        !QMetaObject::invokeMethod(undo, "clicked") ||
        reader.property("annotations").property("length").toInt() != countAll - 1 ||
        !redo->property("enabled").toBool() || !QMetaObject::invokeMethod(redo, "clicked") ||
        reader.property("annotations").property("length").toInt() != countAll ||
        contents(pdf) != initialPdf) {
        qWarning("PDF undo/redo could not reverse the latest draft change without touching original.");
        return false;
    }
    qInfo("PDF draft undo/redo passed in the real reading flow.");


    auto *bookmarkEditor = readerDialog->findChild<QObject *>("pdfBookmarkEditor");
    auto *bookmarkTitle = readerDialog->findChild<QObject *>("pdfBookmarkTitle");
    auto *renameBookmark = readerDialog->findChild<QObject *>("pdfRenameBookmark");
    auto *bookmarkQuery = readerDialog->findChild<QObject *>("pdfBookmarkQuery");
    auto *annotationQuery = readerDialog->findChild<QObject *>("pdfAnnotationQuery");
    auto *notesButton = readerDialog->findChild<QObject *>("pdfReadingNotesExport");
    auto *notesDialog = readerDialog->findChild<QObject *>("pdfReadingNotesDialog");
    auto *onlyCurrentNotes = readerDialog->findChild<QObject *>("pdfNotesOnlyCurrent");
    auto *includeSourceName = readerDialog->findChild<QObject *>("pdfNotesIncludeSourceName");
    auto *saveNotes = readerDialog->findChild<QObject *>("pdfSaveReadingNotes");
    const auto addStudyBookmark = [&](const QString &title) {
        if (!bookmarkEditor || !bookmarkTitle)
            return false;
        const auto before = reader.property("bookmarks").property("length").toInt();
        const auto editorObject = engine.newQObject(bookmarkEditor);
        return invokeQml(editorObject, "open") && waitUntil([&] { return bookmarkEditor->property("opened").toBool(); }) &&
            bookmarkTitle->setProperty("text", title) && invokeQml(editorObject, "accept") &&
            waitUntil([&] { return !bookmarkEditor->property("visible").toBool() &&
                                   reader.property("bookmarks").property("length").toInt() == before + 1; });
    };
    if (!annotationQuery || !bookmarkQuery || !readerDialog->setProperty("annotationQuery", QStringLiteral("高亮")) ||
        !waitUntil([&] { return userNotes->property("count").toInt() == countHere; }) ||
        !readerDialog->setProperty("annotationQuery", "Unrelated filter") ||
        !waitUntil([&] { return userNotes->property("count").toInt() == 0; }) || removeNote->property("enabled").toBool() ||
        !readerDialog->setProperty("annotationQuery", "") || !addStudyBookmark(QStringLiteral("第一页复习 FirstToken")) ||
        !invokeQml(reader, "jumpToPage", {QJSValue(3)}) || !readingAt(3) ||
        !addStudyBookmark(QStringLiteral("四页错题 FourthToken [draft]")) ||
        !readerDialog->setProperty("bookmarkQuery", "fourthtoken") ||
        !waitUntil([&] { return reader.property("bookmarkRows").property("length").toInt() == 1; }) ||
        reader.property("bookmarkRows").property(0).property("item").property("page").toInt() != 3 ||
        !sidebarMode->setProperty("currentIndex", 0) ||
        !invokeQml(reader, "selectUserRow", {QJSValue(true), reader.property("bookmarkRows").property(0)}) ||
        !renameBookmark || !renameBookmark->property("enabled").toBool() ||
        !QMetaObject::invokeMethod(renameBookmark, "clicked") ||
        !waitUntil([&] { return bookmarkEditor->property("opened").toBool(); }) ||
        !bookmarkTitle->property("text").toString().contains("FourthToken") ||
        !bookmarkTitle->setProperty("text", QStringLiteral("FourthToken revised")) ||
        !invokeQml(engine.newQObject(bookmarkEditor), "accept") ||
        !waitUntil([&] { return !bookmarkEditor->property("visible").toBool(); }) ||
        reader.property("bookmarks").property(1).property("title").toString() != "FourthToken revised" ||
        !readerDialog->setProperty("bookmarkQuery", "") ||
        !invokeQml(reader, "jumpToPage", {QJSValue(0)}) || !readingAt(0)) {
        qWarning("PDF note filters did not combine content, page scope, and safe selection.");
        return false;
    }
    qInfo("PDF study-note filters passed: annotation query, unmatched hides action, bookmark title and page identity.");
    const auto notesExport = [&](bool currentOnly, bool includeName) {
        const auto jobs = controller.jobs().size();
        if (!notesButton || !notesDialog || !onlyCurrentNotes || !saveNotes || !includeSourceName ||
            !waitUntil([&] { return notesButton->property("enabled").toBool(); }) ||
            !QMetaObject::invokeMethod(notesButton, "clicked") ||
            !waitUntil([&] { return notesDialog->property("visible").toBool(); }) ||
            !readerDialog->setProperty("exportNotesCurrentPage", currentOnly) ||
            onlyCurrentNotes->property("checked").toBool() != currentOnly ||
            includeSourceName->property("checked").toBool() ||
            !readerDialog->setProperty("includeNotesSourceName", includeName) ||
            includeSourceName->property("checked").toBool() != includeName ||
            !saveNotes->property("enabled").toBool() || !QMetaObject::invokeMethod(saveNotes, "clicked"))
            return QByteArray{};
        if (!waitUntil([&] {
            return !controller.inspecting() && !notesDialog->property("visible").toBool() &&
                   controller.jobs().size() == jobs + 1 && lastOutput(controller, "reading-notes.md").isFile();
        }))
            return QByteArray{};
        return contents(lastOutput(controller, "reading-notes.md").filePath());
    };
    const auto firstNotes = notesExport(true, false);
    const auto namedNotes = notesExport(false, true);
    const auto allNotes = notesExport(false, false);
    if (!firstNotes.contains("FirstToken") || firstNotes.contains("FourthToken") ||
        !allNotes.contains("FirstToken") || !allNotes.contains("FourthToken") ||
        allNotes.indexOf("FirstToken") > allNotes.indexOf("FourthToken") ||
        allNotes.contains(files.path().toUtf8()) || allNotes.contains(QFileInfo(pdf).fileName().toUtf8()) ||
        !namedNotes.contains(QFileInfo(pdf).fileName().toUtf8()) || namedNotes.contains(files.path().toUtf8()) ||
        !namedNotes.contains("FourthToken revised") ||
        !reader.property("dirty").toBool() || contents(pdf) != initialPdf) {
        qWarning("PDF Markdown export did not preserve scope, order, privacy, or the original and dirty state.");
        return false;
    }
    qInfo("PDF study notes passed: real current-page/all Markdown files, order, no source path/filename, dirty state preserved.");

    auto *subsetButton = readerDialog->findChild<QObject *>("pdfPageSubset");
    auto *subsetDialog = readerDialog->findChild<QObject *>("pdfPageSubsetDialog");
    auto *subsetText = readerDialog->findChild<QObject *>("pdfPageSubsetText");
    auto *subsetMode = readerDialog->findChild<QObject *>("pdfPageSubsetMode");
    auto *subsetSummary = readerDialog->findChild<QObject *>("pdfPageSubsetSummary");
    auto *subsetSave = readerDialog->findChild<QObject *>("pdfSavePageSubset");
    const auto openSubset = [&] {
        return subsetButton && subsetDialog && subsetText && subsetMode && subsetSummary && subsetSave &&
            waitUntil([&] { return subsetButton->property("enabled").toBool(); }) &&
            QMetaObject::invokeMethod(subsetButton, "clicked") &&
            waitUntil([&] { return subsetDialog->property("opened").toBool(); });
    };
    const auto saveSubset = [&](const QString &expected) {
        const auto jobs = controller.jobs().size();
        return subsetSummary->property("text").toString().endsWith(expected) &&
            subsetSave->property("enabled").toBool() &&
            QMetaObject::invokeMethod(subsetSave, "clicked") &&
            waitUntil([&] { return controller.jobs().size() == jobs + 1 &&
                                   lastOutput(controller, "matched-pages.pdf").isFile() && !controller.inspecting(); }) &&
            contents(lastOutput(controller, "matched-pages.pdf").filePath()).startsWith("%PDF") &&
            reader.property("dirty").toBool() && contents(pdf) == initialPdf;
    };
    if (!openSubset() || !subsetText->setProperty("text", "4-2") || subsetSave->property("enabled").toBool() ||
        !subsetText->setProperty("text", QStringLiteral("3，1-2，2")) || !saveSubset("1-3") ||
        !openSubset() || !subsetMode->setProperty("currentIndex", 1) || !saveSubset("1,4")) {
        qWarning() << "PDF selected-page export did not accept custom/bookmark pages safely."
                   << (subsetSummary ? subsetSummary->property("text") : QVariant())
                   << reader.property("message").toString();
        return false;
    }
    qInfo("PDF selected pages passed: manual Chinese punctuation/overlap and bookmark scope, real copies, original and dirty kept.");
    auto *saveBundle = readerDialog->findChild<QObject *>("pdfSaveReviewBundle");
    const auto jobsBeforeBundle = controller.jobs().size();
    if (!saveBundle || !openSubset() || !subsetMode->setProperty("currentIndex", 1) ||
        !saveBundle->property("enabled").toBool() ||
        !QMetaObject::invokeMethod(saveBundle, "clicked") ||
        !waitUntil([&] { return controller.jobs().size() == jobsBeforeBundle + 1 &&
                                lastOutput(controller, "reading-review.zip").isFile(); }) ||
        !contents(lastOutput(controller, "reading-review.zip").filePath()).startsWith("PK") ||
        !reader.property("dirty").toBool() || contents(pdf) != initialPdf) {
        qWarning("PDF integrated review bundle failed.");
        return false;
    }
    qInfo("PDF integrated review bundle saved after selecting bookmark pages; draft and original retained.");

    auto *previousReview = readerDialog->findChild<QObject *>("pdfReviewPrevious");
    auto *nextReview = readerDialog->findChild<QObject *>("pdfReviewNext");
    auto *reviewSelection = readerDialog->findChild<QObject *>("pdfReviewSelection");
    const auto reviewCount = [&] { return reader.property("reviewPages").property("length").toInt(); };
    const auto reviewClick = [](QObject *button) {
        return button && button->property("visible").toBool() && button->property("enabled").toBool() &&
               QMetaObject::invokeMethod(button, "clicked");
    };
    const auto beforeReview = controller.jobs().size();
    if (!readingAt(0) || reviewCount() != 2 || !reviewClick(nextReview) || !readingAt(3) ||
        reader.property("selectedBookmark").toInt() != 1 ||
        !readingKey(Qt::Key_PageDown, Qt::ShiftModifier) || !readingAt(0) ||
        !reviewClick(jumpBack) || !readingAt(3) || !reviewClick(previousReview) || !readingAt(0) ||
        !readerDialog->setProperty("bookmarkQuery", "Nonmatching") || reviewCount() != 0 ||
        !sidebarMode->setProperty("currentIndex", 1) || reviewCount() != 1 ||
        nextReview->property("enabled").toBool() ||
        !readerDialog->setProperty("annotationsCurrentOnly", false) || reviewCount() != 2 ||
        !readingKey(Qt::Key_PageUp, Qt::ShiftModifier) || !readingAt(3) ||
        !reviewClick(reviewSelection) || !waitUntil([&] { return subsetDialog->property("opened").toBool(); }) ||
        subsetMode->property("currentIndex").toInt() != 3 || !subsetSummary->property("text").toString().endsWith("1,4") ||
        !readerDialog->setProperty("annotationQuery", QStringLiteral("高亮")) ||
        subsetSave->property("enabled").toBool() || saveBundle->property("enabled").toBool() ||
        !invokeQml(engine.newQObject(subsetDialog), "reject") ||
        !waitUntil([&] { return !subsetDialog->property("visible").toBool(); }) ||
        controller.jobs().size() != beforeReview) {
        qWarning("PDF review navigation, focus, page scope or stale-filter rejection failed.");
        return false;
    }
    if (!readerDialog->setProperty("annotationQuery", "") ||
        !readerDialog->setProperty("annotationsCurrentOnly", true) ||
        !sidebarMode->setProperty("currentIndex", 0) ||
        !readerDialog->setProperty("bookmarkQuery", "fourthtoken") || reviewCount() != 1 ||
        !reviewClick(reviewSelection) || !waitUntil([&] { return subsetDialog->property("opened").toBool(); }) ||
        subsetMode->property("currentIndex").toInt() != 2 || !subsetSummary->property("text").toString().endsWith(QStringLiteral("：4")) ||
        controller.jobs().size() != beforeReview || !reviewClick(saveBundle) ||
        !waitUntil([&] { return controller.jobs().size() == beforeReview + 1 && !controller.inspecting() &&
                                lastOutput(controller, "reading-review.zip").isFile(); }) ||
        !readerDialog->setProperty("bookmarkQuery", "") || !reviewClick(nextReview) || !readingAt(0) ||
        !reader.property("dirty").toBool() || contents(pdf) != initialPdf) {
        qWarning("PDF review did not confirm a filtered bundle or preserve the draft and original.");
        return false;
    }
    qInfo("PDF filtered review passed: both lists, focus-scoped Shift+PgUp/PgDown, wrap, history, stale denial, confirmed bookmark bundle.");

    auto *bookmarkMatches = readerDialog->findChild<QObject *>("pdfAddSearchBookmarks");
    auto *bookmarkPreview = readerDialog->findChild<QObject *>("pdfSearchBookmarkStatus");
    if (!bookmarkMatches || !bookmarkPreview || !searchEdit->setProperty("text", "Additional") ||
        !waitUntil([&] { return !controller.inspecting(); }) ||
        !searchEnter(Qt::NoModifier) ||
        !waitUntil([&] { return reader.property("matches").property("length").toInt() == 28; }) ||
        !readingAt(3) || !bookmarkMatches->property("enabled").toBool() ||
        !QMetaObject::invokeMethod(bookmarkMatches, "clicked") ||
        !waitUntil([&] { return reader.property("bookmarks").property("length").toInt() == 29; }) ||
        bookmarkMatches->property("enabled").toBool() ||
        reader.property("bookmarks").property(1).property("title").toString() != "FourthToken revised" ||
        reader.property("bookmarks").property(28).property("page").toInt() != 30) {
        qWarning("Search-result bookmarks failed deduplication, repeat protection, or preserved title.");
        return false;
    }
    qInfo("PDF reading review passed: renamed existing title, opt-in source basename, 27 newly bookmarked result pages with repeat protection.");

    auto *copyMatchPages = readerDialog->findChild<QObject *>("pdfCopyMatchPages");
    auto *exportMatchPages = readerDialog->findChild<QObject *>("pdfExportMatchPages");
    auto *matchExportDialog = readerDialog->findChild<QObject *>("pdfMatchExportDialog");
    auto *matchExportRanges = readerDialog->findChild<QObject *>("pdfMatchExportRanges");
    const auto jobsBeforeMatchExport = controller.jobs().size();
    if (!copyMatchPages || !exportMatchPages || !matchExportDialog || !matchExportRanges ||
        !openScope() || !rangeStart->setProperty("value", 6) || !rangeEnd->setProperty("value", 8) ||
        !finishScope(rangeApply, 5, 7) || !searchEnter(Qt::NoModifier) ||
        !waitUntil([&] { return reader.property("matches").property("length").toInt() == 3; }) ||
        !readingAt(5) || !copyAndCheck(copyMatchPages, "matched-pages", [](const QString &actual) {
            return actual == "6-8";
        }) ||
        !exportMatchPages->property("enabled").toBool() || !QMetaObject::invokeMethod(exportMatchPages, "clicked") ||
        !waitUntil([&] { return matchExportDialog->property("opened").toBool(); }) ||
        !matchExportRanges->property("text").toString().endsWith("6-8") ||
        controller.jobs().size() != jobsBeforeMatchExport ||
        !invokeQml(engine.newQObject(matchExportDialog), "accept") ||
        !waitUntil([&] { return controller.jobs().size() == jobsBeforeMatchExport + 1 &&
                                lastOutput(controller, "matched-pages.pdf").isFile(); }) ||
        !contents(lastOutput(controller, "matched-pages.pdf").filePath()).startsWith("%PDF") ||
        !reader.property("dirty").toBool() || contents(pdf) != initialPdf ||
        !searchEdit->setProperty("text", "Unsubmitted search") ||
        copyMatchPages->property("enabled").toBool() || exportMatchPages->property("enabled").toBool()) {
        qWarning() << "PDF match page ranges/export failed."
                   << reader.property("matchedPageRanges").toString() << reader.property("currentPage").toInt()
                   << reader.property("message").toString();
        return false;
    }
    qInfo("PDF matched pages passed: no output before confirmation, actual PDF saved, stale results disabled; clipboard check reported separately.");

    const bool passed = triesPreflight("annotations_added", countAll) &&
        !lastOutput(controller, "annotated.pdf").isFile() &&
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
        !triesPreflight("existing_removed", 1) || contents(markedPdf) != initialMarked ||
        !invokeQml(reader, "exportPdf") ||
        !waitUntil([&] {
            const auto output = lastOutput(controller, "annotated.pdf");
            return !reader.property("dirty").toBool() && output.isFile() && output.filePath() != markedPdf;
        }) || contents(markedPdf) != initialMarked || !invokeQml(reader, "leave") ||
        !waitUntil([&] { return !controller.inspecting() && !readerDialog->property("visible").toBool(); }))
        return false;
    qInfo("PDF preflight passed: accurate addition and original-removal counts, no output until export, and unmodified originals.");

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

bool verifyNativePlugins(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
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

bool verifyImagePrivacy(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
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
    const auto previousLog = controller.applicationLogPreview();
    const auto previousText = controller.applicationLogPreview(100, false, true, "txt");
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
    const auto textDestination = QUrl::fromLocalFile(fixture.filePath("diagnostic.txt"));
    if (previousText.isEmpty() || previousText == controller.applicationLogPreview(100, false, true, "txt") ||
        controller.exportApplicationLog(previousText, textDestination, 100, false, true, "txt").isEmpty() ||
        QFileInfo::exists(textDestination.toLocalFile())) return false;
    if (controller.exportApplicationLog(previousLog, destination).isEmpty() || QFileInfo::exists(destination.toLocalFile()))
        return false;
    if (job.value("state") != QStringLiteral("失败") || job.value("errorCode") != "file_not_found" ||
        !job.value("canRetry").toBool() || QFileInfo(fixture.filePath("out")).exists() ||
        // R13 preserves the concrete cause, not the previous raw private input path.
        !(job.value("message").toString().contains(QStringLiteral("找不到")) ||
          job.value("message").toString().contains(QStringLiteral("不存在"))) ||
        job.value("message").toString().contains(privateName) ||
        job.value("feedback").toMap().value("reason") != job.value("message") ||
        !job.value("feedback").toMap().value("copyText").toString().contains("file_not_found") ||
        safeReport.contains(privateName) ||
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

static bool verifyApplicationLogUi(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    auto history = engine.newQObject(root->findChild<QObject *>("taskHistory"));
    auto review = engine.newQObject(root->findChild<QObject *>("taskDiagnosticReview"));
    auto *preview = root->findChild<QQuickItem *>("previewApplicationLog");
    auto *refresh = root->findChild<QQuickItem *>("refreshApplicationLog");
    const auto jobs = controller.jobs();
    if (!preview || !refresh || !history.isObject() || !review.isObject() || jobs.isEmpty() ||
        !invokeQml(engine.newQObject(root), "showTasks") || !preview->isVisible() ||
        !QMetaObject::invokeMethod(preview, "clicked") || !review.property("visible").toBool() ||
        !history.property("reviewingApplicationLog").toBool()) return false;
    const auto before = history.property("diagnosticText").toString();
    const auto report = QJsonDocument::fromJson(before.toUtf8()).object();
    const auto events = report.value("events").toArray();
    const auto id = jobs.last().toMap().value("taskId").toString();
    if (before != controller.applicationLogPreview() || before.contains(id) || before.contains("private-diagnostic-marker") ||
        before.contains("time_utc") || report.value("application_version").toString() != QCoreApplication::applicationVersion() ||
        !report.value("catalogue_engine_availability").toObject().contains("ffmpeg") ||
        events.size() < 3 || events.last().toObject().value("error_code").toString() != "file_not_found" ||
        events.last().toObject().value("phase").toString() != "failed") return false;
    QTemporaryDir dir;
    if (!dir.isValid()) return false;
    QFile file(dir.filePath(QStringLiteral("应用日志.json")));
    const auto target = QUrl::fromLocalFile(file.fileName());
    if (controller.exportApplicationLog(before, QUrl("file://server/share/report.json")).isEmpty() ||
        controller.exportApplicationLog(before, QUrl("https://example.invalid/report.json")).isEmpty()) return false;
    history.setProperty("diagnosticText", before + " ");
    if (!invokeQml(history, "saveReviewedDiagnostic", {engine.toScriptValue(target)}) || file.exists() ||
        history.property("diagnosticError").toString().isEmpty() || !review.property("visible").toBool() ||
        !QMetaObject::invokeMethod(refresh, "clicked") || history.property("diagnosticText").toString() != before ||
        !history.property("diagnosticError").toString().isEmpty()) return false;
    if (!invokeQml(history, "saveReviewedDiagnostic", {engine.toScriptValue(target)}) ||
        review.property("visible").toBool() || controller.exportApplicationLog(before, target).isEmpty() ||
        !file.open(QIODevice::ReadOnly) || file.readAll() != before.toUtf8() || controller.jobs() != jobs) return false;
    auto *range = root->findChild<QQuickItem *>("applicationLogLimit");
    auto *problems = root->findChild<QQuickItem *>("applicationLogProblems");
    auto *brief = root->findChild<QQuickItem *>("applicationLogSummaryOnly");
    if (!range || !problems || !brief || !QMetaObject::invokeMethod(preview, "clicked") ||
        !QMetaObject::invokeMethod(range, "activated", Q_ARG(int, 0)) ||
        !problems->setProperty("checked", true) || !QMetaObject::invokeMethod(problems, "toggled")) return false;
    const auto filtered = history.property("diagnosticText").toString();
    const auto selected = QJsonDocument::fromJson(filtered.toUtf8()).object();
    const auto matched = selected.value("events").toArray();
    if (filtered != controller.applicationLogPreview(25, true) || filtered == before ||
        matched.isEmpty() || matched.size() > 25 || selected.value("event_limit").toInt() != 25 ||
        selected.value("event_filter").toString() != "failed_or_interrupted" ||
        matched.last().toObject().value("error_code").toString() != "file_not_found") return false;
    for (const auto &entry : matched) {
        const auto phase = entry.toObject().value("phase").toString();
        if (phase != "failed" && phase != "interrupted") return false;
    }

    QFile summaryFile(dir.filePath(QStringLiteral("应用日志摘要.json")));
    const auto summaryUrl = QUrl::fromLocalFile(summaryFile.fileName());
    if (!brief->setProperty("checked", true) || !QMetaObject::invokeMethod(brief, "toggled")) return false;
    const auto summary = history.property("diagnosticText").toString();
    const auto counts = QJsonDocument::fromJson(summary.toUtf8()).object().value("summary").toObject();
    if (summary != controller.applicationLogPreview(25, true, true) || summary.contains("since_first") ||
        summary.contains("attempt") || counts.value("events").toInt() != matched.size() ||
        counts.value("failed").toInt() < 1 || !controller.applicationLogPreview(26, true, true).isEmpty() ||
        controller.exportApplicationLog(filtered, summaryUrl, 25, true, true).isEmpty() ||
        controller.exportApplicationLog(summary, summaryUrl, 50, true, true).isEmpty() ||
        controller.exportApplicationLog(summary, summaryUrl, 25, false, true).isEmpty() || summaryFile.exists() ||
        !QMetaObject::invokeMethod(refresh, "clicked") || history.property("diagnosticText").toString() != summary ||
        !invokeQml(history, "saveReviewedDiagnostic", {engine.toScriptValue(summaryUrl)}) ||
        review.property("visible").toBool() || !summaryFile.open(QIODevice::ReadOnly) ||
        summaryFile.readAll() != summary.toUtf8() || controller.jobs() != jobs) return false;
    auto *format = root->findChild<QQuickItem *>("applicationLogFormat");
    auto *copy = root->findChild<QQuickItem *>("copyApplicationLogSummary");
    if (!format || !copy || !QMetaObject::invokeMethod(preview, "clicked") ||
        history.property("diagnosticText").toString() != before || copy->isVisible() ||
        !QMetaObject::invokeMethod(format, "activated", Q_ARG(int, 1)) || !copy->isVisible() ||
        !brief->property("checked").toBool() || brief->isEnabled()) return false;
    const auto text = history.property("diagnosticText").toString();
    QFile textFile(dir.filePath(QStringLiteral("排查摘要.txt")));
    const auto textUrl = QUrl::fromLocalFile(textFile.fileName());
    const auto wrongUrl = QUrl::fromLocalFile(dir.filePath("wrong.json"));
    if (text != controller.applicationLogPreview(100, false, true, "txt") || text.contains(id) ||
        text.contains("private-diagnostic-marker") || !text.contains("file_not_found") ||
        !text.contains(QStringLiteral("找不到文件")) || !text.contains("ffmpeg") ||
        controller.exportApplicationLog(text, wrongUrl, 100, false, true, "txt").isEmpty() ||
        QFileInfo::exists(wrongUrl.toLocalFile()) ||
        controller.exportApplicationLog(before, textUrl, 100, false, true, "txt").isEmpty() ||
        controller.exportApplicationLog(text, textUrl, 100, false, false, "txt").isEmpty() ||
        controller.exportApplicationLog(text, textUrl, 50, false, true, "txt").isEmpty() ||
        controller.exportApplicationLog(text, textUrl, 100, true, true, "txt").isEmpty() ||
        textFile.exists()) return false;
    // Do not touch a real user's clipboard during an unattended runtime check.
    if (QGuiApplication::platformName() == "offscreen") {
        auto *clipboard = QGuiApplication::clipboard();
        if (!clipboard) return false;
        clipboard->setText("untouched");
        history.setProperty("diagnosticText", text + " ");
        if (!QMetaObject::invokeMethod(copy, "clicked") || history.property("logCopied").toBool() ||
            history.property("diagnosticError").toString().isEmpty() || clipboard->text() != "untouched" ||
            !QMetaObject::invokeMethod(refresh, "clicked") || clipboard->text() != "untouched" ||
            !QMetaObject::invokeMethod(copy, "clicked") || !history.property("logCopied").toBool() ||
            clipboard->text() != text || !review.property("visible").toBool()) return false;
        qInfo("Application log clipboard verified: offscreen Qt, explicit copy, stale refusal and exact readback.");
    }
    if (!invokeQml(history, "saveReviewedDiagnostic", {engine.toScriptValue(textUrl)}) ||
        review.property("visible").toBool() || controller.exportApplicationLog(text, textUrl, 100, false, true, "txt").isEmpty() ||
        !textFile.open(QIODevice::ReadOnly) || textFile.readAll() != text.toUtf8() || controller.jobs() != jobs ||
        !QMetaObject::invokeMethod(preview, "clicked") || history.property("diagnosticText").toString() != before ||
        copy->isVisible() || !invokeQml(review, "close")) return false;
    qInfo("Application log text verified: redaction, guidance, stale/format/scope refusal, exact TXT, no replacement, JSON reset.");
    qInfo("Application log filters verified: range, problems, summary, mismatched scope, refresh, save and reopen.");
    qInfo("Application log verified: real worker events, redaction, stale preview, refresh, exact JSON and overwrite refusal.");
    return true;
}

// Drive the real history dialog on the private-name worker failure above. No
// user clipboard access on interactive platforms, no writes outside this fixture.
static bool verifyScopedLogUi(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    const auto jobs = controller.jobs();
    QTemporaryDir dir;
    auto history = engine.newQObject(root->findChild<QObject *>("taskHistory"));
    auto review = engine.newQObject(root->findChild<QObject *>("taskDiagnosticReview"));
    auto *open = root->findChild<QQuickItem *>("previewSelectedTaskLog");
    auto *format = root->findChild<QQuickItem *>("applicationLogFormat");
    auto *refresh = root->findChild<QQuickItem *>("refreshApplicationLog");
    auto *copy = root->findChild<QQuickItem *>("copyApplicationLogSummary");
    if (!dir.isValid() || jobs.isEmpty() || !open || !format || !refresh || !copy) return false;
    const auto job = jobs.last().toMap();
    const auto id = job.value("taskId").toString();
    const auto openPreview = [&]() {
        return open->isVisible() && QMetaObject::invokeMethod(open, "clicked") &&
               review.property("visible").toBool() && history.property("reviewingTaskLog").toBool();
    };
    if (!invokeQml(history, "showTask", {QJSValue(id), QJSValue(job.value("title").toString())}) ||
        !openPreview() || !copy->isVisible()) return false;
    const auto text = history.property("diagnosticText").toString();
    const auto reviewed = controller.taskLogPreview(id, 25, true, true, "txt");
    QFile summary(dir.filePath("summary.txt"));
    const auto url = QUrl::fromLocalFile(summary.fileName());
    if (text != reviewed.value("text").toString() || !text.contains("file_not_found") ||
        !text.contains(QStringLiteral("找不到文件")) || text.contains(id) || text.contains("private-diagnostic-marker") ||
        text.contains(reviewed.value("revision").toString()) ||
        controller.exportTaskLog({}, reviewed, url, 25, true, true, "txt").isEmpty() ||
        controller.exportTaskLog(id, reviewed, url, 50, true, true, "txt").isEmpty() ||
        controller.exportTaskLog(id, reviewed, url, 25, false, true, "txt").isEmpty() ||
        controller.exportTaskLog(id, reviewed, url, 25, true, true, "json").isEmpty() ||
        controller.exportApplicationLog(text, url, 25, true, true, "txt").isEmpty() || summary.exists()) return false;
    history.setProperty("logRevision", "stale");
    if (!invokeQml(history, "saveReviewedDiagnostic", {engine.toScriptValue(url)}) || summary.exists() ||
        history.property("diagnosticError").toString().isEmpty()) return false;
    if (QGuiApplication::platformName() == "offscreen") {
        auto *clipboard = QGuiApplication::clipboard();
        if (!clipboard) return false;
        clipboard->setText("untouched");
        if (!QMetaObject::invokeMethod(copy, "clicked") || clipboard->text() != "untouched" ||
            !QMetaObject::invokeMethod(refresh, "clicked") || !QMetaObject::invokeMethod(copy, "clicked") ||
            !history.property("logCopied").toBool() || clipboard->text() != text) return false;
    }
    if (!QMetaObject::invokeMethod(refresh, "clicked") ||
        !invokeQml(history, "saveReviewedDiagnostic", {engine.toScriptValue(url)}) ||
        review.property("visible").toBool() || !history.property("diagnosticText").toString().isEmpty() ||
        !summary.open(QIODevice::ReadOnly) || summary.readAll() != text.toUtf8() ||
        controller.exportTaskLog(id, reviewed, url, 25, true, true, "txt").isEmpty() ||
        !openPreview() || !QMetaObject::invokeMethod(format, "activated", Q_ARG(int, 0))) return false;
    const auto json = history.property("diagnosticText").toString();
    const auto report = QJsonDocument::fromJson(json.toUtf8()).object();
    QFile detail(dir.filePath("detail.json"));
    const auto target = QUrl::fromLocalFile(detail.fileName());
    if (report.value("report") != "single_task_log" || report.value("events").toArray().size() != 1 ||
        json.contains(id) || json.contains("private-diagnostic-marker") || json.contains("revision") ||
        !invokeQml(history, "saveReviewedDiagnostic", {engine.toScriptValue(target)}) ||
        !detail.open(QIODevice::ReadOnly) || detail.readAll() != json.toUtf8() ||
        !invokeQml(history, "close") || controller.jobs() != jobs) return false;
    qInfo("Single-task log verified: worker failure, TXT/JSON previews, stale and scope refusal, exact local saves.");
    return true;
}

// Exercise the filtered list on the real failed worker job created above.
static bool verifyTaskHistoryFilters(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    auto window = engine.newQObject(root);
    auto list = engine.newQObject(root->findChild<QObject *>("historyList"));
    auto history = engine.newQObject(root->findChild<QObject *>("taskHistory"));
    auto review = engine.newQObject(root->findChild<QObject *>("taskDiagnosticReview"));
    auto *preview = root->findChild<QQuickItem *>("previewFilteredDiagnostics");
    auto *clear = root->findChild<QQuickItem *>("clearAllTaskHistory");
    if (!preview || !clear || !list.isObject() || !history.isObject() || !review.isObject() ||
        !invokeQml(window, "showTasks")) return false;
    const auto jobs = controller.jobs();
    const auto id = jobs.constLast().toMap().value("taskId").toString();
    list.setProperty("stateFilter", 1);
    list.setProperty("query", QStringLiteral("private-diagnostic-marker FILE_NOT_FOUND ") + id);
    const auto rows = list.property("entries");
    if (rows.property("length").toInt() != 1 || rows.property(0).property("index").toInt() != jobs.size() - 1 ||
        clear->isEnabled() || !preview->isVisible() || !preview->isEnabled() ||
        !QMetaObject::invokeMethod(preview, "clicked") || !review.property("visible").toBool()) return false;
    const auto report = history.property("diagnosticText").toString();
    if (report.isEmpty() || report.contains("private-diagnostic-marker") || report.contains("file_not_found") ||
        report != controller.taskDiagnosticBatch({id})) return false;
    QTemporaryDir temp;
    if (!temp.isValid()) return false;
    QFile file(temp.filePath("filtered.json"));
    if (!invokeQml(history, "saveReviewedDiagnostic", {engine.toScriptValue(QUrl::fromLocalFile(file.fileName()))}) ||
        review.property("visible").toBool() || !file.open(QIODevice::ReadOnly) || file.readAll() != report.toUtf8())
        return false;
    list.setProperty("query", QStringLiteral("not-a-matching-query ") + id);
    if (list.property("entries").property("length").toInt() || preview->isEnabled() ||
        !invokeQml(list, "clearFilters") || list.property("filtered").toBool() ||
        list.property("entries").property("length").toInt() != jobs.size() || !clear->isEnabled() ||
        controller.jobs() != jobs) return false;
    qInfo("Task history verified: combined filters, exact redacted preview and saved JSON, no-match and reset.");
    return true;
}

bool waitForVerification(const std::function<bool()> &condition, int timeout)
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
    }, 30000)) {
        qWarning() << "Isolated scan quality job did not complete successfully. Worker busy:" << controller.busy();
        return false;
    }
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

bool verifyPdfWorkbench(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    if (!verifyWorkbench(engine, root, controller)) {
        qWarning("PDF workbench check failed.");
        return false;
    }
    qInfo("PDF workbench import, rotation, export, compression preview and cancellation passed.");
    return verifyFlowApproval(engine, root, controller);
}

#ifdef Q_OS_WIN
bool verifyPdfSoak(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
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
    const auto verifyPageRecovery = [&](const QString &preview) {
        const auto cache = QFileInfo(preview).dir();
        const auto ready = [&](int page) {
            const auto sheet = itemAt.callWithInstance(list, {QJSValue(page)});
            return !controller.inspecting() && reader.property("currentPage").toInt() == page &&
                   sheet.property("imageReady").toBool() && reader.property("renderError").toString().isEmpty();
        };
        const auto jump = [&](int page) { return invokeQml(reader, "goToPage", {QJSValue(page)}); };
        if (!cache.mkdir("page-61.png") || !jump(60) || !invokeQml(reader, "fetchVisible") ||
            !controller.inspecting() || !jump(120) || !waitForVerification([&] { return ready(120); }) ||
            QFileInfo::exists(cache.filePath("page-60.png")) || !QFileInfo::exists(preview)) {
            qWarning("PDF stale batch error blocked a later page or left a partial preview.");
            return false;
        }
        if (!jump(60) || !waitForVerification([&] { return ready(60); }) ||
            !reader.property("currentPageOnly").toBool()) {
            qWarning("PDF single-page fallback failed after an adjacent page error.");
            return false;
        }
        if (!jump(61) || !waitForVerification([&] {
                return !controller.inspecting() && !reader.property("renderError").toString().isEmpty();
            }) || !cache.rmdir("page-61.png") || !invokeQml(reader, "retryPage") ||
            !waitForVerification([&] { return ready(61); })) {
            qWarning("PDF page retry failed after restoring the preview path.");
            return false;
        }
        qInfo("PDF stale batch, partial preview cleanup, single-page fallback and retry passed.");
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
        if (round == 0 && !verifyPageRecovery(preview)) return false;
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

bool benchmarkPdfPages(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    QTemporaryDir fixture;
    auto *object = root->findChild<QObject *>("pdfReader");
    auto *listObject = root->findChild<QObject *>("pdfPageList");
    if (!fixture.isValid() || !object || !listObject) return false;
    const auto path = fixture.filePath("benchmark.pdf");
    {
        QPdfWriter pdf(path);
        QPainter painter(&pdf);
        QImage scan(700, 900, QImage::Format_RGB32);
        scan.fill(Qt::white);
        if (!painter.isActive()) return false;
        for (int page = 0; page < 240; ++page) {
            if (page && !pdf.newPage()) return false;
            painter.drawImage(0, 0, scan);
            painter.drawText(500, 850, QStringLiteral("Page render sample %1").arg(page + 1));
        }
    }
    auto reader = engine.newQObject(object);
    auto list = engine.newQObject(listObject);
    const auto itemAt = list.property("itemAtIndex");
    const auto ready = [&](int index) {
        const auto delegate = itemAt.callWithInstance(list, {QJSValue(index)});
        return reader.property("sizes").property("length").toInt() == 240 &&
               reader.property("currentPage").toInt() == index && delegate.property("imageReady").toBool();
    };
    QElapsedTimer timer;
    timer.start();
    if (!invokeQml(reader, "open") || !invokeQml(reader, "openDocumentAt", {QJSValue(path), QJSValue(0)}) ||
        !waitForVerification([&] { return ready(0); }, 15000)) return false;
    const auto openMs = timer.nsecsElapsed() / 1e6;
    QList<double> jumps, turns;
    const auto timePage = [&](int index, QList<double> &series) {
        if (!waitForVerification([&] { return !controller.inspecting(); }, 15000)) return false;
        timer.restart();
        if (!invokeQml(reader, "goToPage", {QJSValue(index)}) ||
            !waitForVerification([&] { return ready(index); }, 15000)) return false;
        series.append(timer.nsecsElapsed() / 1e6);
        return true;
    };
    for (const auto page : {119, 30, 220, 59, 150, 80, 185, 11, 203, 96, 166, 238}) {
        if (!timePage(page, jumps) || !timePage(page + 1, turns)) {
            qWarning() << "PDF benchmark target failed:" << page << reader.property("message").toString();
            return false;
        }
    }
    if (!invokeQml(reader, "leave") || !waitForVerification([&] {
        return !object->property("visible").toBool() && !controller.inspecting();
    }, 15000)) return false;
    const auto median = [](QList<double> values) {
        std::sort(values.begin(), values.end());
        return (values.at((values.size() - 1) / 2) + values.at(values.size() / 2)) / 2;
    };
    qInfo().noquote() << QStringLiteral("PDF_BENCH pages=240 bytes=%1 open_ms=%2 jump_median_ms=%3 jump_max_ms=%4 next_median_ms=%5 next_max_ms=%6 n=%7")
        .arg(QFileInfo(path).size()).arg(openMs, 0, 'f', 2)
        .arg(median(jumps), 0, 'f', 2).arg(*std::max_element(jumps.cbegin(), jumps.cend()), 0, 'f', 2)
        .arg(median(turns), 0, 'f', 2).arg(*std::max_element(turns.cbegin(), turns.cend()), 0, 'f', 2).arg(jumps.size());
    return true;
}

static bool verifyShownInputFilter(QQmlApplicationEngine &engine, QObject *root, Controller &controller,
                                  const QVariantList &paths, const QString &destination)
{
    const auto fail = [](const char *step) { qWarning() << "Input filter verification:" << step; return false; };
    auto window = engine.newQObject(root);
    auto *output = root->findChild<QObject *>("outputDirectory");
    if (!output || paths.size() != 3 || !QDir().mkpath(destination)) return fail("fixture");
    const auto originalInputs = window.property("inputs");
    const auto originalOutput = output->property("text");
    const auto restore = qScopeGuard([&] {
        window.setProperty("inputs", originalInputs);
        output->setProperty("text", originalOutput);
        invokeQml(window, "showCategory", {QJSValue(QStringLiteral("常用"))});
    });
    auto *quickWindow = qobject_cast<QQuickWindow *>(root);
    if (!quickWindow || !invokeQml(window, "showCategory", {QJSValue(QStringLiteral("全部工具"))}) ||
        !invokeQml(window, "reopenTool", {QJSValue("file.hash")}))
        return fail("filter after tool selection");
    window.setProperty("inputs", engine.toScriptValue(paths));
    // A Loader may still own an old, unparented canvas queued for deletion.
    // For test interactions find the visible one, not the first QObject match.
    const auto findVisible = [](QQuickItem *start, const QString &name, const auto &self) -> QQuickItem * {
        if (!start || !start->isVisible()) return nullptr;
        if (start->objectName() == name) return start;
        for (auto *child : start->childItems())
            if (auto *item = self(child, name, self)) return item;
        return nullptr;
    };
    QQuickItem *canvas = nullptr;
    QJSValue canvasView;
    const auto shown = [&] { return canvasView.property("visibleInputs").property("length").toInt(); };
    if (!waitForVerification([&] {
        canvas = findVisible(quickWindow->contentItem(), QStringLiteral("allToolsCanvas"), findVisible);
        canvasView = canvas ? engine.newQObject(canvas) : QJSValue{};
        return canvas && shown() == paths.size();
    })) return fail("full input presentation");
    auto *query = findVisible(canvas, QStringLiteral("workspaceInputQuery"), findVisible);
    auto *run = findVisible(quickWindow->contentItem(), QStringLiteral("runSelectedTool"), findVisible);
    if (!query || !run) return fail("workbench controls");
    auto queryView = engine.newQObject(query);
    queryView.setProperty("text", QJSValue("no matching basename in fixture"));
    if (!waitForVerification([&] { return canvasView.property("filteringInputs").toBool() && shown() == 0; }))
        return fail("query did not hide input rows");
    if (window.property("inputs").toVariant().toList() != paths)
        return fail("query changed the task input collection");
    engine.newQObject(output).setProperty("text", QJSValue(destination));
    if (!waitForVerification([&] { return run->property("enabled").toBool(); }) ||
        !runTask(controller, [&] { return QMetaObject::invokeMethod(run, "clicked"); }) ||
        window.property("inputs").toVariant().toList() != paths || shown() != 0)
        return fail("hash job submission with hidden inputs");
    QFile report(lastOutput(controller, "hashes.json").filePath());
    if (!report.open(QIODevice::ReadOnly) || QJsonDocument::fromJson(report.readAll()).array().size() != paths.size())
        return fail("hash report did not contain all three inputs");
    qInfo("Workspace input filter verified: no visible rows; all three original inputs included in real hash job.");

    auto *review = root->findChild<QObject *>("inputBatchReview");
    auto batchReview = engine.newQObject(review);
    const auto isExpectedChoice = [&] {
        const auto rows = canvasView.property("visibleInputs");
        return shown() == 1 && rows.property(quint32(0)).property("source").toInt() == 1;
    };
    const auto routeReview = [&] {
        auto *start = findVisible(canvas, QStringLiteral("workspaceStartInputBatch"), findVisible);
        if (!start || !start->isEnabled() || !QMetaObject::invokeMethod(start, "clicked"))
            return fail("temporary batch control not clickable");
        if (!waitForVerification([&] { return review->property("canConfirm").toBool(); })) {
            qWarning() << "Batch review state: visible" << review->property("visible")
                       << "stale" << review->property("stale") << "valid" << review->property("validPlan")
                       << "count" << review->property("includedCount")
                       << "projection" << canvasView.property("currentFilteredSourceIndices").callWithInstance(canvasView).toVariant();
            return fail("temporary batch review not confirmable");
        }
        return true;
    };
    const auto currentInputs = [&] { return window.property("inputs").toVariant().toList(); };
    const auto beforeBatch = controller.jobs().size();
    queryView.setProperty("text", QJSValue("other"));
    if (!review) return fail("find temporary batch review");
    if (!waitForVerification(isExpectedChoice)) return fail("one row filter for temporary batch");
    if (!routeReview()) return false;
    if (review->property("originalCount").toInt() != 3 || review->property("includedCount").toInt() != 1 ||
        currentInputs() != paths) return fail("preview keeps original task scope");
    queryView.setProperty("text", QJSValue("a different source"));
    if (!waitForVerification([&] { return review->property("stale").toBool() && !review->property("canConfirm").toBool(); }) ||
        !invokeQml(batchReview, "close") || !waitForVerification([&] { return !review->property("visible").toBool(); }) ||
        currentInputs() != paths || controller.jobs().size() != beforeBatch)
        return fail("stale temporary selection must not apply or submit");

    queryView.setProperty("text", QJSValue("other"));
    const QVariantList subset{paths.at(1)};
    if (!waitForVerification(isExpectedChoice) || !routeReview() || !invokeQml(batchReview, "confirmReview") ||
        !waitForVerification([&] { return currentInputs() == subset && !review->property("visible").toBool(); }) ||
        controller.jobs().size() != beforeBatch ||
        !runTask(controller, [&] { return QMetaObject::invokeMethod(run, "clicked"); }))
        return fail("explicit temporary batch with one separately confirmed job");
    QFile batchReport(lastOutput(controller, "hashes.json").filePath());
    if (!batchReport.open(QIODevice::ReadOnly))
        return fail("temporary batch output unavailable");
    const auto hashed = QJsonDocument::fromJson(batchReport.readAll()).array();
    const auto expectedFile = QFileInfo(paths.at(1).toString()).canonicalFilePath();
    if (hashed.size() != 1 || expectedFile.isEmpty() ||
        QFileInfo(hashed.first().toObject().value("file").toString()).canonicalFilePath() != expectedFile)
        return fail("temporary batch must process only the chosen actual file");
    const auto added = report.fileName();
    const auto afterJob = controller.jobs().size();
    auto restored = paths;
    restored.append(added);
    if (!invokeQml(window, "addUrls", {engine.toScriptValue(QVariantList{QUrl::fromLocalFile(added)})}) ||
        !invokeQml(window, "beginInputBatchExit", {QJSValue("restore")}) ||
        !waitForVerification([&] { return review->property("canConfirm").toBool(); }) ||
        review->property("addedCount").toInt() != 1 || !invokeQml(batchReview, "confirmReview") ||
        !waitForVerification([&] { return currentInputs() == restored && !review->property("visible").toBool(); }) ||
        controller.jobs().size() != afterJob)
        return fail("restore original order and append one new input without running tools");
    qInfo("Temporary input batch verified: stale confirmation refused; explicit subset ran separately; original order restored with new input.");
    return true;
}

static bool verifyCsvRelationship(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    QTemporaryDir fixture;
    auto window = engine.newQObject(root);
    auto *output = root->findChild<QObject *>("outputDirectory");
    if (!fixture.isValid() || !output) return false;
    const auto originalInputs = window.property("inputs");
    const auto originalOutput = output->property("text");
    const auto restore = qScopeGuard([&] {
        window.setProperty("inputs", originalInputs);
        output->setProperty("text", originalOutput);
        invokeQml(window, "showCategory", {QJSValue(QStringLiteral("常用"))});
    });
    const auto leftPath = fixture.filePath("left.csv");
    const auto rightPath = fixture.filePath("lookup.tsv");
    const QByteArray leftBytes("id,name\n001,Alpha\n002,Beta\n001,Again\n");
    const QByteArray rightBytes("code\tteam\n001\tX\n090\tUnused\n");
    for (const auto &source : {qMakePair(leftPath, leftBytes), qMakePair(rightPath, rightBytes)}) {
        QFile file(source.first);
        if (!file.open(QIODevice::WriteOnly | QIODevice::NewOnly) ||
            file.write(source.second) != source.second.size()) return false;
    }
    if (!invokeQml(window, "reopenTool", {QJSValue("data.csv_join")}) ||
        window.property("selected").property("id").toString() != "data.csv_join" ||
        controller.helpEntry("data.csv_join").value("tips").toMap().value("left_keys").toString().isEmpty())
        return false;
    window.setProperty("inputs", engine.toScriptValue(QVariantList{leftPath, rightPath}));
    engine.newQObject(output).setProperty("text", QJSValue(fixture.filePath("outputs")));
    if (!invokeQml(window, "setParam", {QJSValue("left_keys"), QJSValue(R"(["id"] )")}) ||
        !invokeQml(window, "setParam", {QJSValue("right_keys"), QJSValue(R"(["code"] )")}) ||
        !runTask(controller, [&] { return invokeQml(window, "submitSelected"); }))
        return false;
    QFile outputCsv(lastOutput(controller, "csv-joined.csv").filePath());
    QFile counts(lastOutput(controller, "csv-join-counts.json").filePath());
    if (!outputCsv.open(QIODevice::ReadOnly) || !counts.open(QIODevice::ReadOnly)) return false;
    auto text = outputCsv.readAll();
    text.replace("\r\n", "\n");
    if (text != QByteArray::fromHex("efbbbf") +
                "\"id\",\"name\",\"team\"\n\"001\",\"Alpha\",\"X\"\n\"002\",\"Beta\",\"\"\n\"001\",\"Again\",\"X\"\n")
        return false;
    const auto summary = QJsonDocument::fromJson(counts.readAll()).object();
    if (summary.value("matched_left_rows").toInt() != 2 ||
        summary.value("unmatched_left_rows").toInt() != 1 || summary.value("unused_right_rows").toInt() != 1)
        return false;
    for (const auto &source : {qMakePair(leftPath, leftBytes), qMakePair(rightPath, rightBytes)}) {
        QFile file(source.first);
        if (!file.open(QIODevice::ReadOnly) || file.readAll() != source.second) return false;
    }
    qInfo("CSV relationship verified in the workbench: exact keys, left order, TSV lookup, counts and unchanged originals.");
    return true;
}

static bool verifyPageAndTableOutputs(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    QTemporaryDir samples;
    auto *output = root->findChild<QObject *>("outputDirectory");
    auto *readerObject = root->findChild<QObject *>("pdfReader");
    if (!samples.isValid() || !output || !readerObject) return false;
    auto window = engine.newQObject(root);
    auto reader = engine.newQObject(readerObject);
    const auto savedInputs = window.property("inputs");
    const auto savedOutput = output->property("text");
    const auto restore = qScopeGuard([&] {
        if (reader.property("visible").toBool()) invokeQml(reader, "close");
        window.setProperty("inputs", savedInputs);
        output->setProperty("text", savedOutput);
        invokeQml(window, "showCategory", {QJSValue(QStringLiteral("常用"))});
    });
    const auto pdf = samples.filePath(QStringLiteral("五页讲义.pdf"));
    {
        QPdfWriter writer(pdf);
        QPainter painter(&writer);
        if (!painter.isActive()) return false;
        for (int index = 1; index <= 5; ++index) {
            if (index > 1 && !writer.newPage()) return false;
            painter.drawText(600, 600, QStringLiteral("Original page %1").arg(index));
        }
    }
    const auto tsv = samples.filePath(QStringLiteral("月度宽表.tsv"));
    const auto tsvContents = QStringLiteral("编号\t一月\t二月\n001\t12\t\n002\t0\t34\n").toUtf8();
    {
        QFile source(tsv);
        if (!source.open(QIODevice::WriteOnly | QIODevice::NewOnly) || source.write(tsvContents) != tsvContents.size())
            return false;
    }
    const auto read = [](const QString &path) {
        QFile file(path);
        return file.open(QIODevice::ReadOnly) ? file.readAll() : QByteArray{};
    };
    const auto verifyRendered = [&](const QFileInfo &outputPdf, int pages) {
        return outputPdf.isFile() && invokeQml(reader, "open") &&
               invokeQml(reader, "openDocumentAt", {QJSValue(outputPdf.filePath()), QJSValue(0)}) &&
               waitForVerification([&] {
                   const auto image = reader.property("images").property(quint32(0)).toVariant().toUrl().toLocalFile();
                   return reader.property("sizes").property("length").toInt() == pages
                          && QFileInfo(image).isFile() && !controller.inspecting();
               }, 20000) && invokeQml(reader, "close") && waitForVerification([&] {
                   return !reader.property("visible").toBool();
               });
    };
    const auto originalPdf = read(pdf);
    if (originalPdf.isEmpty()) return false;
    const auto setUp = [&](const char *tool, const QString &path, const char *tip) {
        if (!invokeQml(window, "reopenTool", {QJSValue(tool)}) ||
            window.property("selected").property("id").toString() != QLatin1String(tool) ||
            controller.helpEntry(QString::fromLatin1(tool)).value("tips").toMap().value(tip).toString().isEmpty())
            return false;
        window.setProperty("inputs", engine.toScriptValue(QVariantList{path}));
        engine.newQObject(output).setProperty("text", QJSValue(samples.filePath("outputs")));
        return true;
    };
    const auto set = [&](const char *key, const QString &value) {
        return invokeQml(window, "setParam", {QJSValue(key), QJSValue(value)});
    };
    // Admission now starts a separate AppContainer before the task is queued.
    constexpr int pdfAdmissionAndTaskMs = 45000;
    if (!setUp("pdf.booklet", pdf, "paper") || !set("paper", "a4") || !set("binding", "right") ||
        !runTask(controller, [&] { return invokeQml(window, "submitSelected"); }, pdfAdmissionAndTaskMs))
        return false;
    if (!verifyRendered(lastOutput(controller, "booklet.pdf"), 4))
        return false;
    if (!setUp("data.csv_unpivot", tsv, "value_columns") ||
        !set("id_columns", QStringLiteral(R"(["编号"])")) ||
        !set("value_columns", QStringLiteral(R"(["二月","一月"])")) ||
        !set("skip_empty", "true") || !runTask(controller, [&] { return invokeQml(window, "submitSelected"); }))
        return false;
    auto csv = read(lastOutput(controller, "csv-unpivoted.csv").filePath());
    csv.replace("\r\n", "\n");
    if (csv != QByteArray::fromHex("efbbbf") +
               QStringLiteral("\"编号\",\"字段\",\"值\"\n\"001\",\"一月\",\"12\"\n"
                              "\"002\",\"二月\",\"34\"\n\"002\",\"一月\",\"0\"\n").toUtf8() ||
        read(pdf) != originalPdf || read(tsv) != tsvContents)
        return false;
    qInfo("PDF booklet and CSV unpivot verified through native workbench, real PDFium preview, ordered output and unchanged sources.");

    const auto spread = samples.filePath(QStringLiteral("试卷双页.pdf"));
    {
        QPdfWriter writer(spread);
        if (!writer.setPageOrientation(QPageLayout::Landscape)) return false;
        QPainter painter(&writer);
        if (!painter.isActive()) return false;
        const auto totalWidth = painter.viewport().width();
        painter.drawText(totalWidth / 4, 600, "LEFT page");
        painter.drawText(totalWidth * 3 / 4, 600, "RIGHT page");
    }
    const auto spreadOriginal = read(spread);
    if (spreadOriginal.isEmpty() || !setUp("pdf.split_spread", spread, "cut_percent") ||
        !set("cut_percent", "45") || !set("order", "right_first") ||
        !runTask(controller, [&] { return invokeQml(window, "submitSelected"); }, pdfAdmissionAndTaskMs) ||
        !verifyRendered(lastOutput(controller, "split-spread.pdf"), 2) || read(spread) != spreadOriginal)
        return false;
    const auto groupSource = samples.filePath(QStringLiteral("考核流水.tsv"));
    const auto groupBytes = QStringLiteral("编号\t金额\n001\t-0.1\n1\t2\n001\t-0.2\n003\t\n").toUtf8();
    {
        QFile file(groupSource);
        if (!file.open(QIODevice::WriteOnly | QIODevice::NewOnly) || file.write(groupBytes) != groupBytes.size())
            return false;
    }
    if (!setUp("data.csv_group", groupSource, "key_columns") ||
        !set("key_columns", QStringLiteral(R"(["编号"])")) ||
        !set("sum_column", QStringLiteral("金额")) ||
        !runTask(controller, [&] { return invokeQml(window, "submitSelected"); }))
        return false;
    auto grouped = read(lastOutput(controller, "csv-grouped.csv").filePath());
    grouped.replace("\r\n", "\n");
    if (grouped != QByteArray::fromHex("efbbbf") +
                   QStringLiteral("\"编号\",\"记录数\",\"求和值\",\"空值数\"\n\"001\",\"2\",\"-0.3\",\"0\"\n"
                                  "\"1\",\"1\",\"2\",\"0\"\n\"003\",\"1\",\"\",\"1\"\n").toUtf8() ||
        read(groupSource) != groupBytes)
        return false;
    qInfo("PDF spread split and CSV group summary verified: two real reading pages, exact negative decimal, distinct literal keys and no source edits.");
    return true;
}

static bool verifyHeaderWorkspaceMenu(QQmlApplicationEngine &engine, QObject *root)
{
    auto *button = root->findChild<QQuickItem *>("workspaceMenuButton");
    auto *popup = root->findChild<QObject *>("workspaceMenu");
    auto *viewer = root->findChild<QObject *>("documentViewer");
    if (!button || !popup || !viewer)
        return false;
    const auto click = [](QQuickItem *item) {
        auto *win = item ? item->window() : nullptr;
        if (!win || !item->isVisible() || !item->isEnabled() || item->width() < 1 || item->height() < 1)
            return false;
        const auto pos = item->mapToScene(item->boundingRect().center());
        if (!QRectF(0, 0, win->width(), win->height()).contains(pos))
            return false;
        for (auto type : {QEvent::MouseButtonPress, QEvent::MouseButtonRelease}) {
            QMouseEvent event(type, pos, win->mapToGlobal(pos), Qt::LeftButton,
                              type == QEvent::MouseButtonPress ? Qt::LeftButton : Qt::NoButton, Qt::NoModifier);
            QCoreApplication::sendEvent(win, &event);
        }
        return true;
    };
    if (!click(button) || !waitForVerification([&] { return popup->property("opened").toBool(); }))
        return false;
    const auto commands = engine.newQObject(root).property("workspaceCommands");
    auto menu = engine.newQObject(popup);
    const int count = menu.property("count").toInt();
    if (count != commands.property("length").toInt() || count <= 0)
        return false;
    QQuickItem *viewerRow = nullptr;
    for (int i = 0; i < count; ++i) {
        const auto spec = commands.property(i);
        auto *row = qobject_cast<QQuickItem *>(menu.property("itemAt").callWithInstance(menu, {i}).toQObject());
        if (!row || row->property("text").toString() != spec.property("label").toString() ||
            !row->isVisible() || !row->isEnabled() || row->width() < row->implicitWidth() - 1 || row->width() < 1)
            return false;
        if (spec.property("id").toString() == "viewer")
            viewerRow = row;
    }
    if (!click(viewerRow) || !waitForVerification([&] {
            return viewer->property("opened").toBool() && !popup->property("visible").toBool();
        }))
        return false;
    return invokeQml(engine.newQObject(viewer), "close") &&
           waitForVerification([&] { return !viewer->property("visible").toBool(); });
}

bool verifyWorkspaceUi(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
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
    if (!verifyHeaderWorkspaceMenu(engine, root))
        return reportFailure("open visible header workspace menu and select the document viewer by mouse");
    if (!verifyDocumentViewer(engine, root, controller, capture))
        return reportFailure("document viewer");
    if (!verifyInputAssistance(engine, root, controller, capture))
        return reportFailure("read-only CSV/PDF parameter assistance");
    if (!verifyToolNavigation(window, root, controller.tools()) || !capture("01-home-light"))
        return reportFailure("home favourites, category coverage or screenshot");
    write("themeMode", "dark");
    if (!capture("02-home-dark")) return reportFailure("dark home screenshot");

    // This fixture submits a real job. Keep the cold-start navigation
    // assertions above, before entering the ordinary workspace scenarios.
    if (!verifyResultReading(engine, root, controller, capture))
        return reportFailure("checked results and source comparison");

    const auto recommendationFixture = [&](const QString &name) {
        const auto path = files.filePath(name);
        QFile file(path);
        return file.open(QIODevice::WriteOnly | QIODevice::NewOnly) && file.write("fixture") == 7 ? path : QString{};
    };
    const auto recommendationIds = [&](const QVariantList &paths) {
        QStringList ids;
        const auto result = window.property("recommendationsFor").callWithInstance(window, {engine.toScriptValue(paths)});
        for (const auto &item : result.toVariant().toList())
            ids.append(item.toMap().value("id").toString());
        return ids;
    };
    const auto suggestionPdf = recommendationFixture("test.pdf");
    const auto suggestionOtherPdf = recommendationFixture("other.pdf");
    const auto suggestionPng = recommendationFixture("test.png");
    const auto suggestionSrt = recommendationFixture("test.srt");
    const auto suggestionVtt = recommendationFixture("test.vtt");
    if (suggestionPdf.isEmpty() || suggestionOtherPdf.isEmpty() || suggestionPng.isEmpty() ||
        suggestionSrt.isEmpty() || suggestionVtt.isEmpty() ||
        recommendationIds({suggestionPdf}).contains("pdf.merge") ||
        recommendationIds({suggestionPdf, suggestionOtherPdf}).value(0) != "pdf.merge" ||
        recommendationIds({suggestionPdf, suggestionPng}) != QStringList{"pdf.compose"} ||
        recommendationIds({suggestionSrt, suggestionVtt}).mid(0, 3) !=
            QStringList{"subtitle.convert", "subtitle.shift", "subtitle.transcript"})
        return reportFailure("preserve home recommendation order for PDF, mixed files and subtitles");
    if (!verifyShownInputFilter(engine, root, controller,
                                {suggestionPdf, suggestionOtherPdf, suggestionPng},
                                files.filePath("filtered-input-job")))
        return reportFailure("display filtering and explicitly chosen temporary batch");
    if (!verifyCsvRelationship(engine, root, controller))
        return reportFailure("CSV / TSV key association");
    if (!verifyPageAndTableOutputs(engine, root, controller))
        return reportFailure("PDF booklet/spread split or CSV unpivot/group");

    auto *workspaceObject = root->findChild<QObject *>("toolWorkspace");
    auto workspacePane = engine.newQObject(workspaceObject);
    const auto shortcuts = window.property("workspacesFor").callWithInstance(window, {QJSValue("PDF")});
    if (!workspaceObject || shortcuts.property("length").toInt() != 3 ||
        shortcuts.property(0).property("id").toString() != "pages" ||
        shortcuts.property(1).property("id").toString() != "reader" ||
        shortcuts.property(2).property("id").toString() != "pdf" ||
        !go("openWorkspace", "audio") || !workspaceObject->property("visible").toBool() ||
        workspacePane.property("selected").property("id").toString() != "audio.timeline" ||
        !invokeQml(workspacePane, "close"))
        return reportFailure("preserve catalog shortcuts and shared workspace navigation");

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
        !waitForVerification([&] { return !window.property("currentJobPreflight").property("error").toVariant().toString().isEmpty(); }) ||
        !QMetaObject::invokeMethod(run, "clicked") ||
        !waitForVerification([&] { return window.property("admissionPending").isNull(); }) ||
        controller.jobs().size() != beforePreflight)
        return reportFailure("job preflight rejects a file as destination without creating a job");
    const auto expectedPreflightError = window.property("currentJobPreflight").property("error").toString();
    const QVariantMap preset{{"name", "preflight fixture"}, {"tool", "image.convert"},
                             {"params", QVariantMap{{"format", "jpg"}}}};
    auto *presetManager = root->findChild<QObject *>("presetManager");
    if (!presetManager || !invokeQml(window, "openPresets") ||
        !invokeQml(window, "runPreset", {engine.toScriptValue(preset)}) ||
        controller.jobs().size() != beforePreflight ||
        !waitForVerification([&] { return presetManager->property("notice").toString() == expectedPreflightError; }) ||
        !presetManager->property("visible").toBool() ||
        !invokeQml(engine.newQObject(presetManager), "close"))
        return reportFailure("presets use the same preflight and keep an invalid submission in the dialog");
    const auto destination = files.filePath("output");
    output->setProperty("text", destination);
    if (preflightSummary->property("visible").toBool() ||
        !QMetaObject::invokeMethod(preflight, "clicked") ||
        !window.property("currentJobPreflight").property("error").toVariant().toString().isEmpty() ||
        !waitForVerification([&] { return window.property("currentJobPreflight").property("estimateKnown").toBool(); }) ||
        QFileInfo::exists(destination) || controller.jobs().size() != beforePreflight)
        return reportFailure("job preflight refresh is read-only and sums known inputs");
    if (!invokeQml(window, "setParam", {QJSValue("format"), QJSValue("jpg")}) ||
        !capture("04-convert-workbench") || !runTask(controller, [&] {
            return run->isEnabled() && QMetaObject::invokeMethod(run, "clicked");
        }))
        return reportFailure("process two images from the main action button");
    const auto task = controller.jobs().constLast().toMap();
    if (task.value("outputs").toList().size() != 2 || window.property("page").toString() != "tool" ||
        window.property("workspaceTask").property("task").property("taskId").toString() != task.value("taskId").toString() ||
        !capture("05-workspace-results"))
        return reportFailure("completed task stays in the same workspace and reports the exact job");
    for (const auto &entry : task.value("outputs").toList()) {
        const auto path = entry.toMap().value("path").toString();
        if (QFileInfo(path).suffix() != "jpg" || QImage(path).size() != photo.size())
            return reportFailure("verify converted JPEG output");
    }
    auto *sideCatalog = root->findChild<QObject *>("allToolsCatalog");
    auto *back = root->findChild<QObject *>("backToAllTools");
    if (!sideCatalog || !back || !QMetaObject::invokeMethod(back, "clicked") ||
        window.property("page").toString() != "catalog" || !sideCatalog->property("visible").toBool() ||
        window.property("inputs").toVariant().toList().size() != 2)
        return reportFailure("back to catalog without dropping file-first inputs");

    window.setProperty("inputs", engine.toScriptValue(QVariantList{}));
    if (!go("reopenTool", "image.convert") || run->isEnabled() ||
        window.property("params").property("format").toString() != "jpg")
        return reportFailure("tool-first entry with no premature submit and restored parameters");
    if (!invokeQml(window, "addUrls", {engine.toScriptValue(QVariantList{QUrl::fromLocalFile(first)})}) ||
        window.property("inputs").toVariant().toList().size() != 1 || !run->isEnabled())
        return reportFailure("tool-first allows later file import without changing settings");
    if (!go("reopenTool", "text.find_context") || run->isEnabled() ||
        window.property("currentCompatibility").property("state").toString() != "conflict" ||
        window.property("inputs").toVariant().toList().size() != 1)
        return reportFailure("incompatible tool preserves original selection and blocks submit");
    if (!go("reopenTool", "image.convert") || !run->isEnabled() ||
        window.property("params").property("format").toString() != "jpg")
        return reportFailure("round-trip tool switch restores in-session settings");

    auto results = engine.newQObject(root->findChild<QObject *>("taskResults"));
    const auto resultIndex = controller.jobs().size() - 1;
    const auto firstResult = task.value("outputs").toList().value(0).toMap().value("path").toString();
    const auto secondResult = task.value("outputs").toList().value(1).toMap().value("path").toString();
    const auto movedResult = secondResult + ".moved";
    const auto beforeReuse = window.property("inputs").toVariant().toList();
    const QVariantList batch{firstResult, secondResult};
    if (!invokeQml(results, "showJob", {QJSValue(int(resultIndex)), QJSValue(task.value("directory").toString())}) ||
        !invokeQml(results, "toggleMatches") || results.property("selected").toVariant().toList() != batch ||
        !QFile::rename(secondResult, movedResult) || !invokeQml(results, "useSelected") ||
        !results.property("visible").toBool() || results.property("issueCount").toInt() != 1 ||
        results.property("selected").toVariant().toList() != QVariantList{firstResult} ||
        results.property("notice").toString().isEmpty() || window.property("inputs").toVariant().toList() != beforeReuse)
        return reportFailure("a missing second result must not replace inputs with a partial selection");
    if (!invokeQml(results, "close") || !QDir().mkdir(secondResult) ||
        !invokeQml(window, "useWorkspaceOutputs", {QJSValue(int(resultIndex)), engine.toScriptValue(batch)}) ||
        !results.property("visible").toBool() || !results.property("items").property(1).property("typeChanged").toBool() ||
        window.property("inputs").toVariant().toList() != beforeReuse || !QDir().rmdir(secondResult) ||
        !QFile::rename(movedResult, secondResult) || !invokeQml(results, "recheck") ||
        results.property("issueCount").toInt() || results.property("selected").property("length").toInt() ||
        !invokeQml(results, "close"))
        return reportFailure("workspace result handoff reviews a file replaced by a folder and refreshes without auto-selecting");
    qInfo("Result handoff passed: moved second JPEG and wrong type both preserve inputs; restored result rechecked.");

    auto handoff = engine.newQObject(root->findChild<QObject *>("resultInputReview"));
    auto *cancelHandoff = root->findChild<QObject *>("cancelResultInputs");
    auto *replaceHandoff = root->findChild<QObject *>("replaceWithResultInputs");
    if (!cancelHandoff || !replaceHandoff || !handoff.isObject() ||
        !invokeQml(results, "showJob", {QJSValue(int(resultIndex)), QJSValue(task.value("directory").toString())}) ||
        !invokeQml(results, "choose", {QJSValue(firstResult), QJSValue(true)}) ||
        !invokeQml(results, "useSelected") || !handoff.property("visible").toBool() ||
        window.property("inputs").toVariant().toList() != beforeReuse ||
        !QMetaObject::invokeMethod(cancelHandoff, "clicked") ||
        !waitForVerification([&] { return !handoff.property("visible").toBool(); }) ||
        !results.property("visible").toBool() || window.property("inputs").toVariant().toList() != beforeReuse ||
        results.property("selected").toVariant().toList() != QVariantList{firstResult} ||
        !invokeQml(results, "useSelected") || !handoff.property("actionable").toBool() ||
        !QMetaObject::invokeMethod(replaceHandoff, "clicked") || window.property("page").toString() != "catalog" ||
        window.property("inputs").toVariant().toList() != QVariantList{firstResult})
        return reportFailure("review/cancel/preserve selection, then explicitly replace input in the file workspace");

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
    if (!go("showCategory", QStringLiteral("全部工具")) || !capture("10-workspace-compact"))
        return reportFailure("catalog and central canvas at small size");
    auto *sidePanel = root->findChild<QQuickItem *>("workspaceSidePanel");
    if (!sidePanel || !waitForVerification([&] {
            return sidePanel->isVisible() && sidePanel->width() <= 360 &&
                   sidePanel->mapToScene(QPointF(sidePanel->width(), 0)).x() <= view->width() + 1;
        }))
        return reportFailure("compact sidebar width");
    window.setProperty("inspectorHidden", true);
    if (sidePanel->isVisible() || !capture("10b-workspace-folded"))
        return reportFailure("hide workspace sidebar");
    window.setProperty("inspectorHidden", false);
    if (!sidePanel->isVisible())
        return reportFailure("restore workspace sidebar");
    window.setProperty("inputs", engine.toScriptValue(QVariantList{}));
    if (!go("reopenTool", "doc.markdown") || !window.property("inlineMarkdown").toBool() ||
        !waitForVerification([&] { return root->findChild<QObject *>("workspaceMarkdownInput") != nullptr; }))
        return reportFailure("open a source-free tool in the central workspace");
    window.setProperty("workspaceMarkdownDraft", QStringLiteral("# 万象工作台\n\n离线编辑"));
    if (!invokeQml(window, "setParam", {QJSValue("format"), QJSValue("md")}) ||
        !runTask(controller, [&] { return run->isEnabled() && QMetaObject::invokeMethod(run, "clicked"); }) ||
        controller.jobs().constLast().toMap().value("toolId") != "doc.markdown")
        return reportFailure("source-free Markdown submits via existing worker");
    if (!go("showSettings", "appearance") || !capture("10-settings-compact"))
        return reportFailure("settings at small size");
    auto settings = engine.newQObject(root->findChild<QObject *>("appearanceSettings"));
    const auto preferred = files.filePath("preferred");
    if (!go("showSettings", "output") || !invokeQml(settings, "outputSelected", {QJSValue(preferred)}) ||
        output->property("text").toString() != preferred || !go("showCategory", QStringLiteral("常用")) ||
        !capture("11-home-compact") || !verifyCommandPalette(engine, root) || !capture("12-tool-compact"))
        return reportFailure("settings apply, compact window and keyboard command");
    const auto noExtension = recommendationFixture("README");
    const auto tsv = recommendationFixture("records.TSV");
    if (noExtension.isEmpty() || tsv.isEmpty() || !recommendationIds({noExtension}).isEmpty() ||
        recommendationIds({tsv}).contains("data.convert") ||
        !recommendationIds({files.path()}).contains("folder.tree_inventory"))
        return reportFailure("distinguish folders, extensionless files and unsupported TSV conversions");

    // Exercise real registry data through both Ctrl+K entry types and the
    // two shared queue paths. A known conflict must not enqueue or lose files.
    const auto beforeAdmission = controller.jobs().size();
    const auto wrong = QVariantList{suggestionPng};
    const auto presetSpec = QVariantMap{{"tool", "text.find_context"}, {"params", QVariantMap{}}};
    window.setProperty("inputs", engine.toScriptValue(wrong));
    auto toolSpec = window.property("presetTools").callWithInstance(window, {engine.toScriptValue(presetSpec)}).property(0);
    const QVariantMap command{{"kind", "tool"}, {"tool", toolSpec.toVariant()}};
    if (!invokeQml(window, "runCommand", {engine.toScriptValue(command)}) ||
        window.property("currentCompatibility").property("reason").toString() != "suffix" || run->isEnabled() ||
        !invokeQml(window, "addStep") || window.property("workflowReady").toBool() ||
        !invokeQml(window, "runPreset", {engine.toScriptValue(presetSpec)}) ||
        !invokeQml(workspacePane, "show", {QJSValue("test"), engine.toScriptValue(QStringList{"text.find_context"}),
                                           engine.toScriptValue(wrong)}) ||
        workspacePane.property("admissible").toBool() || !invokeQml(workspacePane, "runOperation") ||
        !workspaceObject->property("visible").toBool() || !invokeQml(workspacePane, "close") ||
        window.property("inputs").toVariant().toList() != wrong || controller.jobs().size() != beforeAdmission)
        return reportFailure("admission conflict across commands, grouped workspace, preset and linear workflow");
    const auto txt = recommendationFixture("input.TXT");
    window.setProperty("inputs", engine.toScriptValue(QVariantList{txt}));
    if (txt.isEmpty() || !window.property("workflowReady").toBool() || !run->isEnabled())
        return reportFailure("admission updates when replacing incompatible inputs");

    window.setProperty("steps", engine.toScriptValue(QVariantList{}));
    window.setProperty("inputs", engine.toScriptValue(QVariantList{}));
    const QVariantMap create{{"name", "template"}, {"tool", "doc.template"}, {"params", QVariantMap{}}};
    if (!runTask(controller, [&] { return invokeQml(window, "runPreset", {engine.toScriptValue(create)}); }) ||
        !lastOutput(controller, QStringLiteral("文档模板.md")).isFile())
        return reportFailure("submit a source-free preset without adding a dummy file");
    qInfo("Input admission passed: catalog, grouped workspace, presets, linear workflow and real template output.");
    const auto checkRoot = files.filePath(QStringLiteral("交付样本"));
    const auto sampleFile = files.filePath(QStringLiteral("交付样本/文件.txt"));
    if (!QDir().mkpath(checkRoot) || recommendationFixture(QStringLiteral("交付样本/文件.txt")) != sampleFile ||
        !go("showCategory", QStringLiteral("全部工具")))
        return reportFailure("prepare delivery verification fixtures");
    const auto deliveryJob = [&](const QString &id, const QVariantList &paths, const QString &option = QString{},
                                 const QString &key = QStringLiteral("mode")) {
        window.setProperty("inputs", engine.toScriptValue(paths));
        return go("reopenTool", id) &&
               (option.isEmpty() || invokeQml(window, "setParam", {QJSValue(key), QJSValue(option)})) &&
               runTask(controller, [&] { return run->isEnabled() && QMetaObject::invokeMethod(run, "clicked"); }) &&
               controller.jobs().constLast().toMap().value("toolId") == id;
    };
    const auto lastVerdict = [&](const QString &name) {
        QFile result(lastOutput(controller, name).absoluteFilePath());
        return result.open(QIODevice::ReadOnly) ?
            QJsonDocument::fromJson(result.readAll()).object().value("verdict").toString() : QString{};
    };
    if (!deliveryJob("file.zip_handoff", {checkRoot}))
        return reportFailure("queue real delivery ZIP");
    const auto archive = lastOutput(controller, "handoff.zip").absoluteFilePath();
    if (!recommendationIds({archive}).contains("file.verify_zip_handoff") ||
        !deliveryJob("file.verify_zip_handoff", {archive}) ||
        lastVerdict(QStringLiteral("交付核验-一致.json")) != "match")
        return reportFailure("queue ZIP verification");
    const auto zipReport = lastOutput(controller, QStringLiteral("交付核验-一致.json")).absoluteFilePath();
    if (!deliveryJob("folder.file_hash_manifest", {checkRoot}))
        return reportFailure("create folder manifest");
    const auto manifest = lastOutput(controller, "folder-sha256.json").absoluteFilePath();
    window.setProperty("inputs", engine.toScriptValue(QVariantList{manifest, archive}));
    if (!go("reopenTool", "folder.verify_hash_manifest") || run->isEnabled() ||
        window.property("currentCompatibility").property("reason").toString() != "file-and-folder" ||
        !deliveryJob("folder.verify_hash_manifest", {checkRoot, manifest}) ||
        lastVerdict(QStringLiteral("交付核验-一致.json")) != "match")
        return reportFailure("accept only folder plus manifest in workbench");
    QFile edited(sampleFile);
    if (!edited.open(QIODevice::WriteOnly | QIODevice::Truncate) || edited.write("changed") != 7)
        return reportFailure("write changed same-size file");
    edited.close();
    if (!deliveryJob("folder.verify_hash_manifest", {manifest, checkRoot}) ||
        lastVerdict(QStringLiteral("交付核验-有差异.json")) != "differences")
        return reportFailure("show changed transfer as a difference, not a match");
    qInfo("Delivery verification passed: recommend ZIP, run both verifiers and detect same-size edit from the actual UI.");

    const auto folderReport = lastOutput(controller, QStringLiteral("交付核验-有差异.json")).absoluteFilePath();
    if (!deliveryJob("file.collect_delivery_reports", {zipReport, folderReport}))
        return reportFailure("queue combined delivery review");
    QFile combined(lastOutput(controller, QStringLiteral("交付核验汇总-有差异.txt")).absoluteFilePath());
    if (!combined.open(QIODevice::ReadOnly))
        return reportFailure("open anonymous handoff summary");
    const auto summary = QString::fromUtf8(combined.readAll());
    if (!summary.contains(QStringLiteral("内容不同 1")) ||
        !summary.contains(QStringLiteral("报告 2（目录清单）")) ||
        summary.contains(QStringLiteral("文件.txt")) || summary.contains(checkRoot))
        return reportFailure("verify counts and anonymization in actual output file");
    if (!deliveryJob("folder.file_hash_manifest", {checkRoot}))
        return reportFailure("record the second directory version");
    const auto secondManifest = lastOutput(controller, "folder-sha256.json").absoluteFilePath();
    if (!deliveryJob("folder.compare_hash_manifests", {manifest, secondManifest}))
        return reportFailure("queue two-manifest comparison");
    QFile diff(lastOutput(controller, QStringLiteral("目录清单对比-有差异.json")).absoluteFilePath());
    if (!diff.open(QIODevice::ReadOnly))
        return reportFailure("open manifest differences");
    const auto comparison = QJsonDocument::fromJson(diff.readAll()).object();
    if (comparison.value("counts").toObject().value("changed").toInt() != 1 ||
        comparison.value("details").toArray().size() != 0)
        return reportFailure("verify same-size change and private default output from the desktop");
    qInfo("Delivery review passed: batch summary and offline manifest comparison, with anonymous outputs.");
    const auto verifyId = QStringLiteral("folder.verify_hash_manifest");
    if (!recommendationIds({manifest, checkRoot}).contains(verifyId) ||
        recommendationIds({manifest, noExtension}).contains(verifyId) ||
        !deliveryJob(verifyId, {manifest, checkRoot}, QStringLiteral("生成补交单（含相对路径和摘要）")))
        return reportFailure("recommend and prepare a delivery checklist");
    const auto checklist = lastOutput(controller, QStringLiteral("补交单-待补交.json")).absoluteFilePath();
    const auto resendSource = files.filePath(QStringLiteral("发送方目录"));
    if (!QDir().mkpath(resendSource) || recommendationFixture(QStringLiteral("发送方目录/文件.txt")).isEmpty() ||
        recommendationFixture(QStringLiteral("发送方目录/不应发送.txt")).isEmpty() ||
        !deliveryJob(verifyId, {checklist, resendSource}, QStringLiteral("按补交单另存副本（不覆盖）")))
        return reportFailure("stage only requested files from the sender directory");
    const auto retryRoot = lastOutput(controller, QStringLiteral("补交副本"));
    if (!retryRoot.isDir() || !edited.open(QIODevice::ReadOnly) || edited.readAll() != "changed" ||
        !deliveryJob(verifyId, {retryRoot.absoluteFilePath(), checklist}, QStringLiteral("复核独立补交目录")) ||
        lastVerdict(QStringLiteral("补交复核-补交项一致.json")) != "subset_match")
        return reportFailure("recheck only corrected files in an independent directory");
    qInfo("Supplement UI passed: requested, staged from sender and independently rechecked; receiver unchanged.");
    const auto recheck = lastOutput(controller, QStringLiteral("补交复核-补交项一致.json")).absoluteFilePath();
    if (!deliveryJob("file.collect_delivery_reports", {recheck}, QStringLiteral("匿名补交回执（单份复核）"),
                     QStringLiteral("detail")))
        return reportFailure("export a single anonymous supplement receipt");
    QFile anonymous(lastOutput(controller, QStringLiteral("匿名补交回执-补交项一致.txt")).absoluteFilePath());
    if (!anonymous.open(QIODevice::ReadOnly))
        return reportFailure("read the anonymous supplement receipt");
    const auto receiptText = QString::fromUtf8(anonymous.readAll());
    if (!receiptText.contains(QStringLiteral("补交单共 1 项：一致 1")) ||
        !receiptText.contains(QStringLiteral("不代表整批通过")) ||
        receiptText.contains(QStringLiteral("文件.txt")) || receiptText.contains(recheck))
        return reportFailure("check the scope and privacy of supplement receipts");
    qInfo("Supplement receipt passed: one subset, no file names, no whole-delivery claim.");


    if (!verifyTaskDrafts(engine, root, controller, capture)) return reportFailure("task drafts");
    if (!verifyRenameRecheck(engine, root, controller)) return reportFailure("reviewed rename and fresh confirmation");
    if (!verifyFolderIntake(engine, root, controller)) return reportFailure("folder content selection");
    qInfo() << "Workspace UI passed: categories, file drop, image conversion, history, favourites, workflow and settings at device scale"
            << view->devicePixelRatio();
    return true;
}

// Offline smoke for the installed QML, controller and bundled Go binary.
bool verifyNetworkMedia(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    auto window = engine.newQObject(root);
    auto *page = root->findChild<QObject *>("networkPage");
    auto *service = qobject_cast<NetworkMedia *>(controller.networkMedia());
    if (!page || !service || !invokeQml(window, "showCategory", {QJSValue("网络媒体")}) ||
        !waitForVerification([&] { return page->property("visible").toBool() && !service->browsers().isEmpty(); }))
        return false;
    auto view = engine.newQObject(page);
    const auto count = [&] { return view.property("chosenLinks").property("length").toInt(); };
    const auto before = controller.jobs().size();
    service->parse("分享 https://www.douyin.com/video/7123456789123456789?test=1,"
                   "https://www.douyin.com/video/7123456789123456789;https://v.douyin.com/Test123/");
    if (!waitForVerification([&] { return !service->pending() && count() == 2; })) return false;
    auto *invert = page->findChild<QObject *>("mediaInvert");
    if (!invert || !QMetaObject::invokeMethod(invert, "click") || count() != 0) return false;
    QTemporaryDir scratch;
    if (!scratch.isValid()) return false;
    QFile file(scratch.filePath("分享.txt"));
    if (!file.open(QIODevice::WriteOnly) || file.write("https://v.douyin.com/Test123/") < 0) return false;
    file.close();
    service->importTxt(QUrl::fromLocalFile(file.fileName()));
    if (!waitForVerification([&] { return !service->pending() && count() == 1; })) return false;
    qInfo() << "Network media offline IPC OK" << QCoreApplication::applicationFilePath()
            << QCoreApplication::applicationVersion() << service->browsers();
    return controller.jobs().size() == before && !service->live();
}

bool verifyDesktop(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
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
    if (!verifyLibrarySuite(engine, root, controller)) return false;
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
    if (!window.property("workflowReady").toBool()) { qWarning("Two-input workflow did not become eligible."); return false; }
    if (!verifyWorkbench(engine, root, controller)) { qWarning("Workbench self-test failed."); return false; }
    if (!verifySubtitles(engine, root, controller)) { qWarning("Subtitle pipeline self-test failed."); return false; }
    if (!verifyWorkerFailure(controller)) { qWarning("Missing-input worker diagnostics self-test failed."); return false; }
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
    if (!historyWorks || !verifyApplicationLogUi(engine, root, controller) ||
        !verifyScopedLogUi(engine, root, controller) || !verifyTaskHistoryFilters(engine, root, controller) ||
        !verifyAutomation(engine, root, controller) || !verifyAutomationBacklog()) {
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

} // namespace SelfTest
