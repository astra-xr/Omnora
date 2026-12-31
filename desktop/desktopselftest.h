#pragma once

#include <QtGlobal>
#include <functional>

class Controller;
class QObject;
class QQmlApplicationEngine;
class QString;

// Installed self-test entry points. Startup owns argument parsing and exit codes.
namespace SelfTest {
bool verifyDesktop(QQmlApplicationEngine &engine, QObject *root, Controller &controller);
bool verifyPdfWorkbench(QQmlApplicationEngine &engine, QObject *root, Controller &controller);
bool verifyReadingAndImageWorkbenches(QQmlApplicationEngine &engine, QObject *root, Controller &controller);
bool benchmarkPdfPages(QQmlApplicationEngine &engine, QObject *root, Controller &controller);
bool verifyVisualUi(QQmlApplicationEngine &engine, QObject *root, Controller &controller);
bool verifyToolHelp(QQmlApplicationEngine &engine, QObject *root, Controller &controller);
bool verifyReviewWorkflow(QQmlApplicationEngine &engine, QObject *root, Controller &controller);
bool verifyFolderIntake(QQmlApplicationEngine &engine, QObject *root, Controller &controller);
bool verifyNetworkMedia(QQmlApplicationEngine &engine, QObject *root, Controller &controller);
bool verifyWorkspaceUi(QQmlApplicationEngine &engine, QObject *root, Controller &controller);
bool verifyStudyArchive(QQmlApplicationEngine &engine, QObject *root, Controller &controller, const QString &taskDirectory);
bool verifyLibraryWorkflow(QQmlApplicationEngine &engine, QObject *root, Controller &controller);
bool verifyNativePlugins(QQmlApplicationEngine &engine, QObject *root, Controller &controller);
bool verifyImagePrivacy(QQmlApplicationEngine &engine, QObject *root, Controller &controller);
bool waitForVerification(const std::function<bool()> &condition, int timeout = 10000);
bool verifyTaskStorage(const QString &directory);
bool verifyTaskEventMigration(const QString &directory);
bool verifyTaskArtifacts(const QString &directory);
bool verifyCommittedRecovery(const QString &directory);
bool verifyQueue(Controller &controller);
bool verifyRecoverySuite(const QString &directory);
#ifdef Q_OS_WIN
bool verifyPdfSoak(QQmlApplicationEngine &engine, QObject *root, Controller &controller);
bool verifyWorkerProcessTrees();
#endif
} // namespace SelfTest
