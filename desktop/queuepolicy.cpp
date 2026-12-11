#include "queuepolicy.h"

namespace QueuePolicy {

bool requiresExclusive(const QJsonObject &request)
{
    const auto tool = request.value("tool").toString();
    return tool != "file.hash" && tool != "file.identify" && tool != "text.clean" && tool != "text.stats";
}

bool canDispatch(Capacity capacity, bool exclusive)
{
    return capacity.running < capacity.total && !capacity.exclusiveRunning &&
           (!exclusive || capacity.running == 0);
}

WaitReason waitingReason(Capacity capacity, bool paused, bool earlierUnpaused, bool exclusive)
{
    if (paused) return WaitReason::Paused;
    if (earlierUnpaused) return WaitReason::EarlierTask;
    if (capacity.exclusiveRunning) return WaitReason::ExclusiveRunning;
    if (capacity.running && exclusive) return WaitReason::NeedsExclusive;
    if (capacity.running == capacity.total) return WaitReason::SlotsFull;
    return WaitReason::Starting;
}

QString reasonText(WaitReason reason)
{
    switch (reason) {
    case WaitReason::Paused: return QStringLiteral("已暂停排队");
    case WaitReason::EarlierTask: return QStringLiteral("等待队列中的前序任务");
    case WaitReason::ExclusiveRunning: return QStringLiteral("等待独占任务完成");
    case WaitReason::NeedsExclusive: return QStringLiteral("此任务需独占资源，等待运行中的任务完成");
    case WaitReason::SlotsFull: return QStringLiteral("并行工作位已满");
    case WaitReason::Starting: return QStringLiteral("等待启动");
    }
    Q_UNREACHABLE();
}

}
