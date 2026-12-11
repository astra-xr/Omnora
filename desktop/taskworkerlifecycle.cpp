#include "taskworkerlifecycle.h"
#include "workerprotocol.h"
#include <QDir>
#include <QFile>
#include <QJsonDocument>

namespace TaskWorkerLifecycle {
namespace {
const char *markerName(Intent intent)
{
    return intent == Intent::Cancel ? "cancel" : "cancel.pause";
}
}

QStringList arguments()
{
    return {"-B", "-m", "formabox", "run", "--request", "-"};
}

void addWireFields(QJsonObject &request, const QString &workspace)
{
    request.insert("cancel", QDir(workspace).filePath(markerName(Intent::Cancel)));
    request.insert(WorkerProtocol::versionField, WorkerProtocol::version);
}

QByteArray encodeRequest(const QJsonObject &request)
{
    auto wireRequest = request;
    wireRequest.remove("_presetUsageKey");
    return QJsonDocument(wireRequest).toJson(QJsonDocument::Compact);
}

void removeTransientFields(QJsonObject &request)
{
    request.remove("cancel");
    request.remove("workflow_approval");
}

bool canSignal(Intent intent, const QString &tool, bool hasWorkspace, bool hasOutcome, bool deadlineActive)
{
    return hasWorkspace && !hasOutcome && !deadlineActive &&
           (intent == Intent::Cancel || tool == "folder.batch");
}

QString writeMarker(Intent intent, const QString &workspace)
{
    QFile flag(QDir(workspace).filePath(markerName(intent)));
    if (!flag.open(QIODevice::WriteOnly))
        return flag.errorString();
    flag.close();
    return {};
}
}
