#pragma once

#include <QJsonObject>
#include <QStringList>
#include <QVariant>
#include <functional>
#include <optional>

// Read-only projection of the desktop histories. The caller owns retention,
// the task store, and filesystem export.
namespace TaskHistoryReview {
using EventLookup = std::function<QVariantList(const QString &taskId)>;
using ToolLookup = std::function<QVariantMap(const QString &toolId)>;
using RequestLookup = std::function<QJsonObject(qsizetype jobIndex)>;

inline constexpr int applicationLogLimit = 100;
inline constexpr bool validLogLimit(int limit) { return limit == 25 || limit == 50 || limit == applicationLogLimit; }
QString applicationLog(const std::optional<QVariantList> &latestEvents, const QVariantList &catalogue,
                       int limit = applicationLogLimit, bool problemsOnly = false, bool summaryOnly = false,
                       const QString &format = "json");

// Returns {text, revision}. Only text is publishable; revision binds the local
// preview to its exact task, event stream, scope and reviewed content.
QVariantMap taskLog(const std::optional<QVariantList> &latestEvents, const QVariantList &catalogue,
                    const QVariantList &jobs, const QString &taskId, int limit, bool problemsOnly,
                    bool summaryOnly, const QString &format);

QStringList diagnosticToolIds(const QJsonObject &request);
QVariantMap compareResults(const QVariantList &jobs, const QString &before, const QString &after);
QString diagnostic(const QVariantList &jobs, const QString &taskId, const EventLookup &events,
                   const ToolLookup &tool, const RequestLookup &retryRequest, bool bundled);
QString diagnosticBatch(const QVariantList &jobs, const QStringList &taskIds, const EventLookup &events);
}
