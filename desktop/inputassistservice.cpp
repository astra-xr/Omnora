#include "inputassistservice.h"

#include <QDir>
#include <QFileInfo>
#include <QImageReader>
#include <QJsonArray>
#include <QRegularExpression>
#include <QSet>
#include <QUrl>
#include <cmath>
#include <utility>

namespace {
constexpr auto csvCommand = "preview-csv-header";
constexpr auto pdfCommand = "preview-pdf-spread";
const QStringList encodings{QStringLiteral("UTF-8"), QStringLiteral("GB18030")};
const QStringList delimiters{QStringLiteral("逗号"), QStringLiteral("分号"), QStringLiteral("制表符")};

bool hasRevision(const QString &value)
{
    static const QRegularExpression hex("^[0-9a-f]{64}$");
    return hex.match(value).hasMatch();
}

bool plausibleInput(const QString &path)
{
    // No filesystem access before the worker's local/reparse check.
    return !path.isEmpty() && path.size() <= 32767 && !path.contains(QChar{}) &&
           QDir::isAbsolutePath(path) && !QDir::fromNativeSeparators(path).startsWith("//");
}

QJsonObject withRevision(QJsonObject input, const QString &revision)
{
    if (!revision.isEmpty()) input.insert("expectedRevision", revision);
    return input;
}

QString displayError(QString raw)
{
    if (raw == QStringLiteral("操作超时"))
        return QStringLiteral("读取预览超时，请重试或继续手动填写。");
    // Worker diagnostics can contain input paths. Pass only bounded,
    // single-line, domain-specific guidance, never Python/engine diagnostics.
    raw.replace(QStringLiteral("CSV/TSV"), QStringLiteral("CSV 或 TSV"));
    const QStringList expectedStarts{QStringLiteral("CSV"), QStringLiteral("表头"), QStringLiteral("源 CSV"),
        QStringLiteral("首条逻辑记录"), QStringLiteral("所选文件"), QStringLiteral("无法按"), QStringLiteral("无法解析"),
        QStringLiteral("PDF"), QStringLiteral("源 PDF"), QStringLiteral("请选择"), QStringLiteral("文件"),
        QStringLiteral("请先解密"), QStringLiteral("支持"), QStringLiteral("暂不支持"), QStringLiteral("第")};
    if (raw.size() <= 200 && !raw.contains(QRegularExpression(R"([/\\\x00-\x1f\x7f\x{202a}-\x{202e}\x{2066}-\x{2069}])"))) {
        for (const auto &start : expectedStarts)
            if (raw.startsWith(start)) return raw;
    }
    return QStringLiteral("无法读取预览。请检查本机文件、输入格式和选项后重试。");
}

QVariantMap csvResult(const QJsonObject &request, const QJsonObject &result)
{
    const auto fields = result.value("headers").toArray();
    const auto revision = result.value("revision").toString();
    const auto codec = result.value("encoding").toString();
    const auto delimiter = result.value("delimiter").toString();
    if (fields.isEmpty() || fields.size() > 512 || !hasRevision(revision) ||
        codec != request.value("encoding").toString() || !encodings.contains(codec) ||
        !delimiters.contains(delimiter))
        return {};
    const auto selected = request.value("delimiter").toString();
    if (selected != QStringLiteral("按扩展名") && selected != delimiter) return {};
    QStringList headers;
    QSet<QString> unique;
    for (const auto &entry : fields) {
        const auto field = entry.toString();
        if (field.trimmed().isEmpty() || field.size() > 512 || field.contains(QChar{}) || unique.contains(field))
            return {};
        unique.insert(field);
        headers.append(field);
    }
    return {{"headers", headers}, {"revision", revision}, {"encoding", codec}, {"delimiter", delimiter}};
}
}

InputAssistService::InputAssistService(InspectionRunner::ConfigureProcess configure)
    : m_runner(std::move(configure))
{
    connect(&m_runner, &InspectionRunner::busyChanged, this, &InputAssistService::busyChanged);
    connect(&m_runner, &InspectionRunner::finished, this, &InputAssistService::finished);
}

InputAssistService::~InputAssistService()
{
    // Release the child process before attempting to remove its temp files.
    m_runner.stop();
}

void InputAssistService::stopPending()
{
    m_requestId = 0;
    if (busy()) {
        m_runner.stop();
        emit busyChanged();
    }
    m_pendingImage.reset();
}

void InputAssistService::cancel()
{
    stopPending();
    m_displayedImage.reset();
}

void InputAssistService::previewCsv(const QString &path, const QString &encoding, const QString &delimiter,
                                    quint32 requestId, const QString &expectedRevision)
{
    cancel();
    if (!requestId || !plausibleInput(path) || !encodings.contains(encoding) ||
        !(delimiters.contains(delimiter) || delimiter == QStringLiteral("按扩展名")) ||
        (!expectedRevision.isEmpty() && !hasRevision(expectedRevision))) {
        emit ready("csv", requestId, {}, QStringLiteral("请选择本机 CSV/TSV，并核对编码和分隔符。"));
        return;
    }
    m_requestId = requestId;
    m_runner.start(csvCommand, 15000, withRevision({{"path", path}, {"encoding", encoding},
                                                    {"delimiter", delimiter}}, expectedRevision));
}

void InputAssistService::previewSpread(const QString &path, int page, quint32 requestId,
                                       const QString &expectedRevision)
{
    stopPending();
    if (!requestId || !plausibleInput(path) || page < 0 || page >= 750 ||
        (!expectedRevision.isEmpty() && !hasRevision(expectedRevision))) {
        emit ready("pdf", requestId, {}, QStringLiteral("请选择本机 PDF 和有效页码。"));
        return;
    }
    m_pendingImage = std::make_unique<QTemporaryDir>();
    if (!m_pendingImage->isValid()) {
        m_pendingImage.reset();
        emit ready("pdf", requestId, {}, QStringLiteral("无法建立临时预览目录。"));
        return;
    }
    m_requestId = requestId;
    m_runner.start(pdfCommand, 30000, withRevision({{"path", path}, {"page", page},
                                                  {"output", m_pendingImage->path()}}, expectedRevision));
}

QVariantMap InputAssistService::spreadResult(const QJsonObject &request, const QJsonObject &result) const
{
    const auto page = result.value("page").toInteger(-1);
    const auto total = result.value("total").toInteger(-1);
    const auto w = result.value("width").toDouble();
    const auto h = result.value("height").toDouble();
    const auto orientation = result.value("orientation").toString();
    const auto revision = result.value("revision").toString();
    if (!m_pendingImage || !m_pendingImage->isValid() || page != request.value("page").toInteger(-2) ||
        page < 0 || total <= page || total > 750 || !std::isfinite(w) || !std::isfinite(h) ||
        w <= 0 || h <= 0 || w > 100000 || h > 100000 ||
        orientation != (w > h ? "landscape" : "other") ||
        !hasRevision(revision) || result.value("image").toString() != "spread.png")
        return {};
    const auto image = QFileInfo(m_pendingImage->filePath("spread.png"));
    const auto root = QFileInfo(m_pendingImage->path()).canonicalFilePath();
    if (root.isEmpty() || !image.isFile() || image.isSymLink() || image.isJunction() ||
        image.canonicalFilePath() != QDir(root).filePath("spread.png") ||
        image.size() <= 0 || image.size() > 16 * 1024 * 1024)
        return {};
    QImageReader reader(image.absoluteFilePath(), "png");
    const auto raster = reader.size();
    if (raster.width() <= 0 || raster.height() <= 0 || raster.width() > 1440 || raster.height() > 1440 ||
        std::abs(raster.width() * h - raster.height() * w) > 2 * qMax(w, h))
        return {};
    return {{"page", page}, {"total", total}, {"width", w}, {"height", h},
            {"orientation", orientation}, {"revision", revision},
            {"image", QUrl::fromLocalFile(image.absoluteFilePath())}};
}

void InputAssistService::finished(const QString &command, const QJsonObject &request,
                                 const QJsonValue &value, const QString &error)
{
    const auto id = std::exchange(m_requestId, 0u);
    if (!id) return;
    const auto kind = command == pdfCommand ? QStringLiteral("pdf") : QStringLiteral("csv");
    if (!error.isEmpty()) {
        m_pendingImage.reset();
        emit ready(kind, id, {}, displayError(error));
        return;
    }
    const auto result = (kind == "pdf") ? spreadResult(request, value.toObject()) : csvResult(request, value.toObject());
    const auto expected = request.value("expectedRevision").toString();
    if (result.isEmpty() || (!expected.isEmpty() && result.value("revision").toString() != expected)) {
        m_pendingImage.reset();
        emit ready(kind, id, {}, QStringLiteral("预览结果已失效或不完整，请重新打开预览。"));
        return;
    }
    // A previous frame can remain visible while a new page is checked. Keep it
    // until the next verified frame is announced, then release it.
    auto previous = std::move(m_displayedImage);
    m_displayedImage = std::move(m_pendingImage);
    emit ready(kind, id, result, {});
}
