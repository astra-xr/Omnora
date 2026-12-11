#pragma once
#include <QString>
#include <QVariantMap>

namespace LibraryComparison {
QString exportConfiguration(const QVariantMap &view, const QString &path);
QVariantMap compareConfigurations(const QString &before, const QString &after);
QVariantMap compareReferences(const QVariantMap &view, const QString &left, const QString &right);
}
