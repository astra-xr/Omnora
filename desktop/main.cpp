#include <QApplication>
#include <QDebug>
#include <QDir>
#include <QFileInfo>
#include <QFont>
#include <QFontDatabase>
#include <QIcon>
#include <QMenu>
#include <QQmlApplicationEngine>
#include "qml/visual/LabOptics.h"
#include <QQmlContext>
#include <QQuickStyle>
#include <QQuickWindow>
#include <QSettings>
#include <QStandardPaths>
#include <QSystemTrayIcon>
#include <QTemporaryDir>
#include <QTimer>

#include "controller.h"
#include "workspaces.h"
#include <QElapsedTimer>
#include <QThread>
#include "appupdate.h"
#include "desktopselftest.h"
#ifdef Q_OS_WIN
#include "windowframe_win.h"
#include "powerresumefilter_win.h"
#endif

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
    const bool verifyRecovery = options.contains("--verify-recovery");
    const bool verifyNativeMode = options.contains("--verify-native-plugins");
    const bool verifyImagePrivacyMode = options.contains("--verify-image-privacy");
    const bool verifyVisualUiMode = options.contains("--verify-visual-ui");
    const bool verifyFolderIntakeMode = options.contains("--verify-folder-intake");
    const bool verifyShiguang = options.contains("--verify-shiguang");
    const bool verifyWindows = options.contains("--verify-workspaces") || verifyShiguang;
    const bool verifyNetworkMode = options.contains("--verify-network-media");
    const bool verifyUiMode = options.contains("--verify-ui");
    const bool verifyPdfWorkbench = options.contains("--verify-pdf-workbench");
    const bool verifyPdfReader = options.contains("--verify-pdf-reader");
    const bool verifyHelpMode = options.contains("--verify-help");
    const bool verifyReviewWorkflowMode = options.contains("--verify-review-workflow");
    const bool benchmarkPdf = options.contains("--bench-pdf-pages");
    const bool verifyStudyArchiveMode = options.contains("--verify-study-archive");
    const bool verifyLibraryWorkflowMode = options.contains("--verify-library-workflow");
    const bool verifyTaskQueue = options.contains("--verify-queue");
    const bool verifyTray = options.contains("--verify-tray");
#ifdef Q_OS_WIN
    const bool verifyReadingSoak = options.contains("--verify-pdf-soak");
#else
    const bool verifyReadingSoak = false;
#endif
    const bool showPresets = options.contains("--quick-presets");
    const bool verify = verifyQuick || verifyPresets || verifyImport || verifyInstall || verifyRuntime || verifyPdfWorkbench || verifyPdfReader ||
                        verifyWindows || verifyNativeMode || verifyImagePrivacyMode || verifyNetworkMode || verifyUiMode || verifyHelpMode || verifyReviewWorkflowMode || verifyVisualUiMode || verifyLibraryWorkflowMode ||
                        verifyTaskQueue || verifyStudyArchiveMode || verifyFolderIntakeMode || verifyReadingSoak || verifyTray || verifyRecovery || benchmarkPdf;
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
        if (verifyRecovery)
            return SelfTest::verifyRecoverySuite(verificationSettings->path()) ? 0 : 15;
        if (verifyRuntime &&
            (!SelfTest::verifyTaskStorage(verificationSettings->filePath("storage-check")) ||
             !SelfTest::verifyTaskEventMigration(verificationSettings->filePath("storage-v1")) ||
             !SelfTest::verifyTaskArtifacts(verificationSettings->filePath("storage-v2")) ||
             !SelfTest::verifyCommittedRecovery(verificationSettings->filePath("commit-recovery")))) {
            qWarning("Task storage migration, recovery, artifact records, or password protection failed.");
            return 3;
        }
#ifdef Q_OS_WIN
        if (verifyRuntime && !SelfTest::verifyWorkerProcessTrees()) {
            qWarning("Windows worker process-tree cleanup failed.");
            return 6;
        }
#endif
    }
    const auto localData = QStandardPaths::writableLocation(QStandardPaths::GenericDataLocation);
    const auto taskDirectory = verify ? verificationSettings->filePath("history") :
                               localData.isEmpty() ? QString{} : QDir(localData).filePath("Omnora");
    Controller controller(taskDirectory);
    AppUpdate appUpdater(!verify);
    Workspaces workspaces(verifyWindows);
#ifdef Q_OS_WIN
    PowerResumeFilter powerResume([&] { controller.resetFlowObservations(); });
#endif
    registerLabOptics();
    QQmlApplicationEngine engine;
    QMenu trayMenu;
    QSystemTrayIcon tray(app.windowIcon());
    tray.setToolTip(QStringLiteral("万象 · 自动触发规则正在后台运行"));
    tray.setContextMenu(&trayMenu);
    engine.rootContext()->setContextProperty("trayAvailable", (!verify || verifyTray) && QSystemTrayIcon::isSystemTrayAvailable());
    engine.rootContext()->setContextProperty("workspaceHost", &workspaces);
    engine.rootContext()->setContextProperty("backend", &controller);
    engine.rootContext()->setContextProperty("appUpdater", &appUpdater);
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
            auto *root = engine.rootObjects().constFirst();
            if (verifyWindows) {
                auto entries = workspaces.entries();
                auto *button = root->findChild<QObject *>(verifyShiguang ? "openShiguang" : "openWorkWindow");
                if (verifyShiguang) {
                    entries = {QVariantMap{{"id","shiguang"}, {"title","网络媒体"}}};
                    auto search = engine.newQObject(root).property("activateSearch");
                    search.callWithInstance(engine.newQObject(root), {QJSValue(QStringLiteral("哔哩哔哩"))});
                    if (root->property("page").toString() != "network") { app.exit(24); return; }
                    qInfo() << "Shiguang found in global search" << app.applicationFilePath();
                }
                if (!button || (!verifyShiguang && entries.size() != 3)) { app.exit(23); return; }
                for (int round = 0; round < 2; ++round) {
                    for (const auto &value : entries) {
                        const auto item = value.toMap();
                        const auto id = item.value("id").toString();
                        auto phase = [&]{ return workspaces.states().value(id).toMap().value("phase").toString(); };
                        auto wait = [&](const QString &desired) {
                            QElapsedTimer elapsed;
                            elapsed.start();
                            while (phase() != desired && elapsed.elapsed() < 70000) {
                                if (phase() == "error" || phase() == "other") break;
                                QCoreApplication::processEvents(QEventLoop::AllEvents, 50);
                                QThread::msleep(20);
                            }
                            return phase() == desired;
                        };
                        const auto route = engine.newQObject(root).property("runCommand");
                        auto navigate = route;
                        if (!verifyShiguang) navigate.callWithInstance(engine.newQObject(root), {engine.toScriptValue(item)});
                        QCoreApplication::processEvents();
                        if (root->property("page").toString() != (verifyShiguang ? "network" : "workWindow") ||
                            root->property("category") != item.value("title") ||
                            !button->property("enabled").toBool() || !QMetaObject::invokeMethod(button, "click") ||
                            phase() != "opening" || workspaces.launch(id, false) ||
                            !wait("running") || !wait("idle")) {
                            qWarning() << "Workspace verification failed" << id << workspaces.states();
                            app.exit(23);
                            return;
                        }
                        qInfo() << "Authenticated browser opened and exited" << id << round + 1;
                    }
                }
                const auto manifest = qEnvironmentVariable("OMNORA_TEST_HANDOFF");
                if (verifyShiguang && !manifest.isEmpty()) {
                    auto *dialog = root->findChild<QObject *>("mediaHandoff");
                    auto *confirm = root->findChild<QObject *>("confirmMediaFiles");
                    auto waitFor = [](auto condition) {
                        QElapsedTimer elapsed;
                        elapsed.start();
                        while (!condition() && elapsed.elapsed() < 35000) {
                            QCoreApplication::processEvents(QEventLoop::AllEvents, 50);
                            QThread::msleep(20);
                        }
                        return condition();
                    };
                    if (!dialog || !confirm) { qWarning("Missing handoff controls"); app.exit(25); return; }
                    auto obj = engine.newQObject(dialog);
                    auto window = engine.newQObject(root);
                    auto original = engine.newArray(1);
                    original.setProperty(0, QJSValue(app.applicationFilePath()));
                    window.setProperty("inputs", original);
                    int expected = 1;
                    for (int pass = 0; pass < 3; ++pass) {
                        obj.setProperty("manifest", manifest);
                        obj.property("open").callWithInstance(obj);
                        obj.property("check").callWithInstance(obj, {QJSValue(QFileInfo(manifest).absolutePath())});
                        if (!waitFor([&]{return !obj.property("checking").toBool();}) || !confirm->property("enabled").toBool()) {
                            qWarning() << "Preview failed" << obj.property("problem").toString();
                            app.exit(26); return;
                        }
                        auto files = obj.property("preview").property("files");
                        const int count = files.property("length").toInt();
                        if (pass == 0) obj.property("reject").callWithInstance(obj);
                        else {
                            expected = 1 + count;
                            QMetaObject::invokeMethod(confirm, "click");
                        }
                        if (!count || !waitFor([&]{return !obj.property("visible").toBool();}) ||
                            window.property("inputs").property("length").toInt() != expected ||
                            window.property("inputs").property(0).toString() != app.applicationFilePath()) {
                            qWarning() << "Handoff count or original input mismatch" << pass << count << obj.property("problem").toString();
                            app.exit(27); return;
                        }
                        for (int index = 1; index < expected; ++index) {
                            if (window.property("inputs").property(index).toString() != files.property(index-1).toString()) {
                                app.exit(28); return;
                            }
                        }
                    }
                    qInfo() << "Cancel, append and duplicate import verified, added" << expected - 1;
                }
                app.exit(0);
                return;
            }
            if (verifyInstall) {
                const auto *label = root->findChild<QObject *>(QStringLiteral("aboutVersion"));
                const auto displayed = label ? label->property("text").toString() : QString{};
                const bool versionOk = !app.applicationVersion().isEmpty() &&
                    displayed == app.applicationDisplayName() + " " + app.applicationVersion();
                qInfo() << "Installed About label:" << displayed << app.applicationFilePath();
                app.exit(controller.historyWarning().isEmpty() && versionOk ? 0 : 3);
                return;
            }
            if (verifyPdfReader) {
                const bool passed = SelfTest::verifyReadingAndImageWorkbenches(engine, root, controller);
                if (!passed)
                    qWarning("PDF reader and image workbench regression checks failed.");
                app.exit(passed ? 0 : 3);
                return;
            }
            if (verifyPdfWorkbench) {
                app.exit(SelfTest::verifyPdfWorkbench(engine, root, controller) ? 0 : 3);
                return;
            }
            if (verifyStudyArchiveMode) {
                app.exit(SelfTest::verifyStudyArchive(engine, root, controller, taskDirectory) ? 0 : 18);
                return;
            }
            if (verifyLibraryWorkflowMode) {
                app.exit(SelfTest::verifyLibraryWorkflow(engine, root, controller) ? 0 : 14);
                return;
            }
            if (benchmarkPdf) {
                app.exit(SelfTest::benchmarkPdfPages(engine, root, controller) ? 0 : 16);
                return;
            }
            if (verifyVisualUiMode) {
                app.exit(SelfTest::verifyVisualUi(engine, root, controller) ? 0 : 17);
                return;
            }
            if (verifyHelpMode) {
                app.exit(SelfTest::verifyToolHelp(engine, root, controller) ? 0 : 19);
                return;
            }
            if (verifyReviewWorkflowMode) {
                app.exit(SelfTest::verifyReviewWorkflow(engine, root, controller) ? 0 : 20);
                return;
            }
            if (verifyFolderIntakeMode) {
                app.exit(SelfTest::verifyFolderIntake(engine, root, controller) ? 0 : 21);
                return;
            }
            if (verifyNetworkMode) {
                app.exit(SelfTest::verifyNetworkMedia(engine, root, controller) ? 0 : 22);
                return;
            }
            if (verifyUiMode) {
                app.exit(SelfTest::verifyWorkspaceUi(engine, root, controller) ? 0 : 13);
                return;
            }
            if (verifyImagePrivacyMode) {
                app.exit(SelfTest::verifyImagePrivacy(engine, root, controller) ? 0 : 12);
                return;
            }
            if (verifyNativeMode) {
                if (qEnvironmentVariableIsEmpty("FORMABOX_VERIFY_NATIVE_FIXTURES")) {
                    qWarning("Signed fixture directory is required for --verify-native-plugins.");
                    app.exit(11);
                } else {
                    app.exit(SelfTest::verifyNativePlugins(engine, root, controller) ? 0 : 11);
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
                const bool hidden = SelfTest::waitForVerification([&] { return !window->isVisible() && tray.isVisible(); });
                trayMenu.actions().first()->trigger();
                const bool restored = window->isVisible() && !tray.isVisible();
                if (hidden && restored) qInfo("System tray checks passed: close to tray and restore main window.");
                app.exit(hidden && restored ? 0 : 10);
                return;
            }
#ifdef Q_OS_WIN
            if (verifyReadingSoak) {
                app.exit(SelfTest::verifyPdfSoak(engine, root, controller) ? 0 : 9);
                return;
            }
#endif
            if (verifyTaskQueue) {
                app.exit(SelfTest::verifyQueue(controller) ? 0 : 7);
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
            if (verifyImport && !verifyRuntime) {
                if (launchPassed)
                    qInfo("Send To import verified: both command-line files reached the workspace.");
                app.exit(launchPassed ? 0 : 3);
                return;
            }
            const bool passed = launchPassed && SelfTest::verifyDesktop(engine, root, controller);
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
