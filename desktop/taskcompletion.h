#pragma once
#include <QJsonObject>
#include <QProcess>
#include <QVariant>
#include <functional>

namespace TaskCompletion {
using RecoveredState = std::function<QVariantMap()>;
QVariantMap resolve(const QJsonObject &request, const QJsonObject &reply, const QString &protocolError,
                    int exitCode, QProcess::ExitStatus exitStatus, bool cancelTimedOut,
                    const RecoveredState &recover);

enum class Retention { None, Approval, ScanSource, Retry };
Retention retention(const QString &state, const QString &tool, bool resumable, bool passwordProtected);
}
