#pragma once

#include <QDir>
#include <QHash>
#include <QJsonObject>
#include <QLockFile>
#include <QSqlDatabase>
#include <QVariant>
#include <optional>

class TaskStore final {
public:
    struct Record {
        QVariantMap view;
        QJsonObject request;
    };

    explicit TaskStore(const QString &directory);
    ~TaskStore();
    TaskStore(const TaskStore &) = delete;
    TaskStore &operator=(const TaskStore &) = delete;

    static QString newId();
    static bool hasPassword(const QJsonObject &request);
    static QVariantMap redactedView(const QVariantMap &view, const QJsonObject &request);

    bool available() const { return m_ready; }
    QString error() const { return m_error; }
    bool migrate(const QList<Record> &records);
    QList<Record> load();
    QVariantList events(const QString &taskId);
    qint64 latestEventTime(const QString &taskId) const;
    // Newest first; nullopt means unreadable, distinct from empty history.
    // An explicit ID is restrictive even if empty. Only released problem tasks qualify.
    std::optional<QVariantList> recentLogEvents(int limit, bool problemsOnly = false,
                                               std::optional<QString> taskId = std::nullopt) const;
    bool contains(const QString &taskId) const;
    bool save(const Record &record, bool inFlight);
    // Claim the specific released attempt last seen by this store. A retry must
    // never INSERT a missing row, acquire a newer failure, or bypass an owner.
    bool claimRetry(const Record &queued);
    // Consume exactly one released batch attempt and create its failed-only child
    // in the same transaction; preserve the original artifact/event ledger.
    bool claimFailedBatch(const QString &sourceId, const Record &child);
    // Observe (do not claim or mutate) the exact failed attempt visible to this window.
    bool isCurrentFailure(const QString &id) const;
    bool clearHistory();

private:
    bool persist(const Record &record, bool inFlight, bool retry);
    bool write(const Record &record, bool inFlight, bool imported = false, qint64 *event = nullptr);
    bool claimReleased(const QString &id);
    bool addEvent(const QVariantMap &view, bool imported, bool inFlight, qint64 *event = nullptr);
    bool importSnapshots();
    bool importArtifacts();
    bool writeArtifacts(const QVariantMap &view, bool legacy = false);
    QVariantList readArtifacts(const QString &taskId);
    bool commit();
    bool prune();
    bool fail(QString error);

    QDir m_directory;
    const QString m_session;
    QLockFile m_lock;
    QSqlDatabase m_database;
    struct ReleasedAttempt { qint64 event; QString generation; };
    QHash<QString, ReleasedAttempt> m_seenReleases;
    QString m_error;
    bool m_ready = false;
};
