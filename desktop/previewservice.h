#pragma once

#include <QObject>
#include <QStringList>
#include <QTemporaryDir>
#include <QUrl>
#include <QVariant>
#include <memory>

class InspectionRunner;
class QJsonObject;
class QJsonValue;

class PreviewService final : public QObject {
    Q_OBJECT

public:
    struct SavedPreview {
        QString error;
        QString path;
        QVariantMap details;
        QStringList inputs;
    };

    explicit PreviewService(InspectionRunner &inspection);
    ~PreviewService() override;

    void previewPdf(const QVariantList &inputs, int remaining);
    void previewPdfCompression(const QVariantList &inputs, const QString &pages, int targetKiB, int page);
    void previewRename(const QVariantList &inputs, const QVariantMap &params);
    void previewStudio(const QString &tool, const QVariantList &inputs, const QVariantMap &params,
                       const QVariantMap &options);
    void clearPdfPreview();
    void clearPdfCompression();
    void clearStudioPreview();
    void playStudioSample(const QUrl &url) const;
    void previewImage(const QString &path, const QVariantMap &edits, int revision);
    void previewReader(const QVariantMap &request);
    void clearWorkbench(const QString &kind);
    SavedPreview savePdfCompression(const QString &output) const;
    QString imageExportForWallpaper(int revision) const;
    SavedPreview saveWorkbench(const QString &kind, const QString &output, int revision) const;

signals:
    void pdfPreviewReady(QVariantList pages, QString error);
    void pdfCompressionReady(QVariantMap preview, QString error);
    void renamePreviewReady(QVariantList rows, QString plan, QString error);
    void studioPreviewReady(QVariantMap preview, QString error);
    void imageWorkbenchReady(int revision, QVariantMap preview, QString error);
    void pdfReaderReady(QString action, QVariantMap result, QString error, QString requestId);

private:
    bool makeBatch(std::unique_ptr<QTemporaryDir> &root);
    void finish(const QString &command, const QJsonObject &request, const QJsonValue &result, const QString &error);
    void finishPdf(const QJsonObject &request, const QJsonValue &result, QString error);
    void finishCompression(const QJsonObject &request, const QJsonValue &result, QString error);
    void finishStudio(const QJsonValue &result, QString error);
    void finishImage(const QJsonObject &request, const QJsonValue &result, QString error);
    void finishReader(const QJsonObject &request, const QJsonValue &result, QString error);
    SavedPreview savePreview(const QTemporaryDir *root, const QString &name, const QString &targetName,
                             qint64 size, const QString &output, const QVariantMap &details,
                             const QStringList &inputs) const;

    InspectionRunner &m_inspection;
    std::unique_ptr<QTemporaryDir> m_pdfRoot;
    std::unique_ptr<QTemporaryDir> m_studioRoot;
    std::unique_ptr<QTemporaryDir> m_batch;
    std::unique_ptr<QTemporaryDir> m_compression;
    QVariantMap m_compressionDetails;
    QStringList m_compressionInputs;
    qint64 m_compressionSize = 0;
    std::unique_ptr<QTemporaryDir> m_image;
    std::unique_ptr<QTemporaryDir> m_reader;
    std::unique_ptr<QTemporaryDir> m_readerExport;
    QVariantMap m_imageResult;
    QString m_imageInput;
    QString m_readerInput;
    qint64 m_readerSize = 0;
    qint64 m_readerNotesSize = 0;
    qint64 m_readerMatchPagesSize = 0;
    qint64 m_readerBundleSize = 0;
    int m_imageRevision = -1;
    QList<int> m_readerCache;
    QString m_readerSourcePath;
    QString m_readerSourceSignature;
    bool m_discardReaderPending = false;
    bool m_discardPending = false;
};
