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
#include "desktopselftest.h"
#ifdef Q_OS_WIN
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <psapi.h>
#endif

namespace SelfTest {
bool verifyTaskStorage(const QString &directory)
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

bool verifyTaskEventMigration(const QString &directory)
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

bool verifyTaskArtifacts(const QString &directory)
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

bool verifyCommittedRecovery(const QString &directory)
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
bool verifyWorkerProcessTrees()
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

static bool verifyQueueBarrier(Controller &controller, const QString &input, const QString &output)
{
    const auto first = controller.jobs().size();
    const auto row = [&](qsizetype offset) { return controller.jobs().value(first + offset).toMap(); };
    const auto state = [&](qsizetype offset) { return row(offset).value("state").toString(); };
    bool firstRan = false;
    bool heavyRan = false;
    bool followerRanTooSoon = false;
    bool heavyOverlap = false;
    QObject scope;
    QObject::connect(&controller, &Controller::jobsChanged, &scope, [&] {
        firstRan |= state(0) == QStringLiteral("运行中");
        if (state(1) == QStringLiteral("运行中")) {
            heavyRan = true;
            heavyOverlap |= state(0) == QStringLiteral("运行中") || state(2) == QStringLiteral("运行中");
        }
        if (state(2) == QStringLiteral("运行中"))
            followerRanTooSoon |= state(1) != QStringLiteral("完成");
    });
    controller.submit("file.hash", {input}, {}, output);
    controller.submit("file.split", {input}, {}, output);
    controller.submit("file.identify", {input}, {}, output);
    if (controller.jobs().size() != first + 3 ||
        state(1) != QStringLiteral("等待") || state(2) != QStringLiteral("等待") ||
        row(1).value("message").toString() != QStringLiteral("此任务需独占资源，等待运行中的任务完成") ||
        row(2).value("message").toString() != QStringLiteral("等待队列中的前序任务")) {
        qWarning() << "Unexpected initial queue states and reasons"
                   << state(0) << state(1) << state(2)
                   << row(1).value("message") << row(2).value("message");
        return false;
    }
    const bool passed = waitForVerification([&] { return !controller.busy(); }, 15000) &&
                        firstRan && heavyRan && !heavyOverlap && !followerRanTooSoon &&
                        state(0) == QStringLiteral("完成") && state(1) == QStringLiteral("完成") &&
                        state(2) == QStringLiteral("完成");
    if (!passed)
        qWarning() << "Unexpected exclusive queue result" << state(0) << state(1) << state(2)
                   << firstRan << heavyRan << heavyOverlap << followerRanTooSoon;
    return passed;
}

bool verifyQueue(Controller &controller)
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
    const QVariantMap graph{{"version", 1}, {"nodes", QVariantList{
        QVariantMap{{"id", "hash"}, {"kind", "tool"}, {"tool", "file.hash"}, {"from", QVariantList{"input"}}}}}};
    const auto cancelOutput = fixtures.filePath("cancelled-output");
    if (!controller.submitGraph(graph, inputs, cancelOutput).isEmpty() ||
        controller.jobs().size() != initial + 4 || state(3) != QStringLiteral("等待"))
        return false;
    const auto cancelledId = controller.jobs().at(initial + 3).toMap().value("taskId").toString();
    controller.cancel(initial + 3);
    const auto cancelEvents = controller.taskEvents(cancelledId);
    if (state(3) != QStringLiteral("已取消") || QFileInfo::exists(cancelOutput) || cancelEvents.size() != 2 ||
        cancelEvents.first().toMap().value("errorCode") != "cancelled" ||
        !controller.jobs().at(initial + 3).toMap().value("canRetry").toBool())
        return false;
    if (controller.jobs().size() != initial + 4 || state(2) != QStringLiteral("等待"))
        return false;
    controller.pauseQueued(initial + 2, true);
    if (!controller.jobs().at(initial + 2).toMap().value("paused").toBool())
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
    if (state(2) != QStringLiteral("完成") || !input.exists() || state(3) != QStringLiteral("已取消") ||
        QFileInfo::exists(cancelOutput))
        return false;
    controller.retry(initial + 3);
    if (!waitForVerification([&] { return !controller.busy(); }, 15000)) return false;
    const auto retried = controller.jobs().at(initial + 3).toMap();
    const auto events = controller.taskEvents(cancelledId);
    return retried.value("taskId") == cancelledId && retried.value("state") == QStringLiteral("完成") &&
           !events.isEmpty() && events.first().toMap().value("attempt").toInt() == 2 && input.exists() &&
           verifyQueueBarrier(controller, input.fileName(), fixtures.filePath("exclusive-order"));
}


static bool verifyApprovalReopen(const QString &directory)
{
    const QDir root(directory);
    if (!QDir().mkpath(directory)) return false;
    QFile source(root.filePath(QStringLiteral("审批样本.txt")));
    const QByteArray original("resume only after approval");
    if (!source.open(QIODevice::WriteOnly | QIODevice::NewOnly) || source.write(original) != original.size())
        return false;
    source.close();
    const auto output = root.filePath("output");
    const QVariantList nodes{
        QVariantMap{{"id", "hash"}, {"kind", "tool"}, {"tool", "file.hash"}, {"from", QVariantList{"input"}}},
        QVariantMap{{"id", "review"}, {"kind", "approval"}, {"from", QVariantList{"hash"}}}};
    const QVariantMap graph{{"version", 1}, {"nodes", nodes}};
    QString id, token;
    {
        Controller producer(root.filePath("history"));
        if (!waitForVerification([&] { return !producer.tools().isEmpty(); }, 15000) ||
            !producer.submitGraph(graph, {source.fileName()}, output).isEmpty() ||
            !waitForVerification([&] { return !producer.busy(); }, 15000) || producer.jobs().size() != 1)
            return false;
        const auto row = producer.jobs().first().toMap();
        if (row.value("state") != QStringLiteral("待人工确认") || row.value("canRetry").toBool())
            return false;
        id = row.value("taskId").toString();
        const auto reviewNodes = producer.flowNodes(id);
        if (reviewNodes.size() != 2) return false;
        token = reviewNodes.last().toMap().value("review_token").toString();
        if (id.isEmpty() || token.isEmpty() || producer.hasFlowReport(id)) return false;
    }
    {
        Controller reopened(root.filePath("history"));
        if (!waitForVerification([&] { return !reopened.tools().isEmpty(); }, 15000) ||
            reopened.busy() || reopened.jobs().size() != 1 || !reopened.historyWarning().isEmpty())
            return false;
        const auto before = reopened.jobs().first().toMap();
        if (before.value("taskId") != id || before.value("state") != QStringLiteral("待人工确认") ||
            before.value("canRetry").toBool() || reopened.hasFlowReport(id))
            return false;
        // Ordinary retry (including its legacy index form) must not launch an
        // unapproved attempt or consume the explicit approval token.
        const auto beforeEvents = reopened.taskEvents(id);
        if (reopened.retryTask(id).isEmpty() || reopened.retryTask(QString{}).isEmpty())
            return false;
        reopened.retry(0);
        if (reopened.busy() || reopened.taskEvents(id) != beforeEvents) return false;
        const auto reviewNodes = reopened.flowNodes(id);
        if (reviewNodes.size() != 2 || reviewNodes.last().toMap().value("review_token") != token ||
            reopened.approveFlow(id, "review", "not-the-token").isEmpty() || reopened.busy() ||
            !reopened.approveFlow(id, "review", token).isEmpty() ||
            reopened.approveFlow(id, "review", token).isEmpty() ||
            !waitForVerification([&] { return !reopened.busy(); }, 15000))
            return false;
    }
    Controller finished(root.filePath("history"));
    if (finished.jobs().size() != 1 || !finished.historyWarning().isEmpty() || finished.busy()) return false;
    const auto row = finished.jobs().first().toMap();
    const auto events = finished.taskEvents(id);
    return row.value("taskId") == id && row.value("state") == QStringLiteral("完成") &&
           finished.hasFlowReport(id) && !events.isEmpty() &&
           events.first().toMap().value("attempt").toInt() == 2 &&
           source.open(QIODevice::ReadOnly) && source.readAll() == original;
}

static bool verifyReceiptRefusal(const QString &directory)
{
    const QDir root(directory);
    const int count = 3;
    QStringList ids, receipts;
    {
        TaskStore active(directory);
        for (int index = 0; index < count; ++index) {
            const auto id = TaskStore::newId();
            ids.append(id);
            const auto path = root.filePath("Omnora-" + id);
            if (!QDir().mkpath(path) || !active.save(
                {{{"taskId", id}, {"state", QStringLiteral("运行中")}, {"commitRoot", directory}},
                 QJsonObject{{"output", directory}}}, true))
                return false;
            QFile artifact(QDir(path).filePath("hashes.json"));
            if (!artifact.open(QIODevice::WriteOnly) || artifact.write("{}") != 2) return false;
            artifact.close();
            receipts.append(QDir(path).filePath(".omnora-commit.json"));
            QFile receipt(receipts.last());
            const QJsonObject entry{{"path", "hashes.json"}, {"folder", false}, {"bytes", 2}};
            const auto bytes = index == 0 ? QByteArray("{truncated") : QJsonDocument(QJsonObject{
                {"version", index == 1 ? 2 : 1}, {"task_id", index == 2 ? ids.first() : id},
                {"outputs", QJsonArray{entry}}}).toJson(QJsonDocument::Compact);
            if (!receipt.open(QIODevice::WriteOnly) || receipt.write(bytes) != bytes.size()) return false;
        }
    }
    for (int iteration = 0; iteration < 2; ++iteration) {
        TaskStore reopened(directory);
        const auto rows = reopened.load();
        if (rows.size() != count || !reopened.error().isEmpty()) return false;
        for (int index = 0; index < count; ++index) {
            const auto row = rows[index].view;
            const auto events = reopened.events(ids[index]);
            if (row.value("taskId") != ids[index] || row.value("state") != QStringLiteral("已中断") ||
                !row.value("outputs").toList().isEmpty() || !QFileInfo::exists(receipts[index]) ||
                !QFileInfo::exists(QDir(QFileInfo(receipts[index]).absolutePath()).filePath("hashes.json")) ||
                events.size() != 2 || events.first().toMap().value("errorCode") != "interrupted")
                return false;
        }
    }
    return true;
}

static bool verifyActiveWorkerCancellation(const QString &directory)
{
    QDir root(directory);
    if (!QDir().mkpath(directory)) return false;
    QFile source(root.filePath(QStringLiteral("运行取消样本.txt")));
    const QByteArray original("cancel before worker reads its first input");
    if (!source.open(QIODevice::WriteOnly | QIODevice::NewOnly) || source.write(original) != original.size())
        return false;
    source.close();
    const auto output = root.filePath("outputs");
    Controller controller(root.filePath("history"));
    if (!waitForVerification([&] { return !controller.tools().isEmpty(); }, 15000)) return false;
    const QVariantList nodes{QVariantMap{{"id", "hash"}, {"kind", "tool"}, {"tool", "file.hash"},
                                       {"from", QVariantList{"input"}}}};
    bool sentCancel = false;
    QObject scope;
    QObject::connect(&controller, &Controller::jobsChanged, &scope, [&] {
        // started marks the task running before writing stdin. The real
        // worker sees the cancellation marker before doing useful work.
        if (sentCancel || controller.jobs().isEmpty() ||
            controller.jobs().first().toMap().value("state") != QStringLiteral("运行中")) return;
        sentCancel = true;
        controller.cancel(0);
        controller.cancel(0); // A second click must not start a second cancellation.
    });
    if (!controller.submitGraph({{"version", 1}, {"nodes", nodes}}, {source.fileName()}, output).isEmpty() ||
        !waitForVerification([&] { return !controller.busy(); }, 15000) ||
        !sentCancel || controller.jobs().size() != 1) return false;
    const auto cancelled = controller.jobs().first().toMap();
    const auto id = cancelled.value("taskId").toString();
    const auto events = controller.taskEvents(id);
    if (cancelled.value("state") != QStringLiteral("已取消") || cancelled.value("errorCode") != "cancelled" ||
        !cancelled.value("canRetry").toBool() || QFileInfo::exists(QDir(output).filePath("Omnora-" + id)) ||
        events.size() != 3 || events.first().toMap().value("attempt").toInt() != 1)
        return false;
    controller.retry(0);
    if (!waitForVerification([&] { return !controller.busy(); }, 15000) || controller.jobs().size() != 1)
        return false;
    const auto completed = controller.jobs().first().toMap();
    const auto retryEvents = controller.taskEvents(id);
    return completed.value("taskId") == id && completed.value("state") == QStringLiteral("完成") &&
           !retryEvents.isEmpty() && retryEvents.first().toMap().value("attempt").toInt() == 2 &&
           source.open(QIODevice::ReadOnly) && source.readAll() == original;
}

static bool verifyRetryWithoutLedger(const QString &directory)
{
    const QDir root(directory);
    if (!QDir().mkpath(directory)) return false;
    // An ordinary file in place of the history directory reproducibly makes
    // SQLite unavailable, even when a test runs as an administrator.
    QFile blocked(root.filePath(QStringLiteral("历史不可写")));
    if (!blocked.open(QIODevice::WriteOnly | QIODevice::NewOnly)) return false;
    blocked.close();
    Controller controller(blocked.fileName());
    if (!waitForVerification([&] { return !controller.tools().isEmpty(); }, 15000) ||
        controller.historyWarning().isEmpty()) return false;
    const auto source = root.filePath(QStringLiteral("稍后补回.txt"));
    const auto output = root.filePath(QStringLiteral("结果"));
    const auto id = controller.submit("file.split", {source}, {}, output);
    if (id.isEmpty() || !waitForVerification([&] { return !controller.busy(); }, 15000)) return false;
    const auto before = controller.jobs();
    if (before.isEmpty() || before.last().toMap().value("state") != QStringLiteral("失败")) return false;
    QFile restored(source);
    if (!restored.open(QIODevice::WriteOnly | QIODevice::NewOnly) || restored.write("restored") != 8) return false;
    restored.close();
    const auto notice = controller.retryTask(id);
    return notice.contains(QStringLiteral("未重新排队")) && !controller.busy() &&
           controller.jobs() == before && !QFileInfo::exists(QDir(output).filePath("Omnora-" + id));
}

bool verifyRecoverySuite(const QString &directory)
{
    const QDir root(directory);
    const auto checked = [](bool passed, const char *label) {
        if (passed) qInfo() << "Recovery check passed:" << label;
        else qWarning() << "Recovery check failed:" << label;
        return passed;
    };
    if (!checked(verifyTaskStorage(root.filePath("history")), "legacy settings, password redaction and retry") ||
        !checked(verifyTaskEventMigration(root.filePath("sqlite-v1")), "SQLite v1 events") ||
        !checked(verifyTaskArtifacts(root.filePath("sqlite-v2")), "SQLite v2 artifacts") ||
        !checked(verifyCommittedRecovery(root.filePath("receipts")), "valid, late and size-mismatched receipts") ||
        !checked(verifyReceiptRefusal(root.filePath("invalid-receipts")), "truncated, wrong-version and wrong-task receipts") ||
        !checked(verifyApprovalReopen(root.filePath("approval")), "reopen approval, reject stale/duplicate token, resume") ||
        !checked(verifyActiveWorkerCancellation(root.filePath("live-cancel")), "active worker cancellation and same-ID retry") ||
        !checked(verifyRetryWithoutLedger(root.filePath("unavailable-history")), "unavailable ledger rejects live retry"))
        return false;
#ifdef Q_OS_WIN
    if (!checked(verifyWorkerProcessTrees(), "Windows worker process-tree cleanup")) return false;
#endif
    Controller queue(root.filePath("queue"));
    return checked(waitForVerification([&] { return !queue.tools().isEmpty(); }, 15000) && verifyQueue(queue),
                   "queue pause, cancellation, retry and exclusive ordering");
}

} // namespace SelfTest
