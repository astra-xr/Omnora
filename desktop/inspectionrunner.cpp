#include "inspectionrunner.h"
#include "workerprotocol.h"

#include <QJsonDocument>
#include <utility>

InspectionRunner::InspectionRunner(ConfigureProcess configureProcess)
    : m_configureProcess(std::move(configureProcess))
{
    m_timeout.setSingleShot(true);
    connect(&m_timeout, &QTimer::timeout, this, [this] {
        m_timedOut = true;
        m_process.killTree();
    });
    connect(&m_process, &QProcess::started, this, [this] {
        if (!m_request.isEmpty())
            m_process.write(QJsonDocument(m_request).toJson(QJsonDocument::Compact));
        m_process.closeWriteChannel();
    });
    connect(&m_process, &QProcess::finished, this, &InspectionRunner::finish);
    const auto read = [this] {
        m_reply.drain(m_process);
        if (m_reply.exceeded)
            m_process.killTree();
    };
    connect(&m_process, &QProcess::readyReadStandardOutput, this, read);
    connect(&m_process, &QProcess::readyReadStandardError, this, read);
    connect(&m_process, &QProcess::errorOccurred, this, [this](QProcess::ProcessError error) {
        if (error == QProcess::FailedToStart)
            finish(-1, QProcess::CrashExit);
    });
}

InspectionRunner::~InspectionRunner()
{
    m_process.disconnect(this);
    stop();
}

void InspectionRunner::stop()
{
    m_timeout.stop();
    m_command.clear();
    m_request = {};
    m_process.stop();
}

void InspectionRunner::cancel()
{
    if (busy())
        m_process.killTree();
}

void InspectionRunner::start(const QString &command, int timeout, const QJsonObject &request,
                             const QVariantMap *overrides)
{
    if (busy())
        return;
    m_command = command;
    m_request = request;
    if (!m_request.isEmpty())
        m_request.insert(WorkerProtocol::versionField, WorkerProtocol::version);
    m_timedOut = false;
    m_reply = {};
    m_configureProcess(m_process, overrides);
    m_process.setArguments({"-B", "-m", "formabox", command});
    emit busyChanged();
    m_timeout.start(timeout);
    m_process.startManaged();
}

void InspectionRunner::finish(int code, QProcess::ExitStatus status)
{
    if (!busy())
        return;
    m_timeout.stop();
    m_reply.drain(m_process);
    const auto reply = QJsonDocument::fromJson(m_reply.output).object();
    const auto diagnostics = QString::fromUtf8(m_reply.error).trimmed();
    const auto result = reply.value("result");
    auto error = reply.value("error").toString();
    if (m_timedOut)
        error = QStringLiteral("操作超时");
    else if (m_reply.exceeded)
        error = QStringLiteral("工作进程消息超过 16 MiB");
    else if (code == -1 && m_process.state() == QProcess::NotRunning && reply.isEmpty())
        error = m_process.errorString();
    else if (!WorkerProtocol::supportsVersion(reply))
        error = QStringLiteral("工作进程协议版本不兼容");
    else if (status != QProcess::NormalExit || (error.isEmpty() && (code != 0 || result.isUndefined())))
        error = diagnostics.isEmpty() ? QStringLiteral("无法运行工作进程") : diagnostics.left(500);

    const auto command = std::exchange(m_command, {});
    const auto request = std::exchange(m_request, {});
    m_reply = {};
    emit finished(command, request, result, error);
    if (!busy())
        emit busyChanged();
}
