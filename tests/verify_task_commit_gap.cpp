// Real worker + SQLite. The producer exits without unwinding its TaskStore:
// this exercises stale session ownership as well as the receipt protocol.
#include "committedoutput.h"
#include "batchfeedback.h"
#include "taskstore.h"
#include "taskworkerlifecycle.h"
#include "workerprocess.h"
#include <QCoreApplication>
#include <QDateTime>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QSqlQuery>
#include <QStandardPaths>
#include <QTemporaryDir>
#include <cstdio>
#include <cstdlib>

#define CHECK(expr) do { if (!(expr)) { std::fprintf(stderr, "%d: %s\n", __LINE__, #expr); return 1; } } while (false)

static const QByteArray original("source should not change");
static const auto input = QStringLiteral("原件 file.txt");

static int produce(const QDir &root, const QString &id, bool batch)
{
    TaskStore store(root.path());
    QJsonObject request{{"tool", "file.split"}, {"output", root.path()}, {"output_commit_id", id},
                        {"inputs", QJsonArray{root.filePath(input)}}};
    QVariantMap row{{"taskId", id}, {"commitRoot", root.path()}, {"state", QStringLiteral("等待")}};
    if (batch) {
        request["tool"] = "data.json"; request["independent_batch"] = true;
        request["params"] = QJsonObject{{"compact",true}};
        request["inputs"] = QJsonArray{root.filePath("first.json"),root.filePath("missing.json"),root.filePath("last.json")};
        row["inputCount"] = 3;
    }
    CHECK(store.save({row, request}, true));
    row["state"] = QStringLiteral("运行中");
    CHECK(store.save({row, request}, true));

    auto python = qEnvironmentVariable("FORMABOX_PYTHON");
    if (python.isEmpty()) python = QStandardPaths::findExecutable("python");
    if (python.isEmpty()) python = QStandardPaths::findExecutable("python3");
    CHECK(!python.isEmpty());
    WorkerProcess worker;
    worker.setProgram(python);
    worker.setArguments(TaskWorkerLifecycle::arguments());
    worker.setProcessChannelMode(QProcess::ForwardedErrorChannel);
    auto env = QProcessEnvironment::systemEnvironment();
    env.insert("PYTHONUTF8", "1");
    env.insert("PYTHONPATH", QDir::currentPath());
    worker.setProcessEnvironment(env);
    TaskWorkerLifecycle::addWireFields(request, root.path());
    worker.startManaged();
    CHECK(worker.waitForStarted(5000) && worker.write(TaskWorkerLifecycle::encodeRequest(request)) > 0);
    worker.closeWriteChannel();
    CHECK(worker.waitForFinished(30000) && worker.exitStatus() == QProcess::NormalExit);
    const auto reply = QJsonDocument::fromJson(worker.readAllStandardOutput().trimmed().split('\n').last()).object();
    CHECK(worker.exitCode() == 0 && reply.value("event") == "result" && reply.value("files").toArray().size() == 2);
    CHECK(CommittedOutput::read(row).files.size() == 2);

    std::puts("published");
    std::fflush(stdout);
    CHECK(std::getchar() == 'x');
    std::_Exit(73); // Deliberately skip store.save(completed, false) and the session lock destructor.
}

static bool checkDatabase(QSqlDatabase &db, bool completed)
{
    QSqlQuery query(db);
    return query.exec("SELECT owner IS NULL, request IS NULL, "
                      "(SELECT COUNT(*) FROM task_events), (SELECT COUNT(*) FROM task_artifacts) FROM tasks")
        && query.next() && query.value(0).toBool() == completed && query.value(1).toBool() == completed
        && query.value(2).toInt() == (completed ? 3 : 2) && query.value(3).toInt() == (completed ? 2 : 0)
        && !query.next();
}

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    const auto args = app.arguments();
    if (args.size() == 4 && (args.at(1) == "--produce" || args.at(1) == "--produce-batch"))
        return produce(QDir(args.at(2)), args.at(3), args.at(1) == "--produce-batch");

    QTemporaryDir temp;
    CHECK(temp.isValid());
    const QDir root(temp.path());
    const auto id = TaskStore::newId();
    const QDir output(root.filePath("Omnora-" + id));
    const auto marker = output.filePath(".omnora-commit.json");
    QFile source(root.filePath(input));
    CHECK(source.open(QIODevice::WriteOnly | QIODevice::NewOnly) && source.write(original) == original.size());
    source.close();
    QProcess producer;
    producer.setProcessChannelMode(QProcess::ForwardedErrorChannel);
    producer.start(app.applicationFilePath(), {"--produce", root.path(), id});
    CHECK(producer.waitForStarted(5000) && (producer.canReadLine() || producer.waitForReadyRead(40000)));
    CHECK(producer.readLine().trimmed() == "published" && QFileInfo::exists(marker));
    {
        TaskStore observer(root.path());
        CHECK(observer.available() && observer.load().isEmpty() && observer.events(id).size() == 2);
        CHECK(observer.error().isEmpty() && QFileInfo::exists(marker));
    }
    CHECK(producer.write("x", 1) == 1 && producer.waitForFinished(5000) && producer.exitCode() == 73);

    // A same-length edit between rename and SQLite recovery must not be
    // acknowledged, even when the original modification time is restored.
    const QVariantMap pending{{"taskId", id}, {"commitRoot", root.path()}};
    const auto saved = CommittedOutput::read(pending);
    CHECK(saved.files.size() == 2);
    QFile changed(saved.files.constFirst().toMap().value("path").toString());
    const auto stamp = QFileInfo(changed).lastModified();
    CHECK(changed.open(QIODevice::ReadWrite));
    const auto content = changed.readAll();
    CHECK(!content.isEmpty() && changed.seek(0) && changed.write(QByteArray(content.size(), 'x')) == content.size());
    CHECK(changed.flush() && changed.setFileTime(stamp, QFileDevice::FileModificationTime));
    changed.close();
    CHECK(!CommittedOutput::read(pending) && QFileInfo::exists(marker));
    CHECK(changed.open(QIODevice::ReadWrite) && changed.write(content) == content.size() && changed.flush());
    CHECK(changed.setFileTime(stamp.addSecs(-30), QFileDevice::FileModificationTime));
    changed.close();
    CHECK(!CommittedOutput::read(pending));
    CHECK(changed.open(QIODevice::ReadWrite) && changed.setFileTime(stamp, QFileDevice::FileModificationTime));
    changed.close();
    CHECK(CommittedOutput::read(pending));

    const auto connection = TaskStore::newId();
    {
        auto db = QSqlDatabase::addDatabase("QSQLITE", connection);
        db.setDatabaseName(root.filePath("tasks.sqlite"));
        CHECK(db.open() && checkDatabase(db, false));
        QSqlQuery fault(db);
        CHECK(fault.exec("CREATE TRIGGER fail_second BEFORE INSERT ON task_artifacts WHEN NEW.position=1 "
                         "BEGIN SELECT RAISE(ABORT,'fixture-artifact-abort'); END"));
        {
            TaskStore recovery(root.path());
            CHECK(recovery.available() && recovery.load().isEmpty());
            CHECK(recovery.error().contains("fixture-artifact-abort"));
        }
        CHECK(checkDatabase(db, false) && QFileInfo::exists(marker));
        CHECK(fault.exec("DROP TRIGGER fail_second"));
        CHECK(fault.exec("CREATE TRIGGER skip_second BEFORE INSERT ON task_artifacts WHEN NEW.position=1 "
                         "BEGIN SELECT RAISE(IGNORE); END"));
        {
            TaskStore recovery(root.path());
            CHECK(recovery.available() && recovery.load().isEmpty() && !recovery.error().isEmpty());
        }
        CHECK(checkDatabase(db, false) && QFileInfo::exists(marker));
        CHECK(fault.exec("DROP TRIGGER skip_second"));
        for (int attempt = 0; attempt < 3; ++attempt) {
            TaskStore reopened(root.path());
            const auto rows = reopened.load();
            CHECK(rows.size() == 1 && reopened.error().isEmpty() && rows[0].request.isEmpty());
            const auto &row = rows[0].view;
            CHECK(row.value("taskId") == id && row.value("state") == QStringLiteral("完成"));
            const auto files = row.value("outputs").toList();
            CHECK(files.size() == 2 && files[0].toMap().value("name") == "parts.json"
                  && files[1].toMap().value("name") == "part-000001.bin");
            const auto events = reopened.events(id);
            CHECK(events.size() == 3 && events[0].toMap().value("attempt").toInt() == 1
                  && events[0].toMap().value("state") == QStringLiteral("完成"));
            CHECK(checkDatabase(db, true) && !QFileInfo::exists(marker));
        }
    }
    QSqlDatabase::removeDatabase(connection);
    // Even a caller bypassing the JSONL decoder must not create a completed
    // task with a silently omitted row in task_artifacts.
    TaskStore store(root.path());
    const auto malformedId = TaskStore::newId();
    const QVariantList malformed{QVariantMap{{"path", output.filePath("parts.json")}}, QVariantMap{}};
    const QVariantMap invalid{{"taskId", malformedId}, {"state", QStringLiteral("完成")}, {"outputs", malformed}};
    CHECK(!store.save({invalid, {}}, false) && !store.contains(malformedId) && store.events(malformedId).isEmpty());
    auto missing = invalid;
    missing.remove("outputs");
    CHECK(!store.save({missing, {}}, false) && !store.contains(malformedId));
    CHECK(store.migrate({{missing, {}}}) && store.contains(malformedId));
    QFile part(output.filePath("part-000001.bin"));
    CHECK(source.open(QIODevice::ReadOnly) && source.readAll() == original);
    CHECK(part.open(QIODevice::ReadOnly) && part.readAll() == original);
    // A partial receipt must not silently become completed if the worker has
    // renamed the transaction but the desktop dies before SQLite records it.
    QTemporaryDir batchDir;
    CHECK(batchDir.isValid());
    QDir br(batchDir.path());
    for (const auto &n : {"first.json","last.json"}) {
        QFile f(br.filePath(n));
        CHECK(f.open(QIODevice::WriteOnly | QIODevice::NewOnly));
        CHECK(f.write(QByteArray(n[0]=='f' ? "{\"first\": 1}" : "{\"last\": 3}"))>0);
    }
    auto batchId = TaskStore::newId();
    QProcess batchProducer; batchProducer.setProcessChannelMode(QProcess::ForwardedErrorChannel);
    batchProducer.start(app.applicationFilePath(), {"--produce-batch",br.path(),batchId});
    CHECK(batchProducer.waitForStarted(5000) && (batchProducer.canReadLine() || batchProducer.waitForReadyRead(40000)));
    CHECK(batchProducer.readLine().trimmed()=="published" && batchProducer.write("x",1)==1 &&
          batchProducer.waitForFinished(5000) && batchProducer.exitCode()==73);
    const auto batchMarker=br.filePath("Omnora-"+batchId+"/.omnora-commit.json");
    const auto batchConnection=TaskStore::newId();
    {
        auto db=QSqlDatabase::addDatabase("QSQLITE", batchConnection);
        db.setDatabaseName(br.filePath("tasks.sqlite"));
        CHECK(db.open() && checkDatabase(db,false));
        QSqlQuery update(db);
        CHECK(update.exec("CREATE TRIGGER fail_batch BEFORE INSERT ON task_artifacts WHEN NEW.position=1 "
                          "BEGIN SELECT RAISE(ABORT,'fixture-batch-artifact-abort'); END"));
        TaskStore blocked(br.path());
        CHECK(blocked.available() && blocked.load().isEmpty() && blocked.error().contains("fixture-batch-artifact-abort"));
        CHECK(checkDatabase(db,false) && QFileInfo::exists(batchMarker));
        CHECK(update.exec("DROP TRIGGER fail_batch"));
    }
    QSqlDatabase::removeDatabase(batchConnection);
    for (int opened=0; opened<2; ++opened) {
        TaskStore recovered(br.path());
        const auto all=recovered.load();
        CHECK(all.size()==1 && all[0].view.value("state")==QStringLiteral("部分成功"));
        CHECK(all[0].view.value("outputs").toList().size()==2 && all[0].view.value("errorCode")=="batch_partial");
        const auto retry=BatchFeedback::retry(all[0].request,all[0].view);
        CHECK(retry.value("inputs").toArray()==QJsonArray{br.filePath("missing.json")} &&
              retry.value("params").toObject().value("compact").toBool());
        CHECK(recovered.events(batchId).size()==3 && recovered.events(batchId).first().toMap().value("state")==QStringLiteral("部分成功"));
        CHECK(!QFileInfo::exists(batchMarker));
    }
    std::puts("Real split + partial JSON batch commit gap, active owner, SQLite rollback and reopens passed.");
}
