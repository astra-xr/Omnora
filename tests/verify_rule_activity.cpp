// Standalone Qt6 fixture: compile with flowschedule.cpp, taskstore.cpp,
// committedoutput.cpp and Qt6 Core/Sql, with desktop/ on the include path.
#include "flowschedule.h"
#include <QCoreApplication>
#include <QDateTime>
#include <QDir>
#include <QTemporaryDir>
#include <QFile>
#include <QDebug>

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    QTemporaryDir temp;
    const auto source = temp.filePath("input");
    const auto db = temp.filePath("config");
    if (!temp.isValid() || !QDir().mkpath(source)) return 1;
    const auto touch = [&](const QString &name) {
        QFile file(QDir(source).filePath(name));
        return file.open(QIODevice::WriteOnly) && file.write("sample") == 6;
    };
    const auto now = QDateTime::currentMSecsSinceEpoch();
    const auto row = [](const FlowSchedule &s) {
        return s.settings().value("rules").toList().value(0).toMap();
    };
    QString rule, pending;
    int completed = 0;
    {
        FlowSchedule s(db);
        const QVariantMap config{{"source", source}, {"output", temp.filePath("out")}, {"mode", "folder"}, {"settle", 3},
            {"workflow", QVariantMap{{"version", 1}, {"nodes", QVariantList{QVariantMap{{"id", "hash"},
               {"kind", "tool"}, {"tool", "file.hash"}, {"from", QStringList{"input"}}}}}}}};
        if (!touch("prior.txt") || !s.configure(config).isEmpty()) return 2;
        rule = row(s).value("id").toString();
        auto submit = [&](const auto &, const auto &files, const auto &, const auto &id) -> QString {
            if (completed == 0 && files == QVariantList{QDir(source).filePath("prior.txt")}) { ++completed; return {}; }
            if (completed == 1 && files == QVariantList{QDir(source).filePath("pending.txt")}) {
                pending = id;
                return "queue busy";
            }
            return "unexpected request";
        };
        if (!s.poll(submit, now).isEmpty() || !s.poll(submit, now + 3000).isEmpty() || completed != 1 ||
            !touch("pending.txt") || !s.poll(submit, now + 6000).isEmpty() ||
            s.poll(submit, now + 9000).isEmpty() || pending.isEmpty() ||
            !s.snooze(rule, now + 20000, now + 9000).isEmpty() || !touch("during.txt")) return 3;
    }
    FlowSchedule s(db);
    int replay = 0;
    auto submit = [&](const auto &, const auto &files, const auto &, const auto &id) -> QString {
        if (replay == 0 && id == pending && files == QVariantList{QDir(source).filePath("pending.txt")}) {
            ++replay; return {};
        }
        if (replay == 1 && id != pending && files == QVariantList{QDir(source).filePath("during.txt")}) {
            ++replay; return {};
        }
        return "unexpected request";
    };
    const auto before = row(s);
    const auto activities = before.value("activity").toList();
    if (before.value("pausedUntil").toLongLong() != now + 20000 ||
        before.value("nextCheckAt").toLongLong() != now + 20000 || activities.size() != 2 ||
        activities[0].toMap().value("kind") != "failed" ||
        activities[0].toMap().value("feedback").toMap().value("reason") != "queue busy" ||
        activities[1].toMap().value("kind") != "submitted" ||
        !s.poll(submit, now + 19000).isEmpty() || !s.poll(submit, now + 20000).isEmpty() || replay ||
        !s.poll(submit, now + 23000).isEmpty() || replay != 1 ||
        !s.poll(submit, now + 26000).isEmpty() || replay != 1 ||
        !s.poll(submit, now + 29000).isEmpty() || replay != 2 ||
        !s.poll(submit, now + 32000).isEmpty() || replay != 2 ||
        row(s).value("activity").toList().size() != 4) return 4;
    qInfo("Rule activity and snooze passed: persisted history, same pending ID, fresh stability, no replay of seen files.");
}
