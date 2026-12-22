#pragma once
#include <QDir>
#include <QJsonArray>
#include <QJsonObject>
#include <QSet>
#include <QVariant>

// Wire fields are display/ordinal data only. Retry paths and params come from
// the locally persisted original request, never from diagnostics or a receipt.
namespace BatchFeedback {
inline constexpr int maxItems = 2048;

inline bool terminalWithOutputs(const QString &state) {
    return state == QStringLiteral("完成") || state == QStringLiteral("部分成功");
}

inline QVariantMap checked(const QJsonValue &value, int expectedCount = -1) {
    if (!value.isObject()) return {};
    const auto data = value.toObject();
    const int total = data.value("total").toInt(-1), good = data.value("succeeded").toInt(-1);
    const int bad = data.value("failed").toInt(-1);
    const bool cancelled = data.value("cancelled").toBool(false);
    const int undone = cancelled ? data.value("uncommitted").toInt(-1) : 0;
    if ((data.contains("cancelled") && !cancelled) || (data.contains("uncommitted") && !cancelled) ||
        (cancelled && (good != 0 || undone < 0 || undone > total)) ||
        total < 2 || total > maxItems || (expectedCount >= 0 && total != expectedCount) ||
        good < 0 || good > total || bad < 0 || bad != total-good-undone || !data.value("failures").isArray())
        return {};
    const auto rows = data.value("failures").toArray();
    if (rows.size() != bad) return {};
    int previous = -1;
    QVariantList errors;
    for (const auto &item : rows) {
        const auto row = item.toObject();
        const auto index = row.value("index").toInt(-1);
        const auto name = row.value("name").toString(), code = row.value("code").toString(), reason = row.value("message").toString();
        if (index <= previous || index >= total || !row.value("name").isString() || name.size() > 256 ||
            name.contains('/') || name.contains('\\') || code.isEmpty() || code.size() > 64 ||
            reason.trimmed().isEmpty() || reason.size() > 600)
            return {};
        for (const auto c : code) if (!((c >= u'a' && c <= u'z') || (c >= u'0' && c <= u'9') || c == u'_')) return {};
        previous = index;
        errors.append(QVariantMap{{"index", index}, {"name", name}, {"code", code}, {"message", reason}});
    }
    QVariantMap result{{"total", total}, {"succeeded", good}, {"failed", bad}, {"failures", errors}};
    if (cancelled) { result["cancelled"] = true; result["uncommitted"] = undone; }
    return result;
}

inline bool matchesOutputs(const QVariantMap &batch, const QString &root, const QVariantList &outputs) {
    if (batch.isEmpty() || batch.value("cancelled").toBool()) return false;
    const auto total = batch.value("total").toInt();
    QSet<int> failed, seen;
    for (const auto &failure : batch.value("failures").toList())
        failed.insert(failure.toMap().value("index").toInt());
    for (const auto &item : outputs) {
        const auto path = QDir(root).relativeFilePath(item.toMap().value("path").toString());
        const auto separator = path.indexOf('/');
        if (separator != 4 || path.size() <= separator + 1) return false;
        const auto leading = path.first(4);
        bool ok = false;
        const int sequence = leading.toInt(&ok);
        if (!ok || sequence < 1 || sequence > total ||
            leading != QString::number(sequence).rightJustified(4, u'0') || failed.contains(sequence-1)) return false;
        seen.insert(sequence-1);
    }
    return seen.size() == batch.value("succeeded").toInt();
}

inline void apply(QVariantMap &row, const QVariantMap &batch) {
    row["batch"] = batch;
    const auto good = batch.value("succeeded").toInt(), bad = batch.value("failed").toInt();
    QString msg = QStringLiteral("成功 %1 项，失败 %2 项").arg(good).arg(bad);
    if (bad) {
        const auto first = batch.value("failures").toList().first().toMap();
        msg += QStringLiteral("。第 %1 项%2：%3").arg(first.value("index").toInt()+1)
            .arg(first.value("name").toString().isEmpty() ? QString{} : QStringLiteral("（%1）").arg(first.value("name").toString()),
                 first.value("message").toString());
        row["state"] = good ? QStringLiteral("部分成功") : QStringLiteral("失败");
        row["errorCode"] = good ? QStringLiteral("batch_partial") : QStringLiteral("batch_failed");
    }
    if (batch.value("cancelled").toBool()) {
        row["state"] = QStringLiteral("已取消");
        row["errorCode"] = QStringLiteral("cancelled");
        msg = QStringLiteral("已取消，未发布任何输出。") + msg +
                QStringLiteral("，另有 %1 项未提交").arg(batch.value("uncommitted").toInt());
    }
    row["message"] = msg;
}

inline QJsonObject retry(const QJsonObject &original, const QVariantMap &row) {
    if (!original.value("independent_batch").toBool() || original.value("tool").toString().isEmpty()
        || !original.value("params").isObject() || original.contains("workflow") || original.contains("steps") ||
        original.contains("native_plugin") || row.contains("batchRetriedAs")) return {};
    const auto inputs = original.value("inputs").toArray();
    const auto batch = checked(QJsonObject::fromVariantMap(row.value("batch").toMap()), inputs.size());
    if (batch.value("failed").toInt() <= 0 ||
        !(row.value("state") == QStringLiteral("失败") || row.value("state") == QStringLiteral("部分成功"))) return {};
    QJsonArray remaining;
    for (const auto &f : batch.value("failures").toList()) {
        const auto input = inputs.at(f.toMap().value("index").toInt());
        if (!input.isString() || input.toString().isEmpty()) return {};
        remaining.append(input);
    }
    auto req = original;
    req.remove("output_commit_id"); req.remove("cancel"); req.remove("_presetUsageKey");
    if (remaining.size() == 1) req.remove("independent_batch");
    req["inputs"] = remaining;
    return req;
}
}
