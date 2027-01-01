#include "queuepolicy.h"
#include <QList>
#include <cstdio>

#define CHECK(expr) do { if (!(expr)) { std::fprintf(stderr, "%d: %s\n", __LINE__, #expr); return 1; } } while (false)

struct Job {
    bool paused;
    QJsonObject json;
};

int main()
{
    using namespace QueuePolicy;
    for (const auto *tool : {"file.hash", "file.identify", "text.clean", "text.stats"})
        CHECK(!requiresExclusive(QJsonObject{{"tool", tool}}));
    CHECK(requiresExclusive({{"tool", "file.split"}}));
    CHECK(requiresExclusive({{"workflow", QJsonObject{{"version", 1}}}}));
    CHECK(requiresExclusive({{"tool", "plugin.future"}}));
    CHECK(requiresExclusive({}));

    const auto select = [](const QList<Job> &jobs, Capacity capacity) {
        return next(jobs.cbegin(), jobs.cend(), capacity,
                    [](const Job &item) { return item.paused; },
                    [](const Job &item) -> const QJsonObject & { return item.json; });
    };
    const Capacity capacities[]{{2, 0, false}, {2, 1, false}, {2, 1, true}, {2, 2, false}};
    const WaitReason reasons[]{WaitReason::Paused, WaitReason::EarlierTask, WaitReason::ExclusiveRunning,
                               WaitReason::NeedsExclusive, WaitReason::SlotsFull, WaitReason::Starting};
    const QStringList texts{QStringLiteral("已暂停排队"), QStringLiteral("等待队列中的前序任务"),
        QStringLiteral("等待独占任务完成"), QStringLiteral("此任务需独占资源，等待运行中的任务完成"),
        QStringLiteral("并行工作位已满"), QStringLiteral("等待启动")};
    for (int i = 0; i < 6; ++i) CHECK(reasonText(reasons[i]) == texts.at(i));

    // Compare the extracted policy against the old dispatch and message
    // precedence for every queue of up to four paused/light/heavy requests.
    int fixtures = 0;
    for (int length = 0, variants = 1; length <= 4; ++length, variants *= 4) {
        for (int bits = 0; bits < variants; ++bits) {
            QList<Job> jobs;
            int pattern = bits;
            for (int i = 0; i < length; ++i, pattern /= 4)
                jobs.append(Job{bool(pattern & 1), QJsonObject{{"tool", pattern & 2 ? "file.split" : "file.hash"}}});
            for (const auto capacity : capacities) {
                ++fixtures;
                const auto selected = select(jobs, capacity);
                int prior = -1;
                for (int i = 0; i < jobs.size(); ++i) {
                    const auto &job = jobs[i];
                    const bool heavy = job.json.value("tool") == "file.split";
                    const int expectedReason = job.paused ? 0
                        : prior >= 0 ? 1 : capacity.exclusiveRunning ? 2
                        : capacity.running != 0 && heavy ? 3 : capacity.running == capacity.total ? 4 : 5;
                    CHECK(waitingReason(capacity, job.paused, prior >= 0, heavy) == reasons[expectedReason]);
                    if (!job.paused && prior < 0) prior = i;
                }
                int expected = jobs.size();
                if (prior >= 0 && capacity.running < 2 && !capacity.exclusiveRunning &&
                    (capacity.running == 0 || jobs[prior].json.value("tool") == "file.hash"))
                    expected = prior;
                CHECK(selected - jobs.cbegin() == expected);
            }
        }
    }
    CHECK(fixtures == 1364);
    CHECK(canDispatch({2, 0, false, 0, false}, true));
    CHECK(!canDispatch({2, 0, false, 191, true}, false));
    CHECK(canDispatch({2, 0, false, 192, true}, false));
    CHECK(!canDispatch({2, 1, false, 511, true}, false));
    CHECK(canDispatch({2, 1, false, 512, true}, false));
    CHECK(!canDispatch({2, 0, false, 767, true}, true));
    CHECK(canDispatch({2, 0, false, 768, true}, true));
    const Capacity low{2, 0, false, 400, true};
    CHECK(waitingReason(low, false, false, true) == WaitReason::LowMemory);
    CHECK(waitingReason(low, true, false, true) == WaitReason::Paused);
    CHECK(waitingReason(low, false, true, false) == WaitReason::EarlierTask);
    QList<Job> blocked{{false, {{"tool", "video.convert"}}}, {false, {{"tool", "file.hash"}}}};
    CHECK(select(blocked, low) == blocked.cend());
    blocked.front().paused = true;
    CHECK(select(blocked, low) == blocked.cbegin() + 1);
    Capacity disk{2, 0, false, 1024, true, 639};
    QList<Job> office{{false, {{"tool", "doc.pdf"}}}, {false, {{"tool", "file.hash"}}}};
    CHECK(select(office, disk) == office.cend());
    CHECK(temporaryBudget({{"tool", "doc.epub_pdf"}}) == 640);
    CHECK(temporaryBudget({{"tool", "pdf.render"}}) == 96);
    CHECK(temporaryBudget({{"tool", "pdf.select"}}) == 192);
    CHECK(temporaryBudget({{"tool", "pdf.merge"}}) == 192);
    CHECK(temporaryBudget({{"tool", "doc.markdown"}, {"params", QJsonObject{{"format", "pdf"}}}}) == 640);
    CHECK(temporaryBudget({{"tool", "doc.markdown"}, {"params", QJsonObject{{"format", "html"}}}}) == 0);
    CHECK(waitingReason(disk, false, false, true, 640) == WaitReason::LowTempSpace);
    office.front().paused = true;
    CHECK(select(office, disk) == office.cbegin() + 1);
    office.front().paused = false;
    disk.tempFreeMiB = 640;
    CHECK(select(office, disk) == office.cbegin());
    office.front().json["tool"] = "privacy.office_copy";
    disk.tempFreeMiB = 95;
    CHECK(select(office, disk) == office.cend());
    disk.tempFreeMiB = 96;
    CHECK(select(office, disk) == office.cbegin());
    disk.tempFreeMiB = -1;
    CHECK(select(office, disk) == office.cbegin());
#ifdef Q_OS_WIN
    Capacity live{2, 0, false};
    sampleMemory(live);
    sampleTempSpace(live);
    CHECK(live.memoryKnown);
#endif
    std::printf("Queue scheduling matched 1364 legacy-policy cases.\n");
}
