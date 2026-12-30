#include "taskstore.h"
#include "committedoutput.h"
#include "batchfeedback.h"

#include <QDateTime>
#include <QJsonArray>
#include <QJsonDocument>
#include <QRegularExpression>
#include <QSet>
#include <QSqlError>
#include <QSqlQuery>
#include <QUuid>
#include <algorithm>
#include <memory>
#include <utility>

namespace {
// Private to the SQLite snapshot. It is removed before a view reaches the UI,
// reports or public callers. Older releases legitimately have no generation.
const auto releaseKey = QStringLiteral("_omnoraRetryGeneration");

QString staleClaim()
{
    return QStringLiteral("这条任务记录已清除或状态已变。请到处理它的窗口查看，或重启万象刷新记录。");
}

QString lockPath(const QDir &directory, const QString &session)
{
    return directory.filePath("session-" + session + ".lock");
}

bool collectPasswords(const QJsonValue &value, QStringList &secrets)
{
    bool protectedRequest = false;
    if (value.isArray()) {
        for (const auto &item : value.toArray())
            protectedRequest |= collectPasswords(item, secrets);
    } else if (value.isObject()) {
        const auto object = value.toObject();
        for (auto it = object.constBegin(); it != object.constEnd(); ++it) {
            if (it.key() == "terms" && !it.value().toString().isEmpty()) {
                // Custom redaction terms can contain the very data being removed.
                // Keep built-in number-only workflows (empty terms) resumable.
                protectedRequest = true;
                for (const auto &term : it.value().toString().split('|', Qt::SkipEmptyParts))
                    if (!term.trimmed().isEmpty())
                        secrets.append(term.trimmed());
            } else if (it.key().compare("password", Qt::CaseInsensitive) == 0) {
                protectedRequest = true;
                const auto secret = it.value().toVariant().toString();
                if (!secret.isEmpty())
                    secrets.append(secret);
            } else {
                protectedRequest |= collectPasswords(it.value(), secrets);
            }
        }
    }
    return protectedRequest;
}

QString redact(QString text, const QStringList &secrets)
{
    for (const auto &secret : secrets)
        text.replace(secret, QStringLiteral("[已隐藏]"));
    return text;
}

QByteArray encodeSnapshot(QVariantMap fields)
{
    fields.remove("outputs");
    return QJsonDocument::fromVariant(fields).toJson(QJsonDocument::Compact);
}

QVariantMap snapshot(QVariantMap fields, const QStringList &secrets = {})
{
    fields.remove("canRetry");
    fields.remove("canRetryFailed");
    fields.remove("canResume");
    if (!secrets.isEmpty()) {
        for (const auto *key : {"title", "message", "directory"}) {
            if (fields.contains(key))
                fields[key] = redact(fields.value(key).toString(), secrets);
        }
        auto outputs = fields.value("outputs").toList();
        for (auto &value : outputs) {
            auto output = value.toMap();
            for (const auto *key : {"name", "path"})
                output[key] = redact(output.value(key).toString(), secrets);
            output.remove("searchOrigin");
            value = output;
        }
        if (fields.contains("outputs"))
            fields["outputs"] = outputs;
    }
    return fields;
}
}

QString TaskStore::newId()
{
    return QUuid::createUuid().toString(QUuid::Id128);
}

QVariantMap TaskStore::redactedView(const QVariantMap &view, const QJsonObject &request)
{
    QStringList secrets;
    collectPasswords(request, secrets);
    std::sort(secrets.begin(), secrets.end(), [](const auto &a, const auto &b) { return a.size() > b.size(); });
    return snapshot(view, secrets);
}

TaskStore::TaskStore(const QString &directory)
    : m_directory(directory), m_session(newId()), m_lock(lockPath(m_directory, m_session))
{
    if (directory.isEmpty() || !QDir().mkpath(directory)) {
        fail(QStringLiteral("无法创建任务数据目录"));
        return;
    }
    m_lock.setStaleLockTime(0);
    if (!m_lock.tryLock(0)) {
        fail(QStringLiteral("无法登记任务会话"));
        return;
    }
    m_database = QSqlDatabase::addDatabase("QSQLITE", m_session);
    m_database.setConnectOptions("QSQLITE_BUSY_TIMEOUT=2000");
    m_database.setDatabaseName(m_directory.filePath("tasks.sqlite"));
    if (!m_database.open()) {
        fail(m_database.lastError().text());
        return;
    }

    QSqlQuery query(m_database);
    // Lock the schema before inspecting its version so concurrent instances cannot migrate stale data.
    if (!query.exec("PRAGMA foreign_keys=ON") || !query.exec("BEGIN IMMEDIATE")) {
        fail(query.lastError().text());
        return;
    }
    if (!query.exec("PRAGMA user_version") || !query.next()) {
        fail(query.lastError().text());
        m_database.rollback();
        return;
    }
    const auto version = query.value(0).toInt();
    query.finish();
    if (version > 3) {
        fail(QStringLiteral("任务数据库版本高于当前程序支持的版本"));
        m_database.rollback();
        return;
    }
    if (!query.exec("CREATE TABLE IF NOT EXISTS tasks (sequence INTEGER PRIMARY KEY, id TEXT UNIQUE NOT NULL, "
                    "owner TEXT, snapshot BLOB NOT NULL, request BLOB)") ||
        !query.exec("CREATE TABLE IF NOT EXISTS task_meta (key TEXT PRIMARY KEY)") ||
        !query.exec("CREATE TABLE IF NOT EXISTS task_events (sequence INTEGER PRIMARY KEY, "
                    "task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE, attempt INTEGER NOT NULL, "
                    "state TEXT NOT NULL, occurred_at INTEGER, message TEXT, error_code TEXT)") ||
        !query.exec("CREATE INDEX IF NOT EXISTS task_events_by_task ON task_events(task_id, sequence)") ||
        !query.exec("CREATE TABLE IF NOT EXISTS task_artifacts (completion INTEGER NOT NULL "
                    "REFERENCES task_events(sequence) ON DELETE CASCADE, position INTEGER NOT NULL, "
                    "metadata BLOB NOT NULL, PRIMARY KEY(completion, position))")) {
        fail(query.lastError().text());
        m_database.rollback();
        return;
    }
    if ((version < 2 && !importSnapshots()) || (version < 3 && !importArtifacts())) {
        m_database.rollback();
        return;
    }
    if (version < 3 && !query.exec("PRAGMA user_version=3")) {
        fail(query.lastError().text());
        m_database.rollback();
        return;
    }
    m_ready = commit();
}

TaskStore::~TaskStore()
{
    const auto connection = m_database.connectionName();
    m_database.close();
    m_database = QSqlDatabase();
    if (!connection.isEmpty())
        QSqlDatabase::removeDatabase(connection);
}

bool TaskStore::fail(QString error)
{
    m_error = error.isEmpty() ? QStringLiteral("任务数据库不可用") : std::move(error);
    return false;
}

bool TaskStore::commit()
{
    if (m_database.commit())
        return true;
    const auto error = m_database.lastError().text();
    m_database.rollback();
    return fail(error);
}

bool TaskStore::hasPassword(const QJsonObject &request)
{
    QStringList secrets;
    return collectPasswords(request, secrets);
}

bool TaskStore::migrate(const QList<Record> &records)
{
    if (!available())
        return false;
    if (!m_database.transaction())
        return fail(m_database.lastError().text());
    QSqlQuery marker(m_database);
    if (!marker.exec("INSERT OR IGNORE INTO task_meta(key) VALUES('qsettings-history')")) {
        m_database.rollback();
        return fail(marker.lastError().text());
    }
    if (marker.numRowsAffected() == 1) {
        for (const auto &record : records) {
            if (!write(record, false, true)) {
                m_database.rollback();
                return false;
            }
        }
    }
    if (!prune()) {
        m_database.rollback();
        return false;
    }
    return commit();
}

bool TaskStore::save(const Record &record, bool inFlight)
{
    return persist(record, inFlight, false);
}

bool TaskStore::claimRetry(const Record &queued)
{
    if (queued.view.value("state") != QStringLiteral("等待"))
        return fail(QStringLiteral("只能将已确认的历史任务重新排队"));
    return persist(queued, true, true);
}

bool TaskStore::claimFailedBatch(const QString &sourceId, const Record &child)
{
    const auto newId = child.view.value("taskId").toString();
    if (!available() || newId.isEmpty() || sourceId == newId || child.view.value("state") != QStringLiteral("等待") ||
        child.view.value("batchSourceId").toString() != sourceId || hasPassword(child.request) || !m_database.transaction())
        return fail(staleClaim());
    auto abort = [this](const QString &message) { m_database.rollback(); return fail(message); };
    if (!claimReleased(sourceId)) return abort(error());
    QSqlQuery query(m_database);
    query.prepare("SELECT snapshot,request FROM tasks WHERE id=? AND owner=?");
    query.addBindValue(sourceId); query.addBindValue(m_session);
    if (!query.exec() || !query.next()) return abort(staleClaim());
    auto snapshot = QJsonDocument::fromJson(query.value(0).toByteArray()).object().toVariantMap();
    const auto original = QJsonDocument::fromJson(query.value(1).toByteArray()).object();
    const auto expected = BatchFeedback::retry(original, snapshot);
    auto submitted = child.request;
    submitted.remove("output_commit_id");
    if (expected.isEmpty() || expected != submitted || child.request.value("output_commit_id").toString() != newId ||
        snapshot.value("projectId") != child.view.value("projectId")) return abort(staleClaim());
    query.finish();
    snapshot.remove(releaseKey);
    snapshot["batchRetriedAs"] = newId;
    query.prepare("UPDATE tasks SET owner=NULL, snapshot=?, request=NULL WHERE id=? AND owner=?");
    query.addBindValue(encodeSnapshot(snapshot)); query.addBindValue(sourceId); query.addBindValue(m_session);
    if (!query.exec() || query.numRowsAffected() != 1) return abort(staleClaim());
    if (!write(child, true)) return abort(error());
    if (!commit()) return false;
    m_seenReleases.remove(sourceId);
    return true;
}

bool TaskStore::isCurrentFailure(const QString &id) const
{
    const auto seen = m_seenReleases.constFind(id);
    if (!available() || seen == m_seenReleases.cend() || seen->generation.isEmpty()) return false;
    QSqlQuery query(m_database);
    query.prepare("SELECT snapshot FROM tasks WHERE id=? AND owner IS NULL AND "
                  "(SELECT MAX(sequence) FROM task_events WHERE task_id=tasks.id)=?");
    query.addBindValue(id);
    query.addBindValue(seen->event);
    if (!query.exec() || !query.next()) return false;
    const auto snapshot = QJsonDocument::fromJson(query.value(0).toByteArray()).object();
    return snapshot.value("state").toString() == QStringLiteral("失败") &&
           snapshot.value(releaseKey).toString() == seen->generation;
}

bool TaskStore::claimReleased(const QString &id)
{
    // The first write obtains SQLite's writer lock. Keep it through the task
    // snapshot and event insert; no read-then-act window and no new task ID.
    const auto seen = m_seenReleases.constFind(id);
    if (seen == m_seenReleases.cend()) return fail(staleClaim());
    QSqlQuery query(m_database);
    query.prepare("UPDATE tasks SET owner=? WHERE id=? AND owner IS NULL AND "
                  "(SELECT MAX(sequence) FROM task_events WHERE task_id=tasks.id)=?");
    query.addBindValue(m_session);
    query.addBindValue(id);
    query.addBindValue(seen->event);
    if (!query.exec())
        return fail(query.lastError().text());
    if (query.numRowsAffected() != 1) return fail(staleClaim());
    // SQLite can reuse event rowids after a full clear. A persisted scheduler
    // delivery may also reuse its task ID. Validate the release generation
    // under the same writer lock; avoid requiring JSON1 or a schema upgrade.
    query.prepare("SELECT snapshot FROM tasks WHERE id=?");
    query.addBindValue(id);
    if (!query.exec()) return fail(query.lastError().text());
    if (!query.next()) return fail(staleClaim());
    const auto document = QJsonDocument::fromJson(query.value(0).toByteArray());
    const auto generation = document.object().value(releaseKey);
    if (!document.isObject() || (seen->generation.isEmpty() ? !generation.isUndefined()
             : generation.toString() != seen->generation))
        return fail(staleClaim());
    return true;
}

bool TaskStore::persist(const Record &record, bool inFlight, bool retry)
{
    if (!available())
        return false;
    if (!m_database.transaction())
        return fail(m_database.lastError().text());
    const auto id = record.view.value("taskId").toString();
    qint64 event = 0;
    auto saved = record;
    QString generation;
    if (!inFlight && (record.view.value("canRetry").toBool() ||
        record.view.value("state") == QStringLiteral("待人工确认")) && !hasPassword(record.request)) {
        generation = newId();
        saved.view.insert(releaseKey, generation);
    }
    if ((retry && !claimReleased(id)) || !write(saved, inFlight, false, &event) || (!inFlight && !prune())) {
        m_database.rollback();
        return false;
    }
    if (!commit())
        return false;
    // Remember the exact event committed by this transaction, not an event
    // queried after COMMIT (another window may already have changed it).
    if (event > 0 && !generation.isEmpty())
        m_seenReleases.insert(id, {event, generation});
    else
        m_seenReleases.remove(id);
    if (!inFlight)
        CommittedOutput::acknowledge(record.view);
    return true;
}

bool TaskStore::write(const Record &record, bool inFlight, bool imported, qint64 *event)
{
    QStringList secrets;
    const bool protectedRequest = collectPasswords(record.request, secrets);
    std::sort(secrets.begin(), secrets.end(), [](const auto &a, const auto &b) { return a.size() > b.size(); });
    auto request = record.request;
    request.remove("cancel");
    const bool retainRequest = !protectedRequest && !request.isEmpty() &&
                               (inFlight || record.view.value("canRetry").toBool() ||
                                record.view.value("state") == QStringLiteral("待人工确认"));
    const auto view = snapshot(record.view, secrets);
    QSqlQuery query(m_database);
    query.prepare("INSERT INTO tasks(id, owner, snapshot, request) VALUES(?, ?, ?, ?) "
                  "ON CONFLICT(id) DO UPDATE SET owner=excluded.owner, snapshot=excluded.snapshot, request=excluded.request "
                  "WHERE tasks.owner=?");
    query.addBindValue(record.view.value("taskId"));
    query.addBindValue(inFlight ? QVariant(m_session) : QVariant());
    query.addBindValue(encodeSnapshot(view));
    query.addBindValue(retainRequest ? QVariant(QJsonDocument(request).toJson(QJsonDocument::Compact)) : QVariant());
    query.addBindValue(m_session);
    if (!query.exec())
        return fail(query.lastError().text());
    if (query.numRowsAffected() != 1)
        return fail(QStringLiteral("任务正在另一个万象窗口运行或已处理"));
    return addEvent(view, imported, inFlight, event) && writeArtifacts(view, imported);
}

bool TaskStore::addEvent(const QVariantMap &view, bool imported, bool inFlight, qint64 *event)
{
    const auto id = view.value("taskId");
    const auto state = view.value("state").toString();
    if (state.isEmpty())
        return true;
    QSqlQuery query(m_database);
    query.prepare("SELECT attempt, state, sequence FROM task_events WHERE task_id=? ORDER BY sequence DESC LIMIT 1");
    query.addBindValue(id);
    if (!query.exec())
        return fail(query.lastError().text());
    int attempt = imported && !inFlight ? 0 : 1;
    if (query.next()) {
        if (query.value(1).toString() == state) {
            if (event) *event = query.value(2).toLongLong();
            return true;
        }
        attempt = query.value(0).toInt();
        if (state == QStringLiteral("等待"))
            ++attempt;
    }
    query.finish();
    query.prepare("INSERT INTO task_events(task_id, attempt, state, occurred_at, message, error_code) "
                  "VALUES(?, ?, ?, ?, ?, ?)");
    query.addBindValue(id);
    query.addBindValue(attempt);
    query.addBindValue(state);
    query.addBindValue(imported ? QVariant() : QVariant(QDateTime::currentMSecsSinceEpoch()));
    query.addBindValue(view.value("message"));
    query.addBindValue(view.value("errorCode"));
    if (!query.exec())
        return fail(query.lastError().text());
    if (event) *event = query.lastInsertId().toLongLong();
    return true;
}

bool TaskStore::importSnapshots()
{
    QSqlQuery query(m_database);
    if (!query.exec("SELECT id, owner, snapshot FROM tasks WHERE NOT EXISTS "
                    "(SELECT 1 FROM task_events WHERE task_id=tasks.id)"))
        return fail(query.lastError().text());
    while (query.next()) {
        auto view = QJsonDocument::fromJson(query.value(2).toByteArray()).object().toVariantMap();
        view["taskId"] = query.value(0);
        if (!addEvent(view, true, !query.value(1).isNull()))
            return false;
    }
    return true;
}

bool TaskStore::writeArtifacts(const QVariantMap &view, bool legacy)
{
    if (!BatchFeedback::terminalWithOutputs(view.value("state").toString()))
        return true;
    const auto outputs = view.value("outputs").toList();
    // Old QSettings/SQLite snapshots may lack an artifact list. A current
    // completion is all-or-nothing, including the event and every output row.
    if (outputs.isEmpty())
        return legacy || fail(QStringLiteral("完成任务缺少产物记录"));

    QSqlQuery completion(m_database);
    completion.prepare("SELECT sequence FROM task_events WHERE task_id=? AND state=? ORDER BY sequence DESC LIMIT 1");
    completion.addBindValue(view.value("taskId"));
    completion.addBindValue(view.value("state"));
    if (!completion.exec() || !completion.next())
        return fail(completion.lastError().text());
    const auto eventId = completion.value(0);
    completion.finish();

    QSqlQuery insert(m_database);
    if (!insert.prepare("INSERT INTO task_artifacts(completion, position, metadata) VALUES(?, ?, ?)"))
        return fail(insert.lastError().text());
    for (qsizetype index = 0; index < outputs.size(); ++index) {
        const auto item = outputs.at(index).toMap();
        if (item.value("path").toString().isEmpty()) {
            if (legacy) continue;
            return fail(QStringLiteral("任务产物路径为空，未写入完成记录"));
        }
        insert.bindValue(0, eventId);
        insert.bindValue(1, index);
        insert.bindValue(2, QJsonDocument::fromVariant(item).toJson(QJsonDocument::Compact));
        if (!insert.exec())
            return fail(insert.lastError().text());
        if (insert.numRowsAffected() != 1)
            return fail(QStringLiteral("任务产物未完整写入"));
    }
    return true;
}

bool TaskStore::importArtifacts()
{
    QSqlQuery query(m_database);
    if (!query.exec("SELECT id, snapshot FROM tasks"))
        return fail(query.lastError().text());
    QList<QVariantMap> legacy;
    while (query.next()) {
        auto view = QJsonDocument::fromJson(query.value(1).toByteArray()).object().toVariantMap();
        if (view.contains("outputs")) {
            view["taskId"] = query.value(0);
            legacy.append(std::move(view));
        }
    }
    query.finish();
    if (!query.prepare("UPDATE tasks SET snapshot=? WHERE id=?"))
        return fail(query.lastError().text());
    for (const auto &view : legacy) {
        if (!writeArtifacts(view, true))
            return false;
        query.bindValue(0, encodeSnapshot(view));
        query.bindValue(1, view.value("taskId"));
        if (!query.exec())
            return fail(query.lastError().text());
    }
    return true;
}

QVariantList TaskStore::readArtifacts(const QString &taskId)
{
    QSqlQuery query(m_database);
    query.prepare("SELECT metadata FROM task_artifacts WHERE completion=(SELECT sequence FROM task_events "
                  "WHERE task_id=? ORDER BY sequence DESC LIMIT 1) ORDER BY position");
    query.addBindValue(taskId);
    if (!query.exec()) {
        fail(query.lastError().text());
        return {};
    }
    QVariantList outputs;
    while (query.next())
        outputs.append(QJsonDocument::fromJson(query.value(0).toByteArray()).object().toVariantMap());
    return outputs;
}

qint64 TaskStore::latestEventTime(const QString &taskId) const
{
    if (!available() || taskId.isEmpty()) return 0;
    QSqlQuery query(m_database);
    query.prepare("SELECT occurred_at FROM task_events WHERE task_id=? ORDER BY sequence DESC LIMIT 1");
    query.addBindValue(taskId);
    return query.exec() && query.next() ? query.value(0).toLongLong() : 0;
}

QVariantList TaskStore::events(const QString &taskId)
{
    if (!available())
        return {};
    QSqlQuery query(m_database);
    query.prepare("SELECT attempt, state, occurred_at, message, error_code FROM task_events "
                  "WHERE task_id=? ORDER BY sequence DESC");
    query.addBindValue(taskId);
    if (!query.exec()) {
        fail(query.lastError().text());
        return {};
    }
    QVariantList events;
    while (query.next()) {
        events.append(QVariantMap{{"attempt", query.value(0)}, {"state", query.value(1)},
                                  {"timestamp", query.value(2).toLongLong()}, {"message", query.value(3)},
                                  {"errorCode", query.value(4)}});
    }
    return events;
}

std::optional<QVariantList> TaskStore::recentLogEvents(int limit, bool problemsOnly,
                                                         std::optional<QString> taskId) const
{
    if (!available() || limit < 1)
        return std::nullopt;
    // One bounded read, without loading messages, requests, paths or artifacts.
    // Do not report another active window's in-flight work.
    QSqlQuery query(m_database);
    query.setForwardOnly(true);
    // Filter before LIMIT: recent successful work must not hide an older failure.
    QString sql = QStringLiteral("SELECT e.task_id, e.attempt, e.state, e.occurred_at, e.error_code, e.sequence "
                                 "FROM task_events e JOIN tasks t ON t.id=e.task_id WHERE ");
    if (taskId) {
        // Check the unfiltered latest state in the same snapshot. An old failure
        // must not qualify a task retried, completed or claimed by another window.
        static const QRegularExpression validId(R"(\A[0-9a-f]{32}\z)");
        if (!validId.match(*taskId).hasMatch()) return std::nullopt;
        sql += QStringLiteral("e.task_id=? AND t.owner IS NULL AND "
                              "(SELECT state FROM task_events WHERE task_id=t.id "
                              "ORDER BY sequence DESC LIMIT 1) IN ('失败','已中断','部分成功') ");
    } else {
        sql += QStringLiteral("(t.owner IS NULL OR t.owner=?) ");
    }
    if (problemsOnly) sql += QStringLiteral("AND e.state IN ('失败','已中断','部分成功') ");
    if (!query.prepare(sql + QStringLiteral("ORDER BY e.sequence DESC LIMIT ?")))
        return std::nullopt;
    query.addBindValue(taskId.value_or(m_session));
    query.addBindValue(limit);
    if (!query.exec())
        return std::nullopt;
    QVariantList rows;
    while (query.next()) {
        rows.append(QVariantMap{{"taskId", query.value(0)}, {"attempt", query.value(1)},
                                {"state", query.value(2)}, {"timestamp", query.value(3)},
                                {"errorCode", query.value(4)}, {"sequence", query.value(5)}});
    }
    if (query.lastError().isValid() || (taskId && rows.isEmpty()))
        return std::nullopt;
    return rows;
}

bool TaskStore::prune()
{
    QSqlQuery query(m_database);
    // Pending decisions do not take terminal slots. A long-waiting approval
    // that just finished is recent: use its last state transition, not its
    // original creation order. Rows without an event are oldest (legacy).
    return query.exec("DELETE FROM tasks WHERE sequence IN ("
                      "SELECT t.sequence FROM tasks t LEFT JOIN task_events e ON e.sequence="
                      "(SELECT MAX(last.sequence) FROM task_events last WHERE last.task_id=t.id) "
                      "WHERE t.owner IS NULL AND COALESCE(e.state, '')<>'待人工确认' "
                      "ORDER BY e.sequence DESC, t.sequence DESC LIMIT -1 OFFSET 100)") ||
           fail(query.lastError().text());
}

bool TaskStore::contains(const QString &taskId) const
{
    if (!available())
        return false;
    QSqlQuery query(m_database);
    query.prepare("SELECT 1 FROM tasks WHERE id=?");
    query.addBindValue(taskId);
    return query.exec() && query.next();
}

QList<TaskStore::Record> TaskStore::load()
{
    struct Row { Record record; QVariant owner; QByteArray stored; ReleasedAttempt released; };
    QList<Row> rows;
    QSqlQuery query(m_database);
    if (!available() || !query.exec("SELECT id, owner, snapshot, request, "
                                     "(SELECT MAX(sequence) FROM task_events WHERE task_id=tasks.id) "
                                     "FROM tasks ORDER BY sequence")) {
        if (available())
            fail(query.lastError().text());
        return {};
    }
    while (query.next()) {
        const auto stored = query.value(2).toByteArray();
        auto view = QJsonDocument::fromJson(stored).object().toVariantMap();
        if (view.isEmpty())
            continue;
        view["taskId"] = query.value(0).toString();
        const auto generation = view.take(releaseKey).toString();
        rows.append({{view, QJsonDocument::fromJson(query.value(3).toByteArray()).object()}, query.value(1), stored,
                     {query.value(4).toLongLong(), generation}});
    }
    query.finish();

    static const QRegularExpression ownerId("^[a-f0-9]{32}$");
    QList<Record> history;
    for (auto &row : rows) {
        const auto owner = row.owner.toString();
        std::unique_ptr<QLockFile> previous;
        if (!owner.isEmpty()) {
            if (owner == m_session || !ownerId.match(owner).hasMatch())
                continue;
            previous = std::make_unique<QLockFile>(lockPath(m_directory, owner));
            previous->setStaleLockTime(0);
            if (!previous->tryLock(0))
                continue;
        }
        const auto receipt = (!owner.isEmpty() || row.record.view.value("state").toString() == QStringLiteral("已中断"))
                                 ? CommittedOutput::read(row.record.view) : CommittedOutput::Receipt{};
        if (!owner.isEmpty() || receipt) {
            const auto original = row.record.view;
            if (receipt) {
                row.record.view.insert(receipt.recoveredState());
                if (row.record.view.value("state") == QStringLiteral("完成")) row.record.view.remove("errorCode");
            } else {
                row.record.view["state"] = QStringLiteral("已中断");
                row.record.view["progress"] = 0.0;
                row.record.view["message"] = row.record.request.isEmpty()
                    ? QStringLiteral("上次运行中断，请重新提交此任务")
                    : QStringLiteral("上次运行中断，可手动再次处理");
                row.record.view["errorCode"] = "interrupted";
            }
            if (!m_database.transaction()) {
                fail(m_database.lastError().text());
                continue;
            }
            query.prepare("UPDATE tasks SET owner=NULL, snapshot=?, request=CASE WHEN ? THEN NULL ELSE request END "
                          "WHERE id=? AND owner IS ? AND snapshot=?");
            auto releasedView = snapshot(row.record.view);
            const bool finished = receipt && row.record.view.value("state") == QStringLiteral("完成");
            row.released.generation = !finished && !row.record.request.isEmpty() ? newId() : QString{};
            if (!row.released.generation.isEmpty())
                releasedView.insert(releaseKey, row.released.generation);
            query.addBindValue(encodeSnapshot(releasedView));
            query.addBindValue(finished);
            query.addBindValue(row.record.view.value("taskId"));
            query.addBindValue(row.owner);
            query.addBindValue(row.stored);
            if (!query.exec()) {
                fail(query.lastError().text());
                m_database.rollback();
                continue;
            }
            if (query.numRowsAffected() != 1 || !addEvent(original, true, true) ||
                !addEvent(snapshot(row.record.view), false, false, &row.released.event) || !writeArtifacts(row.record.view)) {
                m_database.rollback();
                continue;
            }
            if (!commit())
                continue;
            if (receipt) {
                if (finished) row.record.request = {};
                CommittedOutput::acknowledge(row.record.view);
            }
        }
        if (BatchFeedback::terminalWithOutputs(row.record.view.value("state").toString())) {
            const auto outputs = readArtifacts(row.record.view.value("taskId").toString());
            if (!outputs.isEmpty())
                row.record.view["outputs"] = outputs;
        }
        if (!row.record.request.isEmpty() && row.released.event > 0)
            m_seenReleases.insert(row.record.view.value("taskId").toString(), row.released);
        history.append(std::move(row.record));
    }
    // Recovery can turn old orphaned rows into terminal history. Keep what
    // SQLite actually retained, not a second positional cap that hides approvals.
    if (!prune())
        return history;
    if (!query.exec("SELECT id FROM tasks WHERE owner IS NULL")) {
        fail(query.lastError().text());
        return history;
    }
    QSet<QString> retained;
    while (query.next())
        retained.insert(query.value(0).toString());
    if (query.lastError().isValid()) {
        fail(query.lastError().text());
        return history;
    }
    history.removeIf([&](const Record &row) {
        return !retained.contains(row.view.value("taskId").toString());
    });
    return history;
}

bool TaskStore::clearHistory()
{
    if (!available())
        return false;
    QSqlQuery query(m_database);
    if (!query.exec("DELETE FROM tasks WHERE owner IS NULL"))
        return fail(query.lastError().text());
    m_seenReleases.clear();
    return true;
}
