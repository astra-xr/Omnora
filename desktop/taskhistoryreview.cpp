#include "taskhistoryreview.h"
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
     {"失败", "failed"}, {"已取消", "cancelled"}, {"已中断", "interrupted"}, {"待人工确认", "approval_required"},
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
 static const QSet<QString> errorCodes{"unsupported_protocol", "invalid_request", "missing_dependency",
     "engine_failed", "timeout", "file_not_found", "permission_denied", "file_conflict", "io_error",
     "invalid_argument", "task_failed", "insufficient_space", "approval_required", "cancelled", "cancel_timeout",
     "process_start_failed", "process_crashed", "protocol_error", "invalid_output", "process_exit_failed",
     "interrupted", "temp_directory_failed"};
 QVariantMap result{{"phase", phaseFor(event)}};
 const auto code = event.value("errorCode").toString();
 if (!code.isEmpty()) result.insert("error_code", errorCodes.contains(code) ? code : QStringLiteral("unknown_error"));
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

static QString supportHint(const QString &code)
{
 if (code == "file_not_found") return QStringLiteral("找不到文件。检查文件是否移走、改名，或存储设备是否断开。");
 if (code == "permission_denied") return QStringLiteral("访问受限。检查输入可读、输出目录可写，文件未被占用。");
 if (code == "file_conflict") return QStringLiteral("文件冲突。先核对已有结果，再选择新的输出位置。");
 if (code == "insufficient_space") return QStringLiteral("空间不足。检查输出盘和临时目录所在磁盘的可用空间。");
 if (code == "io_error" || code == "temp_directory_failed")
  return QStringLiteral("读写异常。检查磁盘空间、连接和临时目录权限。");
 if (code == "missing_dependency" || code == "process_start_failed")
  return QStringLiteral("依赖缺失或进程无法启动。在设置中检查处理引擎是否可用。");
 if (code == "invalid_argument" || code == "invalid_request")
  return QStringLiteral("请求无效。核对文件类型、数量和工具参数。");
 if (code == "unsupported_protocol" || code == "protocol_error")
  return QStringLiteral("通信异常。检查应用和处理引擎版本是否匹配。");
 if (code == "timeout") return QStringLiteral("处理超时。检查资源占用，必要时分批处理。");
 if (code == "interrupted" || code == "cancel_timeout")
  return QStringLiteral("任务中断或取消超时。先检查输出，避免重复执行。");
 if (code == "cancelled") return QStringLiteral("任务已取消，不代表处理失败。");
 if (code == "approval_required") return QStringLiteral("任务等待确认。请在任务列表核对后再决定是否继续。");
 if (code == "invalid_output") return QStringLiteral("结果未通过检查。请保留原件，核对输出文件是否完整。");
 if (code == "engine_failed" || code == "process_crashed" || code == "process_exit_failed")
  return QStringLiteral("处理引擎异常。检查引擎状态和输入文件能否正常打开。");
 return QStringLiteral("请在任务历史中查看对应执行记录，确认原因后再决定是否重试。");
}

// Render only the locally projected summary, never worker messages, UI text or
// caller-provided JSON. Keep the selected scope in the exact reviewed bytes.
static QString readableSummary(const QVariantMap &report)
{
 const auto stats = report.value("summary").toMap();
 const auto codes = stats.value("error_codes").toMap();
 const auto engines = report.value("catalogue_engine_availability").toMap();
 const bool problems = report.value("event_filter").toString() == "failed_or_interrupted";
 const auto version = report.value("application_version").toString();
 static const QRegularExpression release(R"(\A[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}\z)");
 const bool single = report.value("report").toString() == "single_task_log";
 QStringList lines{single ? QStringLiteral("万象 · 单任务脱敏排障摘要") : QStringLiteral("万象 · 脱敏应用日志摘要"),
     QStringLiteral("应用版本：%1　处理协议：%2")
         .arg(release.match(version).hasMatch() ? version : QStringLiteral("未知"))
         .arg(report.value("worker_protocol_version").toInt()),
     (single ? QStringLiteral("范围：仅本次所选任务，%1，最近 %2 条") : QStringLiteral("范围：%1，最近 %2 条"))
         .arg(problems ? QStringLiteral("仅失败与中断") : QStringLiteral("全部事件"))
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
  lines << QStringLiteral("按事件计数，同一任务可以出现多次。");
  if (!codes.isEmpty()) {
   lines << QStringLiteral("\n状态码与排查建议");
   auto keys = codes.keys(); // QMap key order breaks frequency ties.
   std::stable_sort(keys.begin(), keys.end(), [&](const QString &a, const QString &b) {
    return codes.value(a).toInt() > codes.value(b).toInt();
   });
   for (const auto &key : keys)
    lines << QStringLiteral("%1 次 · %2：%3").arg(codes.value(key).toInt()).arg(key, supportHint(key));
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
 int failed = 0, interrupted = 0;
 for (qsizetype i = std::min<qsizetype>(total, limit); i > 0; --i) {
  const auto record = latestEvents->at(i - 1).toMap();
  auto event = diagnosticEvent(record, false);
  const auto phase = event.value("phase").toString();
  if (phase == "failed") ++failed;
  else if (phase == "interrupted") ++interrupted;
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
     {"event_filter", problemsOnly ? "failed_or_interrupted" : "all"},
     {"event_limit", limit}, {"events_truncated", total > limit}, {"summary_only", summaryOnly}, {"events", events},
     {"summary", QVariantMap{{"events", std::min<qsizetype>(total, limit)}, {"tasks", references.size()},
                             {"failed", failed}, {"interrupted", interrupted},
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
 if (phase != "failed" && phase != "interrupted") return {};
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
 const QStringList eligible{"完成", "失败", "已取消", "已中断"};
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
 if (phase != "failed" && phase != "interrupted" && phase != "cancelled") return {};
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
