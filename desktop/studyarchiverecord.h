#pragma once

#include "outputpath.h"
#include <QCryptographicHash>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSet>

namespace StudyArchiveRecord {
// The selected file identifies an existing scan task, never a new list of paths
// to import. Do not inspect the sources (some have intentionally been repaired).
inline bool localPath(const QString &path)
{
    const auto plain = comparableTaskPath(path);
    return QDir::isAbsolutePath(plain) && !plain.startsWith(':') && !plain.startsWith("//") &&
           plain == QDir::cleanPath(plain);
}

inline bool matchesPlan(const QByteArray &bytes, const QVariantMap &job, const QVariantMap &report)
{
    const auto plan = QJsonDocument::fromJson(bytes).object();
    const auto documents = plan.value("documents").toArray();
    if (plan.value("format") != "omnora-scan-library-1" || documents.isEmpty() || documents.size() > 12)
        return false;
    const auto directory = normalizedTaskPathKey(job.value("directory").toString());
    QSet<QString> copies, sources;
    for (const auto &entry : job.value("outputs").toList()) {
        const auto out = entry.toMap();
        const auto path = out.value("path").toString();
        if (out.value("folder").toBool() || !localPath(path) ||
            normalizedTaskPathKey(QFileInfo(path).absolutePath()) != directory)
            return false;
        if (path.endsWith(".pdf", Qt::CaseInsensitive)) {
            const auto name = QFileInfo(path).fileName();
            if (copies.contains(name)) return false;
            copies.insert(name);
        }
    }
    const auto failures = report.value("scanFailures").toList();
    if (copies.size() != report.value("scanSucceeded", -1).toInt() ||
        documents.size() != copies.size() + failures.size()) return false;
    qsizetype failed = 0;
    for (const auto &doc : documents) {
        const auto item = doc.toObject();
        const auto path = item.value("source").toString();
        const auto key = normalizedTaskPathKey(path);
        if (!localPath(path) || !path.endsWith(".pdf", Qt::CaseInsensitive) || sources.contains(key)) return false;
        sources.insert(key);
        const auto output = item.value("output");
        if (output.isNull()) {
            if (failed >= failures.size() || path != failures.at(failed++).toMap().value("path").toString())
                return false;
        } else if (!copies.remove(output.toString())) return false;
    }
    return copies.isEmpty() && failed == failures.size();
}

inline QVariantMap inspect(const QVariantList &jobs, const QVariantMap &catalog, const QString &libraryId,
                           const QString &path)
{
    const auto fail = [](const QString &reason) { return QVariantMap{{"error", reason}}; };
    const QFileInfo file(path);
    if (!localPath(path) || file.fileName() != QStringLiteral("扫描入库记录.omnora-scan.json"))
        return fail(QStringLiteral("请选择原任务目录中的「扫描入库记录.omnora-scan.json」。"));
    const auto key = normalizedTaskPathKey(path);
    qsizetype index = -1;
    QVariantMap report;
    for (qsizetype i = 0; i < jobs.size(); ++i) {
        const auto job = jobs.at(i).toMap();
        const auto tool = job.value("toolId").toString();
        if (job.value("state") != QStringLiteral("完成") || job.value("graph").toBool() ||
            job.value("automated").toBool() || job.value("taskId").toString().isEmpty() ||
            (tool.isEmpty() ? job.value("diagnosticTools").toStringList() != QStringList{"pdf.scan_library"}
                            : tool != "pdf.scan_library")) continue;
        for (const auto &entry : job.value("outputs").toList()) {
            const auto row = entry.toMap();
            if (!row.contains("scanSucceeded") || normalizedTaskPathKey(row.value("path").toString()) != key) continue;
            if (index >= 0) return fail(QStringLiteral("存在多条同路径记录，请从任务结果核对。"));
            index = i;
            report = row;
        }
    }
    if (index < 0) return fail(QStringLiteral("未匹配本机任务历史。请用未移动、未复制的原始记录，或重新选择原件。"));
    const auto job = jobs.at(index).toMap();
    const auto id = job.value("taskId").toString();
    bool found = false, referenced = false, here = false;
    for (const auto &entry : catalog.value("libraries").toList()) {
        const auto library = entry.toMap();
        const bool current = library.value("id").toString() == libraryId;
        found |= current;
        for (const auto &member : library.value("members").toList()) {
            const auto ref = member.toMap();
            if (ref.value("kind") == "artifact" && ref.value("taskId") == id) {
                referenced = true;
                here |= current;
            }
        }
    }
    if (!found || catalog.contains("error")) return fail(QStringLiteral("目标资料库已变化，请刷新资料库。"));
    if (referenced && !here) return fail(QStringLiteral("该任务已由其他资料库引用，请切换到对应资料库。"));
    const auto root = job.value("directory").toString();
    const auto digest = report.value("scanReportSha256").toString();
    constexpr qint64 limit = 2 * 1024 * 1024;
    QFile source(path);
    if (digest.size() != 64) return fail(QStringLiteral("历史记录缺少 SHA-256，不能接续。请重新选择原件。"));
    if (!localPath(root) || !isTaskOutput(QFileInfo(root), file) ||
        !file.isFile() || normalizedTaskPathKey(file.canonicalFilePath()) != key ||
        file.size() < 1 || file.size() > limit || file.size() != report.value("bytes").toLongLong() ||
        !source.open(QIODevice::ReadOnly))
        return fail(QStringLiteral("原记录已变化、不可用或不在任务目录，请恢复原记录或重新选择原件。"));
    QCryptographicHash hash(QCryptographicHash::Sha256);
    QByteArray data;
    data.reserve(file.size());
    while (!source.atEnd() && data.size() <= limit) {
        const auto chunk = source.read(64 * 1024);
        if (chunk.isEmpty()) return fail(QStringLiteral("无法完整读取原记录。"));
        hash.addData(chunk);
        data.append(chunk);
    }
    if (data.size() != file.size() || source.error() != QFileDevice::NoError || hash.result().toHex() != digest.toLatin1() ||
        !matchesPlan(data, job, report))
        return fail(QStringLiteral("记录内容已变化或与任务产物不符，不能接续。请恢复原记录或重新选择原件。"));
    return {{"index", index}, {"task", id}, {"digest", digest}, {"library", libraryId}};
}
} // namespace StudyArchiveRecord
