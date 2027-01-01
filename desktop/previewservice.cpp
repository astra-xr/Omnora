#include "previewservice.h"
#include "inspectionrunner.h"
#include "outputpath.h"

#include <QDesktopServices>
#include <QFile>
#include <QJsonArray>
#include <QSaveFile>
#include <QTimer>
#include <utility>

namespace {
QUrl previewFile(const QTemporaryDir &directory, const QString &name)
{
    if (name.isEmpty() || QFileInfo(name).fileName() != name)
        return {};
    const QFileInfo file(directory.filePath(name));
    if (!file.isFile() || !isTaskOutput(QFileInfo(directory.path()), file))
        return {};
    return QUrl::fromLocalFile(file.filePath());
}

bool plainDirectoryPath(const QString &path)
{
    QString current = path;
    while (true) {
        const QFileInfo entry(current);
        if (!entry.isAbsolute() || entry.isSymLink() || entry.isJunction())
            return false;
        const auto parent = entry.absolutePath();
        if (parent == current)
            return true;
        current = parent;
    }
}
}

PreviewService::PreviewService(InspectionRunner &inspection) : m_inspection(inspection)
{
    connect(&m_inspection, &InspectionRunner::finished, this, &PreviewService::finish);
}

PreviewService::~PreviewService()
{
    if (m_inspection.command().startsWith("preview-"))
        m_inspection.stop();
}

bool PreviewService::makeBatch(std::unique_ptr<QTemporaryDir> &root)
{
    if (!root)
        root = std::make_unique<QTemporaryDir>();
    if (!root->isValid()) {
        root.reset();
        return false;
    }
    auto batch = std::make_unique<QTemporaryDir>(root->filePath("preview-XXXXXX"));
    if (!batch->isValid())
        return false;
    m_batch = std::move(batch);
    return true;
}

void PreviewService::previewPdf(const QVariantList &inputs, int remaining)
{
    if (m_inspection.busy())
        return;
    if (!makeBatch(m_pdfRoot)) {
        emit pdfPreviewReady({}, QStringLiteral("无法创建预览目录"));
        return;
    }
    // Each PDF or image starts its own isolated renderer. Keep the original
    // single-file deadline and allow startup time for the remaining inputs.
    const int timeout = 60000 + 5000 * qBound(0, int(inputs.size()) - 1, 31);
    m_inspection.start("preview-pdf", timeout, QJsonObject::fromVariantMap(
        {{"inputs", inputs}, {"limit", remaining}, {"output", m_batch->path()}}));
}

void PreviewService::previewPdfCompression(const QVariantList &inputs, const QString &pages, int targetKiB, int page)
{
    if (m_inspection.busy())
        return;
    clearPdfCompression();
    m_compression = std::make_unique<QTemporaryDir>();
    if (!m_compression->isValid()) {
        m_compression.reset();
        emit pdfCompressionReady({}, QStringLiteral("无法创建压缩预览目录"));
        return;
    }
    m_inspection.start("preview-pdf-compression", 180000, QJsonObject::fromVariantMap(
        {{"inputs", inputs}, {"pages", pages}, {"output", m_compression->path()},
         {"target_kib", targetKiB}, {"page", page}}));
}

void PreviewService::previewRename(const QVariantList &inputs, const QVariantMap &params)
{
    m_inspection.start("preview-rename", 60000, QJsonObject::fromVariantMap({{"inputs", inputs}, {"params", params}}));
}

void PreviewService::previewStudio(const QString &tool, const QVariantList &inputs, const QVariantMap &params,
                                   const QVariantMap &options)
{
    if (m_inspection.busy())
        return;
    if (!makeBatch(m_studioRoot)) {
        emit studioPreviewReady({}, QStringLiteral("无法创建预览目录"));
        return;
    }
    auto request = options;
    request.insert("tool", tool);
    request.insert("inputs", inputs);
    request.insert("params", params);
    request.insert("output", m_batch->path());
    m_inspection.start("preview-tool", 180000, QJsonObject::fromVariantMap(request));
}

void PreviewService::clearPdfPreview()
{
    if (m_inspection.command() == "preview-pdf")
        m_discardPending = true;
    else
        m_pdfRoot.reset();
}

void PreviewService::clearPdfCompression()
{
    if (m_inspection.command() == "preview-pdf-compression") {
        m_discardPending = true;
        return;
    }
    m_compression.reset();
    m_compressionDetails.clear();
    m_compressionInputs.clear();
    m_compressionSize = 0;
}

void PreviewService::clearStudioPreview()
{
    if (m_inspection.command() == "preview-tool")
        m_discardPending = true;
    else
        m_studioRoot.reset();
}

void PreviewService::playStudioSample(const QUrl &url) const
{
    const QFileInfo file(url.toLocalFile());
    if (m_studioRoot && file.suffix() == "wav" && file.isFile() &&
        isTaskOutput(QFileInfo(m_studioRoot->path()), file))
        QDesktopServices::openUrl(url);
}

void PreviewService::previewImage(const QString &path, const QVariantMap &edits, int revision)
{
    if (m_inspection.busy())
        return;
    clearWorkbench("image");
    m_image = std::make_unique<QTemporaryDir>();
    if (!m_image->isValid()) {
        m_image.reset();
        emit imageWorkbenchReady(revision, {}, QStringLiteral("无法创建图片预览目录"));
        return;
    }
    m_inspection.start("preview-image-workbench", 180000, QJsonObject::fromVariantMap(
        {{"path", path}, {"edits", edits}, {"revision", revision}, {"output", m_image->path()}}));
}

void PreviewService::previewReader(const QVariantMap &request)
{
    if (m_inspection.busy())
        return;
    auto values = request;
    const auto action = values.value("action").toString();
    const auto requestId = values.value("requestId").toString();
    if (action == "open") {
        clearWorkbench("reader");
        m_reader = std::make_unique<QTemporaryDir>();
    }
    if (!m_reader || !m_reader->isValid()) {
        emit pdfReaderReady(action, {}, QStringLiteral("无法创建 PDF 阅读目录"), requestId);
        return;
    }
    if (action != "open" && (m_readerSourceSignature.isEmpty() ||
        values.value("path").toString() != m_readerSourcePath ||
        values.value("signature").toString() != m_readerSourceSignature)) {
        emit pdfReaderReady(action, {}, QStringLiteral("PDF 与当前阅读文档不符，请重新打开。"), requestId);
        return;
    }
    const bool exporting = action == "export" || action.startsWith("export-");
    if (exporting) {
        m_readerExport = std::make_unique<QTemporaryDir>();
        m_readerSize = m_readerNotesSize = m_readerMatchPagesSize = m_readerBundleSize = 0;
        if (!m_readerExport->isValid()) {
            emit pdfReaderReady(action, {}, QStringLiteral("无法创建 PDF 导出目录"), requestId);
            return;
        }
    }
    values.insert("output", exporting ? m_readerExport->path() : m_reader->path());
    m_inspection.start("preview-pdf-reader", action == "pages" ? 60000 : 180000,
                       QJsonObject::fromVariantMap(values));
}

void PreviewService::clearWorkbench(const QString &kind)
{
    const auto retire = [this](std::unique_ptr<QTemporaryDir> cache) {
        // An asynchronous QML image decode may still hold a preview file open.
        if (cache)
            QTimer::singleShot(250, this,
                [cache = std::shared_ptr<QTemporaryDir>(std::move(cache))]() mutable { cache.reset(); });
    };
    if (kind == "image") {
        if (m_inspection.command() == "preview-image-workbench") {
            m_discardPending = true;
            m_inspection.cancel();
            return;
        }
        retire(std::move(m_image));
        m_imageResult.clear();
        m_imageInput.clear();
        m_imageRevision = -1;
    } else if (kind == "reader") {
        if (m_inspection.command() == "preview-pdf-reader") {
            m_discardReaderPending = true;
            m_inspection.cancel();
            return;
        }
        retire(std::move(m_reader));
        retire(std::move(m_readerExport));
        m_readerCache.clear();
        m_readerSourcePath.clear();
        m_readerSourceSignature.clear();
        m_readerInput.clear();
        m_readerSize = 0;
        m_readerNotesSize = 0;
        m_readerMatchPagesSize = 0;
        m_readerBundleSize = 0;
    }
}

PreviewService::SavedPreview PreviewService::savePdfCompression(const QString &output) const
{
    return savePreview(m_compression.get(), "compressed.pdf", "workbench.pdf", m_compressionSize,
                       output, m_compressionDetails, m_compressionInputs);
}

QString PreviewService::imageExportForWallpaper(int revision) const
{
    if (!m_image || m_inspection.busy() || revision < 0 || revision != m_imageRevision)
        return {};
    const auto file = previewFile(*m_image, m_imageResult.value("export").toString()).toLocalFile();
    const auto expected = m_imageResult.value("size").toLongLong();
    return expected > 0 && !file.isEmpty() && QFileInfo(file).size() == expected ? file : QString{};
}

PreviewService::SavedPreview PreviewService::saveWorkbench(const QString &kind, const QString &output,
                                                            int revision) const
{
    if (kind == "image" && revision == m_imageRevision) {
        const auto file = m_imageResult.value("export").toString();
        const auto size = m_imageResult.value("size").toLongLong();
        return savePreview(m_image.get(), file, file, size, output,
                           {{"original_bytes", m_imageResult.value("original")},
                            {"target_bytes", m_imageResult.value("target")}}, {m_imageInput});
    }
    if (kind == "reader-review-bundle")
        return savePreview(m_readerExport.get(), "reading-review.zip", "reading-review.zip", m_readerBundleSize, output, {}, {});
    if (kind == "reader-match-pages")
        return savePreview(m_readerExport.get(), "matched-pages.pdf", "matched-pages.pdf", m_readerMatchPagesSize, output, {}, {});
    if (kind == "reader-notes")
        return savePreview(m_readerExport.get(), "reading-notes.md", "reading-notes.md", m_readerNotesSize, output, {}, {});
    if (kind == "reader")
        return savePreview(m_readerExport.get(), "annotated.pdf", "annotated.pdf", m_readerSize, output, {}, {m_readerInput});
    return {QStringLiteral("请等待当前编辑的预览完成"), {}, {}};
}

PreviewService::SavedPreview PreviewService::savePreview(const QTemporaryDir *root, const QString &name,
                                                         const QString &targetName, qint64 size,
                                                         const QString &output, const QVariantMap &details,
                                                         const QStringList &inputs) const
{
    if (!root || m_inspection.busy() || size <= 0)
        return {QStringLiteral("请先生成可导出的结果"), {}, {}};
    const auto directory = QDir::cleanPath(output.trimmed());
    if (!plainDirectoryPath(directory) || !QDir().mkpath(directory) || !plainDirectoryPath(directory))
        return {QStringLiteral("无法创建输出目录"), {}, {}};
    QFile preview(previewFile(*root, name).toLocalFile());
    if (!preview.open(QIODevice::ReadOnly) || preview.size() != size)
        return {QStringLiteral("预览文件已失效"), {}, {}};

    QTemporaryDir result(QDir(directory).filePath("Omnora-XXXXXX"));
    if (!result.isValid())
        return {QStringLiteral("无法创建任务目录"), {}, {}};
    const auto path = result.filePath(targetName);
    QSaveFile destination(path);
    if (!destination.open(QIODevice::WriteOnly))
        return {QStringLiteral("无法保存文件：") + destination.errorString(), {}, {}};
    qint64 remaining = size;
    while (remaining > 0) {
        const auto bytes = preview.read(qMin<qint64>(remaining, 1024 * 1024));
        if (bytes.isEmpty() || destination.write(bytes) != bytes.size())
            return {QStringLiteral("无法写入文件：") + destination.errorString(), {}, {}};
        remaining -= bytes.size();
    }
    if (!preview.atEnd() || !destination.commit())
        return {QStringLiteral("无法保存文件：") + destination.errorString(), {}, {}};
    result.setAutoRemove(false);
    return {{}, path, details, inputs};
}

void PreviewService::finish(const QString &command, const QJsonObject &request, const QJsonValue &result,
                            const QString &error)
{
    if (command == "preview-pdf") {
        finishPdf(request, result, error);
    } else if (command == "preview-pdf-compression") {
        finishCompression(request, result, error);
    } else if (command == "preview-tool") {
        finishStudio(result, error);
    } else if (command == "preview-image-workbench") {
        finishImage(request, result, error);
    } else if (command == "preview-pdf-reader") {
        finishReader(request, result, error);
    } else if (command == "preview-rename") {
        const auto details = result.toObject().toVariantMap();
        const auto rows = details.value("rows").toList();
        const auto plan = details.value("plan").toString();
        const auto message = error.isEmpty() && (rows.isEmpty() || plan.size() != 64)
                                 ? QStringLiteral("改名预览结果无效") : error;
        emit renamePreviewReady(rows, plan, message);
    }
}

void PreviewService::finishImage(const QJsonObject &request, const QJsonValue &result, QString error)
{
    if (std::exchange(m_discardPending, false)) {
        clearWorkbench("image");
        return;
    }
    auto row = result.toObject().toVariantMap();
    if (error.isEmpty()) {
        const auto before = previewFile(*m_image, row.value("before").toString());
        const auto after = previewFile(*m_image, row.value("after").toString());
        const auto output = previewFile(*m_image, row.value("export").toString());
        const auto size = row.value("size").toLongLong();
        if (before.isEmpty() || after.isEmpty() || output.isEmpty() || size <= 0 ||
            QFileInfo(output.toLocalFile()).size() != size) {
            error = QStringLiteral("图片预览结果无效");
        } else {
            row["before"] = before;
            row["after"] = after;
            m_imageResult = row;
            m_imageInput = request.value("path").toString();
            m_imageRevision = request.value("revision").toInt(-1);
        }
    }
    if (!error.isEmpty()) {
        m_image.reset();
        row.clear();
    }
    row.remove("export");
    emit imageWorkbenchReady(request.value("revision").toInt(-1), row, error);
}

void PreviewService::finishReader(const QJsonObject &request, const QJsonValue &result, QString error)
{
    // InspectionRunner returns its original request; identity is never
    // taken from the worker reply. Reject obsolete output before touching
    // the current document's cache or export state.
    const auto operation = request.value("action").toString();
    const auto *directory = operation == "export" || operation.startsWith("export-")
                                ? m_readerExport.get() : m_reader.get();
    if (!m_reader || !directory || request.value("output").toString() != directory->path())
        return;
    if (std::exchange(m_discardReaderPending, false)) {
        clearWorkbench("reader");
        return;
    }
    const auto action = request.value("action").toString();
    const auto requestId = request.value("requestId").toString();
    auto row = result.toObject().toVariantMap();
    const auto signature = row.value("signature").toString();
    if (error.isEmpty() && signature.isEmpty())
        error = QStringLiteral("PDF 工作进程返回的结果无效");
    if (error.isEmpty() && action == "search") {
        const auto reply = result.toObject();
        const auto start = reply.value("start_page").toInt(-1);
        const auto end = reply.value("end_page").toInt(-1);
        const auto expectedStart = request.value("start_page").toInt(0);
        const auto expectedEnd = request.value("end_page").toInt(end);
        const auto matches = reply.value("matches").toArray();
        if (request.value("signature") != reply.value("signature") ||
            start < 0 || start != expectedStart || end != expectedEnd || end < start || end >= 1500 ||
            !reply.value("matches").isArray() || !reply.value("limited").isBool() || matches.size() > 250) {
            error = QStringLiteral("PDF 搜索范围与请求不符");
        } else {
            for (const auto &match : matches) {
                const auto hit = match.toObject();
                const auto page = hit.value("page").toInt(-1);
                const auto snippet = hit.value("snippet");
                if (!snippet.isString() || snippet.toString().size() > 240) {
                    error = QStringLiteral("PDF 搜索上下文无效");
                    break;
                }
                if (page < start || page > end) {
                    error = QStringLiteral("PDF 搜索结果超出指定页码范围");
                    break;
                }
            }
        }
    }
    if (error.isEmpty() && action == "text") {
        const auto reply = result.toObject();
        const int expected = request.value("page").toInt(-1);
        if (expected < 0 || reply.value("page").toInt(-1) != expected ||
            request.value("signature") != reply.value("signature") ||
            !reply.value("text").isString() || reply.value("text").toString().size() > 100000 ||
            !reply.value("truncated").isBool())
            error = QStringLiteral("PDF 页面文字与请求不符");
    }
    if (error.isEmpty() && action == "preflight") {
        const auto reply = result.toObject();
        const auto edits = request.value("existing_edits").toArray();
        int removed = 0;
        for (const auto &entry : edits) {
            if (entry.toObject().value("operation").toString() == "remove")
                ++removed;
        }
        if (request.value("signature") != reply.value("signature") ||
            reply.value("annotations_added").toInt(-1) != request.value("annotations").toArray().size() ||
            reply.value("bookmarks_added").toInt(-1) != request.value("bookmarks").toArray().size() ||
            reply.value("existing_edited").toInt(-1) != edits.size() - removed ||
            reply.value("existing_removed").toInt(-1) != removed)
            error = QStringLiteral("PDF 导出检查与请求不符");
    }
    if (error.isEmpty() && (action == "export-match-pages" || action == "export-review-bundle")) {
        const bool bundle = action == "export-review-bundle";
        const QString exportName = bundle ? "reading-review.zip" : "matched-pages.pdf";
        const auto reply = result.toObject();
        const auto expectedPages = request.value("pages").toArray();
        const auto candidate = previewFile(*directory, exportName);
        const auto size = row.value("size").toLongLong();
        if (reply.value("export").toString() != exportName ||
            request.value("signature") != reply.value("signature") ||
            expectedPages.isEmpty() || expectedPages.size() > 250 ||
            reply.value("page_count").toInt(-1) != expectedPages.size() ||
            reply.value("pages") != request.value("pages") ||
            candidate.isEmpty() || size <= 0 || QFileInfo(candidate.toLocalFile()).size() != size) {
            error = QStringLiteral("PDF 选页导出与请求不符");
        } else {
            (bundle ? m_readerBundleSize : m_readerMatchPagesSize) = size;
        }
        row.remove("export");
    }
    if (error.isEmpty() && action == "export-notes") {
        const auto reply = result.toObject();
        const auto candidate = previewFile(*directory, "reading-notes.md");
        const auto size = row.value("size").toLongLong();
        if (reply.value("export").toString() != "reading-notes.md" ||
            request.value("signature") != reply.value("signature") ||
            reply.value("annotations_added").toInt(-1) != request.value("annotations").toArray().size() ||
            reply.value("bookmarks_added").toInt(-1) != request.value("bookmarks").toArray().size() ||
            candidate.isEmpty() || size <= 0 || size > 4 * 1024 * 1024 ||
            QFileInfo(candidate.toLocalFile()).size() != size) {
            error = QStringLiteral("PDF 笔记导出结果无效");
        } else {
            m_readerNotesSize = size;
        }
        row.remove("export");
    }
    if (error.isEmpty() && action == "export") {
        const auto candidate = previewFile(*directory, "annotated.pdf");
        const auto size = row.value("size").toLongLong();
        if (candidate.isEmpty() || size <= 0 || size > 256LL * 1024 * 1024 ||
            row.value("export").toString() != "annotated.pdf" ||
            request.value("signature").toString() != signature || QFileInfo(candidate.toLocalFile()).size() != size)
            error = QStringLiteral("PDF 导出结果无效");
        else {
            m_readerSize = size;
            m_readerInput = request.value("path").toString();
        }
        row.remove("export");
    }
    const bool firstPage = action == "open" && result.toObject().contains("pages");
    if (action == "pages" || firstPage) {
        QList<int> requested;
        if (firstPage) {
            const int count = int(result.toObject().value("sizes").toArray().size());
            const int hint = request.value("initial_page").toInt(-1);
            if (count >= 1 && count <= 1500 && hint >= 0 && hint < 1500)
                requested.append(qMin(count - 1, hint));
        } else {
            for (const auto &value : request.value("pages").toArray()) {
                const int index = value.toInt(-1);
                if (index >= 0 && !requested.contains(index))
                    requested.append(index);
            }
        }
        auto pending = requested;
        QVariantList pages, evicted;
        for (const auto &value : result.toObject().value("pages").toArray()) {
            const auto page = value.toObject();
            const int index = page.value("page").toInt(-1);
            const auto image = previewFile(*m_reader, QString("page-%1.png").arg(index));
            if (!pending.removeOne(index) || image.isEmpty()) {
                error = QStringLiteral("PDF 页面预览无效");
                break;
            }
            pages.append(QVariantMap{{"page", index}, {"image", image}, {"annotations", page.value("annotations").toVariant()}});
        }
        if (error.isEmpty() && (requested.isEmpty() || !pending.isEmpty() ||
                                (!firstPage && request.value("signature") != result.toObject().value("signature"))))
            error = QStringLiteral("PDF 页面预览与请求不符");
        if (!error.isEmpty()) {
            for (int index : requested) {
                if (!m_readerCache.contains(index))
                    QFile::remove(m_reader->filePath(QString("page-%1.png").arg(index)));
            }
            emit pdfReaderReady(action, {}, error, requestId);
            return;
        }
        for (int index : requested) {
            m_readerCache.removeAll(index);
            m_readerCache.append(index);
        }
        while (m_readerCache.size() > 24) {
            const auto index = m_readerCache.takeFirst();
            QFile::remove(m_reader->filePath(QString("page-%1.png").arg(index)));
            evicted.append(index);
        }
        row["pages"] = pages;
        row["evicted"] = evicted;
    }
    if (error.isEmpty() && action == "open") {
        m_readerSourcePath = request.value("path").toString();
        m_readerSourceSignature = signature;
    }
    if (!error.isEmpty())
        row.clear();
    emit pdfReaderReady(action, row, error, requestId);
}

void PreviewService::finishPdf(const QJsonObject &request, const QJsonValue &result, QString error)
{
    const bool discard = std::exchange(m_discardPending, false);
    if (discard)
        error = QStringLiteral("预览已清除");
    QVariantList pages;
    if (error.isEmpty()) {
        const auto inputs = request.value("inputs").toArray();
        for (const auto &value : result.toArray()) {
            const auto row = value.toObject();
            const auto source = row.value("source").toInt(-1);
            const auto page = row.value("page").toInt(-1);
            const auto name = row.value("thumbnail").toString();
            const auto thumbnail = previewFile(*m_batch, name);
            if (source < 0 || source >= inputs.size() || page < 0 || !name.endsWith(".png") || thumbnail.isEmpty()) {
                error = QStringLiteral("预览结果无效");
                break;
            }
            const auto path = inputs.at(source).toString();
            pages.append(QVariantMap{{"path", path}, {"name", QFileInfo(path).fileName()}, {"page", page},
                                     {"thumbnail", thumbnail}, {"rotation", 0}});
        }
        if (pages.isEmpty() && error.isEmpty())
            error = QStringLiteral("文件没有可用页面");
    }
    if (error.isEmpty())
        m_batch->setAutoRemove(false);
    else
        pages.clear();
    m_batch.reset();
    if (discard)
        m_pdfRoot.reset();
    emit pdfPreviewReady(pages, error);
}

void PreviewService::finishCompression(const QJsonObject &request, const QJsonValue &result, QString error)
{
    if (std::exchange(m_discardPending, false))
        error = QStringLiteral("预览已清除");
    auto details = result.toObject().toVariantMap();
    if (error.isEmpty()) {
        const auto candidate = previewFile(*m_compression, "compressed.pdf");
        const auto before = previewFile(*m_compression, "before.png");
        const auto after = previewFile(*m_compression, "after.png");
        const auto size = details.value("size").toLongLong();
        if (candidate.isEmpty() || before.isEmpty() || after.isEmpty() || size <= 0 ||
            size != QFileInfo(candidate.toLocalFile()).size() || !details.contains("met")) {
            error = QStringLiteral("压缩结果无效");
        } else {
            details.insert("before", before);
            details.insert("after", after);
            m_compressionDetails = {{"original_bytes", details.value("original")}, {"target_bytes", details.value("target")}};
            m_compressionInputs = request.value("inputs").toVariant().toStringList();
            m_compressionSize = size;
        }
    }
    if (!error.isEmpty()) {
        clearPdfCompression();
        details.clear();
    }
    emit pdfCompressionReady(details, error);
}

void PreviewService::finishStudio(const QJsonValue &result, QString error)
{
    const bool discard = std::exchange(m_discardPending, false);
    if (discard)
        error = QStringLiteral("预览已清除");
    auto details = result.toObject().toVariantMap();
    if (error.isEmpty() && !result.isObject())
        error = QStringLiteral("预览结果无效");
    if (error.isEmpty()) {
        const auto resolve = [&](const QVariant &name) {
            const auto path = previewFile(*m_batch, name.toString());
            if (path.isEmpty())
                error = QStringLiteral("预览文件无效");
            return path;
        };
        for (const auto *key : {"image", "sample", "frame"})
            if (details.contains(key))
                details[key] = resolve(details.value(key));
        if (details.contains("pictures")) {
            QVariantList pictures;
            for (const auto &file : details.value("pictures").toList())
                pictures.append(resolve(file));
            details["pictures"] = pictures;
        }
        if (details.contains("rows")) {
            QVariantList rows;
            for (const auto &value : details.value("rows").toList()) {
                auto row = value.toMap();
                for (const auto *key : {"thumbnail", "original"})
                    if (row.contains(key))
                        row[key] = resolve(row.value(key));
                rows.append(row);
            }
            details["rows"] = rows;
        }
    }
    if (error.isEmpty())
        m_batch->setAutoRemove(false);
    else
        details.clear();
    m_batch.reset();
    if (discard)
        m_studioRoot.reset();
    emit studioPreviewReady(details, error);
}
