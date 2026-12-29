#pragma once

#include <QObject>
#include <QTemporaryDir>
#include <memory>
#include <QTimer>
#include <QVariantMap>

class Workspaces final : public QObject {
    Q_OBJECT
    Q_PROPERTY(QVariantList entries READ entries CONSTANT)
    Q_PROPERTY(QVariantMap states READ states NOTIFY changed)
public:
    explicit Workspaces(bool probe = false);
    ~Workspaces() override;
    QVariantList entries() const;
    QVariantMap states() const { return status; }
    Q_INVOKABLE bool launch(const QString &id, bool dark);
    Q_INVOKABLE bool hasMediaEncoder() const;
    static QString executable(const QString &base, const QString &id);
    static QString failure(int code);
signals:
    void changed();
private:
    void poll();
    void update(const QString &id, const QString &phase, const QString &error = {});
    struct Instance { void *handle; qint64 pid; };
    QHash<QString, Instance> instances;
    QVariantMap status;
    QTimer timer;
    std::unique_ptr<QTemporaryDir> probeDir;
    const bool verifying;
};
