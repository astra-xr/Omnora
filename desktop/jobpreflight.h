#pragma once

#include "outputpath.h"
#include <QStorageInfo>
#include <QVariant>
#include <limits>
#include <functional>

// Metadata-only inspection. This is not an entitlement or a disk-space guarantee.
inline QVariantMap inspectJobDestination(const QVariantList &inputs, QString output)
{
    QVariantMap result{{"freeKnown", false}, {"estimateKnown", false}};
    output = comparableTaskPath(output.trimmed());
    if (output == "~" || output.startsWith("~/")) output.replace(0, 1, QDir::homePath());
    if (output.startsWith("//")) {
        result["warning"] = QStringLiteral("网络目录未探测；运行时才校验访问权限");
        return result;
    }
    if (!QDir::isAbsolutePath(output) || output.startsWith(':')) {
        result["error"] = QStringLiteral("请选择明确的输出目录");
        return result;
    }
    const auto clean = QDir::cleanPath(output);
    auto probe = QFileInfo(clean);
    for (auto part = probe; ; part = QFileInfo(part.absolutePath())) {
        if (part.isSymLink() || part.isJunction()) {
            result["error"] = QStringLiteral("输出目录不能经过链接或重解析点");
            return result;
        }
        if (part.absolutePath() == part.absoluteFilePath()) break;
    }
    while (!probe.exists() && probe.absolutePath() != probe.absoluteFilePath())
        probe = QFileInfo(probe.absolutePath());
    if (!probe.isDir() || !probe.isWritable()) {
        result["error"] = QStringLiteral("输出位置或最近的已有父目录不可写");
        return result;
    }
    result["directoryExists"] = QFileInfo(clean).isDir();
    result["directoryKnown"] = true;
    auto total = qint64(0);
    bool canEstimate = !inputs.isEmpty() && inputs.size() <= 200;
    for (qsizetype index = 0; canEstimate && index < inputs.size(); ++index) {
        const auto path = comparableTaskPath(inputs[index].toString());
        if (!QDir::isAbsolutePath(path) || path.startsWith("//") || path.startsWith(':')) {
            canEstimate = false;
            break;
        }
        const QFileInfo info(path);
        const auto bytes = info.size();
        if (!info.isFile() || info.isSymLink() || info.isJunction() ||
            normalizedTaskPathKey(path) != normalizedTaskPathKey(info.canonicalFilePath()) ||
            bytes < 0 || bytes > std::numeric_limits<qint64>::max() - total)
            canEstimate = false;
        else total += bytes;
    }
    result["estimateKnown"] = canEstimate;
    if (canEstimate) result["inputBytes"] = total;
    const QStorageInfo storage(probe.absoluteFilePath());
    if (storage.isValid() && storage.isReady() && storage.bytesAvailable() >= 0) {
        result["freeKnown"] = true;
        result["freeBytes"] = storage.bytesAvailable();
        if (storage.isReadOnly()) {
            result["error"] = QStringLiteral("输出卷为只读");
            return result;
        }
        if (canEstimate && total > storage.bytesAvailable())
            result["warning"] = QStringLiteral("可用空间少于输入体积；转换产物和临时文件空间无法预知");
    }
    return result;
}

// Merge the live tool catalog's engine evidence into destination preflight.
QVariantMap inspectJobPreflight(const QStringList &toolIds, const QVariantList &inputs, const QString &output,
                                const std::function<QVariantMap(const QString &)> &findTool);
