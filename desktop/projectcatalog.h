#pragma once

#include <QString>
#include <QVariant>
#include <functional>

class ProjectCatalog final {
public:
    explicit ProjectCatalog(const QString &directory);
    QString read(QVariantList &projects) const;
    QString save(QString &id, const QString &name, const QVariantList &inputs, QVariantList &projects) const;
    QString remove(const QString &id, QVariantList &projects) const;
    QString record(const QVariantMap &task, QVariantList &projects) const;

private:
    QString update(QVariantList &projects, const std::function<QString(QVariantList &)> &change) const;
    const QString m_directory;
};
