#pragma once
#include <QJsonObject>
#include <QStringList>

namespace TaskWorkerLifecycle {
inline constexpr int cancelGraceMs = 5000;
inline constexpr int progressIntervalMs = 50;
enum class Intent { Cancel, PauseBatch };

QStringList arguments();
void addWireFields(QJsonObject &request, const QString &workspace);
QByteArray encodeRequest(const QJsonObject &request);
void removeTransientFields(QJsonObject &request);
bool canSignal(Intent intent, const QString &tool, bool hasWorkspace, bool hasOutcome, bool deadlineActive);
QString writeMarker(Intent intent, const QString &workspace);
}
