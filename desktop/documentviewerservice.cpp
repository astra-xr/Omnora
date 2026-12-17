#include "documentviewerservice.h"
#include "documentformatmatch.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QRegularExpression>
#include <QJsonArray>
#include <QJsonDocument>
#include <utility>

namespace {
const QJsonObject &formats()
{
    static const auto registry = [] {
        QFile file(":/viewer_formats.json");
        if (!file.open(QIODevice::ReadOnly)) return QJsonObject{};
        return QJsonDocument::fromJson(file.readAll()).object();
    }();
    return registry;
}

const QStringList &textComparisonFilters()
{
    static const auto filters = [] {
        QStringList list;
        const auto &registry = formats();
        for (const auto &entry : registry) {
            const auto group = entry.toObject();
            if (group.value("kind").toString() != "text")
                continue;
            for (const auto &suffix : group.value("extensions").toArray())
                list.append("*" + suffix.toString());
            for (const auto &name : group.value("filenames").toArray())
                list.append(name.toString());
        }
        return list;
    }();
    return filters;
}

// Keep child-process diagnostics and paths away from the viewer. The worker
// exposes a handful of bounded, domain-specific reasons in its reply.
QString compareError(const QString &error)
{
    if (error == QStringLiteral("操作超时"))
        return QStringLiteral("文字比较超时。请尝试更短的本地文档。");
    static const QStringList allowed{QStringLiteral("文字比较"), QStringLiteral("只支持"),
        QStringLiteral("请选择"), QStringLiteral("文本编码"), QStringLiteral("无法解码"),
        QStringLiteral("源文档"), QStringLiteral("文档已变化"), QStringLiteral("两份文档"),
        QStringLiteral("左侧文件"), QStringLiteral("右侧文件"), QStringLiteral("文件在比较期间"), QStringLiteral("文本比较请求")};
    static const QRegularExpression diagnosticBreaks(R"([/\\\x00-\x1f\x7f\x{202a}-\x{202e}\x{2066}-\x{2069}])");
    if (error.size() <= 160 && !error.contains(diagnosticBreaks))
        for (const auto &prefix : allowed)
            if (error.startsWith(prefix)) return error;
    return QStringLiteral("无法比较这两份文档。请核对文件格式、编码和大小后重试。");
}

bool boundedComparison(const QJsonObject &result)
{
    if (result.value("kind").toString() != "raw-text-lines" || result.value("schemaVersion").toInt() != 1 ||
        !result.value("rows").isArray() || !result.value("limited").isBool() ||
        !result.value("sameNormalizedText").isBool() || !result.value("sameDecodedText").isBool() ||
        !result.value("left").isObject() || !result.value("right").isObject())
        return false;
    const auto rows = result.value("rows").toArray();
    if (rows.size() > 600 || result.value("totalHunks").toInt(-1) < 0)
        return false;
    const auto countInRange = [](const QJsonObject &item, const char *key, int limit) {
        const int value = item.value(key).toInt(-1);
        return value >= 0 && value <= limit;
    };
    if (!countInRange(result, "added", 4000) || !countInRange(result, "removed", 4000) ||
        !countInRange(result, "omittedRows", 16000))
        return false;
    for (const auto &side : {"left", "right"}) {
        const auto item = result.value(side).toObject();
        if (!countInRange(item, "lineCount", 4000) || !item.value("finalNewline").isBool() ||
            !item.value("newlineCounts").isObject() || item.value("encodingLabel").toString().size() > 48)
            return false;
    }
    for (const auto &entry : rows) {
        const auto row = entry.toObject();
        const auto kind = row.value("kind").toString();
        const auto text = row.value("text");
        if ((kind != "equal" && kind != "insert" && kind != "delete" && kind != "gap") ||
            !countInRange(row, "newLine", 4000) || !countInRange(row, "oldLine", 4000) ||
            !text.isString() || text.toString().size() > 1024 || !row.value("clipped").isBool())
            return false;
    }
    return true;
}
}

DocumentViewerService::DocumentViewerService(InspectionRunner::ConfigureProcess configure)
    : m_runner(configure), m_searchRunner(configure), m_compareRunner(std::move(configure))
{
    connect(&m_runner, &InspectionRunner::busyChanged, this, &DocumentViewerService::busyChanged);
    connect(&m_runner, &InspectionRunner::finished, this,
            [this](const QString &, const QJsonObject &request, const QJsonValue &result, const QString &error) {
        // Echo the initiating path rather than the reader's canonical spelling;
        // a Windows short name or drive-letter case can change in the reply.
        const auto path = request.value("path").toString();
        if (!error.isEmpty()) {
            emit ready({}, error, path);
            return;
        }
        const auto doc = result.toObject();
        const auto kind = doc.value("kind").toString();
        const bool valid = kind == "pdf" ||
                           ((kind == "text" || kind == "table") && !doc.value("sections").toArray().isEmpty());
        if (!valid || doc.value("path").toString().isEmpty() || doc.value("name").toString().isEmpty()) {
            emit ready({}, QStringLiteral("预览数据不完整，请检查桌面端和工作引擎是否配套。"), path);
            return;
        }
        emit ready(doc.toVariantMap(), {}, path);
    });
    connect(&m_searchRunner, &InspectionRunner::busyChanged, this, &DocumentViewerService::searchBusyChanged);
    connect(&m_searchRunner, &InspectionRunner::finished, this,
            [this](const QString &, const QJsonObject &request, const QJsonValue &result, const QString &error) {
        const auto id = std::exchange(m_searchRequestId, 0u);
        if (!id)
            return;
        if (!error.isEmpty()) {
            // Search diagnostics must not accidentally display paths or snippets.
            emit searchReady({}, error == QStringLiteral("操作超时")
                ? QStringLiteral("跨文档查找超时，请减少打开的文档后重试。")
                : QStringLiteral("跨文档查找失败，请重新查找或逐份打开。"), id);
            return;
        }
        const auto resultObject = result.toObject();
        if (resultObject.value("query") != request.value("query") ||
                !m_searchReport.capture(id, request.value("paths").toArray(), resultObject)) {
            emit searchReady({}, QStringLiteral("查找结果不完整，请检查桌面端和工作引擎是否配套。"), id);
            return;
        }
        emit searchReady(resultObject.toVariantMap(), {}, id);
    });
    connect(&m_compareRunner, &InspectionRunner::busyChanged, this, &DocumentViewerService::textCompareBusyChanged);
    connect(&m_compareRunner, &InspectionRunner::finished, this,
            [this](const QString &, const QJsonObject &, const QJsonValue &result, const QString &error) {
        const auto id = std::exchange(m_compareRequestId, 0u);
        if (!id)
            return;
        if (!error.isEmpty()) {
            emit compareReady({}, compareError(error), id);
            return;
        }
        const auto value = result.toObject();
        if (!boundedComparison(value)) {
            emit compareReady({}, QStringLiteral("比较数据不完整，请检查桌面端和工作引擎是否配套。"), id);
            return;
        }
        emit compareReady(value.toVariantMap(), {}, id);
    });
}

QStringList DocumentViewerService::extensions() const
{
    QStringList result;
    const auto &registry = formats();
    for (auto group = registry.constBegin(); group != registry.constEnd(); ++group) {
        const auto values = group.value().toObject().value("extensions").toArray();
        for (const auto &value : values) result.append(value.toString());
    }
    return result;
}

QStringList DocumentViewerService::formatFilters() const
{
    QStringList result;
    for (const auto &suffix : extensions()) result.append("*" + suffix);
    const auto &registry = formats();
    for (auto group = registry.constBegin(); group != registry.constEnd(); ++group) {
        const auto values = group.value().toObject().value("filenames").toArray();
        for (const auto &value : values) result.append(value.toString());
    }
    return result;
}

QVariantList DocumentViewerService::formatGroups() const
{
    QVariantList result;
    const auto &registry = formats();
    for (auto group = registry.constBegin(); group != registry.constEnd(); ++group)
        result.append(group.value().toObject().toVariantMap());
    return result;
}

void DocumentViewerService::clear()
{
    if (!busy()) return;
    m_runner.stop(); // Invalidates the previous request before terminating it.
    emit busyChanged();
}

void DocumentViewerService::open(const QString &path)
{
    openView(path, {});
}

void DocumentViewerService::openView(const QString &path, const QVariantMap &options)
{
    clear();
    QJsonObject request{{"path", path}};
    for (const auto &name : {"mode", "offset", "encoding", "revision", "query", "direction", "match_token"}) {
        if (const auto value = options.constFind(name); value != options.constEnd())
            request.insert(name, QJsonValue::fromVariant(value.value()));
    }
    m_runner.start("document-viewer", 20000, request);
}

void DocumentViewerService::searchCollection(const QStringList &paths, const QString &query, quint32 requestId)
{
    cancelCollectionSearch();
    if (!requestId || paths.isEmpty() || paths.size() > 32 || query.trimmed().isEmpty() || query.size() > 512) {
        emit searchReady({}, QStringLiteral("请选择 1–32 份已打开的文档，并填写有效的查找词。"), requestId);
        return;
    }
    m_searchRequestId = requestId;
    m_searchRunner.start("document-collection-search", 20000,
        QJsonObject{{"paths", QJsonArray::fromStringList(paths)}, {"query", query}});
}

void DocumentViewerService::cancelCollectionSearch()
{
    m_searchRequestId = 0;
    m_searchReport.clear();
    if (!searchBusy())
        return;
    m_searchRunner.stop();
    emit searchBusyChanged();
}

QString DocumentViewerService::searchReport(quint32 requestId, const QVariantList &indices, bool names, bool excerpts) const
{
    return m_searchReport.preview(requestId, indices, names, excerpts);
}

QString DocumentViewerService::saveSearchReport(quint32 requestId, const QVariantList &indices, bool names, bool excerpts,
                                                 const QString &reviewedText, const QUrl &destination) const
{
    return m_searchReport.save(requestId, indices, names, excerpts, reviewedText, destination);
}

bool DocumentViewerService::textCompareEligible(const QString &path) const
{
    // This is only a picker hint. The worker reopens both exact sources
    // independently and checks their actual locality, format and versions.
    return !path.isEmpty() && path.size() <= 32767 && !path.contains(QChar{}) &&
        QDir::isAbsolutePath(path) && !QDir::fromNativeSeparators(path).startsWith("//") &&
        DocumentFormatMatch::knownName(QFileInfo(path).fileName(), textComparisonFilters());
}

void DocumentViewerService::compareText(const QString &first, const QString &second, quint32 requestId)
{
    cancelTextCompare();
    if (!requestId || first == second || !textCompareEligible(first) || !textCompareEligible(second)) {
        emit compareReady({}, QStringLiteral("请选择两份不同的已打开本地源文档。"), requestId);
        return;
    }
    m_compareRequestId = requestId;
    m_compareRunner.start("document-text-compare", 15000, {{"paths", QJsonArray{first, second}}});
}

void DocumentViewerService::cancelTextCompare()
{
    m_compareRequestId = 0;
    if (!textCompareBusy())
        return;
    m_compareRunner.stop();
    emit textCompareBusyChanged();
}
