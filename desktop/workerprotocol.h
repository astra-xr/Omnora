#pragma once

#include <QJsonObject>
#include <QProcess>

namespace WorkerProtocol {
inline constexpr int version = 1;
inline constexpr auto versionField = "protocol_version";
inline constexpr qsizetype replyLimit = 16 * 1024 * 1024;

inline bool supportsVersion(const QJsonObject &message)
{
    const auto value = message.value(versionField);
    return value.isUndefined() || (value.isDouble() && value.toDouble() == version);
}

struct ReplyBuffer {
    QByteArray output;
    QByteArray error;
    bool exceeded = false;

    void drain(QProcess &process)
    {
        const auto chunk = process.readAllStandardOutput();
        exceeded = exceeded || chunk.size() > replyLimit - output.size();
        if (!exceeded)
            output.append(chunk);
        else
            output.clear();
        const auto diagnostics = process.readAllStandardError();
        error.append(diagnostics.first(qMin(diagnostics.size(), 2048 - error.size())));
    }
};
}
