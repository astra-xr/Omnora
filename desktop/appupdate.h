#pragma once

#include "engineregistry.h"
#include "workerprocess.h"

#include <QJsonObject>
#include <QObject>
#include <QTemporaryDir>
#include <QTimer>
#include <memory>
#include <functional>

// No startup network access, no installer execution. The process only checks,
// or prepares a verified copy after an explicit user request.
class AppUpdate final : public QObject {
    Q_OBJECT
    Q_PROPERTY(QString status READ status NOTIFY changed)
    Q_PROPERTY(QString message READ message NOTIFY changed)
    Q_PROPERTY(QString version READ version NOTIFY changed)
    Q_PROPERTY(QString publishedAt READ publishedAt NOTIFY changed)
    Q_PROPERTY(QString releaseNotes READ releaseNotes NOTIFY changed)
    Q_PROPERTY(bool notesTruncated READ notesTruncated NOTIFY changed)
    Q_PROPERTY(bool busy READ busy NOTIFY changed)
    Q_PROPERTY(bool canCheck READ canCheck NOTIFY changed)
    Q_PROPERTY(bool canDownload READ canDownload NOTIFY changed)
    Q_PROPERTY(bool canBrowseRelease READ canBrowseRelease NOTIFY changed)
    Q_PROPERTY(bool hasDownload READ hasDownload NOTIFY changed)
    Q_PROPERTY(double progress READ progress NOTIFY changed)
    Q_PROPERTY(qint64 downloadedBytes READ downloadedBytes NOTIFY changed)
    Q_PROPERTY(qint64 packageBytes READ packageBytes NOTIFY changed)
    Q_PROPERTY(QString packageDigest READ packageDigest NOTIFY changed)
    Q_PROPERTY(QString lastCheckedAt READ lastCheckedAt NOTIFY changed)
    Q_PROPERTY(int retrySeconds READ retrySeconds NOTIFY cooldownChanged)

public:
    using ConfigureProcess = std::function<void(QProcess &)>;
    explicit AppUpdate(bool enabled = true);
    AppUpdate(bool enabled, ConfigureProcess configure, bool platformDownload, QString localDirectory);
    ~AppUpdate() override;

    QString status() const { return m_status; }
    QString message() const { return m_message; }
    QString version() const { return m_version; }
    QString publishedAt() const { return m_publishedAt; }
    QString releaseNotes() const { return m_releaseNotes; }
    bool notesTruncated() const { return m_notesTruncated; }
    bool busy() const { return m_operation != Idle; }
    bool canCheck() const { return m_enabled && !busy() && !m_checkCooldown.isActive(); }
    bool canDownload() const;
    bool canBrowseRelease() const { return m_enabled; }
    bool hasDownload() const { return !m_savedDir.isEmpty(); }
    double progress() const { return m_progress; }
    qint64 downloadedBytes() const { return m_downloadedBytes; }
    qint64 packageBytes() const { return m_asset.value("size").toInteger(); }
    QString packageDigest() const { return m_asset.value("sha256").toString(); }
    QString lastCheckedAt() const { return m_lastCheckedAt; }
    int retrySeconds() const { return (m_checkCooldown.remainingTime() + 999) / 1000; }

    Q_INVOKABLE void check();
    Q_INVOKABLE void download();
    Q_INVOKABLE void cancel();
    Q_INVOKABLE void openRelease();
    Q_INVOKABLE void openDownloadFolder();

signals:
    void changed();
    void cooldownChanged();

private:
    enum Operation { Idle, Check, Download };
    void begin(Operation operation, const QStringList &args, const QJsonObject &request, int timeout);
    void receive();
    void line(const QByteArray &data);
    void finish(int code, QProcess::ExitStatus exitStatus);
    void setState(QString status, QString message);
    bool acceptCheck();
    bool acceptDownload();

    const bool m_enabled;
    const bool m_platformDownload;
    const ConfigureProcess m_configure;
    const QString m_localDirectory;
    EngineRegistry m_engine;
    WorkerProcess m_process;
    QTimer m_timeout;
    QTimer m_checkCooldown;
    QTimer m_countdown;
    Operation m_operation = Idle;
    QString m_status = QStringLiteral("idle");
    QString m_message;
    QString m_version;
    QString m_page;
    QString m_publishedAt;
    QString m_releaseNotes;
    bool m_notesTruncated = false;
    QString m_savedDir;
    qint64 m_savedModified = 0;
    QString m_lastCheckedAt;
    QByteArray m_buffer;
    QJsonObject m_request;
    QJsonObject m_reply;
    QJsonObject m_asset;
    std::unique_ptr<QTemporaryDir> m_pending;
    double m_progress = 0;
    qint64 m_downloadedBytes = 0;
    qsizetype m_receivedBytes = 0;
    bool m_cancelled = false;
    bool m_timedOut = false;
    bool m_invalid = false;
};
