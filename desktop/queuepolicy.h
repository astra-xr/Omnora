#pragma once

#include <QJsonObject>
#include <QString>
#include <algorithm>

namespace QueuePolicy {

struct Capacity {
    qsizetype total;
    qsizetype running;
    bool exclusiveRunning;
    quint64 availableMiB = 0;
    bool memoryKnown = false;
    qint64 tempFreeMiB = -1;
};

enum class WaitReason { Paused, EarlierTask, ExclusiveRunning, NeedsExclusive, SlotsFull, Starting, LowMemory, LowTempSpace };

void sampleMemory(Capacity &capacity);
void sampleTempSpace(Capacity &capacity);
qint64 temporaryBudget(const QJsonObject &request);
bool requiresExclusive(const QJsonObject &request);
bool canDispatch(Capacity capacity, bool exclusive);
WaitReason waitingReason(Capacity capacity, bool paused, bool earlierUnpaused, bool exclusive, qint64 tempMiB = 0);
QString reasonText(WaitReason reason);

// Only paused items are bypassed. A blocked first unpaused item is a
// barrier even if later lightweight work could fit.
template<typename Iterator, typename IsPaused, typename RequestJson>
Iterator next(Iterator first, Iterator last, Capacity capacity, IsPaused isPaused, RequestJson requestJson)
{
    const auto candidate = std::find_if(first, last, [&](const auto &item) { return !isPaused(item); });
    if (candidate == last)
        return last;
    const auto &request = requestJson(*candidate);
    if (waitingReason(capacity, false, false, requiresExclusive(request), temporaryBudget(request)) != WaitReason::Starting)
        return last;
    return candidate;
}

}
