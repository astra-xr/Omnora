#include "toolregistry.h"

#include <QJsonArray>
#include <QJsonDocument>
#include <QTimer>
#include <utility>

ToolRegistry::ToolRegistry(ConfigureProcess configureProcess)
    : m_configureProcess(std::move(configureProcess))
{
    m_timeout.setSingleShot(true);
    connect(&m_timeout, &QTimer::timeout, this, [this] {
        m_timedOut = true;
        m_catalogue.killTree();
    });
    const auto read = [this] {
        m_reply.drain(m_catalogue);
        if (m_reply.exceeded)
            m_catalogue.killTree();
    };
    connect(&m_catalogue, &QProcess::readyReadStandardOutput, this, read);
    connect(&m_catalogue, &QProcess::readyReadStandardError, this, read);
    connect(&m_catalogue, &QProcess::finished, this, [this](int code, QProcess::ExitStatus status) {
        m_timeout.stop();
        m_reply.drain(m_catalogue);
        const auto document = QJsonDocument::fromJson(m_reply.output);
        auto diagnostics = QString::fromUtf8(m_reply.error).left(500);
        if (m_timedOut)
            diagnostics = QStringLiteral("工具清单加载超时");
        else if (m_reply.exceeded)
            diagnostics = QStringLiteral("工具清单超过 16 MiB");
        m_reply = {};
        if (code == 0 && status == QProcess::NormalExit && document.isArray()) {
            m_tools = document.array().toVariantList();
            emit changed();
        } else {
            emit loadFailed(diagnostics);
        }
        schedulePendingReload();
    });
    connect(&m_catalogue, &QProcess::errorOccurred, this, [this](QProcess::ProcessError error) {
        emit startFailed(m_catalogue.errorString());
        if (error == QProcess::FailedToStart) {
            m_timeout.stop();
            schedulePendingReload();
        }
    });
}

ToolRegistry::~ToolRegistry()
{
    // QProcess can emit finished while stopping an active child in its destructor.
    m_catalogue.disconnect(this);
    m_catalogue.stop();
}

QVariantMap ToolRegistry::find(const QString &id) const
{
    for (const auto &entry : m_tools) {
        const auto spec = entry.toMap();
        if (spec.value("id").toString() == id)
            return spec;
    }
    return {};
}

void ToolRegistry::reload()
{
    if (m_catalogue.state() != QProcess::NotRunning) {
        m_reloadPending = true;
        return;
    }
    m_configureProcess(m_catalogue);
    m_reply = {};
    m_timedOut = false;
    m_catalogue.setArguments({"-B", "-m", "formabox", "list", "--check-engines"});
    emit loading();
    m_timeout.start(20000);
    m_catalogue.startManaged();
}

void ToolRegistry::schedulePendingReload()
{
    if (std::exchange(m_reloadPending, false))
        QTimer::singleShot(0, this, &ToolRegistry::reload);
}
