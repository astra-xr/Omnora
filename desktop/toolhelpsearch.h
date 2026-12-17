#pragma once

#include <QList>
#include <QString>
#include <QVariant>

// Immutable between catalog/locale changes. The index is entirely in memory
// and contains only bundled help and tool definitions, never input/user data.
class ToolHelpSearch final {
public:
    static constexpr int maximumQueryLength = 120;
    static constexpr int maximumTokens = 12;
    static constexpr int maximumResults = 256;

    void rebuild(const QVariantList &liveTools, const QString &locale);
    // kind is "" / "tool" / "page"; group is the exact displayed category
    // or empty. Every returned row can be read, even without its tool engine.
    QVariantList topics(const QString &query, const QString &kind, const QString &group, int limit) const;

private:
    struct Topic {
        QVariantMap row;
        QString id;
        QString title;
        QString group;
        QString summary;
        QString formats;
        QString parameters;
        QString steps;
        QString scenarios;
        QString notes;

        int score(const QString &token) const;
    };
    QList<Topic> m_topics;
};
