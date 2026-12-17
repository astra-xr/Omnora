#include "toolhelpregistry.h"
#include "toolhelpsearch.h"

#include <QCoreApplication>
#include <QDebug>
#include <QElapsedTimer>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QSet>

namespace {
bool require(bool condition, const char *message)
{
    if (!condition) qCritical().noquote() << message;
    return condition;
}

QString firstId(const QVariantList &rows)
{
    return rows.isEmpty() ? QString{} : rows.first().toMap().value("id").toString();
}

QVariantMap find(const QVariantList &rows, const QString &id)
{
    for (const auto &value : rows)
        if (const auto row = value.toMap(); row.value("id").toString() == id)
            return row;
    return {};
}
}

int main(int argc, char **argv)
{
    const QCoreApplication app(argc, argv);
    ToolHelpSearch index;
    index.rebuild({}, "en-US");
    const auto guides = ToolHelpRegistry::entries("zh_CN");
    const auto pages = index.topics({}, "page", {}, 256);
    const auto tools = index.topics({}, "tool", {}, 256);
    if (!require(guides.size() == tools.size() + pages.size() &&
                 tools.size() >= 184 && pages.size() >= 38 && guides.contains("data.csv_join") &&
                 guides.contains("data.csv_unpivot") && guides.contains("pdf.booklet") &&
                 guides.contains("data.csv_group") && guides.contains("pdf.split_spread") &&
                 guides.contains("text.normalize_newlines") && guides.contains("doc.split_markdown") &&
                 guides.contains("doc.join_markdown"), "Missing help entries") ||
        !require(guides == ToolHelpRegistry::entries("en-US"), "Locale fallback differs for index and guide") ||
        !require(index.topics({}, {}, {}, 10000).size() == guides.size(), "Clamped full browse lost rows"))
        return 1;
    QSet<QString> ids;
    for (const auto &value : pages + tools) {
        const auto row = value.toMap();
        const auto id = row.value("id").toString();
        const bool page = row.value("kind").toString() == "page";
        if (!require(!ids.contains(id) && guides.contains(id), "Duplicate or undocumented result") ||
            !require(row.value("summary") == ToolHelpRegistry::entry(id, "zh-CN").value("summary"),
                     "Index and guide disagree") ||
            !require(row.value("availability").toString() == (page ? "guide" : "unknown") &&
                     !row.value("action").toBool() && !row.contains("tool"), "Unavailable catalog enabled navigation") ||
            !require(!row.value("group").toString().isEmpty() &&
                     (page ? row.value("title").toString() != id : row.value("title").toString() == id),
                     "Missing or invented startup title"))
            return 2;
        ids.insert(id);
    }

    // Real guide content and schema with a deliberate, test-only missing
    // dependency and one tool whose engine status was not checked.
    const QVariantMap rename{{"id", "file.rename"}, {"label", QStringLiteral("批量重命名（复制）")},
                             {"category", QStringLiteral("文件")}, {"missing_engines", QVariantList{}}};
    const QVariantMap redact{{"id", "privacy.xlsx_text"}, {"label", QStringLiteral("XLSX 单表正文脱敏")},
                             {"category", QStringLiteral("隐私")}, {"engines", QStringList{"openpyxl"}},
                             {"missing_engines", QVariantList{"openpyxl"}},
                             {"private_note", "/fixture-private-data/search-canary-name"}};
    const QVariantMap encrypt{{"id", "pdf.encrypt"}, {"label", QStringLiteral("PDF 加密")}, {"category", "PDF"},
                              {"params", QVariantList{QVariantMap{{"key", "password"}, {"kind", "password"},
                                                                  {"label", QStringLiteral("打开密码")},
                                                                  {"default", "factory-secret-never-index"}}}}};
    index.rebuild({rename, redact, encrypt}, "zh-CN");
    const auto renameRow = find(index.topics("file.rename", "tool", {}, 20), "file.rename");
    const auto redactRow = find(index.topics("privacy.xlsx_text", "tool", {}, 20), "privacy.xlsx_text");
    const auto encryptRow = find(index.topics("pdf.encrypt", {}, {}, 20), "pdf.encrypt");
    if (!require(renameRow.value("availability") == "available" &&
                 renameRow.value("tool").toMap() == QVariantMap{{"id", "file.rename"}},
                 "Live tool metadata is incorrect") ||
        !require(redactRow.value("availability") == "missing" && redactRow.value("action").toBool() &&
                 redactRow.value("missingEngines").toStringList() == QStringList{"openpyxl"},
                 "Missing engine should not block reading its guide") ||
        !require(encryptRow.value("availability") == "unknown", "Unchecked tool incorrectly marked available"))
        return 3;

    constexpr auto limit = ToolHelpSearch::maximumResults;
    if (!require(firstId(index.topics("  ＰＤＦ．ＥＮＣＲＹＰＴ  ", {}, {}, 1)) == "pdf.encrypt",
                 "Exact ID / NFKC / case-fold ranking failed") ||
        !require(firstId(index.topics(QStringLiteral("批量重命名(复制)"), {}, {}, 1)) == "file.rename",
                 "Exact full title should rank before details") ||
        !require(!find(index.topics(QStringLiteral("单表　样例坐标  32 MiB"), "tool", {}, limit),
                       "privacy.xlsx_text").isEmpty(), "AND tokens did not span the title and guide fields") ||
        !require(!find(index.topics(QStringLiteral("保留 空目录 SHA-256"), "tool", {}, limit),
                       "file.zip_handoff").isEmpty(), "Chinese partial tokens did not match real bundled content") ||
        !require(!find(index.topics(QStringLiteral("Markdown 围栏 拆分"), "tool", {}, limit),
                       "doc.split_markdown").isEmpty(), "Markdown heading split help was not searchable") ||
        !require(!find(index.topics(QStringLiteral("Markdown 合并 编号"), "tool", {}, limit),
                       "doc.join_markdown").isEmpty(), "Markdown join help was not searchable") ||
        !require(index.topics(QStringLiteral("脱敏 不存在的查询"), {}, {}, limit).isEmpty(), "Search was not AND") ||
        !require(index.topics("factory-secret-never-index", {}, {}, limit).isEmpty() &&
                 index.topics("search-canary-name", {}, {}, limit).isEmpty() &&
                 index.topics(".*[a-z].*", {}, {}, limit).isEmpty(), "Search matched private or interpreted input"))
        return 4;

    if (!require(firstId(index.topics(QStringLiteral("万能文档"), "page", QStringLiteral("专业工作台"), 1)) == "page.viewer",
                 "Page title and category filter did not match") ||
        !require(index.topics("pdf.encrypt", "page", {}, limit).isEmpty() &&
                 index.topics("privacy.xlsx_text", "tool", QStringLiteral("文件"), limit).isEmpty(),
                 "Tool and group filters leaked") ||
        !require(index.topics({}, "invalid", {}, limit).isEmpty() &&
                 index.topics({}, {}, {}, 0).isEmpty() && index.topics({}, {}, {}, -1).isEmpty() &&
                 index.topics(QString(121, 'a'), {}, {}, limit).isEmpty() &&
                 index.topics(QStringLiteral("a b c d e f g h i j k l m"), {}, {}, limit).isEmpty(),
                 "Invalid search options exceeded bounds"))
        return 5;

    auto repaired = redact;
    repaired["missing_engines"] = QVariantList{};
    index.rebuild({encrypt, repaired, rename}, "zh-CN");
    const auto refreshed = find(index.topics("privacy.xlsx_text", {}, {}, 10), "privacy.xlsx_text");
    if (!require(refreshed.value("availability") == "available" &&
                 refreshed.value("missingEngines").toStringList().isEmpty(), "Stale availability after catalog reload"))
        return 5;

    // Optional integration input: actual formabox catalog JSON with engine
    // availability. The index itself never starts a worker or reads inputs.
    if (app.arguments().size() > 1) {
        QFile file(app.arguments().at(1));
        if (!require(file.open(QIODevice::ReadOnly), "Unable to read the runtime catalog fixture"))
            return 6;
        const auto catalog = QJsonDocument::fromJson(file.readAll()).array().toVariantList();
        index.rebuild(catalog, "zh-CN");
        const auto rows = index.topics({}, "tool", {}, limit);
        if (!require(catalog.size() == rows.size() && rows.size() == tools.size(), "Runtime catalog coverage incorrect"))
            return 7;
        for (const auto &value : catalog) {
            const auto spec = value.toMap();
            const auto row = find(rows, spec.value("id").toString());
            const auto missing = spec.value("missing_engines").toStringList();
            if (!require(row.value("title") == spec.value("label") && row.value("group") == spec.value("category") &&
                         row.value("tool").toMap() == QVariantMap{{"id", spec.value("id")}} &&
                         row.value("action").toBool() &&
                         row.value("availability").toString() == (missing.isEmpty() ? "available" : "missing"),
                         "Live title / category / availability differs from runtime catalog"))
                return 8;
        }
    }

    const QStringList queries{QStringLiteral("目录 内容"), QStringLiteral("SHA-256"), QStringLiteral("压缩 PDF"),
                              QStringLiteral("元数据 公开"), QStringLiteral("编码 BOM")};
    QElapsedTimer timer;
    timer.start();
    qsizetype observed = 0;
    for (int i = 0; i < 500; ++i)
        observed += index.topics(queries.at(i % queries.size()), {}, {}, limit).size();
    qInfo() << "Indexed help coverage:" << tools.size() << "tools and" << pages.size()
            << "pages; 500 searches took" << timer.elapsed() << "ms; result rows visited:" << observed;
    return require(observed > 0 && timer.elapsed() < 10000, "Help search regression budget exceeded") ? 0 : 9;
}
