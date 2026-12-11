#pragma once

#include <QJsonObject>
#include <QString>
#include <algorithm>

namespace QueuePolicy {

struct Capacity {
    qsizetype total;
    qsizetype running;
    bool exclusiveRunning;
};

enum class WaitReason { Paused, EarlierTask, ExclusiveRunning, NeedsExclusive, SlotsFull, Starting };

bool requiresExclusive(const QJsonObject &request);
bool canDispatch(Capacity capacity, bool exclusive);
WaitReason waitingReason(Capacity capacity, bool paused, bool earlierUnpaused, bool exclusive);
QString reasonText(WaitReason reason);

// Only paused items are bypassed. A blocked first unpaused item is a
// barrier even if later lightweight work could fit.
template<typename Iterator, typename IsPaused, typename RequestJson>
Iterator next(Iterator first, Iterator last, Capacity capacity, IsPaused isPaused, RequestJson requestJson)
{
    const auto candidate = std::find_if(first, last, [&](const auto &item) { return !isPaused(item); });
    if (candidate == last || !canDispatch(capacity, requiresExclusive(requestJson(*candidate))))
        return last;
    return candidate;
}

}
