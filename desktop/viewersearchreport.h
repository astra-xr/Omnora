#pragma once

#include <QJsonArray>
#include <QJsonObject>
#include <QString>
#include <QUrl>
#include <QVariant>
#include <QVector>

// Ephemeral, bounded projection of one successful viewer collection search.
// No query, paths, worker diagnostics or navigation capabilities are retained.
class ViewerSearchReport {
public:
    void clear();
    bool capture(quint32 requestId, const QJsonArray &paths, const QJsonObject &result);
    QString preview(quint32 requestId, const QVariantList &indices, bool names, bool excerpts) const;
    QString save(quint32 requestId, const QVariantList &indices, bool names, bool excerpts,
                 const QString &reviewedText, const QUrl &destination) const;

private:
    enum class Status { Match, Miss, Skipped };
    enum class Scope { Preview, Stream, None };
    struct Row {
        QString name, excerpt;
        Status status = Status::Skipped;
        Scope scope = Scope::None;
        bool limited = false;
        int part = -1, start = -1, row = -1, column = -1, byteOffset = -1;
    };
    quint32 m_requestId = 0;
    QVector<Row> m_rows;
};
