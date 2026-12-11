#include "taskhistoryreview.h"
#include "historyreview.h"
#include "workerprotocol.h"

#include <QCoreApplication>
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

static QVariantMap diagnosticEvent(const QVariantMap &event)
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
 if (timestamp > 0)
  result.insert("time_utc", QDateTime::fromMSecsSinceEpoch(timestamp, Qt::UTC).toString(Qt::ISODateWithMs));
 return result;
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
 static const QSet<QString> supportedEngines{"ffmpeg", "tesseract", "LibreOffice", "whisper-cli", "OpenCV", "pillow-heif"};
 QVariantMap engines;
 QStringList tools;
 for (const auto &id : requested) {
  const auto spec = tool(id);
  if (spec.isEmpty() || tools.contains(id)) continue;
  tools.append(id);
  const auto missing = spec.value("missing_engines").toStringList();
  for (const auto &engine : spec.value("engines").toStringList()) {
   if (supportedEngines.contains(engine))
    engines.insert(engine, !spec.contains("missing_engines") ? "unknown" : missing.contains(engine) ? "missing" : "available");
  }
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
