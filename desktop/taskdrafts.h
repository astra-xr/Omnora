#pragma once

#include <QJsonObject>
#include <QVariant>

// This is not retry state. An eligible single-tool run may seed an editable
// draft, never a request (no destination, session token, commit or preset ID).
class TaskDrafts final {
public:
    struct Entry {
        QString tool;
        QVariantMap values;
        QVariantList originals;
    };

    static Entry capture(const QJsonObject &request, const QVariantMap &tool);
    void remember(const QString &id, const QString &project, Entry entry, bool failed = false);
    bool forget(const QString &id);
    void clear() { m_items.clear(); }
    QStringList ids(const QString &project) const;
    QVariantMap review(const QString &id, const QString &project, const QVariantList &current) const;

private:
    struct Stored { QString id, project; Entry entry; bool failed; };
    QList<Stored> m_items;
};
