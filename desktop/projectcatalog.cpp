#include "projectcatalog.h"
#include "outputpath.h"
#include "taskstore.h"

#include <QCryptographicHash>
#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QHash>
#include <QJsonDocument>
#include <QLockFile>
#include <QSaveFile>
#include <QSet>
#include <algorithm>

namespace {
constexpr auto CatalogName = "projects.json";
constexpr qint64 MaxCatalogSize = 12 * 1024 * 1024;
constexpr qsizetype MaxTaskSources = 200;

auto findEntry(QVariantList &items, const QString &field, const QString &id)
{
    return std::find_if(items.begin(), items.end(), [&](const QVariant &item) {
        return item.toMap().value(field).toString() == id;
    });
}

bool sameInputPath(const QString &left, const QString &right)
{
#ifdef Q_OS_WIN
    return left.compare(right, Qt::CaseInsensitive) == 0;
#else
    return left == right;
#endif
}

QString pathKey(const QString &path)
{
    return normalizedTaskPathKey(path);
}

QString assetId(QByteArrayView kind, const QString &ownerId, const QString &path)
{
    QCryptographicHash hash(QCryptographicHash::Sha256);
    hash.addData(kind);
    hash.addData(QByteArrayView("\0", 1));
    hash.addData(ownerId.toUtf8());
    hash.addData(QByteArrayView("\0", 1));
    hash.addData(pathKey(path).toUtf8());
    return QString::fromLatin1(hash.result().toHex().first(32));
}

bool availablePath(const QString &path)
{
    const QFileInfo file(path);
    return file.isAbsolute() && (file.isFile() || file.isDir()) && !file.isSymLink() && !file.isJunction();
}

QHash<QString, QString> inputIds(const QVariantMap &project)
{
    QHash<QString, QString> ids;
    for (const auto &value : project.value("inputAssets").toList()) {
        const auto asset = value.toMap();
        const auto id = asset.value("assetId").toString();
        if (id.size() == 32)
            ids.insert(pathKey(asset.value("path").toString()), id);
    }
    return ids;
}

QVariantList inputAssets(const QVariantMap &project, const QVariantList &paths)
{
    auto ids = inputIds(project);
    for (const auto &value : project.value("inputs").toList()) {
        const auto path = value.toString();
        const auto key = pathKey(path);
        if (!ids.contains(key))
            ids.insert(key, assetId("legacy-input", project.value("id").toString(), path));
    }
    QVariantList assets;
    for (const auto &value : paths) {
        const auto path = value.toString();
        auto id = ids.value(pathKey(path));
        if (id.isEmpty()) id = TaskStore::newId();
        assets.append(QVariantMap{{"assetId", id}, {"path", path}});
    }
    return assets;
}

QVariantList taskSources(const QVariantMap &project, const QVariantList &tasks, const QString &taskId,
                         const QStringList &submitted, bool &limited)
{
    QHash<QString, QString> saved;
    for (const auto &value : inputAssets(project, project.value("inputs").toList())) {
        const auto asset = value.toMap();
        saved.insert(pathKey(asset.value("path").toString()), asset.value("assetId").toString());
    }
    QHash<QString, QVariantMap> artifacts;
    for (auto it = tasks.crbegin(); it != tasks.crend(); ++it) {
        const auto task = it->toMap();
        const auto producer = task.value("taskId").toString();
        if (producer == taskId || producer.isEmpty() || task.value("state") != QStringLiteral("完成"))
            continue;
        for (const auto &value : task.value("outputs").toList()) {
            auto output = value.toMap();
            const auto path = output.value("path").toString();
            const auto key = pathKey(path);
            if (output.value("folder").toBool() || !output.contains("modifiedMs") ||
                !QDir::isAbsolutePath(path) || artifacts.contains(key)) continue;
            output.insert("producerTaskId", producer);
            artifacts.insert(key, output);
        }
    }
    QSet<QString> seen;
    QVariantList sources;
    for (const auto &raw : submitted) {
        const auto path = QDir::cleanPath(comparableTaskPath(raw));
        if (!QDir::isAbsolutePath(path) || path.size() > 32767) continue;
        const auto key = pathKey(path);
        if (seen.contains(key)) continue;
        if (sources.size() == MaxTaskSources) {
            limited = true;
            break;
        }
        seen.insert(key);
        QVariantMap source{{"pathAtUse", path}};
        const auto output = artifacts.value(key);
        if (!output.isEmpty()) {
            const QFileInfo actual(path);
            if (actual.isFile() && !actual.isSymLink() && !actual.isJunction() &&
                actual.size() == output.value("bytes").toLongLong() &&
                actual.lastModified().toMSecsSinceEpoch() == output.value("modifiedMs").toLongLong()) {
                const auto producer = output.value("producerTaskId").toString();
                source.insert("producerTaskId", producer);
                source.insert("assetId", assetId("artifact", producer, path));
                source.insert("kind", "artifact");
            }
        }
        if (!source.contains("assetId")) {
            const auto id = saved.value(key);
            source.insert("assetId", id.isEmpty() ? assetId("submission", taskId, path) : id);
            source.insert("kind", id.isEmpty() ? "submission" : "projectInput");
        }
        sources.append(source);
    }
    return sources;
}

bool usableReference(const QString &path)
{
    return availablePath(path) && pathKey(path) == pathKey(QFileInfo(path).canonicalFilePath());
}

bool matchesOutput(const QString &path, const QVariantMap &output)
{
    const QFileInfo file(path);
    return file.isFile() && output.contains("modifiedMs") && file.size() == output.value("bytes").toLongLong() &&
           file.lastModified().toMSecsSinceEpoch() == output.value("modifiedMs").toLongLong();
}

void pruneLibraryAssets(const QVariantList &libraries, QVariantMap &assets)
{
    QSet<QString> used;
    for (const auto &lib : libraries) {
        const auto ids = lib.toMap().value("members").toStringList();
        used.unite(QSet<QString>(ids.begin(), ids.end()));
    }
    for (auto it = assets.begin(); it != assets.end();) {
        if (!used.contains(it.key())) it = assets.erase(it);
        else ++it;
    }
}

bool replaceMemberId(QStringList &ids, const QString &from, const QString &to)
{
    const auto index = ids.indexOf(from);
    if (index < 0) return false;
    ids[index] = to;
    ids.removeDuplicates();
    return true;
}

bool validTag(const QString &label)
{
    return !label.isEmpty() && label.size() <= 40 && std::none_of(label.begin(), label.end(), [](QChar ch) {
        return ch.category() == QChar::Other_Control || ch == QChar::LineSeparator || ch == QChar::ParagraphSeparator;
    });
}

void storeMemberTags(QVariantMap &library, const QVariantMap &tags)
{
    if (tags.isEmpty()) library.remove("memberTags");
    else library.insert("memberTags", tags);
}

bool matchesMemberFilter(const QString &kind, const QStringList &tags, const QVariantMap &filter)
{
    const auto source = filter.value("source").toString();
    if (!source.isEmpty() && source != kind) return false;
    if (!filter.contains("tag")) return true;
    const auto label = filter.value("tag").toString();
    return label.isEmpty() ? tags.isEmpty() : tags.contains(label);
}

// A path chosen from disk can name inputs in several projects. Only infer an unambiguous origin.
QString librarySources(const QVariantList &projects, const QString &projectId, const QString &taskId,
                       const QSet<QString> &wanted, QHash<QString, QVariantMap> &sources)
{
    if (!taskId.isEmpty() && projectId.isEmpty()) return QStringLiteral("来源项目不可用");
    bool foundProject = false;
    for (const auto &item : projects) {
        const auto project = item.toMap();
        const auto owner = project.value("id").toString();
        if (!projectId.isEmpty() && owner != projectId) continue;
        foundProject = true;
        QVariantList candidates, submitted;
        if (taskId.isEmpty()) {
            candidates = inputAssets(project, project.value("inputs").toList());
        } else {
            auto tasks = project.value("tasks").toList();
            const auto task = findEntry(tasks, "taskId", taskId);
            if (task == tasks.end() || task->toMap().value("state") != QStringLiteral("完成"))
                return QStringLiteral("已完成的来源任务不可用");
            candidates = task->toMap().value("outputs").toList();
            submitted = task->toMap().value("sources").toList();
        }
        for (const auto &candidate : candidates) {
            auto ref = candidate.toMap();
            const auto path = ref.value("path").toString();
            const auto key = pathKey(path);
            if (!wanted.contains(key)) continue;
            ref["kind"] = taskId.isEmpty() ? "projectInput" : "artifact";
            ref["projectId"] = owner;
            if (!taskId.isEmpty()) {
                ref["taskId"] = taskId;
                ref["assetId"] = assetId("artifact", taskId, path);
                auto origin = ref.take("searchOrigin").toMap();
                const QFileInfo original(origin.value("path").toString());
                for (const auto &item : submitted) {
                    if (origin.isEmpty()) break;
                    const auto input = item.toMap();
                    const auto inputPath = input.value("pathAtUse").toString();
                    const bool direct = pathKey(inputPath) == pathKey(original.filePath());
                    if (!direct && !isTaskOutput(QFileInfo(inputPath), original)) continue;
                    if (input.value("kind") == "projectInput") {
                        const auto inputId = input.value("assetId").toString();
                        const auto current = inputAssets(project, project.value("inputs").toList());
                        const auto live = std::find_if(current.cbegin(), current.cend(), [&](const auto &value) {
                            return value.toMap().value("assetId").toString() == inputId;
                        });
                        if (live != current.cend()) {
                            const auto root = live->toMap().value("path").toString();
                            const auto relative = direct ? QString{} : QDir(inputPath).relativeFilePath(original.filePath());
                            origin["sourceAssetId"] = inputId;
                            origin["sourceRelative"] = relative;
                            origin["path"] = relative.isEmpty() ? root : QDir(root).filePath(relative);
                        }
                    }
                    ref["searchOrigin"] = origin;
                    break;
                }
            }
            if (sources.contains(key) && sources.value(key).value("assetId") != ref.value("assetId"))
                sources[key] = QVariantMap{};
            else sources[key] = ref;
        }
    }
    return !foundProject && !projectId.isEmpty() ? QStringLiteral("来源项目已移除") : QString{};
}
}

ProjectCatalog::ProjectCatalog(const QString &directory) : m_directory(directory) {}

QString ProjectCatalog::read(QVariantList &projects) const
{
    State state;
    const auto error = readState(state);
    if (error.isEmpty()) projects = std::move(state.projects);
    return error;
}

QString ProjectCatalog::readState(State &state) const
{
    if (m_directory.isEmpty())
        return QStringLiteral("无法确定项目保存位置");
    QFile file(QDir(m_directory).filePath(CatalogName));
    if (!file.exists()) {
        state = {};
        return {};
    }
    if (!file.open(QIODevice::ReadOnly) || file.size() > MaxCatalogSize)
        return QStringLiteral("无法读取项目目录，或目录文件过大");
    const auto content = QJsonDocument::fromJson(file.read(MaxCatalogSize + 1)).toVariant().toMap();
    const QVariant value = content.value("projects");
    const auto version = content.value("version").toInt();
    if (version < 1 || version > 3 || value.metaType().id() != QMetaType::QVariantList)
        return QStringLiteral("项目目录格式无效");
    if (version >= 2 && (content.value("libraries").metaType().id() != QMetaType::QVariantList ||
                         content.value("libraryAssets").metaType().id() != QMetaType::QVariantMap))
        return QStringLiteral("资料库目录格式无效");
    state = {value.toList(), content.value("libraries").toList(), content.value("libraryAssets").toMap()};
    if (version >= 2) {
        QSet<QString> libraryIds;
        for (const auto &entry : state.libraries) {
            const auto row = entry.toMap();
            const auto id = row.value("id").toString();
            const auto members = row.value("members");
            if (id.isEmpty() || libraryIds.contains(id) || members.metaType().id() != QMetaType::QVariantList)
                return QStringLiteral("资料库记录格式无效");
            libraryIds.insert(id);
            for (const auto &member : members.toList()) {
                const auto ref = state.assets.value(member.toString()).toMap();
                if (!QDir::isAbsolutePath(ref.value("path").toString()))
                    return QStringLiteral("资料库成员记录缺失或路径无效");
            }
            if (row.contains("memberTags")) {
                if (version != 3 || row.value("memberTags").metaType().id() != QMetaType::QVariantMap)
                    return QStringLiteral("资料库标签格式无效");
                const auto memberIds = members.toStringList();
                const auto tags = row.value("memberTags").toMap();
                for (auto it = tags.cbegin(); it != tags.cend(); ++it) {
                    if (!memberIds.contains(it.key()) || it->metaType().id() != QMetaType::QVariantList)
                        return QStringLiteral("资料库标签缺少对应成员或格式无效");
                    for (const auto &label : it->toList()) {
                        if (label.metaType().id() != QMetaType::QString || !validTag(label.toString()))
                            return QStringLiteral("资料库标签内容无效");
                    }
                }
            }
        }
    }
    return {};
}

QString ProjectCatalog::update(QVariantList &projects, const std::function<QString(QVariantList &)> &change) const
{
    return edit([&](State &state) { return change(state.projects); }, &projects);
}

QString ProjectCatalog::edit(const std::function<QString(State &)> &change, QVariantList *projects) const
{
    if (m_directory.isEmpty() || !QDir().mkpath(m_directory))
        return QStringLiteral("无法创建项目目录");
    QLockFile lock(QDir(m_directory).filePath("projects.lock"));
    if (!lock.tryLock(250))
        return QStringLiteral("项目正在另一窗口保存");
    State next;
    if (const auto error = readState(next); !error.isEmpty())
        return error;
    if (const auto error = change(next); !error.isEmpty())
        return error;
    QVariantMap content{{"version", 1}, {"projects", next.projects}};
    if (!next.libraries.isEmpty()) {
        const bool tagged = std::any_of(next.libraries.cbegin(), next.libraries.cend(), [](const QVariant &lib) {
            return lib.toMap().contains("memberTags");
        });
        content.insert("version", tagged ? 3 : 2);
        content.insert("libraries", next.libraries);
        content.insert("libraryAssets", next.assets);
    }
    const auto data = QJsonDocument::fromVariant(content).toJson(QJsonDocument::Compact);
    QSaveFile file(QDir(m_directory).filePath(CatalogName));
    if (data.size() > MaxCatalogSize || !file.open(QIODevice::WriteOnly) || file.write(data) != data.size() || !file.commit())
        return QStringLiteral("无法保存项目目录或已达容量上限");
    if (projects) *projects = std::move(next.projects);
    return {};
}

QString ProjectCatalog::save(QString &id, const QString &display, const QVariantList &inputs, QVariantList &projects) const
{
    const auto name = display.trimmed();
    if (name.isEmpty() || name.size() > 60 || name.contains(QChar::LineFeed))
        return QStringLiteral("项目名称需要 1–60 个字符");
    if (inputs.size() > 200)
        return QStringLiteral("每个项目最多保存 200 个输入");
    QSet<QString> unique;
    QVariantList paths;
    for (const auto &item : inputs) {
        const auto path = comparableTaskPath(QDir::cleanPath(item.toString()));
        if (!QDir::isAbsolutePath(path) || path.size() > 32767)
            return QStringLiteral("项目输入需要绝对路径");
        if (!unique.contains(path)) {
            unique.insert(path);
            paths.append(path);
        }
    }
    return update(projects, [&](QVariantList &next) -> QString {
        if (id.isEmpty()) {
            if (next.size() >= 64)
                return QStringLiteral("最多保存 64 个项目");
            id = TaskStore::newId();
            next.append(QVariantMap{{"id", id}, {"name", name}, {"inputs", paths},
                                    {"inputAssets", inputAssets({}, paths)}, {"tasks", QVariantList{}}});
        } else {
            const auto entry = findEntry(next, "id", id);
            if (entry == next.end())
                return QStringLiteral("项目不存在或已移除");
            auto row = entry->toMap();
            row["name"] = name;
            row["inputAssets"] = inputAssets(row, paths);
            row["inputs"] = paths;
            *entry = row;
        }
        return {};
    });
}

QString ProjectCatalog::indexPath(const QString &id) const
{
    const auto key = QCryptographicHash::hash(id.toUtf8(), QCryptographicHash::Sha256).toHex();
    return QDir(m_directory).filePath(QStringLiteral("project-index-%1.sqlite").arg(QString::fromLatin1(key)));
}

std::unique_ptr<QLockFile> ProjectCatalog::lockIndex(const QString &id) const
{
    return lockCache(indexPath(id));
}

QString ProjectCatalog::libraryIndexPath(const QString &id) const
{
    const auto key = QCryptographicHash::hash(id.toUtf8(), QCryptographicHash::Sha256).toHex();
    return QDir(m_directory).filePath(QStringLiteral("library-index-%1.sqlite").arg(QString::fromLatin1(key)));
}

std::unique_ptr<QLockFile> ProjectCatalog::lockLibraryIndex(const QString &id) const
{
    return lockCache(libraryIndexPath(id));
}

std::unique_ptr<QLockFile> ProjectCatalog::lockCache(const QString &path) const
{
    if (m_directory.isEmpty() || !availablePath(m_directory) ||
        !sameInputPath(QDir::cleanPath(m_directory), QFileInfo(m_directory).canonicalFilePath()))
        return {};
    auto lock = std::make_unique<QLockFile>(path + ".lock");
    lock->setStaleLockTime(0);
    if (!lock->tryLock(0)) return {};
    return lock;
}

static QString clearProjectIndex(const QString &path)
{
    // SQLite can leave a rollback journal when a search is interrupted.
    for (const auto &suffix : {QString{}, QStringLiteral("-journal"), QStringLiteral("-wal"), QStringLiteral("-shm")}) {
        const QFileInfo file(path + suffix);
        if ((file.exists() || file.isSymLink()) && !QFile::remove(file.filePath()))
            return QStringLiteral("无法清除本地正文索引，请关闭使用它的进程后重试");
    }
    return {};
}

QString ProjectCatalog::setIndexEnabled(const QString &id, bool enabled, QVariantList &projects) const
{
    auto lock = lockIndex(id);
    if (!lock) return QStringLiteral("本地索引目录不可用或正在使用，请稍后重试");
    return update(projects, [&](QVariantList &next) -> QString {
        auto entry = findEntry(next, "id", id);
        if (entry == next.end()) return QStringLiteral("找不到项目");
        auto row = entry->toMap();
        if (!enabled) {
            if (const auto error = clearProjectIndex(indexPath(id)); !error.isEmpty()) return error;
        }
        row.insert("indexEnabled", enabled);
        *entry = row;
        return {};
    });
}

QString ProjectCatalog::remove(const QString &id, QVariantList &projects) const
{
    std::unique_ptr<QLockFile> lock;
    return update(projects, [&](QVariantList &next) -> QString {
        const auto entry = findEntry(next, "id", id);
        if (entry == next.end())
            return QStringLiteral("找不到项目");
        if (entry->toMap().value("indexEnabled").toBool()) {
            lock = lockIndex(id);
            if (!lock) return QStringLiteral("本地正文索引正在使用或目录不可用，请稍后重试");
            if (const auto error = clearProjectIndex(indexPath(id)); !error.isEmpty()) return error;
        }
        next.erase(entry);
        return {};
    });
}

QString ProjectCatalog::relocateInput(const QString &id, const QString &previous, QString &replacement,
                                      QVariantList &projects) const
{
    replacement = QDir::cleanPath(comparableTaskPath(replacement));
    if (!QDir::isAbsolutePath(replacement) || replacement.size() > 32767)
        return QStringLiteral("请选择绝对路径的文件或文件夹");
    const QFileInfo target(replacement);
    if (!(target.isFile() || target.isDir()) || target.isSymLink() || target.isJunction() ||
        !sameInputPath(replacement, comparableTaskPath(target.canonicalFilePath())))
        return QStringLiteral("替换位置需要普通文件或文件夹，且不能经过链接或重解析点");

    return edit([&](State &state) -> QString {
        auto &next = state.projects;
        const auto entry = findEntry(next, "id", id);
        if (entry == next.end())
            return QStringLiteral("项目不存在或已移除");
        auto row = entry->toMap();
        auto inputs = row.value("inputs").toList();
        const auto position = std::find(inputs.begin(), inputs.end(), QVariant(previous));
        if (position == inputs.end())
            return QStringLiteral("原引用已变更，请重新打开项目");
        for (auto it = inputs.cbegin(); it != inputs.cend(); ++it) {
            if (it != position && sameInputPath(it->toString(), replacement))
                return QStringLiteral("新位置已在项目输入中");
        }
        auto assets = inputAssets(row, inputs);
        const auto index = position - inputs.begin();
        auto asset = assets.at(index).toMap();
        asset["path"] = replacement;
        const auto shared = state.assets.find(asset.value("assetId").toString());
        if (shared != state.assets.end()) {
            auto reference = shared->toMap();
            reference["path"] = replacement;
            *shared = reference;
        }
        for (auto it = state.assets.begin(); it != state.assets.end(); ++it) {
            auto reference = it->toMap();
            auto origin = reference.value("searchOrigin").toMap();
            if (origin.value("sourceAssetId") != asset.value("assetId")) continue;
            const auto relative = origin.value("sourceRelative").toString();
            origin["path"] = relative.isEmpty() ? replacement : QDir(replacement).filePath(relative);
            reference["searchOrigin"] = origin;
            *it = reference;
        }
        assets[index] = asset;
        *position = replacement;
        row["inputs"] = inputs;
        row["inputAssets"] = assets;
        *entry = row;
        return {};
    }, &projects);
}

QString ProjectCatalog::record(const QVariantMap &task, const std::optional<QStringList> &submittedInputs,
                               QVariantList &projects) const
{
    const auto id = task.value("projectId").toString();
    if (id.isEmpty())
        return {};
    return update(projects, [&](QVariantList &next) -> QString {
        const auto entry = findEntry(next, "id", id);
        if (entry == next.end())
            return QStringLiteral("任务原属项目已被移除");
        auto row = entry->toMap();
        auto tasks = row.value("tasks").toList();
        const auto taskId = task.value("taskId").toString();
        const auto position = findEntry(tasks, "taskId", taskId);
        auto item = position == tasks.end() ? QVariantMap{} : position->toMap();
        for (const auto *key : {"taskId", "title", "state", "outputs"})
            item.insert(key, task.value(key));
        if (submittedInputs && !item.contains("sources")) {
            bool limited = false;
            item.insert("sources", taskSources(row, tasks, taskId, *submittedInputs, limited));
            item.insert("sourcesLimited", limited);
        }
        if (position != tasks.end())
            tasks.erase(position);
        tasks.append(item);
        while (tasks.size() > 120)
            tasks.removeFirst();
        row["tasks"] = tasks;
        *entry = row;
        return {};
    });
}

QVariantMap ProjectCatalog::taskTrace(const QString &id, const QString &taskId, const QVariantMap &latestTask) const
{
    QVariantList projects;
    if (const auto error = read(projects); !error.isEmpty()) return {{"error", error}};
    const auto selected = findEntry(projects, "id", id);
    if (selected == projects.end()) return {{"error", QStringLiteral("项目不存在或已移除")}};
    const auto project = selected->toMap();
    auto tasks = project.value("tasks").toList();
    const auto entry = findEntry(tasks, "taskId", taskId);
    if (entry == tasks.end()) return {{"error", QStringLiteral("项目中的任务记录已不可用")}};
    auto trace = entry->toMap();
    const auto state = trace.value("state").toString();
    if ((state == QStringLiteral("等待") || state == QStringLiteral("运行中")) &&
        latestTask.value("taskId").toString() == taskId && latestTask.value("projectId").toString() == id) {
        trace["state"] = latestTask.value("state");
        trace["outputs"] = latestTask.value("outputs");
    }
    QHash<QString, QString> locations;
    for (const auto &item : inputAssets(project, project.value("inputs").toList())) {
        const auto asset = item.toMap();
        locations.insert(asset.value("assetId").toString(), asset.value("path").toString());
    }
    trace["sourcesKnown"] = trace.contains("sources");
    auto sources = trace.value("sources").toList();
    for (auto &item : sources) {
        auto source = item.toMap();
        const auto knownInput = source.value("kind").toString() == "projectInput";
        const auto path = knownInput ? locations.value(source.value("assetId").toString()) : source.value("pathAtUse").toString();
        source["currentPath"] = path;
        source["available"] = availablePath(path);
        if (source.contains("producerTaskId")) {
            const auto producer = findEntry(tasks, "taskId", source.value("producerTaskId").toString());
            if (producer != tasks.end()) source["producerTitle"] = producer->toMap().value("title");
        }
        item = source;
    }
    trace["sources"] = sources;
    auto outputs = trace.value("outputs").toList();
    for (auto &item : outputs) {
        auto output = item.toMap();
        output["assetId"] = assetId("artifact", taskId, output.value("path").toString());
        output["available"] = availablePath(output.value("path").toString());
        item = output;
    }
    trace["outputs"] = outputs;
    return trace;
}

QVariantMap ProjectCatalog::libraryView() const
{
    State state;
    if (const auto error = readState(state); !error.isEmpty()) return {{"error", error}};
    for (auto &entry : state.libraries) {
        auto library = entry.toMap();
        const auto tags = library.take("memberTags").toMap();
        QVariantList members;
        for (const auto &id : library.value("members").toStringList()) {
            if (!state.assets.contains(id)) return {{"error", QStringLiteral("资料库成员记录缺失")}};
            auto asset = state.assets.value(id).toMap();
            asset.insert("assetId", id);
            asset.insert("tags", tags.value(id).toStringList());
            members.append(asset);
        }
        library["members"] = members;
        entry = library;
    }
    return {{"libraries", state.libraries}};
}

QVariantMap ProjectCatalog::createLibrary(const QString &display) const
{
    const auto name = display.trimmed();
    if (name.isEmpty() || name.size() > 60 || name.contains(QChar::LineFeed))
        return {{"error", QStringLiteral("资料库名称需要 1–60 个字符")}};
    const auto id = TaskStore::newId();
    const auto error = edit([&](State &state) -> QString {
        if (state.libraries.size() >= 64) return QStringLiteral("最多保存 64 个资料库");
        if (findEntry(state.libraries, "name", name) != state.libraries.end())
            return QStringLiteral("资料库名称已存在");
        state.libraries.append(QVariantMap{{"id", id}, {"name", name}, {"members", QStringList{}}});
        return {};
    });
    return {{"id", error.isEmpty() ? id : QString{}}, {"error", error}};
}

QString ProjectCatalog::removeLibrary(const QString &id) const
{
    std::unique_ptr<QLockFile> lock;
    return edit([&](State &state) -> QString {
        const auto lib = findEntry(state.libraries, "id", id);
        if (lib == state.libraries.end()) return QStringLiteral("资料库已移除");
        if (lib->toMap().value("indexEnabled").toBool()) {
            lock = lockLibraryIndex(id);
            if (!lock) return QStringLiteral("资料库索引正在使用，请稍后重试");
            if (const auto error = clearProjectIndex(libraryIndexPath(id)); !error.isEmpty()) return error;
        }
        state.libraries.erase(lib);
        pruneLibraryAssets(state.libraries, state.assets);
        return {};
    });
}

QString ProjectCatalog::configureLibraryIndex(const QString &id, bool enabled, bool clear) const
{
    const auto lock = lockLibraryIndex(id);
    if (!lock) return QStringLiteral("资料库索引正在使用或目录不可用，请稍后重试");
    return edit([&](State &state) -> QString {
        const auto lib = findEntry(state.libraries, "id", id);
        if (lib == state.libraries.end()) return QStringLiteral("资料库已移除");
        if (!enabled || clear)
            if (const auto error = clearProjectIndex(libraryIndexPath(id)); !error.isEmpty()) return error;
        auto row = lib->toMap();
        if (enabled) row.insert("indexEnabled", true);
        else row.remove("indexEnabled");
        *lib = row;
        return {};
    });
}

QString ProjectCatalog::addLibraryMembers(const QString &id, const QStringList &paths, const QString &projectId,
                                         const QString &taskId) const
{
    if (paths.isEmpty() || paths.size() > 200) return QStringLiteral("每次请选择 1–200 项资料");
    return edit([&](State &state) -> QString {
        const auto lib = findEntry(state.libraries, "id", id);
        if (lib == state.libraries.end()) return QStringLiteral("资料库已移除");
        QSet<QString> wanted;
        for (const auto &path : paths) wanted.insert(pathKey(path));
        QHash<QString, QVariantMap> sources;
        if (const auto error = librarySources(state.projects, projectId, taskId, wanted, sources); !error.isEmpty())
            return error;
        auto members = lib->toMap().value("members").toStringList();
        for (const auto &raw : paths) {
            const auto path = QDir::cleanPath(comparableTaskPath(raw));
            if (path.size() > 32767 || !usableReference(path))
                return QStringLiteral("无法引用缺失的文件、链接或无效路径：%1").arg(path);
            const auto direct = assetId("library-file", {}, path);
            QString key = direct;
            QVariantMap asset{{"path", path}, {"originalPath", path}, {"kind", "file"}};
            const auto source = sources.value(pathKey(path));
            if (source.isEmpty()) {
                if (!projectId.isEmpty()) return QStringLiteral("项目引用已变更，请重新打开项目");
                QString existing;
                for (auto it = state.assets.cbegin(); it != state.assets.cend(); ++it) {
                    const auto known = it->toMap();
                    if (known.value("kind") != "artifact" && sameInputPath(known.value("path").toString(), path)) {
                        if (!existing.isEmpty()) { existing.clear(); break; }
                        existing = it.key();
                    }
                }
                if (!sources.contains(pathKey(path)) && !existing.isEmpty()) key = existing;
            } else {
                key = source.value("assetId").toString();
                asset["projectId"] = source.value("projectId");
                asset["kind"] = source.value("kind");
                if (!taskId.isEmpty()) {
                    if (!matchesOutput(path, source)) return QStringLiteral("产物已变化或缺少生成记录，请从文件选择器引用当前文件");
                    asset["taskId"] = taskId;
                    asset["bytes"] = source.value("bytes");
                    asset["modifiedMs"] = source.value("modifiedMs");
                    if (source.contains("searchOrigin")) asset["searchOrigin"] = source.value("searchOrigin");
                }
                // A manually chosen file can later acquire its existing project asset identity.
                if (taskId.isEmpty() && state.assets.value(direct).toMap().value("kind") == "file") {
                    for (auto &item : state.libraries) {
                        auto row = item.toMap();
                        auto ids = row.value("members").toStringList();
                        if (!replaceMemberId(ids, direct, key)) continue;
                        row["members"] = ids;
                        auto tagMap = row.value("memberTags").toMap();
                        if (tagMap.contains(direct)) {
                            auto labels = tagMap.value(key).toStringList();
                            labels.append(tagMap.take(direct).toStringList());
                            labels.removeDuplicates();
                            tagMap[key] = labels;
                            storeMemberTags(row, tagMap);
                        }
                        item = row;
                    }
                    replaceMemberId(members, direct, key);
                    state.assets.remove(direct);
                }
            }
            if (!state.assets.contains(key)) state.assets.insert(key, asset);
            if (!members.contains(key)) members.append(key);
        }
        if (members.size() > 200) return QStringLiteral("每个资料库最多引用 200 项资料");
        auto row = lib->toMap();
        row["members"] = members;
        *lib = row;
        return {};
    });
}

QString ProjectCatalog::removeLibraryMember(const QString &id, const QString &asset) const
{
    std::unique_ptr<QLockFile> lock;
    return edit([&](State &state) -> QString {
        const auto lib = findEntry(state.libraries, "id", id);
        if (lib == state.libraries.end()) return QStringLiteral("资料库已移除");
        auto row = lib->toMap();
        auto members = row.value("members").toStringList();
        if (!members.removeAll(asset)) return QStringLiteral("成员已从资料库移除");
        if (row.value("indexEnabled").toBool()) {
            lock = lockLibraryIndex(id);
            if (!lock) return QStringLiteral("资料库索引正在使用，请稍后重试");
            if (const auto error = clearProjectIndex(libraryIndexPath(id)); !error.isEmpty()) return error;
        }
        row["members"] = members;
        auto tags = row.value("memberTags").toMap();
        tags.remove(asset);
        storeMemberTags(row, tags);
        *lib = row;
        pruneLibraryAssets(state.libraries, state.assets);
        return {};
    });
}

QString ProjectCatalog::changeMemberTag(const QString &id, const QString &asset, const QString &label, bool add) const
{
    const auto name = label.trimmed().normalized(QString::NormalizationForm_C);
    if (!validTag(name)) return QStringLiteral("标签需要 1–40 个字符，请使用单行文字");
    return edit([&](State &state) -> QString {
        const auto lib = findEntry(state.libraries, "id", id);
        if (lib == state.libraries.end()) return QStringLiteral("资料库已移除");
        auto row = lib->toMap();
        if (!row.value("members").toStringList().contains(asset)) return QStringLiteral("成员已从资料库移除");
        auto tagMap = row.value("memberTags").toMap();
        auto labels = tagMap.value(asset).toStringList();
        if (add) {
            if (!labels.contains(name)) labels.append(name);
        } else labels.removeAll(name);
        if (labels.isEmpty()) tagMap.remove(asset);
        else tagMap[asset] = labels;
        storeMemberTags(row, tagMap);
        *lib = row;
        return {};
    });
}

QVariantList ProjectCatalog::filterMembers(const QVariantList &members, const QVariantMap &filter)
{
    QVariantList matches;
    for (const auto &value : members) {
        const auto row = value.toMap();
        if (matchesMemberFilter(row.value("kind").toString(), row.value("tags").toStringList(), filter))
            matches.append(value);
    }
    return matches;
}

QVariantMap ProjectCatalog::libraryInputs(const QString &id, const QString &asset, const QVariantMap &filter,
                                         const std::optional<QStringList> &shown) const
{
    return resolveLibraryInputs(id, asset, filter, shown, false);
}

QVariantMap ProjectCatalog::librarySearchScope(const QString &id, const QVariantMap &filter, const QStringList &shown) const
{
    return resolveLibraryInputs(id, {}, filter, shown, true);
}

QVariantMap ProjectCatalog::resolveLibraryInputs(const QString &id, const QString &asset, const QVariantMap &filter,
                                                const std::optional<QStringList> &shown, bool skipUnavailable) const
{
    State state;
    if (const auto error = readState(state); !error.isEmpty()) return {{"error", error}};
    const auto lib = findEntry(state.libraries, "id", id);
    if (lib == state.libraries.end()) return {{"error", QStringLiteral("资料库已移除")}};
    auto ids = lib->toMap().value("members").toStringList();
    if (!asset.isEmpty()) {
        if (!ids.contains(asset)) return {{"error", QStringLiteral("成员已从资料库移除")}};
        ids = {asset};
    }
    if (shown) {
        const auto tags = lib->toMap().value("memberTags").toMap();
        ids.removeIf([&](const QString &key) {
            return !matchesMemberFilter(state.assets.value(key).toMap().value("kind").toString(),
                                        tags.value(key).toStringList(), filter);
        });
        if (ids != *shown) return {{"error", QStringLiteral("资料库成员或筛选结果已变化，请刷新列表后重试")}};
    }
    QStringList paths;
    QSet<QString> seen;
    QVariantList issues;
    QVariantMap origins;
    int skipped = 0;
    for (const auto &key : ids) {
        const auto ref = state.assets.value(key).toMap();
        const auto path = ref.value("path").toString();
        if (!usableReference(path) || (ref.value("kind") == "artifact" && !matchesOutput(path, ref))) {
            const auto reason = QStringLiteral("引用已失效或产物已变化");
            if (!skipUnavailable) return {{"error", reason + QStringLiteral("：") + path}};
            ++skipped;
            if (issues.size() < 8) issues.append(QVariantMap{{"path", path}, {"reason", reason}});
            continue;
        }
        const auto location = pathKey(path);
        if (!seen.contains(location)) { seen.insert(location); paths.append(path); }
        if (skipUnavailable && ref.contains("searchOrigin")) origins.insert(location, ref.value("searchOrigin"));
    }
    if (skipUnavailable)
        return {{"paths", paths}, {"issues", issues}, {"skipped", skipped}, {"origins", origins},
                {"indexEnabled", lib->toMap().value("indexEnabled").toBool()}};
    return {{"paths", paths}};
}
