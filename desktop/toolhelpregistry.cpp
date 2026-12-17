#include "toolhelpregistry.h"

#include <QCoreApplication>
#include <QDir>
#include <QFile>
#include <QHash>
#include <QJsonDocument>
#include <QJsonObject>
#include <QStringList>

namespace {
class HelpLabels {
    Q_DECLARE_TR_FUNCTIONS(HelpLabels)
};

using Locales = QHash<QString, QVariantMap>;
const QString defaultLocale = QStringLiteral("zh-cn");

const Locales &content()
{
    static const auto locales = [] {
        Locales result;
        const QDir root(":/help");
        for (const auto &name : root.entryList(QDir::Dirs | QDir::NoDotAndDotDot)) {
            QVariantMap bundle;
            const QDir folder(root.filePath(name));
            for (const auto &fileName : folder.entryList({"*.json"}, QDir::Files)) {
                QFile file(folder.filePath(fileName));
                if (!file.open(QIODevice::ReadOnly) || file.size() > 1024 * 1024)
                    continue;
                const auto document = QJsonDocument::fromJson(file.readAll()).object();
                for (const auto &section : {"tools", "pages"}) {
                    const auto entries = document.value(section).toObject();
                    for (auto it = entries.constBegin(); it != entries.constEnd(); ++it) {
                        if (!bundle.contains(it.key()) && it.value().isObject())
                            bundle.insert(it.key(), it.value().toObject().toVariantMap());
                    }
                }
            }
            result.insert(name.toLower(), bundle);
        }
        return result;
    }();
    return locales;
}

QStringList languageFallbacks(const QString &locale)
{
    const auto wanted = QString(locale).replace('_', '-').toLower();
    QStringList tags{wanted, wanted.section('-', 0, 0), defaultLocale};
    tags.removeAll(QString{});
    tags.removeDuplicates();
    return tags;
}

QStringList dotted(const QStringList &suffixes)
{
    QStringList items;
    for (const auto &suffix : suffixes)
        if (!suffix.isEmpty()) items.append("." + suffix.toLower());
    return items;
}

QString showDefault(const QString &kind, const QVariant &value)
{
    const auto text = value.toString();
    if (kind != "bool")
        return text;
    if (text == "true" || text == "1") return HelpLabels::tr("开启");
    if (text == "false" || text == "0") return HelpLabels::tr("关闭");
    return text;
}
}

namespace ToolHelpRegistry {
QVariantMap entry(const QString &id, const QString &locale)
{
    if (id.isEmpty()) return {};
    const auto &bundles = content();
    for (const auto &tag : languageFallbacks(locale)) {
        const auto bundle = bundles.constFind(tag);
        if (bundle != bundles.cend()) {
            const auto found = bundle.value().constFind(id);
            if (found != bundle.value().cend())
                return found.value().toMap();
        }
    }
    return {};
}

QVariantMap entries(const QString &locale)
{
    QVariantMap result;
    const auto &bundles = content();
    for (const auto &tag : languageFallbacks(locale)) {
        const auto bundle = bundles.constFind(tag);
        if (bundle == bundles.cend()) continue;
        for (auto it = bundle.value().cbegin(); it != bundle.value().cend(); ++it)
            if (!result.contains(it.key()))
                result.insert(it.key(), it.value());
    }
    return result;
}

QString inputDetails(const QVariantMap &tool, const QVariantMap &guide)
{
    QStringList lines;
    const auto curated = guide.value("formats").toString().trimmed();
    if (!curated.isEmpty()) lines.append(curated);
    if (tool.isEmpty()) return lines.join("\n");
    const auto contract = tool.value("input_contract").toMap();
    const auto kind = contract.value("kind").toString();
    if (contract.value("one_file_one_folder").toBool()) {
        lines.append(HelpLabels::tr("需要一个目录和一个核验文件；两者顺序不限。"));
    } else if (kind == "folder") {
        lines.append(HelpLabels::tr("输入类型：文件夹。"));
    } else if (kind == "file") {
        lines.append(HelpLabels::tr("输入类型：文件。"));
    } else if (kind == "either") {
        lines.append(HelpLabels::tr("可选文件或目录，具体取决于功能和模式。"));
    } else if (kind == "none") {
        lines.append(HelpLabels::tr("无需导入文件，按界面填写内容。"));
    }
    const auto suffixes = dotted(contract.value("suffixes").toStringList());
    if (!suffixes.isEmpty()) {
        const bool strict = contract.value("strict").toBool();
        lines.append((strict ? HelpLabels::tr("输入后缀：%1。") :
                               HelpLabels::tr("常见输入后缀：%1。以实际内容校验为准。"))
                    .arg(suffixes.join("、")));
    } else if (curated.isEmpty() && kind != "folder" && kind != "none") {
        const auto flow = dotted(tool.value("flow_accepts").toStringList());
        if (!flow.isEmpty())
            lines.append(HelpLabels::tr("工作流格式提示：%1。实际读取还需校验文件内容与引擎。").arg(flow.join("、")));
    }
    if (kind != "none" && tool.contains("minimum") && !contract.value("one_file_one_folder").toBool()) {
        const int min = tool.value("minimum").toInt();
        const int max = tool.value("maximum").toInt();
        if (min == max && max > 0)
            lines.append(HelpLabels::tr("输入数量：%1 项。").arg(min));
        else if (max > 0)
            lines.append(HelpLabels::tr("输入数量：%1–%2 项。").arg(min).arg(max));
        else if (min > 0)
            lines.append(HelpLabels::tr("至少输入 %1 项。实际处理仍受格式和资源上限约束。").arg(min));
    }
    const auto dependencies = tool.value("engines").toStringList();
    if (!dependencies.isEmpty())
        lines.append(HelpLabels::tr("需要本机组件：%1。").arg(dependencies.join("、")));
    const auto missing = tool.value("missing_engines").toStringList();
    if (!missing.isEmpty())
        lines.append(HelpLabels::tr("当前缺少：%1。仍可阅读说明。").arg(missing.join("、")));
    if (lines.isEmpty())
        lines.append(HelpLabels::tr("没有固定后缀清单。请按步骤选取与当前操作匹配的本机文件，再检查兼容性提示。"));
    return lines.join("\n");
}

QString parameterTip(const QVariantMap &guide, const QString &key)
{
    if (key.isEmpty()) return {};
    return guide.value("tips").toMap().value(key).toString();
}

QVariantList parameterDetails(const QVariantMap &tool, const QVariantMap &guide)
{
    if (tool.isEmpty()) return guide.value("params").toList();
    QVariantList result;
    for (const auto &field : tool.value("params").toList()) {
        const auto spec = field.toMap();
        const auto kind = spec.value("kind").toString();
        const auto key = spec.value("key").toString();
        if (kind == "internal" || key.isEmpty())
            continue;
        QStringList details;
        if (kind == "choice") {
            const auto options = spec.value("choices").toStringList();
            if (!options.isEmpty())
                details.append(HelpLabels::tr("可选：%1。").arg(options.join("、")));
        } else if (kind == "number") {
            details.append(HelpLabels::tr("填写数值，以字段标注的单位和范围为准。"));
        } else if (kind == "bool") {
            details.append(HelpLabels::tr("可开启或关闭。"));
        } else if (kind == "password") {
            details.append(HelpLabels::tr("仅为当前文件填写所需密码，不要把密码写入说明或提交给别人。"));
        } else {
            details.append(HelpLabels::tr("按字段提示填写文本。"));
        }
        if (kind != "password" && spec.contains("default")) {
            const auto initial = showDefault(kind, spec.value("default"));
            if (!initial.isEmpty())
                details.append(HelpLabels::tr("初始值：%1。").arg(initial));
        }
        const auto help = parameterTip(guide, key);
        const auto tip = help.isEmpty() ? details.join(" ") : help;
        if (!help.isEmpty()) details.prepend(help);
        result.append(QVariantMap{{"key", key}, {"label", spec.value("label")},
                                  {"kind", kind}, {"detail", details.join(" ")}, {"tip", tip}});
    }
    return result;
}
}
