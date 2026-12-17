#pragma once

#include "inspectionrunner.h"
#include <QTemporaryDir>
#include <memory>

// A read-only inspection channel used by the parameter editors. It neither
// stages an output task nor shares cancellation with the job queue/reader.
class InputAssistService final : public QObject {
    Q_OBJECT
    Q_PROPERTY(bool busy READ busy NOTIFY busyChanged)
public:
    explicit InputAssistService(InspectionRunner::ConfigureProcess configure);
    ~InputAssistService() override;
    bool busy() const { return m_runner.busy(); }

    Q_INVOKABLE void previewCsv(const QString &path, const QString &encoding, const QString &delimiter,
                               quint32 requestId, const QString &expectedRevision);
    Q_INVOKABLE void previewSpread(const QString &path, int page, quint32 requestId,
                                  const QString &expectedRevision);
    Q_INVOKABLE void cancel();

signals:
    void busyChanged();
    void ready(const QString &kind, quint32 requestId, const QVariantMap &result, const QString &error);

private:
    InspectionRunner m_runner;
    quint32 m_requestId = 0;
    std::unique_ptr<QTemporaryDir> m_pendingImage;
    std::unique_ptr<QTemporaryDir> m_displayedImage;
    void stopPending();
    void finished(const QString &command, const QJsonObject &request, const QJsonValue &value, const QString &error);
    QVariantMap spreadResult(const QJsonObject &request, const QJsonObject &result) const;
};
