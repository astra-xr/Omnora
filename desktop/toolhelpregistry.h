#pragma once

#include <QString>
#include <QVariant>

namespace ToolHelpRegistry {
// Entries are embedded resources; a future locale can add translations without
// changing tool IDs, QML, worker arguments or settings.
QVariantMap entry(const QString &id, const QString &locale);
QVariantMap entries(const QString &locale);
QString inputDetails(const QVariantMap &tool, const QVariantMap &guide);
QVariantList parameterDetails(const QVariantMap &tool, const QVariantMap &guide);
QString parameterTip(const QVariantMap &guide, const QString &key);
}
