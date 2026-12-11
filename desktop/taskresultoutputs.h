#pragma once
#include <QJsonObject>
#include <QVariant>

namespace TaskResultOutputs {
// A successful worker reply still needs validated, on-disk artifacts.
// An empty result means no valid output; the caller chooses the task state.
QVariantMap validate(const QString &requestedPath, const QJsonObject &reply);
}
