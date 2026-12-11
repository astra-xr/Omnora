#include "librarycomparison.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonDocument>
#include <QJsonObject>
#include <QJsonArray>
#include <QMap>
#include <QRegularExpression>
#include <QSet>
#include <algorithm>

namespace {
constexpr qint64 maxSnapshotSize = 2 * 1024 * 1024;
constexpr int sampleLimit = 30;
constexpr auto format = "omnora-library-config";
constexpr auto errorKey = "error";

bool localDirectory(const QFileInfo &directory)
{
    const auto path = QDir::fromNativeSeparators(directory.absoluteFilePath());
    if (!directory.isDir() || directory.isSymLink() || directory.isJunction() || path.startsWith("//"))
        return false;
#ifdef Q_OS_WIN
    constexpr auto comparison = Qt::CaseInsensitive;
#else
    constexpr auto comparison = Qt::CaseSensitive;
#endif
    return path.compare(QDir::fromNativeSeparators(directory.canonicalFilePath()), comparison) == 0;
}

QVariantMap configuration(const QVariantMap &view)
{
    QVariantMap byId;
    for (const auto &item : view.value("libraries").toList()) {
        const auto library = item.toMap();
        QSet<QString> tagNames;
        for (const auto &record : library.value("members").toList())
            for (const auto &tag : record.toMap().value("tags").toStringList())
                tagNames.insert(tag);
        auto tags = tagNames.values();
        std::sort(tags.begin(), tags.end());
        QVariantMap queries;
        for (const auto &entry : library.value("savedQueries").toList()) {
            auto query = entry.toMap();
            const auto id = query.take("id").toString();
            queries.insert(id, query);
        }
        // Avoid member IDs, paths, workflow filenames and content fingerprints in this file.
        // Counts detect additions/removals in aggregate only; label text is explicitly omitted.
        byId.insert(library.value("id").toString(), QVariantMap{
            {"name", library.value("name")}, {"indexEnabled", library.value("indexEnabled").toBool()},
            {"tags", tags}, {"queries", queries},
            {"favoriteCount", library.value("savedWorkflows").toStringList().size()},
            {"namedFavoriteCount", library.value("workflowLabels").toMap().size()},
        });
    }
    return byId;
}

QJsonObject snapshot(const QString &path, QString &error)
{
    const QFileInfo info(path);
    QFile file(path);
    const auto invalid = QStringLiteral("请选择本地普通的资料库配置备份（最多 2 MiB）");
    if (!info.isAbsolute() || !info.isFile() || info.isSymLink() || info.isJunction() ||
        !localDirectory(QFileInfo(info.absolutePath())) || !file.open(QIODevice::ReadOnly)) {
        error = invalid;
        return {};
    }
    const auto bytes = file.read(maxSnapshotSize + 1);
    if (bytes.size() > maxSnapshotSize || file.error() != QFileDevice::NoError) {
        error = invalid;
        return {};
    }
    const auto doc = QJsonDocument::fromJson(bytes).object();
    if (doc.size() != 3 || doc.value("format") != format || doc.value("version") != 1 ||
        !doc.value("libraries").isObject()) {
        error = QStringLiteral("文件不是受支持的万象资料库配置备份");
        return {};
    }
    const auto libraries = doc.value("libraries").toObject();
    static const QRegularExpression idPattern(QStringLiteral("\\A[a-f0-9]{32}\\z"));
    for (auto it = libraries.begin(); it != libraries.end(); ++it) {
        const auto row = it.value().toObject();
        if (!idPattern.match(it.key()).hasMatch() || row.size() != 6 || !row.value("name").isString() ||
            !row.value("indexEnabled").isBool() || !row.value("tags").isArray() || !row.value("queries").isObject() ||
            row.value("favoriteCount").toInt(-1) < 0 || row.value("namedFavoriteCount").toInt(-1) < 0 ||
            row.value("namedFavoriteCount").toInt() > row.value("favoriteCount").toInt()) {
            error = QStringLiteral("资料库配置备份条目格式无效");
            return {};
        }
    }
    return libraries;
}

void addSample(QVariantList &list, const QVariantMap &sample)
{
    if (list.size() < sampleLimit) list.append(sample);
}

QVariantMap findLibrary(const QVariantMap &view, const QString &id)
{
    for (const auto &value : view.value("libraries").toList())
        if (const auto row = value.toMap(); row.value("id").toString() == id) return row;
    return {};
}
}

QString LibraryComparison::exportConfiguration(const QVariantMap &view, const QString &path)
{
    if (view.contains(errorKey)) return view.value(errorKey).toString();
    const QFileInfo info(path);
    if (path.isEmpty() || !info.isAbsolute() || info.exists() || info.isSymLink() ||
        !info.fileName().endsWith(".json", Qt::CaseInsensitive) ||
        !localDirectory(QFileInfo(info.absolutePath())))
        return QStringLiteral("请选择一个已存在的本地目录，并使用新的 JSON 文件名（不会覆盖）");
    const auto bytes = QJsonDocument::fromVariant(QVariantMap{{"format", format}, {"version", 1},
                                                             {"libraries", configuration(view)}}).toJson();
    if (bytes.size() > maxSnapshotSize) return QStringLiteral("配置备份超过 2 MiB，未写入");
    QFile file(path);
    if (!file.open(QIODevice::WriteOnly | QIODevice::NewOnly))
        return QStringLiteral("无法创建配置备份，原有文件未覆盖");
    if (file.write(bytes) != bytes.size() || !file.flush())
        return QStringLiteral("写入失败，可能留下不完整的备份文件");
    return {};
}

QVariantMap LibraryComparison::compareConfigurations(const QString &before, const QString &after)
{
    QString error;
    const auto left = snapshot(before, error);
    if (!error.isEmpty()) return {{errorKey, QStringLiteral("变更前：") + error}};
    const auto right = snapshot(after, error);
    if (!error.isEmpty()) return {{errorKey, QStringLiteral("变更后：") + error}};
    QVariantList samples;
    int added = 0, missing = 0, conflict = 0, same = 0;
    const QMap<QString, QString> fieldNames{{"name", QStringLiteral("名称")}, {"indexEnabled", QStringLiteral("正文索引开关")},
        {"tags", QStringLiteral("标签词表")}, {"queries", QStringLiteral("保存查询")},
        {"favoriteCount", QStringLiteral("收藏数量")}, {"namedFavoriteCount", QStringLiteral("有别名的收藏数")}};
    for (auto it = left.begin(); it != left.end(); ++it) {
        const auto a = it.value().toObject();
        if (!right.contains(it.key())) {
            ++missing; addSample(samples, {{"kind", "missing"}, {"name", a.value("name").toString()}}); continue;
        }
        const auto b = right.value(it.key()).toObject();
        QStringList changed;
        for (auto field = fieldNames.cbegin(); field != fieldNames.cend(); ++field)
            if (a.value(field.key()) != b.value(field.key())) changed.append(field.value());
        if (changed.isEmpty()) { ++same; continue; }
        ++conflict;
        addSample(samples, {{"kind", "conflict"}, {"name", b.value("name").toString()},
                            {"beforeName", a.value("name").toString()}, {"fields", changed}});
    }
    for (auto it = right.begin(); it != right.end(); ++it) {
        if (left.contains(it.key())) continue;
        ++added; addSample(samples, {{"kind", "added"}, {"name", it.value().toObject().value("name").toString()}});
    }
    return {{"added", added}, {"missing", missing}, {"conflicts", conflict}, {"same", same}, {"samples", samples}};
}

QVariantMap LibraryComparison::compareReferences(const QVariantMap &view, const QString &left, const QString &right)
{
    if (view.contains(errorKey)) return {{errorKey, view.value(errorKey)}};
    const auto a = findLibrary(view, left), b = findLibrary(view, right);
    if (a.isEmpty() || b.isEmpty() || left == right)
        return {{errorKey, QStringLiteral("请选择两个仍然存在的不同资料库")}};
    auto byId = [](const QVariantMap &library) {
        QMap<QString, QVariantMap> map;
        for (const auto &entry : library.value("members").toList()) {
            const auto row = entry.toMap();
            map.insert(row.value("assetId").toString(), row);
        }
        return map;
    };
    const auto x = byId(a), y = byId(b);
    QVariantList common, leftOnly, rightOnly;
    int intersection = 0;
    auto label = [](const QVariantMap &row) {
        return QVariantMap{{"name", QFileInfo(row.value("path").toString()).fileName()}, {"kind", row.value("kind")}};
    };
    for (auto it = x.begin(); it != x.end(); ++it) {
        if (y.contains(it.key())) {
            ++intersection;
            addSample(common, label(it.value()));
        } else addSample(leftOnly, label(it.value()));
    }
    for (auto it = y.begin(); it != y.end(); ++it)
        if (!x.contains(it.key())) addSample(rightOnly, label(it.value()));
    return {{"leftName", a.value("name")}, {"rightName", b.value("name")}, {"common", common},
            {"leftOnly", leftOnly}, {"rightOnly", rightOnly}, {"intersection", intersection},
            {"leftOnlyCount", x.size() - intersection}, {"rightOnlyCount", y.size() - intersection}};
}
