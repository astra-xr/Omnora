#pragma once

#include <QJsonObject>
#include <QJsonArray>
#include <QHash>
#include <QLockFile>
#include <QVariant>
#include <functional>

class FlowSchedule {
public:
    using Submit = std::function<QString(const QVariantMap &, const QVariantList &, const QString &, const QString &)>;
    using IsQueued = std::function<bool(const QString &)>;

    explicit FlowSchedule(const QString &directory);
    QVariantMap settings() const;
    QString configure(const QVariantMap &configuration);
    QString snooze(const QString &id, qint64 until, qint64 now);
    QString action(const QString &id, const QString &operation);
    QString poll(const Submit &submit, qint64 now, const IsQueued &isQueued = {});
    void resetObservations() { m_candidates.clear(); }

private:
    struct Observation { QString stamp; qint64 since = 0; qint64 last = 0; };
    static bool observe(Observation &candidate, const QString &stamp, qint64 now, qint64 settle);
    int find(const QString &id) const;
    QString persist(const QJsonArray &rules);
    QString pollRule(int index, const Submit &submit, const IsQueued &isQueued, qint64 now, bool &queued);
    QJsonObject snapshot(const QString &source, QString &error) const;

    QString m_catalog;
    QLockFile m_lock;
    QJsonArray m_rules;
    QHash<QString, QHash<QString, Observation>> m_candidates;
    QHash<QString, QString> m_errors;
    int m_cursor = 0;
    bool m_enabledHere = false;
    QString m_readError;
};
