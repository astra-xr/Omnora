#pragma once

#include "inspectionrunner.h"
#include "viewersearchreport.h"

// Separate inspection channel: changing the preview never cancels an unrelated
// PDF, workflow or library request, and does not go through task persistence.
class DocumentViewerService final : public QObject {
    Q_OBJECT
    Q_PROPERTY(bool busy READ busy NOTIFY busyChanged)
    Q_PROPERTY(bool searchBusy READ searchBusy NOTIFY searchBusyChanged)
    Q_PROPERTY(bool textCompareBusy READ textCompareBusy NOTIFY textCompareBusyChanged)
    Q_PROPERTY(QStringList extensions READ extensions CONSTANT)
    Q_PROPERTY(QStringList formatFilters READ formatFilters CONSTANT)
    Q_PROPERTY(QVariantList formatGroups READ formatGroups CONSTANT)

public:
    explicit DocumentViewerService(InspectionRunner::ConfigureProcess configure);
    bool busy() const { return m_runner.busy(); }
    bool searchBusy() const { return m_searchRunner.busy(); }
    bool textCompareBusy() const { return m_compareRunner.busy(); }
    QStringList extensions() const;
    QStringList formatFilters() const;
    QVariantList formatGroups() const;
    Q_INVOKABLE void open(const QString &path);
    Q_INVOKABLE void openView(const QString &path, const QVariantMap &options);
    Q_INVOKABLE void clear();
    Q_INVOKABLE void searchCollection(const QStringList &paths, const QString &query, quint32 requestId);
    Q_INVOKABLE void cancelCollectionSearch();
    Q_INVOKABLE bool textCompareEligible(const QString &path) const;
    Q_INVOKABLE void compareText(const QString &first, const QString &second, quint32 requestId);
    Q_INVOKABLE void cancelTextCompare();
    Q_INVOKABLE QString searchReport(quint32 requestId, const QVariantList &indices, bool names, bool excerpts) const;
    Q_INVOKABLE QString saveSearchReport(quint32 requestId, const QVariantList &indices, bool names, bool excerpts,
                                         const QString &reviewedText, const QUrl &destination) const;

signals:
    void busyChanged();
    void searchBusyChanged();
    void textCompareBusyChanged();
    void ready(const QVariantMap &document, const QString &error, const QString &requestPath);
    void searchReady(const QVariantMap &result, const QString &error, quint32 requestId);
    void compareReady(const QVariantMap &result, const QString &error, quint32 requestId);

private:
    InspectionRunner m_runner;
    InspectionRunner m_searchRunner;
    InspectionRunner m_compareRunner;
    quint32 m_compareRequestId = 0;
    quint32 m_searchRequestId = 0;
    ViewerSearchReport m_searchReport;
};
