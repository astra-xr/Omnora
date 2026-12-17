#pragma once

#include <QJsonObject>
#include <QStringList>
#include <QVariant>

class Controller;
class ProjectCatalog;

// A single library body-search result. The QML view can select row numbers,
// but never supplies the source, excerpt or final report for publication.
class StudyReview {
public:
    QString capture(const QJsonObject &request, const QVariantMap &result);
    void discard(const QString &token) { if (token == revision) *this = {}; }
    QVariantMap preview(const QVariantMap &selection, const ProjectCatalog &catalog,
                        const Controller &controller) const;
private:
    QString revision, library;
    QStringList shown, paths;
    QVariantMap filter;
    QVariantList hits;
    bool partial = false;
};
