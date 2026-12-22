#include "flowschedule.h"
#include "taskfeedback.h"
#include "outputpath.h"
#include "taskstore.h"
#include <QDateTime>
#include <QDirIterator>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QSaveFile>
#include <algorithm>

#ifdef Q_OS_WIN
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#endif

namespace {
constexpr qsizetype MaximumState = 24 * 1024 * 1024;
constexpr int MaximumRules = 24;
constexpr int MaximumFiles = 20000;
constexpr int BatchSize = 1000;

bool safeDirectory(const QString &path, bool allowMissing)
{
    if (!QDir::isAbsolutePath(path) || path.startsWith("//"))
        return false;
    auto directory = QDir(path).absolutePath();
    const QFileInfo target(directory);
    if (target.exists() ? !target.isDir() : !allowMissing)
        return false;
    for (;;) {
        const QFileInfo item(directory);
        if (item.isSymLink() || item.isJunction())
            return false;
        if (QDir(directory).isRoot())
            return true;
        const auto parent = item.absolutePath();
        if (parent == directory)
            return false;
        directory = parent;
    }
}

bool readyToRead(const QString &path)
{
#ifdef Q_OS_WIN
    auto name = QDir::toNativeSeparators(path);
    if (name.size() >= 248)
        name.prepend(QStringLiteral("\\\\?\\"));
    const auto handle = CreateFileW(reinterpret_cast<LPCWSTR>(name.utf16()), GENERIC_READ, FILE_SHARE_READ,
                                    nullptr, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (handle == INVALID_HANDLE_VALUE)
        return false;
    CloseHandle(handle);
    return true;
#else
    QFile file(path);
    return file.open(QIODevice::ReadOnly);
#endif
}

QString fingerprint(const QFileInfo &file)
{
    return QString::number(file.size()) + ':' + QString::number(file.lastModified().toMSecsSinceEpoch());
}

bool unchanged(const QString &path, const QString &stamp)
{
    const QFileInfo file(path);
    return file.isFile() && !file.isSymLink() && !file.isJunction() &&
           fingerprint(file) == stamp && readyToRead(path);
}

bool inTimeWindow(const QJsonObject &config, qint64 now)
{
    const auto local = QDateTime::fromMSecsSinceEpoch(now);
    const int minute = local.time().hour() * 60 + local.time().minute();
    return config.value("days").toArray().contains(local.date().dayOfWeek()) &&
           minute >= config.value("start").toInt() && minute < config.value("end").toInt();
}

QJsonObject executionGraph(QJsonObject graph)
{
    auto nodes = graph.value("nodes").toArray();
    for (int index = 0; index < nodes.size(); ++index) {
        auto node = nodes[index].toObject();
        node.remove("position");
        node.remove("group");
        nodes[index] = node;
    }
    graph.insert("nodes", nodes);
    return graph;
}
}

namespace {
void noteRuleActivity(QJsonObject &rule, qint64 now, const QString &kind, const QString &task = {}, int count = 0, const QString &reason = {})
{
    auto rows = rule.value("activity").toArray();
    QJsonObject event{{"at", now}, {"kind", kind}, {"task", task}, {"count", count}};
    if (!reason.isEmpty()) {
        const auto info = TaskFeedback::make(QStringLiteral("trigger_failed"), reason);
        event["message"] = info.value("reason").toString();
        event["feedback"] = QJsonObject::fromVariantMap(info);
    }
    rows.prepend(event);
    while (rows.size() > 20) rows.removeLast();
    rule.insert("activity", rows);
}
}
FlowSchedule::FlowSchedule(const QString &directory)
    : m_catalog(QDir(directory).filePath("flow-automation.json")),
      m_lock(QDir(directory).filePath("flow-automation.lock"))
{
    if (directory.isEmpty() || !QDir().mkpath(directory))
        return;
    m_lock.setStaleLockTime(0);
    m_enabledHere = m_lock.tryLock();
    QFile file(m_catalog);
    if (!file.exists())
        return;
    if (!file.open(QIODevice::ReadOnly) || file.size() > MaximumState) {
        m_readError = QStringLiteral("无法读取保存的自动触发规则");
        return;
    }
    const auto document = QJsonDocument::fromJson(file.read(MaximumState + 1));
    if (!document.isObject()) {
        m_readError = QStringLiteral("保存的自动触发规则格式无效");
        return;
    }
    const auto saved = document.object();
    if (saved.value("version").toInt() == 2 && saved.value("rules").isArray()) {
        m_rules = saved.value("rules").toArray();
    } else if (saved.value("version").toInt() == 1 && saved.value("configuration").isObject()) {
        auto legacy = saved;
        auto configuration = legacy.value("configuration").toObject();
        configuration.insert("id", "legacy");
        configuration.insert("name", QStringLiteral("2.0.0 自动触发规则"));
        configuration.insert("enabled", true);
        configuration.insert("days", QJsonArray{1,2,3,4,5,6,7});
        configuration.insert("start", 0);
        configuration.insert("end", 1440);
        configuration.insert("settle", 10);
        legacy.remove("version");
        legacy.insert("configuration", configuration);
        m_rules = {legacy};
    } else if (!saved.isEmpty()) {
        m_readError = QStringLiteral("保存的自动触发规则格式无效");
    }
}

QVariantMap FlowSchedule::settings() const
{
    QVariantList rules;
    for (const auto value : m_rules) {
        const auto rule = value.toObject();
        const auto config = rule.value("configuration").toObject();
        auto summary = config.toVariantMap();
        auto activity = rule.value("activity").toArray();
        if (activity.isEmpty() && rule.value("queuedAt").toInteger() > 0)
            activity.append(QJsonObject{{"at", rule.value("queuedAt")}, {"kind", "submitted"},
                                        {"count", rule.value("queuedCount")}, {"task", ""}});
        summary.insert("activity", activity.toVariantList());
        const auto now = QDateTime::currentMSecsSinceEpoch();
        const bool manual = rule.value("manual").toBool();
        qint64 next = 0;
        if (manual || config.value("enabled").toBool()) {
            auto earliest = std::max<qint64>(now, rule.value("pausedUntil").toInteger());
            if (!manual && config.value("mode") != "folder")
                earliest = std::max<qint64>(earliest, rule.value("due").toInteger());
            if (manual || inTimeWindow(config, earliest)) next = earliest;
            else {
                // Calendar windows are evaluated in local time; stepping in UTC through
                // the next week correctly tolerates a skipped/repeated DST hour.
                auto candidate = ((earliest / 60'000) + 1) * 60'000;
                for (int minute = 0; minute < 8 * 24 * 60; ++minute, candidate += 60'000) {
                    if (inTimeWindow(config, candidate)) { next = candidate; break; }
                }
            }
        }
        summary.insert("nextCheckAt", next);
        summary.insert("queuedAt", rule.value("queuedAt").toInteger());
        summary.insert("queuedCount", rule.value("queuedCount").toInt());
        summary.insert("pausedUntil", rule.value("pausedUntil").toInteger());
        summary.insert("manual", rule.value("manual").toBool());
        summary.insert("error", m_errors.value(config.value("id").toString()));
        rules.append(summary);
    }
    return {{"rules", rules}, {"writable", m_enabledHere}, {"message", m_readError}};
}

QString FlowSchedule::persist(const QJsonArray &rules)
{
    const auto data = QJsonDocument(QJsonObject{{"version", 2}, {"rules", rules}}).toJson(QJsonDocument::Compact);
    QSaveFile file(m_catalog);
    if (data.size() > MaximumState || !file.open(QIODevice::WriteOnly) ||
        file.write(data) != data.size() || !file.commit())
        return QStringLiteral("自动触发规则保存失败，或规则记录超过 24 MiB");
    m_rules = rules;
    return {};
}

int FlowSchedule::find(const QString &id) const
{
    for (int index = 0; index < m_rules.size(); ++index)
        if (m_rules[index].toObject().value("configuration").toObject().value("id").toString() == id)
            return index;
    return -1;
}

QString FlowSchedule::configure(const QVariantMap &configuration)
{
    if (!m_enabledHere)
        return QStringLiteral("自动触发由另一个万象窗口管理");
    const auto source = QDir::cleanPath(comparableTaskPath(configuration.value("source").toString()));
    const auto output = QDir::cleanPath(comparableTaskPath(configuration.value("output").toString()));
    const auto relative = QDir(source).relativeFilePath(output);
    if (!safeDirectory(source, false) || !safeDirectory(output, true) ||
        !(relative == ".." || relative.startsWith("../") || QDir::isAbsolutePath(relative)))
        return QStringLiteral("请选择普通本地文件夹，并使用监听目录之外的输出目录");
    const auto workflow = QJsonObject::fromVariantMap(configuration.value("workflow").toMap());
    const auto nodes = workflow.value("nodes").toArray().size();
    if (workflow.value("version").toInt() != 1 || nodes < 1 || nodes > 32 ||
        TaskStore::hasPassword(workflow) || QJsonDocument(workflow).toJson(QJsonDocument::Compact).size() > 512 * 1024)
        return QStringLiteral("自动触发需要有效且不含密码的工作流");
    const auto mode = configuration.value("mode").toString();
    const auto minutes = configuration.value("minutes", 30).toInt();
    const int settle = configuration.value("settle", 10).toInt();
    const int start = configuration.value("start", 0).toInt();
    const int end = configuration.value("end", 1440).toInt();
    const QJsonArray days = QJsonArray::fromVariantList(configuration.value("days", QVariantList{1,2,3,4,5,6,7}).toList());
    if ((mode != "folder" && mode != "interval") || minutes < 1 || minutes > 1440 ||
        settle < 3 || settle > 600 || start < 0 || end > 1440 || start >= end || days.isEmpty() || days.size() > 7)
        return QStringLiteral("检查触发方式、间隔、稳定等待、星期或同日时段");
    for (const auto day : days)
        if (day.toInt() < 1 || day.toInt() > 7)
            return QStringLiteral("请选择有效的星期");

    auto id = configuration.value("id").toString();
    const auto name = configuration.value("name", QStringLiteral("文件整理")).toString().trimmed();
    if (name.isEmpty() || name.size() > 80)
        return QStringLiteral("请填写不超过 80 字的规则名称");
    const int index = find(id);
    if (!id.isEmpty() && index < 0)
        return QStringLiteral("找不到该规则");
    if (index < 0) {
        if (m_rules.size() >= MaximumRules)
            return QStringLiteral("最多保存 24 条规则");
        id = TaskStore::newId();
    }
    auto record = index < 0 ? QJsonObject{} : m_rules[index].toObject();
    const auto original = record.value("configuration").toObject();
    const QJsonObject payload{{"id", id}, {"name", name}, {"source", source}, {"output", output},
                              {"mode", mode}, {"minutes", minutes}, {"workflow", workflow},
                              {"enabled", configuration.value("enabled", true).toBool()}, {"days", days},
                              {"start", start}, {"end", end}, {"settle", settle}};
    const auto now = QDateTime::currentMSecsSinceEpoch();
    if (original.value("source") != source || original.value("output") != output ||
        executionGraph(original.value("workflow").toObject()) != executionGraph(workflow)) {
        record.remove("seen");
        record.remove("pending");
        record.remove("manual");
    }
    if (original.value("mode") != mode || original.value("minutes").toInt() != minutes)
        record.insert("due", now + minutes * 60'000LL);
    record.insert("configuration", payload);
    auto next = m_rules;
    if (index < 0) next.append(record);
    else next[index] = record;
    const auto error = persist(next);
    if (error.isEmpty()) {
        m_candidates.remove(id);
        m_errors.remove(id);
        m_readError.clear();
    }
    return error;
}

QString FlowSchedule::snooze(const QString &id, qint64 until, qint64 now)
{
    if (!m_enabledHere) return QStringLiteral("自动触发由另一个万象窗口管理");
    const int index = find(id);
    if (index < 0) return QStringLiteral("找不到该规则");
    if (until && (until <= now || until - now > 30LL * 86'400'000))
        return QStringLiteral("暂停结束时间须在未来 30 天内");
    auto next = m_rules;
    auto record = next[index].toObject();
    if (until) record.insert("pausedUntil", until);
    else record.remove("pausedUntil");
    next[index] = record;
    const auto error = persist(next);
    if (error.isEmpty()) m_candidates.remove(id);
    return error;
}

QString FlowSchedule::action(const QString &id, const QString &operation)
{
    if (!m_enabledHere)
        return QStringLiteral("自动触发由另一个万象窗口管理");
    const int index = find(id);
    if (index < 0)
        return QStringLiteral("找不到该规则");
    auto next = m_rules;
    auto record = next[index].toObject();
    auto config = record.value("configuration").toObject();
    if (operation == "remove") {
        next.removeAt(index);
    } else if (operation == "run") {
        if (record.value("pausedUntil").toInteger() > QDateTime::currentMSecsSinceEpoch())
            return QStringLiteral("规则仍在定时暂停，请先提前恢复");
        if (!record.value("manual").toBool() && !record.value("pending").isObject())
            record.remove("seen");
        record.insert("manual", true);
        next[index] = record;
    } else if (operation == "enable" || operation == "disable") {
        config.insert("enabled", operation == "enable");
        if (operation == "disable")
            record.remove("manual");
        record.insert("configuration", config);
        next[index] = record;
    } else {
        return QStringLiteral("未知的自动触发操作");
    }
    const auto error = persist(next);
    if (error.isEmpty() && operation == "remove") {
        m_errors.remove(id);
        m_candidates.remove(id);
    }
    return error;
}

QJsonObject FlowSchedule::snapshot(const QString &source, QString &error) const
{
    if (!safeDirectory(source, false)) {
        error = QStringLiteral("自动触发的输入目录不可用");
        return {};
    }
    QDirIterator iterator(source, QDir::Files | QDir::NoSymLinks | QDir::Readable);
    QJsonObject current;
    while (iterator.hasNext()) {
        iterator.next();
        const auto file = iterator.fileInfo();
        if (file.isJunction() || file.isSymLink() || !file.isFile())
            continue;
        current.insert(file.fileName(), fingerprint(file));
        if (current.size() > MaximumFiles) {
            error = QStringLiteral("自动触发目录的普通文件超过 20,000 个");
            return {};
        }
    }
    return current;
}

bool FlowSchedule::observe(Observation &candidate, const QString &stamp, qint64 now, qint64 settle)
{
    if (candidate.stamp != stamp || now < candidate.last || now - candidate.last > 30'000)
        candidate = {stamp, now, now};
    else
        candidate.last = now;
    return now - candidate.since >= settle;
}

QString FlowSchedule::pollRule(int index, const Submit &submit, const IsQueued &isQueued, qint64 now, bool &queued)
{
    auto rule = m_rules[index].toObject();
    const auto config = rule.value("configuration").toObject();
    const auto id = config.value("id").toString();
    const auto source = config.value("source").toString();
    const auto output = config.value("output").toString();
    const auto workflow = config.value("workflow").toObject().toVariantMap();
    const auto settle = config.value("settle").toInt() * 1000LL;
    const bool watch = config.value("mode").toString() == "folder";
    const bool manual = rule.value("manual").toBool();
    const auto pausedUntil = rule.value("pausedUntil").toInteger();
    if (pausedUntil > now) return {};
    const auto replace = [&](const QJsonObject &data) {
        auto next = m_rules;
        next[index] = data;
        return persist(next);
    };

    if (pausedUntil) {
        rule.remove("pausedUntil");
        m_candidates.remove(id);
        if (const auto error = replace(rule); !error.isEmpty()) return error;
    }
    if (!manual && (!config.value("enabled").toBool() || !inTimeWindow(config, now) ||
                    (!watch && now < rule.value("due").toInteger())))
        return {};
    if (!safeDirectory(output, true))
        return QStringLiteral("自动规则的输出目录不可用");
    const bool replaying = rule.value("pending").isObject();
    if (!replaying) {
        QString error;
        const auto current = snapshot(source, error);
        if (!error.isEmpty())
            return error;
        auto seen = rule.value("seen").toObject();
        for (const auto &name : seen.keys())
            if (!current.contains(name))
                seen.remove(name);
        auto &prior = m_candidates[id];
        QHash<QString, Observation> observed;
        QJsonArray paths;
        QJsonObject stamps;
        bool waiting = false;
        for (auto it = current.constBegin(); it != current.constEnd(); ++it) {
            if (seen.value(it.key()) == it.value())
                continue;
            const auto stamp = it.value().toString();
            auto candidate = prior.value(it.key());
            const bool stable = observe(candidate, stamp, now, settle);
            observed.insert(it.key(), candidate);
            const auto path = QDir(source).filePath(it.key());
            if (!stable || paths.size() >= BatchSize || !unchanged(path, stamp)) {
                waiting = true;
                continue;
            }
            paths.append(path);
            stamps.insert(it.key(), it.value());
        }
        prior = std::move(observed);
        if (paths.isEmpty() && waiting)
            return {};
        if (!paths.isEmpty()) {
            rule.insert("pending", QJsonObject{{"task", TaskStore::newId()}, {"paths", paths}, {"snapshot", stamps}});
            rule.insert("seen", seen);
            if (const auto error = replace(rule); !error.isEmpty())
                return error;
        } else {
            if (watch && !manual && rule.value("seen").toObject() == seen)
                return {};
            rule.insert("manual", false);
            rule.insert("seen", seen);
            rule.insert("due", now + config.value("minutes").toInt() * 60'000LL);
            return replace(rule);
        }
    }

    const auto pending = rule.value("pending").toObject();
    const auto pathList = pending.value("paths").toArray().toVariantList();
    const auto task = pending.value("task").toString();
    const auto stamps = pending.value("snapshot").toObject();
    if (!replaying || !isQueued || !isQueued(task)) {
        if (replaying) {
            if (!safeDirectory(source, false))
                return QStringLiteral("自动规则的来源目录不可用");
            auto &candidates = m_candidates[id];
            bool stable = true;
            for (const auto &pathValue : pathList) {
                const auto path = pathValue.toString();
                const QFileInfo file(path);
                const auto name = file.fileName();
                const auto stamp = stamps.value(name).toString();
                if (file.absolutePath() != source || !unchanged(path, stamp)) {
                    rule.remove("pending");
                    noteRuleActivity(rule, now, "stale", task, static_cast<int>(pathList.size()));
                    m_candidates.remove(id);
                    return replace(rule);
                }
                if (!observe(candidates[name], stamp, now, settle))
                    stable = false;
            }
            if (!stable)
                return {};
        }
        if (const auto error = submit(workflow, pathList, output, task); !error.isEmpty())
            return error;
        queued = true;
    }
    auto seen = rule.value("seen").toObject();
    for (auto item = stamps.constBegin(); item != stamps.constEnd(); ++item)
        seen.insert(item.key(), item.value());
    rule.insert("seen", seen);
    rule.insert("queuedAt", now);
    rule.insert("queuedCount", static_cast<qint64>(pathList.size()));
    noteRuleActivity(rule, now, "submitted", task, static_cast<int>(pathList.size()));
    rule.remove("pending");
    return replace(rule);
}

QString FlowSchedule::poll(const Submit &submit, qint64 now, const IsQueued &isQueued)
{
    if (!m_enabledHere || !m_readError.isEmpty() || m_rules.isEmpty())
        return {};
    QString warning;
    for (int offset = 0; offset < m_rules.size(); ++offset) {
        const int index = (m_cursor + offset) % static_cast<int>(m_rules.size());
        const auto config = m_rules[index].toObject().value("configuration").toObject();
        bool queued = false;
        const auto error = pollRule(index, submit, isQueued, now, queued);
        const auto id = config.value("id").toString();
        if (error.isEmpty()) m_errors.remove(id);
        else {
            if (m_errors.value(id) != error) {
                auto next = m_rules;
                auto rule = next[index].toObject();
                const auto activity = rule.value("activity").toArray();
                const auto previous = activity.isEmpty() ? QJsonObject{} : activity.first().toObject();
                if (previous.value("kind") != "failed" || previous.value("message").toString() != TaskFeedback::scrub(error)) {
                    noteRuleActivity(rule, now, "failed", {}, 0, error);
                    next[index] = rule;
                    persist(next); // diagnostics are supplementary; do not alter pending/seen
                }
            }
            m_errors.insert(id, error);
            if (warning.isEmpty()) warning = config.value("name").toString() + QStringLiteral("：") + error;
        }
        if (queued) {
            m_cursor = (index + 1) % static_cast<int>(m_rules.size());
            break;
        }
    }
    return warning;
}
