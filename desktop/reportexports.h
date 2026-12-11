#pragma once

#include <QByteArray>
#include <QString>
#include <QVariant>

class QFileInfo;

namespace ReportExports {
QByteArray libraryMaintenanceReport(const QVariantMap &snapshot, bool includePaths);
// Publish a fresh JSON file only; never replace the destination.
QString writeNewJsonReport(const QFileInfo &target, const QByteArray &data, const QString &failure);
}
