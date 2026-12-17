// An actual worker and its child hold independent OS resources. Check lock
// release rather than PID disappearance: orphan zombies may not be reaped yet.
#include "workerprocess.h"
#include <QCoreApplication>
#include <QDeadlineTimer>
#include <QFile>
#include <QFileInfo>
#include <QTemporaryDir>
#include <QThread>
#include <cstdio>
#ifdef Q_OS_WIN
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#elif defined(Q_OS_UNIX)
#include <sys/file.h>
#endif

#define CHECK(expr) do { if (!(expr)) { std::fprintf(stderr, "%d: %s\n", __LINE__, #expr); return 1; } } while (false)

static bool lockResource(const QString &path, bool hold)
{
#ifdef Q_OS_WIN
    HANDLE file = CreateFileW(reinterpret_cast<LPCWSTR>(path.utf16()), GENERIC_READ | GENERIC_WRITE,
                              0, nullptr, OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (file == INVALID_HANDLE_VALUE) return false;
#else
    QFile file(path);
    if (!file.open(QIODevice::ReadWrite) || ::flock(file.handle(), LOCK_EX | LOCK_NB) != 0) return false;
#endif
    if (hold) {
        std::puts("locked");
        std::fflush(stdout);
        QDeadlineTimer lifetime(15000);
        while (!lifetime.hasExpired() && QFileInfo::exists(path)) QThread::msleep(20);
    }
#ifdef Q_OS_WIN
    CloseHandle(file);
#endif
    return true;
}

static bool start(WorkerProcess &worker, const QString &path)
{
    worker.setProgram(QCoreApplication::applicationFilePath());
    worker.setArguments({"--branch", path});
    worker.startManaged();
    return worker.waitForStarted(5000) && (worker.canReadLine() || worker.waitForReadyRead(5000))
        && worker.readLine().trimmed() == "locked" && !lockResource(path, false);
}

static bool released(const QString &path)
{
    QDeadlineTimer until(2500);
    while (!until.hasExpired()) {
        if (lockResource(path, false)) return true;
        QThread::msleep(20);
    }
    return false;
}

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    const auto args = app.arguments();
    if (args.size() == 3 && args.at(1) == "--leaf")
        return lockResource(args.at(2), true) ? 0 : 1;
    if (args.size() == 3 && args.at(1) == "--branch") {
        QProcess child;
        child.setProcessChannelMode(QProcess::ForwardedChannels);
        child.start(app.applicationFilePath(), {"--leaf", args.at(2)});
        return child.waitForFinished(20000) ? 0 : 1;
    }
    QTemporaryDir temp;
    CHECK(temp.isValid());
    const auto first = temp.filePath("first");
    const auto second = temp.filePath("second");
    WorkerProcess cancelled;
    {
        WorkerProcess sibling;
        CHECK(start(cancelled, first) && start(sibling, second));
        cancelled.killTree();
        cancelled.killTree();
        CHECK((cancelled.state() == QProcess::NotRunning || cancelled.waitForFinished(5000)) && released(first));
        CHECK(sibling.state() == QProcess::Running && !lockResource(second, false));
    }
    CHECK(released(second));
    CHECK(start(cancelled, first));
    cancelled.stop();
    cancelled.stop();
    CHECK(released(first));
    std::puts("Worker subtree cancellation, isolation, shutdown and slot reuse passed.");
}
