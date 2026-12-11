#pragma once

#include <QByteArray>
#include <QJsonObject>
#include <QString>
#include <functional>

namespace WorkerProtocol {

// One task's stdout stream. Does not own a process, timers, or queue state.
class TaskReplyDecoder final {
public:
    using Progress = std::function<void(double fraction, const QString &message)>;

    void read(const QByteArray &chunk, bool finished, bool workflow, const Progress &progress);
    const QJsonObject &outcome() const { return m_outcome; }
    const QString &error() const { return m_error; }

private:
    void readLine(const QByteArray &line, bool workflow, const Progress &progress);

    QByteArray m_buffer;
    QJsonObject m_outcome;
    QString m_error;
};

}
