#include "taskdrafts.h"
#include "outputpath.h"
#include <QJsonArray>
#include <QSet>
#include <utility>

namespace {
constexpr int maxTasks = 20;
constexpr int maxFiles = 64;
constexpr int maxPathUnits = 32768;

// Explicit opt-in. Do not replay editor snapshots, workflow approvals, model
// downloads, sync/undo, path-valued settings or free text typed into a tool.
bool eligible(const QString &tool)
{
    static const QSet<QString> tools{
        "image.convert", "image.compress", "image.resize", "image.transform", "image.crop",
        "image.stitch", "image.grid", "image.denoise", "image.trim_border", "image.pad_canvas",
        "image.palette", "image.tile_split", "image.tile_join", "image.print_proof",
        "pdf.merge", "pdf.split", "pdf.split_groups", "pdf.select", "pdf.compress", "pdf.text",
        "pdf.render", "pdf.from_images", "pdf.compress_target", "pdf.number", "pdf.crop",
        "pdf.duplex_interleave", "pdf.split_parity", "pdf.reverse_pages",
        "doc.pdf", "doc.office_convert", "file.split", "file.zip", "file.hash",
        "text.encoding", "text.clean", "text.diff", "text.stats", "text.number_lines",
        "text.join_with_index", "text.extract_lines", "data.json", "data.convert",
        "data.csv_split_rows", "data.csv_quality", "data.json_compare",
        "subtitle.convert", "subtitle.shift", "subtitle.transcript", "subtitle.audit_health",
        "video.convert", "video.compress", "video.trim", "video.gif", "video.frames",
        "audio.convert", "audio.trim", "audio.concat", "audio.split"
    };
    return tools.contains(tool);
}

bool allowedValue(const QVariantMap &spec, const QString &value)
{
    const auto kind = spec.value("kind").toString();
    const auto key = spec.value("key").toString();
    if (value.size() > 256 || key.compare("password", Qt::CaseInsensitive) == 0) return false;
    if (kind == "choice") return spec.value("choices").toStringList().contains(value);
    if (kind == "bool") return value == "true" || value == "false";
    if (kind == "number") {
        static const QRegularExpression number(R"(\A[-+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)\z)");
        return value.size() <= 24 && number.match(value).hasMatch();
    }
    if (kind != "text") return false;
    if (key == "expected") return value.isEmpty();
    static const QRegularExpression ranges(R"(\A[0-9 ,，、|:;-]*\z)");
    return (key == "pages" || key == "groups" || key == "ranges") && ranges.match(value).hasMatch();
}

QVariantMap inspect(const QString &path)
{
    const auto local = comparableTaskPath(path);
    if (!QDir::isAbsolutePath(local) || local.startsWith("//") || local.startsWith(':') ||
        local.contains(QChar::Null) || local != QDir::cleanPath(local)) return {};
    const QFileInfo file(local);
    if (!file.isFile() || !file.isReadable() || file.isSymLink() || file.isJunction() ||
        file.size() < 0 || !file.lastModified().isValid() ||
        normalizedTaskPathKey(local) != normalizedTaskPathKey(file.canonicalFilePath())) return {};
    return {{"path", path}, {"name", file.fileName()}, {"suffix", file.suffix()}, {"file", true},
            {"bytes", file.size()}, {"modifiedMs", file.lastModified().toMSecsSinceEpoch()}};
}

bool bounded(const QVariantList &paths)
{
    if (paths.size() > maxFiles) return false;
    qsizetype units = 0;
    QSet<QString> seen;
    for (const auto &value : paths) {
        const auto path = value.toString();
        units += path.size();
        if (path.isEmpty() || units > maxPathUnits) return false;
        const auto key = normalizedTaskPathKey(path);
        if (seen.contains(key)) return false;
        seen.insert(key);
    }
    return true;
}
}

TaskDrafts::Entry TaskDrafts::capture(const QJsonObject &request, const QVariantMap &tool)
{
    const auto id = request.value("tool").toString();
    if (!eligible(id) || id != tool.value("id").toString() || !tool.contains("params") ||
        !request.value("params").isObject() || request.contains("workflow") ||
        request.contains("steps") || request.contains("native_plugin")) return {};
    const auto inputs = request.value("inputs").toArray();
    if (inputs.isEmpty() || inputs.size() > maxFiles || !bounded(inputs.toVariantList())) return {};
    auto params = request.value("params").toObject();
    Entry entry{id, {}, {}};
    for (const auto &field : tool.value("params").toList()) {
        const auto spec = field.toMap();
        const auto key = spec.value("key").toString();
        const auto supplied = params.take(key);
        if (!supplied.isUndefined() && !supplied.isString() && !supplied.isDouble() && !supplied.isBool())
            return {};
        const auto value = supplied.isUndefined() ? spec.value("default").toString() : supplied.toVariant().toString();
        if (id == "image.compress" && key == "retry_sources" && spec.value("kind") == "internal" &&
            value.isEmpty()) continue;
        if (key.isEmpty() || !allowedValue(spec, value)) return {};
        entry.values.insert(key, value);
    }
    if (!params.isEmpty()) return {};
    for (const auto &input : inputs) {
        const auto snapshot = inspect(input.toString());
        if (snapshot.isEmpty()) return {};
        entry.originals.append(snapshot);
    }
    return entry;
}

bool TaskDrafts::forget(const QString &id)
{
    return m_items.removeIf([&](const Stored &item) { return item.id == id; }) != 0;
}

void TaskDrafts::remember(const QString &id, const QString &project, Entry entry, bool failed)
{
    if (id.isEmpty() || entry.tool.isEmpty()) return;
    forget(id);
    m_items.prepend({id, project, std::move(entry), failed});
    if (m_items.size() > maxTasks) m_items.removeLast();
}

QStringList TaskDrafts::ids(const QString &project) const
{
    QStringList result;
    for (const auto &item : m_items)
        if (item.project == project) result.append(item.id);
    return result;
}

QVariantMap TaskDrafts::review(const QString &id, const QString &project, const QVariantList &current) const
{
    for (const auto &item : m_items) {
        if (item.project != project || item.id != id) continue;
        QVariantList originals, workspace;
        QHash<QString, QVariantMap> byPath;
        for (const auto &snapshot : item.entry.originals) {
            auto row = snapshot.toMap();
            const auto path = row.value("path").toString();
            const auto live = inspect(path);
            if (live.isEmpty()) row["issue"] = QStringLiteral("文件不可用或已改型");
            else if (live != row) row["issue"] = QStringLiteral("大小或修改时间有变化");
            originals.append(row);
            byPath.insert(normalizedTaskPathKey(path), row);
        }
        const bool valid = bounded(current);
        if (valid) {
            for (const auto &input : current) {
                const auto path = input.toString();
                const auto key = normalizedTaskPathKey(path);
                auto row = byPath.value(key);
                // A folded path is a collision key, not evidence of identity.
                // Never substitute an original for ../ aliases or case variants.
                if (row.isEmpty()) row = inspect(path);
                else if (item.failed && row.value("path").toString() == path && row.contains("issue")) {
                    // An original stays blocked as an original. Recovery can separately
                    // accept the *current* regular file, with an explicit review in QML.
                    auto replacement = inspect(path);
                    if (!replacement.isEmpty()) {
                        replacement.insert("revisedInput", true);
                        row = std::move(replacement);
                    }
                }
                if (row.isEmpty() || row.value("path").toString() != path)
                    row = {{"path", path}, {"issue", QStringLiteral("文件不可用或路径有歧义，请重新添加")}};
                workspace.append(row);
            }
        }
        return {{"taskId", id}, {"fromFailure", item.failed}, {"toolId", item.entry.tool}, {"params", item.entry.values},
                {"originals", originals}, {"workspace", workspace}, {"workspaceValid", valid}};
    }
    return {};
}
