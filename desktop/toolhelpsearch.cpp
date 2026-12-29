#include "toolhelpsearch.h"

#include "toolhelpregistry.h"

#include <QCoreApplication>
#include <QHash>
#include <QStringList>
#include <algorithm>
#include <utility>

namespace {
class SearchLabels {
    Q_DECLARE_TR_FUNCTIONS(SearchLabels)
};

struct PageLabel {
    const char *id;
    const char *title;
    const char *group;
};

// Page IDs are read from the same resources as tool guides. Only actual
// screen titles and their human categorization need metadata here; never
// infer a page's title from its prose, nor mirror the tool catalog.
constexpr PageLabel pageLabels[] = {
    {"page.home", "工作台", "导航与常用"},
    {"page.feidu", "局域网互传 · 飞渡", "专业工作台"},
    {"page.lueying", "截图与录屏 · 掠影", "专业工作台"},
    {"page.zhaixing", "网页采集 · 摘星", "专业工作台"},
    {"page.network", "拾光 · 视频采集（网络媒体）", "专业工作台"},
    {"page.catalog", "文件工作台 · 全部工具", "导航与常用"},
    {"page.favorites", "编辑常用工具", "导航与常用"},
    {"page.presets", "常用预设", "导航与常用"},
    {"page.commandPalette", "命令面板", "导航与常用"},
    {"page.automation", "自动化", "自动化"},
    {"page.flowEditor", "文件自动化工作流", "自动化"},
    {"page.flowRules", "自动触发规则", "自动化"},
    {"page.flowPreview", "运行前预演", "自动化"},
    {"page.history", "历史记录", "任务与结果"},
    {"page.results", "任务结果", "任务与结果"},
    {"page.comparison", "对比两批任务结果", "任务与结果"},
    {"page.draft", "再做一份", "任务与结果"},
    {"page.executionLog", "执行记录", "任务与结果"},
    {"page.applicationLog", "预览脱敏应用日志", "任务与结果"},
    {"page.singleTaskLog", "本任务排障 · 脱敏预览", "任务与结果"},
    {"page.taskDiagnostics", "预览脱敏任务诊断", "任务与结果"},
    {"page.settings", "设置", "设置与组件"},
    {"page.engines", "引擎设置", "设置与组件"},
    {"page.update", "版本更新", "设置与组件"},
    {"page.extension", "本地插件", "设置与组件"},
    {"page.nativeExtension", "签名插件", "设置与组件"},
    {"page.projects", "本地项目管理", "项目与资料库"},
    {"page.library", "本地资料库", "项目与资料库"},
    {"page.studyArchive", "学习资料归档", "项目与资料库"},
    {"page.studyReview", "核对复习清单 · 逐条复习", "项目与资料库"},
    {"page.libraryReference", "检查资料库引用", "项目与资料库"},
    {"page.image", "图片工作台", "专业工作台"},
    {"page.video", "视频工作台", "专业工作台"},
    {"page.audio", "音频与字幕", "专业工作台"},
    {"page.viewer", "万能文档查看器", "专业工作台"},
    {"page.reader", "PDF 阅读与批注", "专业工作台"},
    {"page.pages", "PDF 页面工作台", "专业工作台"},
    {"page.pdf", "PDF 转换与 OCR", "专业工作台"},
    {"page.documents", "文档工作台", "专业工作台"},
    {"page.data", "数据与开发者工具", "专业工作台"},
    {"page.files", "文件与归档", "专业工作台"},
    {"page.privacy", "隐私工具", "专业工作台"},
};

const PageLabel *pageLabel(const QString &id)
{
    for (const auto &label : pageLabels)
        if (id == QLatin1StringView(label.id))
            return &label;
    return nullptr;
}

QString normalized(const QString &value)
{
    // NFKC makes pasted full-width Latin forms or Unicode spaces usable.
    // No regex or command interpretation: all comparisons are literal.
    return value.normalized(QString::NormalizationForm_KC).toCaseFolded().simplified();
}

QString field(const QString &value)
{
    constexpr qsizetype maxFieldLength = 4096;
    return normalized(value.left(maxFieldLength)).left(maxFieldLength);
}

QStringList strings(const QVariant &value)
{
    auto list = value.toStringList();
    list.removeAll(QString{});
    return list;
}

QString parameterTerms(const QVariantMap &guide, const QVariantMap &tool)
{
    QStringList result;
    const auto tips = guide.value("tips").toMap();
    for (auto it = tips.cbegin(); it != tips.cend(); ++it)
        result << it.key() << it.value().toString();
    for (const auto &value : guide.value("params").toList()) {
        const auto param = value.toMap();
        result << param.value("label").toString() << param.value("detail").toString();
    }
    for (const auto &value : tool.value("params").toList()) {
        const auto param = value.toMap();
        if (param.value("kind").toString() == "internal") continue;
        result << param.value("key").toString() << param.value("label").toString()
               << strings(param.value("choices"));
    }
    // Do not index parameter defaults at all, particularly password fields.
    return field(result.join(' '));
}

QString formatTerms(const QVariantMap &guide, const QVariantMap &tool)
{
    QStringList result{guide.value("formats").toString()};
    const auto suffixes = strings(tool.value("input_contract").toMap().value("suffixes"));
    for (const auto &suffix : suffixes)
        result << (suffix.startsWith('.') ? suffix : "." + suffix);
    result << strings(tool.value("flow_accepts")) << tool.value("flow_produces").toString();
    return field(result.join(' '));
}
}

int ToolHelpSearch::Topic::score(const QString &token) const
{
    if (id == token) return 300;
    if (title == token) return 270;
    if (title.startsWith(token)) return 190;
    if (title.contains(token)) return 165;
    if (id.startsWith(token)) return 155;
    if (id.contains(token)) return 130;
    if (summary.contains(token)) return 100;
    if (group.contains(token)) return 75;
    if (parameters.contains(token)) return 70;
    if (formats.contains(token)) return 66;
    if (steps.contains(token)) return 38;
    if (scenarios.contains(token)) return 32;
    if (notes.contains(token)) return 20;
    return 0;
}

void ToolHelpSearch::rebuild(const QVariantList &liveTools, const QString &locale)
{
    const auto guides = ToolHelpRegistry::entries(locale);
    QHash<QString, QVariantMap> current;
    for (const auto &item : liveTools) {
        const auto tool = item.toMap();
        const auto id = tool.value("id").toString();
        if (guides.contains(id) && !id.startsWith("page.") && !current.contains(id))
            current.insert(id, tool);
    }
    QList<Topic> topics;
    topics.reserve(guides.size());
    for (auto it = guides.cbegin(); it != guides.cend(); ++it) {
        const auto &id = it.key();
        const auto guide = it.value().toMap();
        const auto summary = guide.value("summary").toString();
        if (summary.isEmpty()) continue;

        const auto tool = current.value(id);
        const bool isPage = id.startsWith("page.");
        QString title = tool.value("label").toString();
        QString group = tool.value("category").toString();
        if (isPage) {
            if (const auto *label = pageLabel(id)) {
                title = SearchLabels::tr(label->title);
                group = SearchLabels::tr(label->group);
            }
        }
        if (title.isEmpty()) title = id;
        if (group.isEmpty()) group = isPage ? SearchLabels::tr("页面") : SearchLabels::tr("工具");

        const auto probe = tool.value("missing_engines");
        const auto missing = strings(probe);
        const bool checked = probe.typeId() == QMetaType::QVariantList || probe.typeId() == QMetaType::QStringList;
        QString availability = "unknown";
        if (isPage) availability = "guide";
        else if (checked) availability = missing.isEmpty() ? "available" : "missing";
        QVariantMap row{{"id", id}, {"title", title}, {"group", group},
                        {"kind", isPage ? "page" : "tool"}, {"summary", summary},
                        {"availability", availability}, {"action", !tool.isEmpty()}};
        if (!tool.isEmpty()) {
            row.insert("tool", QVariantMap{{"id", id}});
            row.insert("missingEngines", missing);
        }
        topics.append(Topic{
            std::move(row), field(id), field(title), field(group), field(summary),
            formatTerms(guide, tool), parameterTerms(guide, tool),
            field(strings(guide.value("steps")).join(' ')),
            field(strings(guide.value("scenarios")).join(' ')),
            field((strings(guide.value("limits")) + strings(guide.value("cautions"))).join(' '))
        });
    }
    m_topics = std::move(topics);
}

QVariantList ToolHelpSearch::topics(const QString &query, const QString &kind, const QString &group, int limit) const
{
    if (limit <= 0 || query.size() > maximumQueryLength ||
        (!kind.isEmpty() && kind != "tool" && kind != "page"))
        return {};
    const auto needle = normalized(query);
    if (needle.size() > maximumQueryLength)
        return {};
    const auto tokens = needle.split(' ', Qt::SkipEmptyParts);
    if (tokens.size() > maximumTokens)
        return {};
    limit = std::min(limit, maximumResults);
    struct Hit { const Topic *topic; int score; };
    QList<Hit> hits;
    for (const auto &topic : m_topics) {
        if ((!kind.isEmpty() && topic.row.value("kind").toString() != kind) ||
            (!group.isEmpty() && topic.row.value("group").toString() != group))
            continue;
        int score = 0;
        bool matched = true;
        for (const auto &token : tokens) {
            const int part = topic.score(token);
            if (!part) {
                matched = false;
                break;
            }
            score += part;
        }
        if (!matched) continue;
        if (topic.id == needle) score += 10000;
        else if (topic.title == needle) score += 5000;
        hits.append(Hit{&topic, score});
    }
    // Stable ties in the registry's sorted-ID order, independent of catalog order.
    if (!tokens.isEmpty())
        std::stable_sort(hits.begin(), hits.end(), [](const Hit &a, const Hit &b) { return a.score > b.score; });
    QVariantList result;
    const auto count = std::min<qsizetype>(hits.size(), limit);
    result.reserve(count);
    for (qsizetype i = 0; i < count; ++i)
        result.append(hits.at(i).topic->row);
    return result;
}
