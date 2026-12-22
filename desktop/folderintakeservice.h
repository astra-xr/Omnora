#pragma once

#include <QFutureWatcher>
#include <QObject>
#include <QStringList>
#include <QVariantMap>
#include <atomic>
#include <memory>
#include <optional>

// Enumerates names only; never opens a document, submits a task, or mutates a queue.
// Owns at most one running scan and one replaceable pending request.
class FolderIntakeService final : public QObject
{
    Q_OBJECT
public:
    explicit FolderIntakeService(QObject *parent = nullptr);
    ~FolderIntakeService() override;

    Q_INVOKABLE void scan(const QString &folderPath, bool recursive, const QString &requestId);
    Q_INVOKABLE void cancel();

signals:
    void finished(const QString &requestId, const QVariantMap &result);

private:
    struct Request { QString folder; bool recursive; QString id; };
    void launchNext();

    std::optional<Request> pending_;
    std::shared_ptr<std::atomic_bool> running_;
    QString runningId_;
    QFutureWatcher<QVariantMap> watcher_;
};
