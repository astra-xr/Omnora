#pragma once
#include <QJsonObject>
#include <QStringList>
#include <QVariant>

namespace TaskResultOutputs {
// Read-only, transient views. Handoffs require every requested path in recorded
// order; inspecting an edited file is separate from reusing it as task output.
enum class Use { Reuse, Open };
QVariantList review(const QVariantMap &job);
QVariantList checkedPaths(const QVariantMap &job, const QVariantList &paths, Use use = Use::Reuse);

// Use the viewer's registered names/suffixes, not its unknown-file fallback.
bool isDocumentName(const QString &fileName, const QStringList &formatFilters);
// A completed job, 1–32 selected ordinary local files with recorded size and
// last-modified time, all still in scope. The result keeps recorded ordering.
// Empty means none were handed off; this does not read or authenticate content.
QVariantList readableDocuments(const QVariantMap &job, const QString &taskId, const QVariantList &paths,
                               const QStringList &formatFilters);

// A successful worker reply still needs validated, on-disk artifacts.
// An empty result means no valid output; the caller chooses the task state.
// Journalled jobs also require a complete, ordered match to the same commit.
QVariantMap validate(const QString &requestedPath, const QJsonObject &reply, const QString &commitId = {});
}
