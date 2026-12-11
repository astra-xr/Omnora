#pragma once

#include <QJsonObject>
#include <QStringList>
#include <QVariant>
#include <functional>

// Read-only projection of the desktop histories. The caller owns retention,
// the task store, and filesystem export.
namespace TaskHistoryReview {
using EventLookup = std::function<QVariantList(const QString &taskId)>;
using ToolLookup = std::function<QVariantMap(const QString &toolId)>;
using RequestLookup = std::function<QJsonObject(qsizetype jobIndex)>;

QStringList diagnosticToolIds(const QJsonObject &request);
QVariantMap compareResults(const QVariantList &jobs, const QString &before, const QString &after);
QString diagnostic(const QVariantList &jobs, const QString &taskId, const EventLookup &events,
                   const ToolLookup &tool, const RequestLookup &retryRequest, bool bundled);
QString diagnosticBatch(const QVariantList &jobs, const QStringList &taskIds, const EventLookup &events);
}
