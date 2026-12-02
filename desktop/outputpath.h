#pragma once

#include <QDir>
#include <QFileInfo>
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
    for (const auto *key : {"original_bytes", "target_bytes"}) {
        bool valid = false;
        const auto size = details.value(key).toLongLong(&valid);
        if (valid && size >= 0)
            row.insert(key, size);
    }
    if (file.isFile() && file.suffix() == "sqlite" && details.value("scan_index").toBool())
        row.insert("scanIndex", true);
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
    }
    return row;
}
