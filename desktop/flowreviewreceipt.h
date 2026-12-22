#pragma once
#include <QJsonArray>
#include <QJsonObject>
#include <QRegularExpression>
#include <QHash>
#include <QStringList>
#include <optional>
#include <utility>

// Lives only while a completed worker preview is being delivered. The UI may
// echo the snapshot, but cannot supply the ids of allegedly unused tools.
class FlowReviewReceipt {
public:
    void observe(const QJsonObject &request, const QJsonObject &reply)
    { m_request = request; m_reply = reply; }
    void clear() { m_request = {}; m_reply = {}; }
    std::optional<QStringList> take(const QJsonObject &graph, const QJsonArray &inputs, const QString &snapshot)
    {
        const auto request = std::exchange(m_request, QJsonObject{});
        const auto reply = std::exchange(m_reply, QJsonObject{});
        static const QRegularExpression token(QStringLiteral("^[0-9a-f]{64}$"));
        const auto summary = reply.value("summary").toObject();
        const auto nodes = graph.value("nodes").toArray();
        const auto rows = reply.value("nodes").toArray();
        if (snapshot.size() != 64 || !token.match(snapshot).hasMatch() || reply.value("snapshot") != snapshot ||
            request.value("workflow") != graph || request.value("inputs") != inputs ||
            reply.value("inputs").toInt() <= 0 || (summary.value("routed").toInt() <= 0 && summary.value("uncertain").toInt() <= 0) ||
            nodes.isEmpty() || rows.size() != nodes.size()) return std::nullopt;
        QHash<QString,QString> kinds;
        for (const auto &value : nodes) {
            const auto node = value.toObject();
            kinds.insert(node.value("id").toString(), node.value("kind").toString());
        }
        QStringList idle;
        for (const auto &value : rows) {
            const auto row = value.toObject();
            const auto id = row.value("id").toString();
            const auto kind = row.value("kind").toString();
            if (id.isEmpty() || kind.isEmpty() || kinds.take(id) != kind || !row.value("issues").isArray())
                return std::nullopt;
            for (const auto &entry : row.value("issues").toArray()) {
                const auto issue = entry.toObject();
                if (!issue.value("blocking").isBool() || issue.value("blocking").toBool()) return std::nullopt;
                if (issue.value("code") != QStringLiteral("engine_idle")) continue;
                if (kind != QStringLiteral("tool") || row.value("incoming").toInt(-1) != 0 || idle.contains(id))
                    return std::nullopt;
                idle.append(id);
            }
        }
        return idle;
    }
private:
    QJsonObject m_request, m_reply;
};
