#pragma once

#include <QDir>
#include <QDateTime>
#include <QFileInfo>
#include <QRegularExpression>
#include <QVariant>

inline QString comparableTaskPath(QString path)
{
    path = QDir::fromNativeSeparators(path);
#ifdef Q_OS_WIN
    if (path.startsWith("//?/UNC/", Qt::CaseInsensitive))
        return "//" + path.mid(8);
    if (path.startsWith("//?/") && path.size() > 5 && path.at(5) == ':')
        return path.mid(4);
#endif
    return path;
}

inline QString normalizedTaskPathKey(const QString &path)
{
    const auto normalized = QDir::cleanPath(comparableTaskPath(path));
#ifdef Q_OS_WIN
    return normalized.toCaseFolded();
#else
    return normalized;
#endif
}

inline bool isTaskOutput(const QFileInfo &directory, const QFileInfo &file)
{
    if (!directory.isDir() || !directory.isAbsolute() || directory.isSymLink() || directory.isJunction() ||
        !file.isAbsolute() ||
        !(file.isFile() || file.isDir()))
        return false;
    const auto lexicalRoot = QDir(comparableTaskPath(directory.absoluteFilePath()));
    const auto declared = lexicalRoot.relativeFilePath(comparableTaskPath(file.absoluteFilePath()));
    if (declared == "." || declared == ".." || declared.startsWith("../") || QDir::isAbsolutePath(declared))
        return false;
    auto current = lexicalRoot.absolutePath();
    for (const auto &part : declared.split('/')) {
        current = QDir(current).filePath(part);
        const QFileInfo entry(current);
        if (entry.isSymLink() || entry.isJunction())
            return false;
    }
    const auto root = comparableTaskPath(directory.canonicalFilePath());
    const auto path = comparableTaskPath(file.canonicalFilePath());
    if (root.isEmpty() || path.isEmpty() || path == root)
        return false;
    const auto relative = QDir(root).relativeFilePath(path);
    return relative != ".." && !relative.startsWith("../") && !QDir::isAbsolutePath(relative);
}

inline QVariantMap taskOutputRow(const QFileInfo &file, const QVariantMap &details = {})
{
    QVariantMap row{{"path", file.filePath()}, {"name", file.fileName()},
                    {"bytes", file.isDir() ? -1LL : file.size()}, {"folder", file.isDir()}};
    if (file.isFile() && file.lastModified().isValid())
        row.insert("modifiedMs", file.lastModified().toMSecsSinceEpoch());
    const auto origin = details.value("search_origin").toMap();
    if (file.isFile() && !origin.isEmpty()) {
        const auto kind = origin.value("kind").toString();
        const auto path = QDir::cleanPath(comparableTaskPath(origin.value("path").toString()));
        const auto suffix = file.suffix().toLower();
        bool sized = false, dated = false, tracked = false;
        const auto bytes = origin.value("bytes").toLongLong(&sized);
        const auto modified = origin.value("modified_ms").toLongLong(&dated);
        const auto track = origin.value("track").toInt(&tracked);
        const bool supported = (kind == "pdf" && suffix == "pdf") ||
            (kind == "image" && suffix == "txt") ||
            (kind == "transcript" && suffix == "srt" && tracked && track >= 0 && track < 256);
        if (supported && QDir::isAbsolutePath(path) && path.size() <= 32767 && sized && bytes >= 0 && dated) {
            QVariantMap source{{"kind", kind}, {"path", path}, {"bytes", bytes}, {"modifiedMs", modified}};
            if (kind == "transcript") source["track"] = track;
            row.insert("searchOrigin", source);
        }
    }
    for (const auto *key : {"original_bytes", "target_bytes"}) {
        bool valid = false;
        const auto size = details.value(key).toLongLong(&valid);
        if (valid && size >= 0)
            row.insert(key, size);
    }
    const auto retry = details.value("image_target_retry").toMap();
    const auto target = row.value("target_bytes").toLongLong();
    if (file.isFile() && target > 0 && file.size() > target && !retry.isEmpty()) {
        const auto path = QDir::cleanPath(comparableTaskPath(retry.value("path").toString()));
        const auto format = retry.value("format").toString();
        bool sized = false, dated = false;
        const auto bytes = retry.value("bytes").toLongLong(&sized);
        const auto modified = retry.value("modified_ms").toLongLong(&dated);
        if (QStringList{"jpg", "webp", "png", "avif"}.contains(format) &&
            file.suffix().toLower() == format && QDir::isAbsolutePath(path) && path.size() <= 32767 &&
            sized && bytes >= 0 && dated)
            row.insert("imageTargetRetry", QVariantMap{{"path", path}, {"format", format},
                                                     {"bytes", bytes}, {"modifiedMs", modified}});
    }
    if (file.isFile() && file.suffix() == "sqlite" && details.value("scan_index").toBool())
        row.insert("scanIndex", true);
    const auto scan = details.value("scan_quality_source").toMap();
    if (file.isFile() && file.fileName() == "scan-quality.json" && scan.contains("bytes") && scan.contains("modified_ms"))
        row.insert("scanQualitySource", QVariantMap{{"bytes", scan.value("bytes")},
                                                    {"modifiedMs", scan.value("modified_ms")}});
    if (file.isFile() && file.fileName().endsWith(".omnora-image-privacy.json") && details.contains("image_privacy")) {
        QVariantMap totals;
        const auto counts = details.value("image_privacy").toMap();
        for (const auto *key : {"success", "partial", "failed", "skipped"})
            totals[key] = qBound(0, counts.value(key).toInt(), 256);
        row.insert("imagePrivacy", totals);
    }
    if (details.value("image_privacy_status").toString() == "partial")
        row.insert("imagePrivacyPartial", true);
    if (file.isFile() && file.fileName().endsWith(".omnora-scan.json") && details.contains("scan_succeeded")) {
        QVariantList failures;
        for (const auto &entry : details.value("scan_failures").toList()) {
            const auto failure = entry.toMap();
            const auto path = failure.value("path").toString();
            if (QFileInfo(path).isAbsolute() && path.endsWith(".pdf", Qt::CaseInsensitive))
                failures.append(QVariantMap{{"path", path}, {"reason", failure.value("reason").toString().left(240)}});
            if (failures.size() == 12)
                break;
        }
        row.insert("scanSucceeded", qBound(0, details.value("scan_succeeded").toInt(), 12));
        row.insert("scanFailures", failures);
        const auto hash = details.value("scan_report_sha256").toString();
        static const QRegularExpression sha256("^[0-9a-f]{64}$");
        if (sha256.match(hash).hasMatch()) {
            row.insert("scanReportSha256", hash);
            QStringList sources;
            for (const auto &path : details.value("scan_sources").toStringList()) {
                if (path.size() <= 32767 && QDir::isAbsolutePath(path) && path.endsWith(".pdf", Qt::CaseInsensitive))
                    sources.append(path);
                if (sources.size() == 12) break;
            }
            row.insert("scanSources", sources);
        }
    }
    return row;
}
