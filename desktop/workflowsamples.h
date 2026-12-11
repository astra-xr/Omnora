#pragma once

#include <QString>
#include <QTemporaryDir>
#include <QVariant>
#include <functional>
#include <memory>
#include <vector>

// Owns the isolated snapshots and outputs of this desktop session only.
// The caller owns the graph runner, approvals, and the decision to clear history.
class WorkflowSamples final {
public:
    using Submit = std::function<QString(const QVariantList &snapshots, const QString &output)>;

    // Dispatch is synchronous; retain snapshots only for an accepted job.
    QString prepareAndSubmit(const QVariantMap &workflow, const QVariantList &samples, const Submit &submit);
    void clear() { m_workspaces.clear(); }

private:
    std::vector<std::unique_ptr<QTemporaryDir>> m_workspaces;
};
