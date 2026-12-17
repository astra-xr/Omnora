#include "taskresultpairs.h"
#include "outputpath.h"
#include "taskresultoutputs.h"

#include <QFile>
#include <QJsonValue>
#include <QMap>
#include <QSet>
#include <filesystem>
#include <limits>
#include <optional>

namespace TaskResultPairs {
namespace {
constexpr qsizetype maximumRecords = 10'000;
constexpr qsizetype maximumPathUnits = 2 * 1024 * 1024;

struct Item {
    QString path;
    qint64 bytes;
};

struct Pair {
    QString relative;
    Item oldItem;
    Item newItem;
};

struct PairSet {
    QVariantMap oldJob;
    QVariantMap newJob;
    QList<Pair> visible;
    qsizetype total = 0;
    bool available = false;
};

std::optional<QVariantMap> completedJob(const QVariantList &jobs, const QString &id)
{
    if (id.isEmpty()) return {};
    std::optional<QVariantMap> job;
    for (const auto &entry : jobs) {
        const auto row = entry.toMap();
        if (row.value("taskId").toString() != id) continue;
        if (job || row.value("state") != QStringLiteral("完成")) return {};
        job = row;
    }
    return job;
}

QString absoluteSpelling(const QString &input)
{
    if (input.isEmpty() || input.size() > 32767) return {};
    for (qsizetype i = 0; i < input.size(); ++i) {
        const auto unit = input.at(i);
        const auto value = unit.unicode();
        if (unit.category() == QChar::Other_Control || unit.isLowSurrogate() || value == 0x061c ||
                (value >= 0x200e && value <= 0x200f) || (value >= 0x2028 && value <= 0x202e) ||
                (value >= 0x2066 && value <= 0x2069))
            return {};
        if (unit.isHighSurrogate() && (++i == input.size() || !input.at(i).isLowSurrogate())) return {};
    }
    auto path = QDir::fromNativeSeparators(input);
    // This is purely lexical. Actual containment and device/link rejection
    // still come from readableDocuments, and only on an explicit open.
    if (path.startsWith("//") || QDir::cleanPath(path) != path) return {};
#ifdef Q_OS_WIN
    if (path.size() < 3 || path.at(1) != u':' || path.at(2) != u'/' ||
            path.at(0).toUpper() < u'A' || path.at(0).toUpper() > u'Z' ||
            QStringView(path).sliced(3).contains(u':'))
        return {};
    path[0] = path.at(0).toUpper();
#else
    if (!path.startsWith(u'/')) return {};
#endif
    return path;
}

std::optional<QMap<QString, Item>> collect(const QVariantMap &job, const QString &root,
                                          const QStringList &filters)
{
    const auto outputs = job.value("outputs").toList();
    if (outputs.isEmpty() || outputs.size() > maximumRecords) return {};
    const auto prefix = root.endsWith(u'/') ? root : root + u'/';
    QMap<QString, Item> rows;
    QSet<QString> seen, ambiguous;
    qsizetype units = 0;
    for (const auto &value : outputs) {
        const auto row = value.toMap();
        const auto field = row.value("path");
        if (field.typeId() != QMetaType::QString) continue;
        const auto raw = field.toString();
        units += raw.size();
        if (units > maximumPathUnits) return {};
        const auto spelled = absoluteSpelling(raw);
        if (spelled.size() <= prefix.size() || !spelled.startsWith(prefix)) continue;
        const auto name = spelled.mid(prefix.size());
        // Exact relative spelling is the matching rule. Confusable duplicate
        // records within either side cannot nominate a winner, even when one
        // record is a folder, unsupported or missing metadata.
        const auto group = name.normalized(QString::NormalizationForm_C).toCaseFolded();
        if (seen.contains(group))
            ambiguous.insert(group);
        seen.insert(group);
        const auto bytes = QJsonValue::fromVariant(row.value("bytes")).toInteger(-1);
        constexpr auto unknown = std::numeric_limits<qint64>::min();
        const auto stamp = QJsonValue::fromVariant(row.value("modifiedMs")).toInteger(unknown);
        const auto folder = row.value("folder");
        if (folder.typeId() != QMetaType::Bool || folder.toBool() || bytes < 0 || stamp == unknown ||
                !TaskResultOutputs::isDocumentName(name.section(u'/', -1), filters))
            continue;
        rows.insert(name, {raw, bytes});
    }
    for (auto i = rows.begin(); i != rows.end();) {
        if (ambiguous.contains(i.key().normalized(QString::NormalizationForm_C).toCaseFolded()))
            i = rows.erase(i);
        else
            ++i;
    }
    return rows;
}

PairSet pairSet(const QVariantList &jobs, const QString &oldId, const QString &newId,
                const QStringList &filters)
{
    if (oldId == newId) return {};
    const auto oldJob = completedJob(jobs, oldId);
    const auto newJob = completedJob(jobs, newId);
    if (!oldJob || !newJob) return {};
    const auto oldRoot = absoluteSpelling(oldJob->value("directory").toString());
    const auto newRoot = absoluteSpelling(newJob->value("directory").toString());
    if (oldRoot.isEmpty() || newRoot.isEmpty() ||
            normalizedTaskPathKey(oldRoot) == normalizedTaskPathKey(newRoot)) return {};
    const auto oldFiles = collect(*oldJob, oldRoot, filters);
    const auto newFiles = collect(*newJob, newRoot, filters);
    if (!oldFiles || !newFiles) return {};

    PairSet result{*oldJob, *newJob, {}, 0, true};
    for (auto file = oldFiles->cbegin(); file != oldFiles->cend(); ++file) {
        const auto updated = newFiles->constFind(file.key());
        if (updated == newFiles->cend() ||
                normalizedTaskPathKey(file->path) == normalizedTaskPathKey(updated->path))
            continue;
        if (++result.total <= maximumPairs)
            result.visible.append({file.key(), file.value(), updated.value()});
    }
    return result;
}

std::filesystem::path identityPath(const QString &path)
{
#ifdef Q_OS_WIN
    // The local path was already vetted by readableDocuments. Retain the
    // native long-path spelling for the metadata-only equivalence check.
    return std::filesystem::path((QStringLiteral("\\\\?\\") + QDir::toNativeSeparators(path)).toStdWString());
#else
    return std::filesystem::path(QFile::encodeName(path).toStdString());
#endif
}
}

QVariantMap candidates(const QVariantList &jobs, const QString &oldId, const QString &newId,
                       const QStringList &formatFilters)
{
    const auto set = pairSet(jobs, oldId, newId, formatFilters);
    QVariantList pairs;
    pairs.reserve(set.visible.size());
    for (const auto &row : set.visible) {
        pairs.append(QVariantMap{{"relativeName", row.relative}, {"beforeBytes", row.oldItem.bytes},
                                 {"afterBytes", row.newItem.bytes}});
    }
    return {{"available", set.available}, {"pairs", pairs}, {"total", set.total},
            {"truncated", set.total > maximumPairs}};
}

QVariantList checkedPair(const QVariantList &jobs, const QString &oldId, const QString &newId,
                        const QString &relative, const QStringList &formatFilters)
{
    if (relative.isEmpty() || relative.size() > 32767) return {};
    const auto scope = pairSet(jobs, oldId, newId, formatFilters);
    for (const auto &pair : scope.visible) {
        if (pair.relative != relative) continue;
        const QVariantList oldPath{pair.oldItem.path};
        const QVariantList newPath{pair.newItem.path};
        if (TaskResultOutputs::readableDocuments(scope.oldJob, oldId, oldPath, formatFilters) != oldPath ||
                TaskResultOutputs::readableDocuments(scope.newJob, newId, newPath, formatFilters) != newPath)
            return {};
        // Two lexical paths can still point to one inode (hard links).
        // Reject aliases and files whose identity the OS cannot determine.
        std::error_code failure;
        const auto same = std::filesystem::equivalent(identityPath(pair.oldItem.path),
                                                       identityPath(pair.newItem.path), failure);
        if (same || failure) return {};
        return {pair.oldItem.path, pair.newItem.path};
    }
    return {};
}
}
