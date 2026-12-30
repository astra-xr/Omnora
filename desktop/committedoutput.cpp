#include "committedoutput.h"
#include "outputpath.h"
#include "batchfeedback.h"

#include <QFile>
#include <QCryptographicHash>
#include <QDateTime>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QRegularExpression>
#include <QSet>

namespace CommittedOutput {
QVariantMap Receipt::recoveredState() const
{
    QVariantMap result{{"state", QStringLiteral("完成")}, {"directory", directory}, {"outputs", files},
            {"progress", 1.0}, {"message", QStringLiteral("已恢复 %1 项已提交的输出").arg(files.size())}};
    if (!batch.isEmpty()) BatchFeedback::apply(result, batch);
    return result;
}

bool Receipt::matches(const QVariantMap &result) const
{
    const auto outputs = result.value("outputs").toList();
    if (!*this || files.size() != outputs.size() || batch != result.value("batch").toMap() ||
        normalizedTaskPathKey(directory) != normalizedTaskPathKey(result.value("directory").toString()))
        return false;
    for (qsizetype index = 0; index < files.size(); ++index) {
        const auto committed = files.at(index).toMap();
        const auto reported = outputs.at(index).toMap();
        if (normalizedTaskPathKey(committed.value("path").toString()) !=
                normalizedTaskPathKey(reported.value("path").toString()) ||
            committed.value("folder") != reported.value("folder") ||
            committed.value("bytes") != reported.value("bytes"))
            return false;
    }
    return true;
}

Receipt read(const QVariantMap &task)
{
    const auto id = task.value("taskId").toString();
    const auto rootPath = task.value("commitRoot").toString();
    static const QRegularExpression idPattern("^[a-f0-9]{32}$");
    if (!idPattern.match(id).hasMatch() || !QDir::isAbsolutePath(rootPath))
        return {};

    const QFileInfo root(rootPath);
    const QFileInfo directory(QDir(rootPath).filePath("Omnora-" + id));
    if (root.isSymLink() || root.isJunction() || !directory.isDir() || directory.isJunction() ||
        !isTaskOutput(root, directory))
        return {};
    const QDir output(directory.absoluteFilePath());
    const QFileInfo marker(output.filePath(".omnora-commit.json"));
    if (!marker.isFile() || !isTaskOutput(directory, marker) || marker.size() > 16 * 1024 * 1024)
        return {};
    QFile receipt(marker.absoluteFilePath());
    if (!receipt.open(QIODevice::ReadOnly))
        return {};
    const auto document = QJsonDocument::fromJson(receipt.read(16 * 1024 * 1024 + 1)).object();
    const auto outputs = document.value("outputs").toArray();
    if (document.value("version").toInt() != 1 || document.value("task_id").toString() != id || outputs.isEmpty())
        return {};

    QVariantList files;
    QSet<QString> seen;
    qint64 digestBudget = 4 * 1024 * 1024;
    int digestCount = 0;
    for (const auto &value : outputs) {
        const auto entry = value.toObject();
        const auto relative = entry.value("path").toString();
        if (relative.isEmpty() || QDir::isAbsolutePath(relative) || relative == "." || relative == ".." ||
            relative.startsWith("../") || relative.contains('\\') || relative.contains(':') ||
            relative.contains(QChar::Null) || relative != QDir::cleanPath(relative))
            return {};
        const QFileInfo file(output.filePath(relative));
        const auto folder = entry.value("folder");
        const auto size = entry.value("bytes").toInteger(-2);
        if (!isTaskOutput(directory, file) || file.isJunction() || file == marker || !folder.isBool() ||
            folder.toBool() != file.isDir() || size != (file.isDir() ? -1 : file.size()))
            return {};
        if (entry.contains("modified_ms")) {
            const auto modified = entry.value("modified_ms");
            if (!file.isFile() || !modified.isDouble() || !file.lastModified().isValid() ||
                modified.toDouble() != double(file.lastModified().toMSecsSinceEpoch()))
                return {};
        }
        // Graph receipts already carry digests for *every* output, including
        // directories and pre-3.1.4 files without a modification timestamp.
        // The budget limits reading, not how many entries a worker may report.
        if (entry.contains("sha256") && !folder.toBool() && digestCount < 64 && size <= digestBudget) {
            const auto expected = entry.value("sha256").toString();
            if (!file.isFile() || expected.size() != 64 || size < 0)
                return {};
            ++digestCount;
            digestBudget -= size;
            QFile data(file.absoluteFilePath());
            if (!data.open(QIODevice::ReadOnly)) return {};
            const auto content = data.read(size + 1);
            if (content.size() != size || data.error() != QFile::NoError ||
                QCryptographicHash::hash(content, QCryptographicHash::Sha256).toHex() != expected.toLatin1())
                return {};
        }
        const auto canonical = file.canonicalFilePath();
        if (seen.contains(canonical))
            return {};
        seen.insert(canonical);
        files.append(taskOutputRow(file, entry.value("details").toObject().toVariantMap()));
    }
    QVariantMap batch;
    if (document.contains("batch")) {
        batch = BatchFeedback::checked(document.value("batch"), task.value("inputCount",-1).toInt());
        if (!BatchFeedback::matchesOutputs(batch, directory.absoluteFilePath(), files)) return {};
    }
    return {marker.absoluteFilePath(), directory.absoluteFilePath(), files, batch};
}

void acknowledge(const QVariantMap &task)
{
    if (!BatchFeedback::terminalWithOutputs(task.value("state").toString()))
        return;
    const auto receipt = read(task);
    if (receipt.matches(task))
        QFile::remove(receipt.path);
}
}
