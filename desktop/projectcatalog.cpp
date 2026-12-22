#include "projectcatalog.h"
#include "libraryinputidentity.h"
#include "outputpath.h"
#include "taskstore.h"

#include <QCryptographicHash>
#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QHash>
#include <QJsonDocument>
#include <QLockFile>
#include <QRegularExpression>
#include <QSaveFile>
#include <QUrl>
#include <QSet>
#include <algorithm>
#include <filesystem>
#include <iterator>
#include <utility>

namespace {
constexpr auto CatalogName = "projects.json";
constexpr qint64 MaxCatalogSize = 12 * 1024 * 1024;
constexpr qsizetype MaxTaskSources = 200;
constexpr qsizetype MaxSavedQueries = 24;
constexpr qsizetype MaxSavedWorkflows = 24;
constexpr qint64 MaxWorkflowBytes = 1024 * 1024;

// Stored references must be usable without network I/O. Never probe disk while
// parsing the catalog: a missing favorite must not prevent opening other libraries.
bool localWorkflowPath(const QString &path)
{
    const auto p = QDir::fromNativeSeparators(path);
    if (p.isEmpty() || p.size() > 32767 || p.contains(QChar::Null) ||
        p.startsWith("//") || p.startsWith(':') || !QDir::isAbsolutePath(p) ||
        p != QDir::cleanPath(p) || !p.endsWith(".json", Qt::CaseInsensitive)) return false;
#ifdef Q_OS_WIN
    if (p.size() < 4 || !p.at(0).isLetter() || p.mid(1, 2) != ":/" || p.mid(2).contains(':')) return false;
#endif
    return true;
}

bool validWorkflowFingerprints(const QVariant &value, const QStringList &refs)
{
    static const QRegularExpression sha256(QStringLiteral("^[0-9a-f]{64}$"));
    const auto values = value.toMap();
    if (value.metaType().id() != QMetaType::QVariantMap || values.isEmpty() || values.size() > refs.size())
        return false;
    for (auto it = values.cbegin(); it != values.cend(); ++it) {
        if (!refs.contains(it.key()) || it->metaType().id() != QMetaType::QString ||
            !sha256.match(it->toString()).hasMatch()) return false;
    }
    return true;
}

bool unsafeLabelChar(const QChar c)
{
    return c.category() == QChar::Other_Control || c.category() == QChar::Separator_Line ||
           c.category() == QChar::Separator_Paragraph ||
           (c.unicode() >= 0x202a && c.unicode() <= 0x202e) ||
           (c.unicode() >= 0x2066 && c.unicode() <= 0x2069);
}

bool validWorkflowLabels(const QVariant &value, const QStringList &refs)
{
    const auto names = value.toMap();
    if (value.metaType().id() != QMetaType::QVariantMap || names.isEmpty() || names.size() > refs.size())
        return false;
    for (auto it = names.cbegin(); it != names.cend(); ++it) {
        const auto name = it->toString();
        if (!refs.contains(it.key()) || it->metaType().id() != QMetaType::QString ||
            name.isEmpty() || name.size() > 64 || name.trimmed() != name ||
            std::any_of(name.cbegin(), name.cend(), unsafeLabelChar)) return false;
    }
    return true;
}

bool validWorkflowRefs(const QVariant &value)
{
    const auto refs = value.toList();
    if (value.metaType().id() != QMetaType::QVariantList || refs.isEmpty() || refs.size() > MaxSavedWorkflows)
        return false;
    QSet<QString> seen;
    for (const auto &ref : refs) {
        const auto path = ref.toString();
        const auto key = normalizedTaskPathKey(path);
        if (ref.metaType().id() != QMetaType::QString || !localWorkflowPath(path) || seen.contains(key)) return false;
        seen.insert(key);
    }
    return true;
}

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

QString referenceIssue(const QVariantMap &reference)
{
    const auto path = reference.value("path").toString();
#ifdef Q_OS_WIN
    if (comparableTaskPath(path).startsWith("//")) return QStringLiteral("remote");
    const std::filesystem::path native(QDir::toNativeSeparators(path).toStdWString());
#else
    const std::filesystem::path native(QFile::encodeName(path).constData());
#endif
    std::error_code error;
    const auto state = std::filesystem::status(native, error);
    if (error == std::errc::permission_denied) return QStringLiteral("denied");
    if (state.type() == std::filesystem::file_type::not_found) return QStringLiteral("missing");
    if (error) return QStringLiteral("unavailable");
    if (!usableReference(path)) return QStringLiteral("unsafe");
    if (reference.value("kind") == "artifact" && !matchesOutput(path, reference)) return QStringLiteral("changed");
    if (std::filesystem::is_directory(state)) {
        const std::filesystem::directory_iterator entries(native, error);
        if (error == std::errc::permission_denied) return QStringLiteral("denied");
        return error ? QStringLiteral("unavailable") : QString{};
    }
    QFile file(path);
    if (file.open(QIODevice::ReadOnly)) return {};
    return file.error() == QFileDevice::PermissionsError ? QStringLiteral("denied") : QStringLiteral("unavailable");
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

bool validQueryName(const QString &name)
{
    return name == name.trimmed() && !name.isEmpty() && name.size() <= 60 &&
        std::none_of(name.cbegin(), name.cend(), [](QChar ch) {
            return ch.category() == QChar::Other_Control || ch.category() == QChar::Other_Format ||
                   ch == QChar::LineSeparator || ch == QChar::ParagraphSeparator;
        });
}

bool validQueryFilter(const QVariantMap &filter)
{
    static const QStringList sources{"", "projectInput", "artifact", "file"};
    const auto source = filter.value("source");
    if (source.metaType().id() != QMetaType::QString || !sources.contains(source.toString()))
        return false;
    if (!filter.contains("tag")) return filter.size() == 1;
    const auto tag = filter.value("tag");
    return filter.size() == 2 && tag.metaType().id() == QMetaType::QString &&
        (tag.toString().isEmpty() || validTag(tag.toString()));
}

bool validSavedQueries(const QVariant &value)
{
    const auto queries = value.toList();
    if (value.metaType().id() != QMetaType::QVariantList || queries.isEmpty() || queries.size() > MaxSavedQueries)
        return false;
    static const QRegularExpression idFormat("^[a-f0-9]{32}$");
    QSet<QString> ids, names;
    for (const auto &entry : queries) {
        const auto row = entry.toMap();
        const auto id = row.value("id").toString();
        const auto name = row.value("name").toString();
        const auto key = name.toCaseFolded();
        QVariantMap normalized;
        if (row.size() != 4 || !idFormat.match(id).hasMatch() ||
            row.value("name").metaType().id() != QMetaType::QString || !validQueryName(name) ||
            !validQueryFilter(row.value("filter").toMap()) ||
            !ProjectCatalog::normalizeFileQuery(row.value("fields").toMap(), normalized).isEmpty() ||
            ids.contains(id) || names.contains(key))
            return false;
        ids.insert(id);
        names.insert(key);
    }
    return true;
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
    if (version < 1 || version > 7 || value.metaType().id() != QMetaType::QVariantList)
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
                if (version < 3 || row.value("memberTags").metaType().id() != QMetaType::QVariantMap)
                    return QStringLiteral("资料库标签格式无效");
                const auto memberList = members.toStringList();
                const QSet<QString> memberIds(memberList.cbegin(), memberList.cend());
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
            if (row.contains("workflowLabels") && (version < 7 ||
                !validWorkflowLabels(row.value("workflowLabels"), row.value("savedWorkflows").toStringList())))
                return QStringLiteral("资料库工作流收藏名称无效");
            if (row.contains("savedWorkflows") && (version < 5 || !validWorkflowRefs(row.value("savedWorkflows"))))
                return QStringLiteral("资料库常用工作流的格式无效");
            if (row.contains("workflowFingerprints") && (version < 6 ||
                !validWorkflowFingerprints(row.value("workflowFingerprints"), row.value("savedWorkflows").toStringList())))
                return QStringLiteral("资料库工作流指纹格式无效");
            if (row.contains("savedQueries") && (version < 4 || !validSavedQueries(row.value("savedQueries"))))
                return QStringLiteral("资料库保存查询的格式无效");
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
        int version = 2;
        for (const auto &entry : next.libraries) {
            const auto library = entry.toMap();
            if (library.contains("workflowLabels")) { version = 7; break; }
            if (library.contains("workflowFingerprints")) version = std::max(version, 6);
            if (library.contains("savedWorkflows")) version = std::max(version, 5);
            if (library.contains("savedQueries")) version = std::max(version, 4);
            if (library.contains("memberTags")) version = std::max(version, 3);
        }
        content.insert("version", version);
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

    return edit([&](State &state) { return relocateInput(state, id, previous, replacement); }, &projects);
}

QString ProjectCatalog::relocateInput(State &state, const QString &id, const QString &previous, const QString &replacement,
                                     bool apply)
{
    const auto entry = findEntry(state.projects, "id", id);
    if (entry == state.projects.end()) return QStringLiteral("项目不存在或已移除");
    auto row = entry->toMap();
    auto inputs = row.value("inputs").toList();
    const auto position = std::find(inputs.begin(), inputs.end(), QVariant(previous));
    if (position == inputs.end()) return QStringLiteral("原引用已变更，请重新打开项目");
    for (auto it = inputs.cbegin(); it != inputs.cend(); ++it) {
        if (it != position && sameInputPath(it->toString(), replacement))
            return QStringLiteral("新位置已在项目输入中");
    }
    if (!apply) return {};
    auto assets = inputAssets(row, inputs);
    const auto index = position - inputs.begin();
    auto asset = assets.at(index).toMap();
    const auto key = asset.value("assetId").toString();
    asset["path"] = replacement;
    const auto shared = state.assets.find(key);
    if (shared != state.assets.end()) {
        auto reference = shared->toMap();
        reference["path"] = replacement;
        *shared = reference;
    }
    for (auto it = state.assets.begin(); it != state.assets.end(); ++it) {
        auto reference = it->toMap();
        auto origin = reference.value("searchOrigin").toMap();
        if (origin.value("sourceAssetId") != key) continue;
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
    QHash<QString, QVariantList> consumers;
    for (const auto &record : std::as_const(tasks)) {
        const auto candidate = record.toMap();
        const auto consumerId = candidate.value("taskId").toString();
        if (consumerId.isEmpty() || consumerId == taskId) continue;
        QSet<QString> seen;
        for (const auto &input : candidate.value("sources").toList()) {
            const auto edge = input.toMap();
            const auto key = edge.value("assetId").toString();
            if (edge.value("kind").toString() == "artifact" &&
                edge.value("producerTaskId").toString() == taskId && !key.isEmpty() && !seen.contains(key)) {
                consumers[key].append(QVariantMap{{"taskId", consumerId}, {"title", candidate.value("title")},
                                                  {"state", candidate.value("state")}});
                seen.insert(key);
            }
        }
    }
    auto outputs = trace.value("outputs").toList();
    for (auto &item : outputs) {
        auto output = item.toMap();
        const auto key = assetId("artifact", taskId, output.value("path").toString());
        output["assetId"] = key;
        output["available"] = availablePath(output.value("path").toString());
        output["consumers"] = consumers.value(key);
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
    return addLibraryReferences(id, paths, projectId, taskId);
}

QString ProjectCatalog::addLibraryTaskResults(const QString &id, const QStringList &paths, const QVariantMap &task) const
{
    const auto taskId = task.value("taskId").toString();
    if (taskId.isEmpty() || task.value("state") != QStringLiteral("完成"))
        return QStringLiteral("已完成的来源任务不可用");
    return addLibraryReferences(id, paths, task.value("projectId").toString(), taskId, task);
}

QString ProjectCatalog::addLibraryReferences(const QString &id, const QStringList &paths, const QString &projectId,
                                            const QString &taskId, const QVariantMap &task) const
{
    return edit([&](State &state) -> QString {
        const auto report = stageLibraryImport(state, id, paths, projectId, taskId, task, false);
        if (const auto error = report.value("error").toString(); !error.isEmpty()) return error;
        for (const auto &entry : report.value("rows").toList()) {
            const auto reason = entry.toMap().value("reason").toString();
            if (!reason.isEmpty()) return reason;
        }
        return {};
    });
}

QVariantMap ProjectCatalog::previewLibraryImport(const QString &id, const QStringList &paths, const QVariantMap &task) const
{
    State state;
    if (const auto error = readState(state); !error.isEmpty()) return {{"error", error}};
    return stageLibraryImport(state, id, paths, task.value("projectId").toString(),
                              task.value("taskId").toString(), task, true);
}

QString ProjectCatalog::confirmLibraryImport(const QString &id, const QVariantList &selection, const QVariantMap &task) const
{
    if (selection.isEmpty() || selection.size() > 200) return QStringLiteral("每次请选择 1–200 项资料");
    QStringList paths;
    for (const auto &entry : selection) paths.append(entry.toMap().value("path").toString());
    return edit([&](State &state) -> QString {
        const auto report = stageLibraryImport(state, id, paths, task.value("projectId").toString(),
                                               task.value("taskId").toString(), task, true);
        if (const auto error = report.value("error").toString(); !error.isEmpty()) return error;
        const auto current = report.value("rows").toList();
        for (qsizetype i = 0; i < selection.size(); ++i) {
            const auto row = current.at(i).toMap();
            const auto expected = selection.at(i).toMap();
            if (row.value("status") != "add" || row.value("assetId") != expected.value("assetId") ||
                row.value("resolvedPath") != expected.value("resolvedPath") || row.value("stamp") != expected.value("stamp"))
                return QStringLiteral("所选条目或来源已变化，请重新预演");
        }
        return {};
    });
}

QVariantMap ProjectCatalog::stageLibraryImport(State &state, const QString &id, const QStringList &paths,
                                               const QString &projectId, const QString &taskId,
                                               const QVariantMap &task, bool review)
{
    if (paths.isEmpty() || paths.size() > 200) return {{"error", QStringLiteral("每次请选择 1–200 项资料")}};
    const auto lib = findEntry(state.libraries, "id", id);
    if (lib == state.libraries.end()) return {{"error", QStringLiteral("资料库已移除")}};
    if (!task.isEmpty() && (taskId.isEmpty() || task.value("state") != QStringLiteral("完成")))
        return {{"error", QStringLiteral("已完成的来源任务不可用")}};

    QSet<QString> wanted;
    for (const auto &path : paths) wanted.insert(pathKey(path));
    QHash<QString, QVariantMap> sources;
    if (task.isEmpty() || !projectId.isEmpty()) {
        const auto error = librarySources(state.projects, projectId, taskId, wanted, sources);
        if (task.isEmpty() && !error.isEmpty()) return {{"error", error}};
    }
    QSet<QString> confirmed;
    if (!task.isEmpty()) {
        const QFileInfo directory(task.value("directory").toString());
        for (const auto &entry : task.value("outputs").toList()) {
            auto ref = entry.toMap();
            const auto path = ref.value("path").toString();
            const auto key = pathKey(path);
            if (!wanted.contains(key) || !isTaskOutput(directory, QFileInfo(path)) || !matchesOutput(path, ref))
                continue;
            confirmed.insert(key);
            if (sources.value(key).isEmpty()) {
                ref["assetId"] = assetId("artifact", taskId, path);
                ref["kind"] = "artifact";
                ref["projectId"] = projectId;
                sources.insert(key, ref);
            }
        }
    }

    auto members = lib->toMap().value("members").toStringList();
    QVariantList rows;
    QSet<QString> seen;
    for (const auto &raw : paths) {
        const auto path = QDir::cleanPath(comparableTaskPath(raw));
        const auto location = pathKey(path);
        QVariantMap row{{"path", path}, {"status", "unavailable"}};
        QString reason;
        if (seen.contains(location)) {
            row["status"] = "duplicate";
            rows.append(row);
            continue;
        }
        seen.insert(location);
        if (!task.isEmpty() && !confirmed.contains(location))
            reason = QStringLiteral("选中的产物缺失、已变化或缺少生成记录，请重新打开任务结果");
        else if (path.size() > 32767 || !usableReference(path) ||
                 (review && !referenceIssue({{"path", path}}).isEmpty()))
            reason = QStringLiteral("路径缺失、不可读取或经过链接");
        const auto source = sources.value(location);
        if (reason.isEmpty() && source.isEmpty() && !projectId.isEmpty())
            reason = QStringLiteral("项目引用已变更，请重新打开项目");
        if (reason.isEmpty() && !taskId.isEmpty() && !matchesOutput(path, source))
            reason = QStringLiteral("产物已变化或缺少生成记录，请从文件选择器引用当前文件");
        if (!reason.isEmpty()) {
            row["reason"] = review ? reason : QStringLiteral("%1：%2").arg(reason, path);
            rows.append(row);
            continue;
        }

        const auto direct = assetId("library-file", {}, path);
        auto key = direct;
        QVariantMap asset{{"path", path}, {"originalPath", path}, {"kind", "file"}};
        if (!source.isEmpty()) {
            key = source.value("assetId").toString();
            asset["projectId"] = source.value("projectId");
            asset["kind"] = source.value("kind");
            if (!taskId.isEmpty()) {
                asset["taskId"] = taskId;
                asset["bytes"] = source.value("bytes");
                asset["modifiedMs"] = source.value("modifiedMs");
                if (source.contains("searchOrigin")) asset["searchOrigin"] = source.value("searchOrigin");
            }
        } else if (!sources.contains(location)) {
            QString existing;
            for (auto it = state.assets.cbegin(); it != state.assets.cend(); ++it) {
                const auto known = it->toMap();
                if (known.value("kind") != "artifact" && sameInputPath(known.value("path").toString(), path)) {
                    if (!existing.isEmpty()) { existing.clear(); break; }
                    existing = it.key();
                }
            }
            if (!existing.isEmpty()) key = existing;
        }

        const bool promote = !source.isEmpty() && taskId.isEmpty() &&
            state.assets.value(direct).toMap().value("kind") == "file";
        const bool existing = members.contains(key) || (promote && members.contains(direct));
        const auto stored = state.assets.value(key, asset).toMap();
        row["resolvedPath"] = stored.value("path");
        if (existing) {
            row["status"] = "existing";
            if (review) {
                rows.append(row);
                continue;
            }
        } else if (members.size() >= 200) {
            row["reason"] = QStringLiteral("资料库已达到 200 项上限");
            rows.append(row);
            continue;
        }
        if (review && !referenceIssue(stored).isEmpty()) {
            row["reason"] = QStringLiteral("共享引用的当前位置不可使用");
            rows.append(row);
            continue;
        }

        if (promote) {
            // A manually chosen file can later acquire its existing project asset identity.
            for (auto &item : state.libraries) {
                auto library = item.toMap();
                auto ids = library.value("members").toStringList();
                if (!replaceMemberId(ids, direct, key)) continue;
                library["members"] = ids;
                auto tagMap = library.value("memberTags").toMap();
                if (tagMap.contains(direct)) {
                    auto labels = tagMap.value(key).toStringList();
                    labels.append(tagMap.take(direct).toStringList());
                    labels.removeDuplicates();
                    tagMap[key] = labels;
                    storeMemberTags(library, tagMap);
                }
                item = library;
            }
            replaceMemberId(members, direct, key);
            state.assets.remove(direct);
        }
        if (!state.assets.contains(key)) state.assets.insert(key, asset);
        if (!members.contains(key)) members.append(key);
        if (!existing) {
            const QFileInfo file(path), resolved(stored.value("path").toString());
            row["status"] = "add";
            row["assetId"] = key;
            row["stamp"] = QStringLiteral("%1/%2/%3/%4").arg(file.isDir() ? -1 : file.size())
                .arg(file.lastModified().toMSecsSinceEpoch()).arg(resolved.isDir() ? -1 : resolved.size())
                .arg(resolved.lastModified().toMSecsSinceEpoch());
        }
        rows.append(row);
    }
    auto library = lib->toMap();
    library["members"] = members;
    *lib = library;
    return {{"rows", rows}};
}

QString ProjectCatalog::removeLibraryMember(const QString &id, const QString &asset) const
{
    return removeLibraryReferences(id, {asset});
}

QString ProjectCatalog::libraryCatalogRevision() const
{
    return LibraryInputIdentity::observe(QDir(m_directory).absoluteFilePath(CatalogName));
}

QString ProjectCatalog::removeReviewedLibraryMember(const QString &id, const QString &asset, const QString &path,
                                                     const QStringList &tags, const QString &revision) const
{
    if (asset.isEmpty() || path.isEmpty() || revision.isEmpty()) return QStringLiteral("无法核对待移出的资料库引用");
    return removeLibraryReferences(id, {asset}, {}, MemberReview{path, tags, revision});
}

QVariantMap ProjectCatalog::libraryReferenceIssues(const QString &id) const
{
    State state;
    if (const auto error = readState(state); !error.isEmpty()) return {{"error", error}};
    const auto lib = findEntry(state.libraries, "id", id);
    if (lib == state.libraries.end()) return {{"error", QStringLiteral("资料库已移除")}};
    const auto members = lib->toMap().value("members").toStringList();
    QVariantList issues;
    for (const auto &asset : members) {
        const auto reference = state.assets.value(asset).toMap();
        const auto issue = referenceIssue(reference);
        if (!issue.isEmpty())
            issues.append(QVariantMap{{"assetId", asset}, {"path", reference.value("path")},
                                      {"kind", reference.value("kind")}, {"issue", issue}});
    }
    return {{"checked", members.size()}, {"issues", issues}};
}

QString ProjectCatalog::relinkLibraryReference(const QString &id, const QString &asset, const QString &previous,
                                             QString replacement, QVariantList &projects) const
{
    replacement = QDir::cleanPath(comparableTaskPath(replacement));
    if (!QDir::isAbsolutePath(replacement) || replacement.size() > 32767)
        return QStringLiteral("请选择本地文件或文件夹");
    return edit([&](State &state) -> QString {
        const auto lib = findEntry(state.libraries, "id", id);
        const auto ref = state.assets.find(asset);
        if (lib == state.libraries.end() || !lib->toMap().value("members").toStringList().contains(asset) ||
            ref == state.assets.end() || ref->toMap().value("path") != previous)
            return QStringLiteral("资料库引用已变更，请重新检查");
        const auto reference = ref->toMap();
        if (referenceIssue(reference).isEmpty()) return QStringLiteral("原引用已恢复，请重新检查");
        auto candidate = reference;
        candidate["path"] = replacement;
        const auto issue = referenceIssue(candidate);
        if (issue == "changed") return QStringLiteral("选定文件的大小或修改时间与原产物记录不符");
        if (!issue.isEmpty()) return QStringLiteral("请选择可读取、不经过链接的本地文件或文件夹");
        return relinkLibraryAsset(state, asset, replacement, true);
    }, &projects);
}

QString ProjectCatalog::relinkLibraryAsset(State &state, const QString &asset, const QString &replacement, bool apply)
{
    const auto location = pathKey(replacement);
    for (const auto &entry : state.libraries) {
        const auto members = entry.toMap().value("members").toStringList();
        if (!members.contains(asset)) continue;
        for (const auto &other : members) {
            if (other != asset && pathKey(state.assets.value(other).toMap().value("path").toString()) == location)
                return QStringLiteral("有资料库已引用这个位置");
        }
    }
    auto ref = state.assets.find(asset);
    auto reference = ref->toMap();
    if (reference.value("kind") == "projectInput")
        return relocateInput(state, reference.value("projectId").toString(), reference.value("path").toString(),
                             replacement, apply);
    if (apply) {
        reference["path"] = replacement;
        *ref = reference;
    }
    return {};
}

namespace {
QString validateRelocationRoots(QString &oldRoot, QString &newRoot)
{
    oldRoot = QDir::cleanPath(comparableTaskPath(oldRoot.trimmed()));
    newRoot = QDir::cleanPath(comparableTaskPath(newRoot));
    if (!QDir::isAbsolutePath(oldRoot) || !QDir::isAbsolutePath(newRoot) ||
        oldRoot.size() > 32767 || newRoot.size() > 32767 ||
        oldRoot.startsWith("//") || newRoot.startsWith("//"))
        return QStringLiteral("请输入旧目录的本地绝对路径，并选择本地新目录");
    if (pathKey(oldRoot) == pathKey(newRoot))
        return QStringLiteral("新旧目录需要不同");
    if (!referenceIssue({{"path", newRoot}}).isEmpty() || !QFileInfo(newRoot).isDir())
        return QStringLiteral("新目录需要可读取，且不能经过链接");
    return {};
}
}

QVariantMap ProjectCatalog::relocationCandidate(State &state, const QString &asset,
                                                const QString &oldRoot, const QString &newRoot)
{
    auto ref = state.assets.value(asset).toMap();
    const auto path = ref.value("path").toString();
    const auto relative = QDir(oldRoot).relativeFilePath(comparableTaskPath(path));
    if (relative == ".." || relative.startsWith("../") || QDir::isAbsolutePath(relative) ||
        referenceIssue(ref).isEmpty())
        return {};
    const auto replacement = QDir::cleanPath(QDir(newRoot).filePath(relative));
    ref["path"] = replacement;
    const auto issue = referenceIssue(ref);
    const auto error = issue.isEmpty() ? relinkLibraryAsset(state, asset, replacement, false) : QString{};
    const QFileInfo target(replacement);
    const bool ready = issue.isEmpty() && error.isEmpty();
    return {{"assetId", asset}, {"path", path}, {"replacement", replacement}, {"issue", issue},
            {"error", error}, {"ready", ready},
            {"stamp", ready ? QStringLiteral("%1/%2").arg(target.isDir() ? -1 : target.size())
                .arg(target.lastModified().toMSecsSinceEpoch()) : QString{}}};
}

QVariantMap ProjectCatalog::previewLibraryRelocation(const QString &id, QString oldRoot, QString newRoot) const
{
    if (const auto error = validateRelocationRoots(oldRoot, newRoot); !error.isEmpty()) return {{"error", error}};
    State state;
    if (const auto error = readState(state); !error.isEmpty()) return {{"error", error}};
    const auto library = findEntry(state.libraries, "id", id);
    if (library == state.libraries.end()) return {{"error", QStringLiteral("资料库已移除")}};
    QVariantList rows;
    QSet<QString> targets;
    for (const auto &asset : library->toMap().value("members").toStringList()) {
        auto row = relocationCandidate(state, asset, oldRoot, newRoot);
        if (row.isEmpty()) continue;
        if (row.value("ready").toBool()) {
            const auto key = pathKey(row.value("replacement").toString());
            if (targets.contains(key)) {
                row["ready"] = false;
                row["error"] = QStringLiteral("多个引用指向同一候选位置");
            }
            targets.insert(key);
        }
        rows.append(row);
    }
    return {{"rows", rows}};
}

QString ProjectCatalog::relocateLibraryReferences(const QString &id, QString oldRoot, QString newRoot,
                                                  const QVariantMap &selection, QVariantList &projects) const
{
    if (selection.isEmpty() || selection.size() > 200) return QStringLiteral("每次请选择 1–200 项资料");
    return edit([&](State &state) -> QString {
        if (const auto error = validateRelocationRoots(oldRoot, newRoot); !error.isEmpty()) return error;
        const auto library = findEntry(state.libraries, "id", id);
        if (library == state.libraries.end()) return QStringLiteral("资料库已移除");
        const auto members = library->toMap().value("members").toStringList();
        for (auto it = selection.cbegin(); it != selection.cend(); ++it) {
            const auto asset = it.key();
            if (!members.contains(asset)) return QStringLiteral("有引用已从资料库移除，请重新预演");
            const auto candidate = relocationCandidate(state, asset, oldRoot, newRoot);
            const auto expected = it->toMap();
            if (!candidate.value("ready").toBool() || candidate.value("path") != expected.value("path") ||
                candidate.value("replacement") != expected.value("replacement") ||
                candidate.value("stamp") != expected.value("stamp"))
                return QStringLiteral("有引用或候选位置已变化，请重新预演");
            if (const auto error = relinkLibraryAsset(state, asset, candidate.value("replacement").toString(), true);
                !error.isEmpty()) return error;
        }
        return {};
    }, &projects);
}

QString ProjectCatalog::removeCheckedLibraryMembers(const QString &id, const QVariantMap &paths) const
{
    return removeLibraryReferences(id, paths.keys(), paths);
}

QString ProjectCatalog::removeLibraryReferences(const QString &id, const QStringList &assets,
                                                const QVariantMap &checked,
                                                const std::optional<MemberReview> &reviewedMember) const
{
    if (assets.isEmpty() || assets.size() > 200) return QStringLiteral("每次请选择 1–200 项资料");
    std::unique_ptr<QLockFile> lock;
    return edit([&](State &state) -> QString {
        const auto lib = findEntry(state.libraries, "id", id);
        if (lib == state.libraries.end()) return QStringLiteral("资料库已移除");
        auto row = lib->toMap();
        auto members = row.value("members").toStringList();
        for (const auto &asset : assets) {
            if (!members.removeAll(asset)) return QStringLiteral("成员已从资料库移除，请重新检查");
            // Compare what this dialog showed, under the same catalogue lock that commits removal.
            // This is a reference operation, not a disk-file deletion; never inspect or open its contents.
            if (reviewedMember && libraryCatalogRevision() != reviewedMember->revision)
                return QStringLiteral("资料库在确认期间已重新保存，未移出。请关闭后重新核对。");
            if (reviewedMember &&
                (state.assets.value(asset).toMap().value("path").toString() != reviewedMember->path ||
                 row.value("memberTags").toMap().value(asset).toStringList() != reviewedMember->tags))
                return QStringLiteral("这项引用的位置或标签已变化，未移出。请关闭后重新核对。");
            if (!checked.isEmpty()) {
                const auto reference = state.assets.value(asset).toMap();
                if (reference.value("path") != checked.value(asset) || referenceIssue(reference).isEmpty())
                    return QStringLiteral("有引用已恢复或变更，请重新检查");
            }
        }
        if (row.value("indexEnabled").toBool()) {
            lock = lockLibraryIndex(id);
            if (!lock) return QStringLiteral("资料库索引正在使用，请稍后重试");
            if (const auto error = clearProjectIndex(libraryIndexPath(id)); !error.isEmpty()) return error;
        }
        row["members"] = members;
        auto tags = row.value("memberTags").toMap();
        for (const auto &asset : assets) tags.remove(asset);
        storeMemberTags(row, tags);
        *lib = row;
        pruneLibraryAssets(state.libraries, state.assets);
        return {};
    });
}

QString ProjectCatalog::changeMemberTags(const QString &id, const QStringList &assets, const QString &label, bool add) const
{
    if (assets.isEmpty() || assets.size() > 200) return QStringLiteral("每次请选择 1–200 项资料");
    const auto name = label.trimmed().normalized(QString::NormalizationForm_C);
    if (!validTag(name)) return QStringLiteral("标签需要 1–40 个字符，请使用单行文字");
    return edit([&](State &state) -> QString {
        const auto lib = findEntry(state.libraries, "id", id);
        if (lib == state.libraries.end()) return QStringLiteral("资料库已移除");
        auto row = lib->toMap();
        const auto members = row.value("members").toStringList();
        auto tagMap = row.value("memberTags").toMap();
        for (const auto &asset : assets) {
            if (!members.contains(asset)) return QStringLiteral("有成员已从资料库移除，请重新选择");
            auto labels = tagMap.value(asset).toStringList();
            if (add) {
                if (!labels.contains(name)) labels.append(name);
            } else labels.removeAll(name);
            if (labels.isEmpty()) tagMap.remove(asset);
            else tagMap[asset] = labels;
        }
        storeMemberTags(row, tagMap);
        *lib = row;
        return {};
    });
}

QString ProjectCatalog::normalizeFileQuery(const QVariantMap &fields, QVariantMap &normalized)
{
    normalized.clear();
    const auto noExtension = fields.value("noExtension", false);
    if (noExtension.metaType().id() != QMetaType::Bool)
        return QStringLiteral("无效的扩展名条件");

    struct TextField { const char *key; qsizetype limit; };
    constexpr TextField textFields[]{
        {"name", 255}, {"pathFragment", 1024}, {"extension", 40},
        {"minBytes", 19}, {"maxBytes", 19}, {"startDate", 10}, {"endDate", 10}};
    for (const auto &field : textFields) {
        const auto raw = fields.value(field.key, QString{});
        const auto text = raw.toString().trimmed();
        if (raw.metaType().id() != QMetaType::QString || text.size() > field.limit)
            return QStringLiteral("文件查询条件格式无效或过长");
        if (!text.isEmpty()) normalized.insert(field.key, text);
    }
    if (noExtension.toBool()) normalized.insert("noExtension", true);
    for (auto it = fields.cbegin(); it != fields.cend(); ++it) {
        if (it.key() != "noExtension" && std::none_of(std::begin(textFields), std::end(textFields), [&](const auto &field) {
            return it.key() == field.key;
        })) return QStringLiteral("文件查询包含未知条件");
    }
    auto suffix = normalized.value("extension").toString();
    if (!suffix.isEmpty()) {
        if (suffix.startsWith('.')) suffix.remove(0, 1);
        if (noExtension.toBool() || suffix.isEmpty() || suffix.contains('.') || suffix.contains('/') || suffix.contains('\\'))
            return QStringLiteral("请输入单个扩展名，或选择无扩展名");
    }

    qint64 sizes[2]{-1, -1};
    static const QRegularExpression sizePattern("^[0-9]{1,19}$");
    const char *sizeKeys[]{"minBytes", "maxBytes"};
    for (int i = 0; i < 2; ++i) {
        const auto text = normalized.value(sizeKeys[i]).toString();
        if (text.isEmpty()) continue;
        bool valid = false;
        sizes[i] = text.toLongLong(&valid);
        if (!valid || !sizePattern.match(text).hasMatch())
            return QStringLiteral("文件大小请输入非负的整数字节数");
    }
    if (sizes[0] >= 0 && sizes[1] >= 0 && sizes[0] > sizes[1])
        return QStringLiteral("最小文件大小不能大于最大文件大小");

    QDate dates[2];
    static const QRegularExpression datePattern("^[0-9]{4}-[0-9]{2}-[0-9]{2}$");
    const char *dateKeys[]{"startDate", "endDate"};
    for (int i = 0; i < 2; ++i) {
        const auto text = normalized.value(dateKeys[i]).toString();
        if (text.isEmpty()) continue;
        dates[i] = QDate::fromString(text, Qt::ISODate);
        if (!dates[i].isValid() || !datePattern.match(text).hasMatch())
            return QStringLiteral("修改日期请输入有效的 YYYY-MM-DD");
    }
    if (dates[0].isValid() && dates[1].isValid() && dates[0] > dates[1])
        return QStringLiteral("起始修改日期不能晚于结束修改日期");
    if (normalized.isEmpty()) return QStringLiteral("请至少填写一项文件查询条件");
    return {};
}

QVariantMap ProjectCatalog::readLocalWorkflow(const QString &source)
{
    const auto path = QDir::fromNativeSeparators(source);
    if (!localWorkflowPath(path))
        return {{"error", QStringLiteral("请选择本机绝对路径的 JSON 工作流文件")}};
    const QFileInfo info(path);
    if (!info.isFile() || !usableReference(path))
        return {{"error", QStringLiteral("工作流已移动、删除或路径不可用：%1").arg(path)}};
    QFile file(path);
    if (info.size() > MaxWorkflowBytes || !file.open(QIODevice::ReadOnly))
        return {{"error", QStringLiteral("工作流不可读或超过 1 MiB：%1").arg(path)}};
    const auto bytes = file.read(MaxWorkflowBytes + 1);
    if (file.error() != QFileDevice::NoError || bytes.size() > MaxWorkflowBytes)
        return {{"error", QStringLiteral("工作流读取失败或超过 1 MiB：%1").arg(path)}};
    // Node semantics remain owned by the normal read-only worker preview.
    const auto document = QJsonDocument::fromJson(bytes);
    const auto graph = document.toVariant().toMap();
    const auto nodes = graph.value("nodes");
    if (graph.size() != 2 || graph.value("version").metaType().id() == QMetaType::QString ||
        graph.value("version").metaType().id() == QMetaType::Bool || graph.value("version").toDouble() != 1 ||
        nodes.metaType().id() != QMetaType::QVariantList || nodes.toList().isEmpty() || nodes.toList().size() > 32)
        return {{"error", QStringLiteral("工作流 JSON 无效：需要版本 1 和 1–32 个节点。%1").arg(path)}};
    const auto fingerprint = QCryptographicHash::hash(document.toJson(QJsonDocument::Compact), QCryptographicHash::Sha256);
    return {{"url", QUrl::fromLocalFile(path)}, {"text", QString::fromUtf8(bytes)},
            {"fingerprint", QString::fromLatin1(fingerprint.toHex())}};
}

QString ProjectCatalog::rememberLibraryWorkflow(const QString &id, const QString &source, const QString &previewedText) const
{
    const auto path = QDir::fromNativeSeparators(source);
    const auto result = readLocalWorkflow(path);
    if (result.contains("error")) return result.value("error").toString();
    if (!previewedText.isNull() && result.value("text").toString() != previewedText)
        return QStringLiteral("工作流在预演后已变化，请重新预演再收藏");
    return edit([&](State &state) -> QString {
        const auto library = findEntry(state.libraries, "id", id);
        if (library == state.libraries.end()) return QStringLiteral("资料库已移除");
        auto row = library->toMap();
        auto refs = row.value("savedWorkflows").toStringList();
        auto fingerprints = row.value("workflowFingerprints").toMap();
        const auto digest = result.value("fingerprint").toString();
        const auto existing = std::find_if(refs.cbegin(), refs.cend(), [&](const QString &ref) { return sameInputPath(ref, path); });
        if (existing != refs.cend()) {
            if (fingerprints.contains(*existing) && fingerprints.value(*existing).toString() != digest)
                return QStringLiteral("与原收藏的工作流内容不一致；如需更换，请先移除原收藏再收藏新版本");
            fingerprints.insert(*existing, digest);
        } else {
            if (refs.size() >= MaxSavedWorkflows) return QStringLiteral("每个资料库最多收藏 24 个工作流");
            refs.append(path);
            fingerprints.insert(path, digest);
        }
        row["savedWorkflows"] = refs;
        row["workflowFingerprints"] = fingerprints;
        *library = row;
        return {};
    });
}

QString ProjectCatalog::setLibraryWorkflowLabel(const QString &id, const QString &path, const QString &label) const
{
    const auto display = label.trimmed();
    if (display.size() > 64 || std::any_of(label.cbegin(), label.cend(), unsafeLabelChar))
        return QStringLiteral("收藏名不能超过 64 个字符，也不能包含换行或控制字符");
    const auto requested = QDir::fromNativeSeparators(path);
    return edit([&](State &state) -> QString {
        const auto library = findEntry(state.libraries, "id", id);
        if (library == state.libraries.end()) return QStringLiteral("资料库已移除");
        auto row = library->toMap();
        const auto refs = row.value("savedWorkflows").toStringList();
        const auto match = std::find_if(refs.cbegin(), refs.cend(), [&](const QString &ref) { return sameInputPath(ref, requested); });
        if (match == refs.cend()) return QStringLiteral("收藏已移除或已更换位置，请刷新后重试");
        auto names = row.value("workflowLabels").toMap();
        if (display.isEmpty()) names.remove(*match);
        else names.insert(*match, display);
        if (names.isEmpty()) row.remove("workflowLabels");
        else row["workflowLabels"] = names;
        *library = row;
        return {};
    });
}

QString ProjectCatalog::forgetLibraryWorkflow(const QString &id, const QString &path) const
{
    return edit([&](State &state) -> QString {
        const auto library = findEntry(state.libraries, "id", id);
        if (library == state.libraries.end()) return QStringLiteral("资料库已移除");
        auto row = library->toMap();
        auto refs = row.value("savedWorkflows").toStringList();
        auto fingerprints = row.value("workflowFingerprints").toMap();
        const auto previous = QDir::fromNativeSeparators(path);
        const auto match = std::find_if(refs.begin(), refs.end(), [&](const QString &ref) { return sameInputPath(ref, previous); });
        if (match == refs.end()) return QStringLiteral("本库未收藏这个工作流");
        auto names = row.value("workflowLabels").toMap();
        names.remove(*match);
        if (names.isEmpty()) row.remove("workflowLabels");
        else row["workflowLabels"] = names;
        fingerprints.remove(*match);
        refs.erase(match);
        if (fingerprints.isEmpty()) row.remove("workflowFingerprints");
        else row["workflowFingerprints"] = fingerprints;
        if (refs.isEmpty()) row.remove("savedWorkflows");
        else row["savedWorkflows"] = refs;
        *library = row;
        return {};
    });
}

QString ProjectCatalog::relocateLibraryWorkflow(const QString &id, const QString &oldPath, const QString &newPath) const
{
    const auto previous = QDir::fromNativeSeparators(oldPath);
    const auto replacement = QDir::fromNativeSeparators(newPath);
    return edit([&](State &state) -> QString {
        const auto library = findEntry(state.libraries, "id", id);
        if (library == state.libraries.end()) return QStringLiteral("资料库已移除");
        auto row = library->toMap();
        auto refs = row.value("savedWorkflows").toStringList();
        const auto match = std::find_if(refs.begin(), refs.end(), [&](const QString &ref) { return sameInputPath(ref, previous); });
        if (match == refs.end()) return QStringLiteral("当前资料库已不再收藏原路径，请刷新后重试");
        if (sameInputPath(*match, replacement)) return QStringLiteral("所选位置与原位置相同");
        for (const auto &ref : std::as_const(refs))
            if (sameInputPath(ref, replacement)) return QStringLiteral("该位置已是本库的另一条收藏，未修改原收藏");
        const auto candidate = readLocalWorkflow(replacement);
        if (candidate.contains("error")) return candidate.value("error").toString();
        auto fingerprints = row.value("workflowFingerprints").toMap();
        auto digest = fingerprints.value(*match).toString();
        if (digest.isEmpty()) {
            // Legacy v5 only stored paths. Never guess by filename or accept a
            // lookalike when the original has already disappeared.
            digest = readLocalWorkflow(*match).value("fingerprint").toString();
            if (digest.isEmpty())
                return QStringLiteral("旧收藏未记录内容指纹，且原文件不可读。请先恢复原位置，或预演并重新收藏新文件。");
        }
        if (digest != candidate.value("fingerprint").toString())
            return QStringLiteral("所选文件与原收藏的工作流内容不一致，未修改收藏。如是改编版本，请单独预演并收藏。");
        fingerprints.remove(*match);
        auto names = row.value("workflowLabels").toMap();
        if (names.contains(*match)) {
            const auto name = names.take(*match);
            names.insert(replacement, name);
            row["workflowLabels"] = names;
        }
        *match = replacement;  // preserve ordering; do not merge unrelated references
        fingerprints.insert(replacement, digest);
        row["savedWorkflows"] = refs;
        row["workflowFingerprints"] = fingerprints;
        *library = row;
        return {};
    });
}

QVariantMap ProjectCatalog::libraryWorkflow(const QString &id, const QString &path) const
{
    State state;
    if (const auto error = readState(state); !error.isEmpty()) return {{"error", error}};
    const auto library = findEntry(state.libraries, "id", id);
    if (library != state.libraries.end()) {
        const auto refs = library->toMap().value("savedWorkflows").toStringList();
        for (const auto &ref : refs) {
            if (sameInputPath(ref, QDir::fromNativeSeparators(path))) return readLocalWorkflow(ref);
        }
    }
    return {{"error", QStringLiteral("当前资料库未收藏这个工作流，请刷新后重试")}};
}

QVariantMap ProjectCatalog::saveLibraryQuery(const QString &id, const QString &display, const QVariantMap &filter,
                                             const QVariantMap &fields) const
{
    const auto name = display.trimmed().normalized(QString::NormalizationForm_C);
    if (!validQueryName(name)) return {{"error", QStringLiteral("查询名称需要 1–60 个字符，请用单行文字")}};
    if (!validQueryFilter(filter)) return {{"error", QStringLiteral("查询的来源或标签条件无效")}};
    QVariantMap normalized;
    if (const auto error = normalizeFileQuery(fields, normalized); !error.isEmpty()) return {{"error", error}};
    const auto queryId = TaskStore::newId();
    const auto error = edit([&](State &state) -> QString {
        const auto library = findEntry(state.libraries, "id", id);
        if (library == state.libraries.end()) return QStringLiteral("资料库已移除");
        auto row = library->toMap();
        auto queries = row.value("savedQueries").toList();
        if (queries.size() >= MaxSavedQueries) return QStringLiteral("每个资料库最多保存 24 条查询");
        const auto duplicate = std::any_of(queries.cbegin(), queries.cend(), [&](const auto &entry) {
            return entry.toMap().value("name").toString().toCaseFolded() == name.toCaseFolded();
        });
        if (duplicate) return QStringLiteral("本库已有同名查询");
        queries.append(QVariantMap{{"id", queryId}, {"name", name}, {"filter", filter}, {"fields", normalized}});
        row["savedQueries"] = queries;
        *library = row;
        return {};
    });
    return error.isEmpty() ? QVariantMap{{"id", queryId}} : QVariantMap{{"error", error}};
}

QString ProjectCatalog::removeLibraryQuery(const QString &id, const QString &queryId) const
{
    return edit([&](State &state) -> QString {
        const auto library = findEntry(state.libraries, "id", id);
        if (library == state.libraries.end()) return QStringLiteral("资料库已移除");
        auto row = library->toMap();
        auto queries = row.value("savedQueries").toList();
        const auto query = findEntry(queries, "id", queryId);
        if (query == queries.end()) return QStringLiteral("已保存的查询不存在");
        queries.erase(query);
        if (queries.isEmpty()) row.remove("savedQueries");
        else row["savedQueries"] = queries;
        *library = row;
        return {};
    });
}

QVariantMap ProjectCatalog::savedLibraryQueryScope(const QString &id, const QString &queryId) const
{
    const auto view = libraryView();
    if (view.contains("error")) return view;
    auto libraries = view.value("libraries").toList();
    const auto library = findEntry(libraries, "id", id);
    if (library == libraries.end()) return {{"error", QStringLiteral("资料库已移除")}};
    const auto row = library->toMap();
    auto queries = row.value("savedQueries").toList();
    const auto query = findEntry(queries, "id", queryId);
    if (queryId.isEmpty() || query == queries.end())
        return {{"error", QStringLiteral("动态集合对应的查询已移除")}};
    const auto saved = query->toMap();
    const auto filter = saved.value("filter").toMap();
    QStringList shown;
    for (const auto &member : filterMembers(row.value("members").toList(), filter))
        shown.append(member.toMap().value("assetId").toString());
    auto scope = resolveLibraryInputs(id, {}, filter, shown, true, nullptr, true);
    if (scope.contains("error")) return scope;
    scope["filter"] = filter;
    scope["shown"] = shown;
    scope["fields"] = saved.value("fields");
    return scope;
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
    // A study batch is transient. Never replace a library's persistent FTS
    // cache with just the copies the user confirmed in the intake dialog.
    if (filter.contains("studyBatch")) {
        const auto batch = filter.value("studyBatch").toMap();
        const auto selection = batch.value("selection").toMap();
        if (batch.value("library") != id || batch.value("task").toString().isEmpty() ||
            selection.isEmpty() || selection.size() > 12)
            return {{"error", QStringLiteral("本批副本范围无效，请返回资料库重新选择")}};
        auto scope = resolveLibraryInputs(id, {}, filter, shown, true, &selection);
        if (!scope.contains("error")) scope["indexEnabled"] = false;
        return scope;
    }
    return resolveLibraryInputs(id, {}, filter, shown, true);
}

QVariantMap ProjectCatalog::selectedLibraryInputs(const QString &id, const QVariantMap &filter, const QStringList &shown,
                                                 const QVariantMap &selection) const
{
    if (selection.isEmpty() || selection.size() > 200)
        return {{"error", QStringLiteral("请选择 1–200 项资料")}};
    return resolveLibraryInputs(id, {}, filter, shown, false, &selection);
}

// All four Library -> workspace entry points must prove the same ordered view
// and selected id/path pairs. A catalog is atomically replaced on each save:
// observing both sides also covers remove/readd with the same deterministic id.
// Conservatively invalidate a pending handoff after unrelated catalog saves.
QVariantMap ProjectCatalog::libraryInputReceipt(const QString &id, const QVariantMap &filter,
                                               const QStringList &shown, const QVariantMap &selection) const
{
    if (!validQueryFilter(filter) || shown.isEmpty() || shown.size() > 200 || selection.isEmpty() ||
        selection.size() > shown.size() || QSet<QString>(shown.cbegin(), shown.cend()).size() != shown.size())
        return {{"error", QStringLiteral("请选择当前列表中的 1–200 项资料")}};
    const auto before = libraryCatalogRevision();
    if (before.isEmpty())
        return {{"error", QStringLiteral("无法核对本地资料库的文件身份，请刷新列表后重试。")}};
    QStringList stamps;
    auto result = resolveLibraryInputs(id, {}, filter, shown, false, &selection, false, &stamps);
    if (result.contains("error")) return result;
    if (before != libraryCatalogRevision())
        return {{"error", QStringLiteral("核对期间资料库已重新保存，请刷新列表后重试。")}};
    result["catalogStamp"] = before;
    result["inputStamps"] = stamps;
    return result;
}

QVariantMap ProjectCatalog::resolveLibraryInputs(const QString &id, const QString &asset, const QVariantMap &filter,
                                                const std::optional<QStringList> &shown, bool skipUnavailable,
                                                const QVariantMap *selection, bool localOnly, QStringList *inputStamps) const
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
        if (selection) {
            for (auto it = selection->cbegin(); it != selection->cend(); ++it) {
                if (!ids.contains(it.key()))
                    return {{"error", QStringLiteral("所选成员已离开当前资料库或筛选范围，请重新勾选。\n%1")
                        .arg(it.value().toString())}};
            }
        }
        if (ids != *shown) return {{"error", QStringLiteral("资料库成员或筛选结果已变化，请刷新列表后重试")}};
    }
    if (selection) ids.removeIf([&](const QString &key) { return !selection->contains(key); });
    QStringList paths;
    QSet<QString> seen;
    QVariantList issues;
    QVariantMap origins;
    int skipped = 0;
    for (const auto &key : ids) {
        const auto ref = state.assets.value(key).toMap();
        const auto path = ref.value("path").toString();
        if (localOnly && (comparableTaskPath(path).startsWith("//") || comparableTaskPath(path).startsWith(':'))) {
            ++skipped;
            if (issues.size() < 8)
                issues.append(QVariantMap{{"path", path}, {"reason", QStringLiteral("动态集合不读取网络位置")}});
            continue;
        }
        if (selection) {
            if (skipUnavailable && (ref.value("kind") != "artifact" ||
                ref.value("taskId") != filter.value("studyBatch").toMap().value("task") ||
                !path.endsWith(".pdf", Qt::CaseInsensitive)))
                return {{"error", QStringLiteral("本批副本的来源已变化，请返回资料库重新选择")}};
            const auto previous = selection->value(key).toString();
            if (previous != path)
                return {{"error", QStringLiteral("所选引用的位置已变化，请核对新位置后重新勾选。\n%1\n→ %2")
                    .arg(previous, path)}};
            static const QHash<QString, QString> reasons{
                {"missing", QStringLiteral("所选文件或文件夹已移走或删除")},
                {"changed", QStringLiteral("所选任务产物已变化")},
                {"denied", QStringLiteral("所选路径访问被拒绝")},
                {"unsafe", QStringLiteral("所选路径经过链接或类型不受支持")},
                {"remote", QStringLiteral("所选路径位于网络位置")}
            };
            // Stamp before and after admission: a replaced reference cannot be
            // admitted with one object's type/record and another object's ID.
            if (inputStamps && !LibraryInputIdentity::localPath(path))
                return {{"error", QStringLiteral("所选位置不支持本地身份核对，未载入。\n%1").arg(path)}};
            const auto before = inputStamps ? LibraryInputIdentity::observe(path) : QString{};
            const auto issue = referenceIssue(ref);
            if (!issue.isEmpty())
                return {{"error", QStringLiteral("%1，请重新勾选。\n%2")
                    .arg(reasons.value(issue, QStringLiteral("所选路径暂时无法读取")), path)}};
            if (inputStamps) {
                if (before.isEmpty() || before != LibraryInputIdentity::observe(path))
                    return {{"error", QStringLiteral("文件身份无法核对或已变化，未载入。\n%1").arg(path)}};
                inputStamps->append(before); // one per selected reference, even if paths overlap
            }
        } else if (!usableReference(path) || (ref.value("kind") == "artifact" && !matchesOutput(path, ref))) {
            const auto reason = QStringLiteral("引用已失效或产物已变化");
            if (!skipUnavailable) return {{"error", reason + QStringLiteral("：") + path}};
            ++skipped;
            if (issues.size() < 8) issues.append(QVariantMap{{"path", path}, {"reason", reason}});
            continue;
        }
        const auto location = inputStamps ? path : pathKey(path);
        if (!seen.contains(location)) { seen.insert(location); paths.append(path); }
        if (skipUnavailable && ref.contains("searchOrigin")) origins.insert(location, ref.value("searchOrigin"));
    }
    if (skipUnavailable)
        return {{"paths", paths}, {"issues", issues}, {"skipped", skipped}, {"origins", origins},
                {"indexEnabled", lib->toMap().value("indexEnabled").toBool()}};
    return {{"paths", paths}};
}
