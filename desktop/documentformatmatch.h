#pragma once

#include <QString>
#include <QStringList>

// These are app-owned viewer registry entries, not user-supplied wildcard
// expressions. Compare only the supplied leaf, without touching the disk.
namespace DocumentFormatMatch {
inline bool knownName(const QString &name, const QStringList &filters)
{
    if (name.isEmpty() || name == "." || name == ".." || name.contains('/') ||
        name.contains('\\') || name.contains(QChar{}))
        return false;
    for (const auto &filter : filters) {
        const bool extension = filter.startsWith("*.");
        const auto pattern = extension ? QStringView(filter).mid(1) : QStringView(filter);
        if (pattern.isEmpty() || pattern.contains('/') || pattern.contains('\\') ||
            pattern.contains('*') || pattern.contains('?') || pattern.contains('[') ||
            pattern.contains(']') || pattern.contains(QChar{}))
            continue;
        if (extension ? (name.size() > pattern.size() && name.endsWith(pattern, Qt::CaseInsensitive))
                      : QStringView(name).compare(pattern, Qt::CaseInsensitive) == 0)
            return true;
    }
    return false;
}
}
