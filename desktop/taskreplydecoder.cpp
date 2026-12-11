#include "taskreplydecoder.h"
#include "workerprotocol.h"
#include <QJsonDocument>
#include <algorithm>
#include <utility>

namespace WorkerProtocol {

void TaskReplyDecoder::read(const QByteArray &chunk, bool finished, bool workflow, const Progress &progress)
{
    if (!m_error.isEmpty()) return;
    m_buffer += chunk;
    const auto tooLong = QStringLiteral("工作进程消息超过 16 MiB");
    qsizetype start = 0;
    for (auto newline = m_buffer.indexOf('\n'); newline >= 0; newline = m_buffer.indexOf('\n', start)) {
        if (newline - start > replyLimit) {
            m_error = tooLong;
            break;
        }
        readLine(m_buffer.mid(start, newline - start), workflow, progress);
        start = newline + 1;
        if (!m_error.isEmpty()) break;
    }
    m_buffer.remove(0, start);
    if (m_buffer.size() > replyLimit)
        m_error = tooLong;
    if (!m_error.isEmpty())
        m_buffer.clear();
    else if (finished)
        readLine(std::exchange(m_buffer, {}), workflow, progress);
}

void TaskReplyDecoder::readLine(const QByteArray &line, bool workflow, const Progress &progress)
{
    if (line.trimmed().isEmpty()) return;
    const auto invalid = QStringLiteral("工作进程返回了无效的协议消息");
    const auto document = QJsonDocument::fromJson(line);
    if (!document.isObject() || !m_outcome.isEmpty()) {
        m_error = invalid;
        return;
    }
    const auto object = document.object();
    if (!supportsVersion(object)) {
        m_error = QStringLiteral("工作进程协议版本不兼容");
        return;
    }
    const auto event = object.value("event").toString();
    if (event == "progress") {
        const auto total = object.value("total").toDouble();
        const auto fraction = total > 0 ? std::clamp(object.value("current").toDouble() / total, 0.0, 0.99) : -1.0;
        progress(fraction, object.value("message").toString());
    } else if (event == "result" || (event == "approval_required" && workflow) ||
               ((event == "error" || event == "cancelled") &&
                (!object.contains(versionField) || !object.value("error_code").toString().isEmpty()))) {
        m_outcome = object;
    } else {
        m_error = invalid;
    }
}

}
