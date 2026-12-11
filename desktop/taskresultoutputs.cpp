#include "taskresultoutputs.h"
#include "outputpath.h"
#include <QJsonArray>

namespace TaskResultOutputs {
QVariantMap validate(const QString &outputPath, const QJsonObject &reply)
{
    const QFileInfo directory(reply.value("directory").toString());
    auto requestedPath = QDir::fromNativeSeparators(outputPath);
    if (requestedPath == "~" || requestedPath.startsWith("~/"))
        requestedPath.replace(0, 1, QDir::homePath());
    const QFileInfo requestedOutput(QDir(requestedPath).absolutePath());
    const auto files = reply.value("files").toArray();
    if (!directory.isDir() || !isTaskOutput(requestedOutput, directory) || files.isEmpty())
        return {};

    const auto details = reply.value("details").toArray();
    QVariantList outputs;
    for (qsizetype index = 0; index < files.size(); ++index) {
        const QFileInfo file(files.at(index).toString());
        if (!isTaskOutput(directory, file))
            return {};
        outputs.append(taskOutputRow(file, index < details.size() ? details.at(index).toObject().toVariantMap()
                                                                  : QVariantMap{}));
    }

    auto message = QStringLiteral("输出 %1 项").arg(files.size());
    for (const auto &output : outputs) {
        const auto item = output.toMap();
        if (item.contains("imagePrivacy")) {
            const auto counts = item.value("imagePrivacy").toMap();
            message = QStringLiteral("清理成功 %1 · 部分成功 %2 · 失败 %3 · 跳过 %4")
                .arg(counts.value("success").toInt()).arg(counts.value("partial").toInt())
                .arg(counts.value("failed").toInt()).arg(counts.value("skipped").toInt());
            break;
        }
        if (item.contains("scanSucceeded")) {
            message = QStringLiteral("已入库 %1 份 · %2 份待重试")
                .arg(item.value("scanSucceeded").toInt()).arg(item.value("scanFailures").toList().size());
            break;
        }
    }
    return {{"state", "完成"}, {"progress", 1.0}, {"directory", directory.absoluteFilePath()},
            {"message", message}, {"outputs", outputs}};
}
}
