#pragma once

#include "outputpath.h"

#include <QMap>

namespace HistoryReview {
inline QVariantMap compare(const QVariantMap &before, const QVariantMap &after)
{
    using Entries = QMap<QString, QVariantMap>;
    const auto collect = [](const QVariantMap &task, Entries &entries) {
        const auto outputRoot = QDir::cleanPath(comparableTaskPath(task.value("directory").toString()));
        const auto outputs = task.value("outputs").toList();
        if (task.value("state").toString() != "完成" || outputs.isEmpty() || outputs.size() > 10'000 ||
            !QDir::isAbsolutePath(outputRoot))
            return false;
        const auto rootKey = normalizedTaskPathKey(outputRoot);
        const auto prefix = rootKey.endsWith('/') ? rootKey : rootKey + '/';
        const QDir base(outputRoot);
        for (const auto &value : outputs) {
            const auto record = value.toMap();
            const auto path = QDir::cleanPath(comparableTaskPath(record.value("path").toString()));
            if (!QDir::isAbsolutePath(path) || !normalizedTaskPathKey(path).startsWith(prefix))
                return false;
            const auto relative = base.relativeFilePath(path);
            if (relative.isEmpty() || relative == "." || relative == ".." || relative.startsWith("../") ||
                QDir::isAbsolutePath(relative))
                return false;
            const auto key = normalizedTaskPathKey(relative);
            if (entries.contains(key))
                return false;
            QVariantMap row{{"path", relative}};
            if (record.contains("folder")) row.insert("folder", record.value("folder"));
            bool valid = false;
            const auto bytes = record.value("bytes").toLongLong(&valid);
            if (record.contains("folder") && !record.value("folder").toBool() && valid && bytes >= 0)
                row.insert("bytes", bytes);
            entries.insert(key, row);
        }
        return true;
    };

    const auto oldState = before.value("state").toString();
    const auto newState = after.value("state").toString();
    QVariantMap result{{"beforeState", oldState}, {"afterState", newState},
                       {"recovered", oldState == "失败" && newState == "完成"}};
    Entries oldFiles, newFiles;
    const bool comparable = collect(before, oldFiles) && collect(after, newFiles);
    result.insert("comparable", comparable);
    if (!comparable)
        return result;

    QVariantList changes;
    int added = 0, removed = 0, resized = 0, uncertain = 0, types = 0;
    for (auto old = oldFiles.cbegin(); old != oldFiles.cend(); ++old) {
        const auto updated = newFiles.constFind(old.key());
        if (updated == newFiles.cend()) {
            ++removed;
            changes.append(QVariantMap{{"kind", "removed"}, {"path", old->value("path")}});
        } else if (old->contains("folder") && updated->contains("folder") &&
                   old->value("folder") != updated->value("folder")) {
            ++types;
            changes.append(QVariantMap{{"kind", "type"}, {"path", updated->value("path")}});
        } else if (old->contains("bytes") && updated->contains("bytes")) {
            const auto a = old->value("bytes").toLongLong();
            const auto b = updated->value("bytes").toLongLong();
            if (a != b) {
                ++resized;
                changes.append(QVariantMap{{"kind", "size"}, {"path", updated->value("path")},
                                           {"beforeBytes", a}, {"afterBytes", b}});
            }
        } else if (!old->value("folder").toBool() || !updated->value("folder").toBool()) {
            ++uncertain;
        }
    }
    for (auto item = newFiles.cbegin(); item != newFiles.cend(); ++item) {
        if (!oldFiles.contains(item.key())) {
            ++added;
            changes.append(QVariantMap{{"kind", "added"}, {"path", item->value("path")}});
        }
    }
    result.insert("changes", changes);
    result.insert("added", added);
    result.insert("removed", removed);
    result.insert("resized", resized);
    result.insert("typeChanged", types);
    result.insert("sizeUnknown", uncertain);
    return result;
}

}
