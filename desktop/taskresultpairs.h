#pragma once

#include <QStringList>
#include <QVariant>

namespace TaskResultPairs {
inline constexpr qsizetype maximumPairs = 128;

// Metadata only. Expose exact relative names and recorded sizes, never local
// paths. total counts the unambiguous eligible pairs, including omitted rows.
QVariantMap candidates(const QVariantList &jobs, const QString &oldId, const QString &newId,
                       const QStringList &formatFilters);

// For an explicitly selected visible candidate, verify both regular files
// using the task-result handoff guard. Return [old, new] or an empty list.
QVariantList checkedPair(const QVariantList &jobs, const QString &oldId, const QString &newId,
                        const QString &relative, const QStringList &formatFilters);
}
