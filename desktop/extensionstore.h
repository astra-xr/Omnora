#pragma once

#include <QJsonObject>
#include <QString>
#include <QVariant>
#include <functional>

class QJsonArray;

class ExtensionStore final {
public:
    explicit ExtensionStore(const QString &directory);
    QVariantMap view() const;
    QString install(const QString &path) const;
    QString setEnabled(const QString &id, bool enabled) const;
    QString remove(const QString &id) const;
    QVariantMap runnable(const QString &id) const;

private:
    QString read(QJsonArray &entries) const;
    QString edit(const std::function<QString(QJsonArray &)> &change) const;
    const QString m_directory;
};
