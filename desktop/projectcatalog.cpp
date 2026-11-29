#include "projectcatalog.h"
#include "outputpath.h"
#include "taskstore.h"

#include <QDir>
#include <QFile>
#include <QJsonDocument>
#include <QLockFile>
#include <QSaveFile>
#include <QSet>
#include <algorithm>

namespace {
constexpr auto CatalogName = "projects.json";
constexpr qint64 MaxCatalogSize = 12 * 1024 * 1024;

auto findEntry(QVariantList &items, const QString &field, const QString &id)
{
    return std::find_if(items.begin(), items.end(), [&](const QVariant &item) {
        return item.toMap().value(field).toString() == id;
    });
}
}

ProjectCatalog::ProjectCatalog(const QString &directory) : m_directory(directory) {}

QString ProjectCatalog::read(QVariantList &projects) const
{
    if (m_directory.isEmpty())
        return QStringLiteral("无法确定项目保存位置");
    QFile file(QDir(m_directory).filePath(CatalogName));
    if (!file.exists()) {
        projects.clear();
        return {};
    }
    if (!file.open(QIODevice::ReadOnly) || file.size() > MaxCatalogSize)
        return QStringLiteral("无法读取项目目录，或目录文件过大");
    const auto content = QJsonDocument::fromJson(file.read(MaxCatalogSize + 1)).toVariant().toMap();
    const QVariant value = content.value("projects");
    if (content.value("version").toInt() != 1 || value.metaType().id() != QMetaType::QVariantList)
        return QStringLiteral("项目目录格式无效");
    projects = value.toList();
    return {};
}

QString ProjectCatalog::update(QVariantList &projects, const std::function<QString(QVariantList &)> &change) const
{
    if (m_directory.isEmpty() || !QDir().mkpath(m_directory))
        return QStringLiteral("无法创建项目目录");
    QLockFile lock(QDir(m_directory).filePath("projects.lock"));
    if (!lock.tryLock(250))
        return QStringLiteral("项目正在另一窗口保存");
    QVariantList next;
    if (const auto error = read(next); !error.isEmpty())
        return error;
    if (const auto error = change(next); !error.isEmpty())
        return error;
    const auto data = QJsonDocument::fromVariant(QVariantMap{{"version", 1}, {"projects", next}})
                          .toJson(QJsonDocument::Compact);
    QSaveFile file(QDir(m_directory).filePath(CatalogName));
    if (data.size() > MaxCatalogSize || !file.open(QIODevice::WriteOnly) || file.write(data) != data.size() || !file.commit())
        return QStringLiteral("无法保存项目目录或已达容量上限");
    projects = std::move(next);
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
            next.append(QVariantMap{{"id", id}, {"name", name}, {"inputs", paths}, {"tasks", QVariantList{}}});
        } else {
            const auto entry = findEntry(next, "id", id);
            if (entry == next.end())
                return QStringLiteral("项目不存在或已移除");
            auto row = entry->toMap();
            row["name"] = name;
            row["inputs"] = paths;
            *entry = row;
        }
        return {};
    });
}

QString ProjectCatalog::remove(const QString &id, QVariantList &projects) const
{
    return update(projects, [&](QVariantList &next) -> QString {
        const auto entry = findEntry(next, "id", id);
        if (entry == next.end())
            return QStringLiteral("找不到项目");
        next.erase(entry);
        return {};
    });
}

QString ProjectCatalog::record(const QVariantMap &task, QVariantList &projects) const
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
        const auto position = findEntry(tasks, "taskId", task.value("taskId").toString());
        QVariantMap item;
        for (const auto *key : {"taskId", "title", "state", "outputs"})
            item.insert(key, task.value(key));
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
