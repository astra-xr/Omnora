#pragma once
#include "workerprocess.h"
#include <QJsonObject>
#include <QUrl>
#include <QTemporaryDir>
#include <memory>
#include <QVariantList>

// Search state lives only for the application session. Downloads use Controller's task workers.
class NetworkMedia final : public QObject {
    Q_OBJECT
    Q_PROPERTY(QVariantList items READ items NOTIFY searchChanged)
    Q_PROPERTY(bool live READ live NOTIFY searchChanged)
    Q_PROPERTY(bool pending READ pending NOTIFY pendingChanged)
    Q_PROPERTY(QString note READ note NOTIFY searchChanged)
    Q_PROPERTY(QString browsers READ browsers NOTIFY browsersChanged)
public:
    NetworkMedia();
    ~NetworkMedia() override;
    static QString executable();
    QVariantList items() const { return m_items; }
    QString note() const { return m_note; }
    bool live() const { return m_live; }
    bool pending() const { return !m_action.isEmpty(); }
    QString browsers() const { return m_browsers; }
    Q_INVOKABLE void detect();
    Q_INVOKABLE void parse(const QString &text);
    Q_INVOKABLE void importTxt(const QUrl &file);
    Q_INVOKABLE void search(const QString &text);
    Q_INVOKABLE void more();
    Q_INVOKABLE void stop();
    Q_INVOKABLE void selectHits(const QStringList &ids);
    Q_INVOKABLE void original(const QString &id);
signals:
    void searchChanged();
    void browsersChanged();
    void pendingChanged();
    void failed(const QString &reason);
    void linksReady(const QVariantList &links);
    void newSearch();
    void coverReady(const QString &id, const QString &data);
private:
    std::unique_ptr<QTemporaryDir> scratch;
    WorkerProcess process;
    QByteArray buffer;
    QString m_action, m_note, m_browsers;
    QVariantList m_items;
    int seq = 0;
    bool m_live = false;
    void send(QString op, QJsonObject payload = {});
    void receive(const QJsonObject &reply);
    void disconnected();
};
