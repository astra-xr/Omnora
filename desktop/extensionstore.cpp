#include "extensionstore.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QLockFile>
#include <QRegularExpression>
#include <QSaveFile>
#include <QSet>

namespace {
constexpr qint64 MaxManifestBytes = 64 * 1024;
constexpr qint64 MaxStoreBytes = 2 * 1024 * 1024;
constexpr int MaxExtensions = 32;
constexpr auto StoreName = "extensions.json";

bool displayText(const QJsonValue &value, qsizetype limit)
{
    const auto text = value.toString();
    static const QRegularExpression invisible("[\\p{Cc}\\p{Cf}]");
    return !text.trimmed().isEmpty() && text.size() <= limit && !text.contains(invisible);
}

bool ordinaryFile(const QFileInfo &file)
{
    if (!file.isAbsolute() || !file.isFile() || file.isSymLink() || file.isJunction())
        return false;
#ifdef Q_OS_WIN
    constexpr auto compare = Qt::CaseInsensitive;
#else
    constexpr auto compare = Qt::CaseSensitive;
#endif
    return file.absoluteFilePath().compare(file.canonicalFilePath(), compare) == 0;
}

bool allowedParams(const QString &tool, const QJsonObject &params)
{
    if (tool == "text.stats" || tool == "file.identify") return params.isEmpty();
    if (tool == "file.hash") {
        const auto algorithm = params.value("algorithm").toString("sha256");
        return params.isEmpty() || (params.size() == 1 && params.value("algorithm").isString() &&
                                    (algorithm == "sha256" || algorithm == "sha512"));
    }
    if (tool == "text.clean") {
        for (auto it = params.begin(); it != params.end(); ++it)
            if ((it.key() != "dedup" && it.key() != "blank") || !it.value().isBool()) return false;
        return true;
    }
    return false;
}

QString validate(const QJsonObject &manifest)
{
    const auto keys = manifest.keys();
    const QSet<QString> fields(keys.begin(), keys.end());
    if (fields != QSet<QString>{"api", "id", "version", "name", "description", "author", "license", "permissions", "steps"})
        return QStringLiteral("插件清单字段无效");
    if (manifest.value("api") != QJsonValue(1))
        return QStringLiteral("插件 API 版本不兼容，需要 API 1");
    static const QRegularExpression idPattern("^[a-z][a-z0-9-]{0,23}(?:\\.[a-z][a-z0-9-]{0,23}){1,3}$");
    static const QRegularExpression versionPattern("^(0|[1-9][0-9]{0,3})(\\.(0|[1-9][0-9]{0,3})){2}$");
    if (!idPattern.match(manifest.value("id").toString()).hasMatch() ||
        !versionPattern.match(manifest.value("version").toString()).hasMatch() ||
        !displayText(manifest.value("name"), 60) || !displayText(manifest.value("description"), 240) ||
        !displayText(manifest.value("author"), 60) || !displayText(manifest.value("license"), 60))
        return QStringLiteral("插件编号、版本或显示信息格式无效");
    if (manifest.value("permissions") != QJsonArray{"input.read", "output.write"})
        return QStringLiteral("此版本只支持读取所选输入和在所选目录生成产物");
    const auto steps = manifest.value("steps").toArray();
    if (steps.isEmpty() || steps.size() > 8)
        return QStringLiteral("插件需要 1–8 个工作流步骤");
    for (const auto &entry : steps) {
        const auto step = entry.toObject();
        if (step.size() != 2 || !step.value("tool").isString() || !step.value("params").isObject() ||
            !allowedParams(step.value("tool").toString(), step.value("params").toObject()))
            return QStringLiteral("插件包含未开放的工具或无效的参数");
    }
    return {};
}

qsizetype position(const QJsonArray &entries, const QString &id)
{
    for (qsizetype i = 0; i < entries.size(); ++i)
        if (entries[i].toObject().value("manifest").toObject().value("id").toString() == id) return i;
    return -1;
}
}

ExtensionStore::ExtensionStore(const QString &directory) : m_directory(directory) {}

QString ExtensionStore::read(QJsonArray &entries) const
{
    if (m_directory.isEmpty()) return QStringLiteral("无法确定插件保存位置");
    QFile file(QDir(m_directory).filePath(StoreName));
    const QFileInfo info(file);
    if (!info.exists() && !info.isSymLink()) { entries = {}; return {}; }
    if (!ordinaryFile(info) || !file.open(QIODevice::ReadOnly) || file.size() > MaxStoreBytes)
        return QStringLiteral("无法读取插件目录文件");
    const auto root = QJsonDocument::fromJson(file.read(MaxStoreBytes + 1)).object();
    if (root.value("version") != QJsonValue(1) || !root.value("entries").isArray())
        return QStringLiteral("插件目录格式无效");
    entries = root.value("entries").toArray();
    QSet<QString> ids;
    if (entries.size() > MaxExtensions) return QStringLiteral("插件目录超过容量上限");
    for (const auto &entry : entries) {
        const auto row = entry.toObject();
        const auto manifest = row.value("manifest").toObject();
        if (!row.value("enabled").isBool() || !validate(manifest).isEmpty())
            return QStringLiteral("已安装插件的清单或状态无效");
        const auto id = manifest.value("id").toString();
        if (ids.contains(id)) return QStringLiteral("插件目录包含重复编号");
        ids.insert(id);
    }
    return {};
}

QString ExtensionStore::edit(const std::function<QString(QJsonArray &)> &change) const
{
    if (m_directory.isEmpty() || !QDir().mkpath(m_directory)) return QStringLiteral("无法创建插件保存目录");
    const auto path = QDir(m_directory).filePath(StoreName);
    const QFileInfo directory(m_directory);
    if (directory.isSymLink() || directory.isJunction() ||
        directory.absoluteFilePath() != directory.canonicalFilePath())
        return QStringLiteral("插件保存目录不可用");
    QLockFile lock(path + ".lock");
    if (!lock.tryLock(0)) return QStringLiteral("插件列表正在写入，请稍后重试");
    QJsonArray entries;
    if (const auto error = read(entries); !error.isEmpty()) return error;
    if (const auto error = change(entries); !error.isEmpty()) return error;
    QSaveFile file(path);
    const auto bytes = QJsonDocument(QJsonObject{{"version", 1}, {"entries", entries}}).toJson(QJsonDocument::Compact);
    if (bytes.size() > MaxStoreBytes || !file.open(QIODevice::WriteOnly) ||
        file.write(bytes) != bytes.size() || !file.commit()) return QStringLiteral("无法写入插件列表");
    return {};
}

QVariantMap ExtensionStore::view() const
{
    QJsonArray entries;
    if (const auto error = read(entries); !error.isEmpty()) return {{"error", error}};
    QVariantList plugins;
    for (const auto &entry : entries) {
        const auto row = entry.toObject();
        auto display = row.value("manifest").toObject().toVariantMap();
        display["enabled"] = row.value("enabled").toBool();
        plugins.append(display);
    }
    return {{"plugins", plugins}};
}

QString ExtensionStore::install(const QString &path) const
{
    QFile file(path);
    if (!path.endsWith(".omnora-plugin.json", Qt::CaseInsensitive) || !ordinaryFile(QFileInfo(path)) ||
        !file.open(QIODevice::ReadOnly) || file.size() > MaxManifestBytes)
        return QStringLiteral("请选择不超过 64 KiB 的本地 .omnora-plugin.json 文件");
    const auto source = file.read(MaxManifestBytes + 1);
    const auto manifest = QJsonDocument::fromJson(source).object();
    if (source.size() > MaxManifestBytes) return QStringLiteral("插件清单过大");
    if (const auto error = validate(manifest); !error.isEmpty()) return error;
    return edit([&](QJsonArray &entries) -> QString {
        if (position(entries, manifest.value("id").toString()) >= 0)
            return QStringLiteral("此编号的插件已安装");
        if (entries.size() == MaxExtensions) return QStringLiteral("最多安装 32 个插件");
        entries.append(QJsonObject{{"manifest", manifest}, {"enabled", false}});
        return {};
    });
}

QString ExtensionStore::setEnabled(const QString &id, bool enabled) const
{
    return edit([&](QJsonArray &entries) -> QString {
        const auto index = position(entries, id);
        if (index < 0) return QStringLiteral("插件已卸载");
        auto row = entries[index].toObject();
        row["enabled"] = enabled;
        entries[index] = row;
        return {};
    });
}

QString ExtensionStore::remove(const QString &id) const
{
    return edit([&](QJsonArray &entries) -> QString {
        const auto index = position(entries, id);
        if (index < 0) return QStringLiteral("插件已卸载");
        entries.removeAt(index);
        return {};
    });
}

QVariantMap ExtensionStore::runnable(const QString &id) const
{
    QJsonArray entries;
    if (const auto error = read(entries); !error.isEmpty()) return {{"error", error}};
    const auto index = position(entries, id);
    if (index < 0) return {{"error", QStringLiteral("插件已卸载")}};
    const auto row = entries[index].toObject();
    if (!row.value("enabled").toBool()) return {{"error", QStringLiteral("请先启用插件")}};
    return row.value("manifest").toObject().toVariantMap();
}
