#include "taskhistoryreview.h"
#include "taskfeedback.h"
#include "historyreview.h"
#include "workerprotocol.h"

#include <QCoreApplication>
#include <QCryptographicHash>
#include <QDateTime>
#include <QJsonArray>
#include <QJsonDocument>
#include <QRegularExpression>
#include <QSet>
#include <QSysInfo>
#include <algorithm>

namespace TaskHistoryReview {
QStringList diagnosticToolIds(const QJsonObject &request)
{
 QStringList ids{request.value("tool").toString()};
 for (const auto &step : request.value("steps").toArray())
  ids.append(step.toObject().value("tool").toString());
 for (const auto &node : request.value("workflow").toObject().value("nodes").toArray())
  if (node.toObject().value("kind") == "tool") ids.append(node.toObject().value("tool").toString());
 ids.removeAll(QString{});
 ids.removeDuplicates();
 return ids;
}

static QString phaseFor(const QVariantMap &event)
{
 static const QHash<QString, QString> phases{{"等待", "queued"}, {"运行中", "running"}, {"完成", "completed"},
     {"失败", "failed"}, {"部分成功", "partial"}, {"已取消", "cancelled"}, {"已中断", "interrupted"}, {"待人工确认", "approval_required"},
     {"可继续", "resumable"}};
 return phases.value(event.value("state").toString(), "unknown");
}

static bool validReportId(const QString &id)
{
 static const QRegularExpression pattern("^[0-9a-f]{32}$");
 return pattern.match(id).hasMatch();
}

static QVariantMap diagnosticEvent(const QVariantMap &event, bool includeWallClock = true)
{
 QVariantMap result{{"phase", phaseFor(event)}};
 const auto code = event.value("errorCode").toString();
 if (!code.isEmpty()) result.insert("error_code", TaskFeedback::knownCode(code) ? code : QStringLiteral("unknown_error"));
 const auto attempt = event.value("attempt").toInt();
 if (attempt > 0) result.insert("attempt", attempt);
 const auto timestamp = event.value("timestamp").toLongLong();
 if (includeWallClock && timestamp > 0)
  result.insert("time_utc", QDateTime::fromMSecsSinceEpoch(timestamp, Qt::UTC).toString(Qt::ISODateWithMs));
 return result;
}

static void collectEngines(QVariantMap &engines, const QVariantMap &spec)
{
 static const QSet<QString> supported{"ffmpeg", "tesseract", "LibreOffice", "whisper-cli", "OpenCV", "pillow-heif"};
 const auto unavailable = spec.value("missing_engines");
 const bool known = unavailable.typeId() == QMetaType::QVariantList || unavailable.typeId() == QMetaType::QStringList;
 const auto missing = unavailable.toStringList();
 for (const auto &engine : spec.value("engines").toStringList()) {
  if (supported.contains(engine))
   engines.insert(engine, !known ? "unknown" : missing.contains(engine) ? "missing" : "available");
 }
}

// Render only the locally projected summary, never worker messages, UI text or
// caller-provided JSON. Keep the selected scope in the exact reviewed bytes.
static QString readableSummary(const QVariantMap &report)
{
 const auto stats = report.value("summary").toMap();
 const auto codes = stats.value("error_codes").toMap();
 const auto engines = report.value("catalogue_engine_availability").toMap();
 const bool problems = report.value("event_filter").toString() != "all";
 const bool partial = stats.value("partial").toInt() > 0;
 const auto version = report.value("application_version").toString();
 static const QRegularExpression release(R"(\A[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}\z)");
 const bool single = report.value("report").toString() == "single_task_log";
 QStringList lines{single ? QStringLiteral("万象 · 单任务脱敏排障摘要") : QStringLiteral("万象 · 脱敏应用日志摘要"),
     QStringLiteral("应用版本：%1　处理协议：%2")
         .arg(release.match(version).hasMatch() ? version : QStringLiteral("未知"))
         .arg(report.value("worker_protocol_version").toInt()),
     (single ? QStringLiteral("范围：仅本次所选任务，%1，最近 %2 条") : QStringLiteral("范围：%1，最近 %2 条"))
         .arg(problems ? (partial ? QStringLiteral("含失败、部分成功与中断") : QStringLiteral("仅失败与中断")) : QStringLiteral("全部事件"))
         .arg(report.value("event_limit").toInt())};
 if (!report.value("history_available").toBool())
  lines << QStringLiteral("历史暂不可读，无法统计任务事件。");
 else if (!stats.value("events").toInt())
  lines << (problems ? QStringLiteral("暂无失败或中断事件。") : QStringLiteral("暂无已保存的任务事件。"));
 else {
  if (report.value("events_truncated").toBool()) lines << QStringLiteral("更早的匹配事件已省略。");
  lines << QStringLiteral("共 %1 条事件，涉及 %2 个任务。失败 %3 次，中断 %4 次。")
      .arg(stats.value("events").toInt()).arg(stats.value("tasks").toInt())
      .arg(stats.value("failed").toInt()).arg(stats.value("interrupted").toInt());
  if (partial) lines << QStringLiteral("其中另有 %1 次部分成功；没有将它们计作全部失败。").arg(stats.value("partial").toInt());
  lines << QStringLiteral("按事件计数，同一任务可以出现多次。");
  if (!codes.isEmpty()) {
   lines << QStringLiteral("\n状态码与排查建议");
   auto keys = codes.keys(); // QMap key order breaks frequency ties.
   std::stable_sort(keys.begin(), keys.end(), [&](const QString &a, const QString &b) {
    return codes.value(a).toInt() > codes.value(b).toInt();
   });
   for (const auto &key : keys)
    lines << QStringLiteral("%1 次 · %2：%3").arg(codes.value(key).toInt()).arg(key, TaskFeedback::hint(key));
  } else if (stats.value("failed").toInt() || stats.value("interrupted").toInt())
   lines << QStringLiteral("未记录状态码，请在任务历史中查看执行记录。");
 }
 lines << QStringLiteral("\n引擎状态（来自工具目录，非实时检测）");
 if (engines.isEmpty()) lines << QStringLiteral("暂无引擎信息。");
 for (auto it = engines.cbegin(); it != engines.cend(); ++it) {
  const auto state = it.value().toString();
  lines << QStringLiteral("%1：%2").arg(it.key(), state == "available" ? QStringLiteral("可用") :
      state == "missing" ? QStringLiteral("缺少") : QStringLiteral("未知"));
 }
 return lines.join('\n') + '\n';
}

static QString renderLog(const std::optional<QVariantList> &latestEvents, const QVariantList &catalogue,
                         int limit, bool problemsOnly, bool summaryOnly, const QString &format, bool single)
{
 if (!validLogLimit(limit) || (format != "json" && (format != "txt" || !summaryOnly))) return {};
 QVariantMap engines;
 for (const auto &entry : catalogue) collectEngines(engines, entry.toMap());

 // Assign report-local references in chronological order. Never emit original
 // identifiers, wall clock times, tool choices, free text or task parameters.
 const qsizetype total = latestEvents ? latestEvents->size() : 0;
 QHash<QString, int> references;
 QHash<QString, qint64> firstSeen;
 QVariantList events;
 QVariantMap errorCounts;
 int failed = 0, interrupted = 0, partial = 0;
 for (qsizetype i = std::min<qsizetype>(total, limit); i > 0; --i) {
  const auto record = latestEvents->at(i - 1).toMap();
  auto event = diagnosticEvent(record, false);
  const auto phase = event.value("phase").toString();
  if (phase == "failed") ++failed;
  else if (phase == "interrupted") ++interrupted;
  else if (phase == "partial") ++partial;
  else if (problemsOnly) return {}; // Never label an unfiltered result as problems-only.
  const auto code = event.value("error_code").toString(); // Already allow-listed.
  if (!code.isEmpty()) errorCounts.insert(code, errorCounts.value(code).toInt() + 1);
  const auto id = record.value("taskId").toString();
  if (!references.contains(id)) references.insert(id, int(references.size()) + 1);
  if (summaryOnly) continue; // Omit even relative timing and retry counts.
  event.insert("task", references.value(id));
  const auto timestamp = record.value("timestamp").toLongLong();
  if (timestamp > 0) {
   if (!firstSeen.contains(id)) firstSeen.insert(id, timestamp);
   const auto start = firstSeen.value(id);
   if (timestamp >= start) event.insert("since_first_observed_ms", timestamp - start);
  }
  events.append(event);
 }
 const QVariantMap report{{"schema_version", 1}, {"report", single ? "single_task_log" : "application_log"},
     {"application_version", QCoreApplication::applicationVersion()}, {"worker_protocol_version", WorkerProtocol::version},
     {"catalogue_engine_availability", engines}, {"history_available", latestEvents.has_value()},
     {"event_filter", problemsOnly ? (partial ? "failed_interrupted_or_partial" : "failed_or_interrupted") : "all"},
     {"event_limit", limit}, {"events_truncated", total > limit}, {"summary_only", summaryOnly}, {"events", events},
     {"summary", QVariantMap{{"events", std::min<qsizetype>(total, limit)}, {"tasks", references.size()},
                             {"failed", failed}, {"interrupted", interrupted}, {"partial", partial},
                             {"error_codes", errorCounts}}}};
 if (format == "txt") return readableSummary(report);
 return QString::fromUtf8(QJsonDocument::fromVariant(report).toJson(QJsonDocument::Indented));
}

QString applicationLog(const std::optional<QVariantList> &latestEvents, const QVariantList &catalogue,
                       int limit, bool problemsOnly, bool summaryOnly, const QString &format)
{
 return renderLog(latestEvents, catalogue, limit, problemsOnly, summaryOnly, format, false);
}

QVariantMap taskLog(const std::optional<QVariantList> &latestEvents, const QVariantList &catalogue,
                    const QVariantList &jobs, const QString &taskId, int limit, bool problemsOnly,
                    bool summaryOnly, const QString &format)
{
 if (taskId.size() != 32 || !validReportId(taskId) || !latestEvents || latestEvents->isEmpty()) return {};
 const auto latest = latestEvents->first().toMap();
 const auto phase = phaseFor(latest);
 if (phase != "failed" && phase != "partial" && phase != "interrupted") return {};
 const auto job = std::find_if(jobs.cbegin(), jobs.cend(), [&](const auto &entry) {
  return entry.toMap().value("taskId").toString() == taskId;
 });
 if (job == jobs.cend() || phaseFor(job->toMap()) != phase) return {};
 for (const auto &entry : *latestEvents) {
  const auto event = entry.toMap();
  if (event.value("taskId").toString() != taskId || event.value("sequence").toLongLong() <= 0) return {};
 }
 const auto text = renderLog(latestEvents, catalogue, limit, problemsOnly, summaryOnly, format, true);
 if (text.isEmpty()) return {};
 // The same counts can recur after a retry, or match a different task. Keep
 // this local comparison key out of both the serialized report and clipboard.
 const QJsonArray scope{taskId, limit, problemsOnly, summaryOnly, format, QJsonArray::fromVariantList(*latestEvents)};
 const auto revision = QCryptographicHash::hash(QJsonDocument(scope).toJson(QJsonDocument::Compact),
                                                 QCryptographicHash::Sha256).toHex();
 return {{"text", text}, {"revision", QString::fromLatin1(revision)}};
}

QVariantMap compareResults(const QVariantList &jobs, const QString &before, const QString &after)
{
 if (before.isEmpty() || before == after)
  return {{"error", QStringLiteral("请选择两条不同的任务记录")}};
 const auto lookup = [&](const QString &id) {
  for (const auto &item : jobs) {
   const auto job = item.toMap();
   if (job.value("taskId").toString() == id) return job;
  }
  return QVariantMap{};
 };
 const auto first = lookup(before);
 const auto second = lookup(after);
 const QStringList eligible{"完成", "部分成功", "失败", "已取消", "已中断"};
 if (!eligible.contains(first.value("state").toString()) || !eligible.contains(second.value("state").toString()))
  return {{"error", QStringLiteral("任务记录不可用，或尚未完成")}};
 return HistoryReview::compare(first, second);
}

QString diagnostic(const QVariantList &jobs, const QString &taskId, const EventLookup &eventsFor,
                   const ToolLookup &tool, const RequestLookup &retryRequest, bool bundled) {
 if (!validReportId(taskId)) return {};
 const auto job = std::find_if(jobs.cbegin(), jobs.cend(), [&](const auto &item) {
  return item.toMap().value("taskId").toString() == taskId;
 });
 if (job == jobs.cend()) return {};
 const auto row = job->toMap();
 auto task = diagnosticEvent(row);
 const auto phase = task.value("phase").toString();
 if (phase != "failed" && phase != "partial" && phase != "interrupted" && phase != "cancelled") return {};
 const auto records = eventsFor(taskId);
 QVariantList events;
 for (const auto &record : records.mid(0, 100)) events.prepend(diagnosticEvent(record.toMap()));
 task.insert("id", taskId);
 task.insert("events", events);
 task.insert("events_truncated", records.size() > 100);

 static const QRegularExpression versionPattern("^\\d{1,4}\\.\\d{1,4}\\.\\d{1,4}$");
 const auto taskVersion = row.value("diagnosticVersion").toString();
 if (versionPattern.match(taskVersion).hasMatch()) task.insert("application_version", taskVersion);
 auto requested = row.value("diagnosticTools").toStringList();
 if (requested.isEmpty()) {
  requested = diagnosticToolIds(retryRequest(job - jobs.cbegin()));
  if (requested.isEmpty()) requested.append(row.value("toolId").toString());
 }
 QVariantMap engines;
 QStringList tools;
 for (const auto &id : requested) {
  const auto spec = tool(id);
  if (spec.isEmpty() || tools.contains(id)) continue;
  tools.append(id);
  collectEngines(engines, spec);
 }
 task.insert("tools", tools);
 // Export structured fields only. Error and node text can contain arbitrary user data.
 const QVariantMap report{{"schema_version", 1}, {"application_version", QCoreApplication::applicationVersion()},
     {"worker_protocol_version", WorkerProtocol::version}, {"system", QSysInfo::kernelType()},
     {"system_version", QSysInfo::kernelVersion()}, {"architecture", QSysInfo::currentCpuArchitecture()},
     {"engine_configuration", bundled ? "bundled" : "development"},
     {"catalogue_engine_availability_at_export", engines}, {"task", task}};
 return QString::fromUtf8(QJsonDocument::fromVariant(report).toJson(QJsonDocument::Indented));
}

QString diagnosticBatch(const QVariantList &jobs, const QStringList &taskIds, const EventLookup &eventsFor)
{
 if (taskIds.isEmpty() || taskIds.size() > 50) return {};
 QSet<QString> seen;
 QVariantList tasks;
 for (const auto &id : taskIds) {
  if (!validReportId(id) || seen.contains(id)) return {};
  const auto job = std::find_if(jobs.cbegin(), jobs.cend(), [&](const auto &value) {
   return value.toMap().value("taskId").toString() == id;
  });
  if (job == jobs.cend()) return {}; // Never silently omit a selected task.
  seen.insert(id);
  const auto phase = phaseFor(job->toMap());
  QVariantList phases;
  const auto history = eventsFor(id);
  const auto count = std::min<qsizetype>(history.size(), 100);
  for (qsizetype i = 0; i < count; ++i)
   phases.prepend(phaseFor(history.at(i).toMap()));
  tasks.append(QVariantMap{{"id", id}, {"phase", phase}, {"events", phases}, {"events_truncated", history.size() > count}});
 }
 const QVariantMap report{{"schema_version", 1}, {"report", "selected_task_diagnostics"}, {"tasks", tasks}};
 return QString::fromUtf8(QJsonDocument::fromVariant(report).toJson(QJsonDocument::Indented));
}
}
