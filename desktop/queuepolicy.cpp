#include "queuepolicy.h"
#include <QDir>
#ifdef Q_OS_WIN
#include <qt_windows.h>
#endif

namespace QueuePolicy {

void sampleTempSpace(Capacity &capacity)
{
#ifdef Q_OS_WIN
    const auto temp = QDir::toNativeSeparators(QDir::tempPath());
    ULARGE_INTEGER free{};
    if (!temp.startsWith(QStringLiteral("\\\\")) &&
        GetDiskFreeSpaceExW(reinterpret_cast<LPCWSTR>(temp.utf16()), &free, nullptr, nullptr))
        capacity.tempFreeMiB = static_cast<qint64>(free.QuadPart / (1024 * 1024));
#else
    Q_UNUSED(capacity);
#endif
}

qint64 temporaryBudget(const QJsonObject &request)
{
    // Admission floor for the private runtime copies, not a size estimate
    // for arbitrary inputs or the user's output volume.
    const auto tool = request.value("tool").toString();
    if (tool == "doc.pdf" || tool == "doc.office_convert" || tool == "doc.epub_pdf" ||
        (tool == "doc.markdown" && request.value("params").toObject().value("format").toString().toLower() == "pdf"))
        return 640;
    if (tool == "privacy.office_copy" || tool == "pdf.render" ||
        tool == "pdf.binding_check" || tool == "pdf.scan_quality" ||
        tool == "pdf.duplicate_page_report" || tool == "pdf.text") return 96;
    // Generation and isolated verification can temporarily coexist.
    if (tool == "pdf.merge" || tool == "pdf.compress" || tool == "pdf.select" ||
        tool == "pdf.split" || tool == "pdf.split_groups") return 192;
    return 0;
}

void sampleMemory(Capacity &capacity)
{
#ifdef Q_OS_WIN
    MEMORYSTATUSEX memory{};
    memory.dwLength = sizeof(memory);
    if (GlobalMemoryStatusEx(&memory)) {
        capacity.memoryKnown = true;
        capacity.availableMiB = qMin(memory.ullAvailPhys, memory.ullAvailPageFile) / (1024 * 1024);
    }
#else
    Q_UNUSED(capacity);
#endif
}

static bool memoryBlocked(Capacity capacity, bool exclusive)
{
    // Admission limits only. Never interrupt a running job or claim to
    // reserve memory. Probe failure retains the original exclusive policy.
    if (!capacity.memoryKnown)
        return false;
    const quint64 requiredMiB = exclusive ? 768 : (capacity.running ? 512 : 192);
    return capacity.availableMiB < requiredMiB;
}

bool requiresExclusive(const QJsonObject &request)
{
    const auto tool = request.value("tool").toString();
    return tool != "file.hash" && tool != "file.identify" && tool != "text.clean" && tool != "text.stats";
}

bool canDispatch(Capacity capacity, bool exclusive)
{
    return !memoryBlocked(capacity, exclusive) && capacity.running < capacity.total && !capacity.exclusiveRunning &&
           (!exclusive || capacity.running == 0);
}

WaitReason waitingReason(Capacity capacity, bool paused, bool earlierUnpaused, bool exclusive, qint64 tempMiB)
{
    if (paused) return WaitReason::Paused;
    if (earlierUnpaused) return WaitReason::EarlierTask;
    if (capacity.exclusiveRunning) return WaitReason::ExclusiveRunning;
    if (capacity.running && exclusive) return WaitReason::NeedsExclusive;
    if (capacity.running >= capacity.total) return WaitReason::SlotsFull;
    if (memoryBlocked(capacity, exclusive)) return WaitReason::LowMemory;
    if (capacity.tempFreeMiB >= 0 && capacity.tempFreeMiB < tempMiB) return WaitReason::LowTempSpace;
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
    case WaitReason::LowMemory: return QStringLiteral("可用内存不足，正在等待释放内存（每 3 秒重试）");
    case WaitReason::LowTempSpace: return QStringLiteral("系统临时目录空间不足，正在等待释放空间（每 3 秒重试）");
    }
    Q_UNREACHABLE();
}

}
