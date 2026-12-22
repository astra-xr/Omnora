#include "taskresultoutputs.h"
#include "committedoutput.h"
#include "batchfeedback.h"
#include "documentformatmatch.h"
#include "outputpath.h"
#include <QHash>
#include <QJsonArray>
#include <QSet>
#include <limits>

#ifdef Q_OS_WIN
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#endif

namespace TaskResultOutputs {
namespace {
bool canOpenResult(const QFileInfo &file)
{
    const auto suffix = file.suffix().toLower();
    static const QStringList formats = {"pdf", "png", "jpg", "jpeg", "webp", "bmp", "gif", "tif", "tiff", "avif",
        "ico", "docx", "xlsx", "pptx", "rtf", "txt", "json", "csv", "zip", "mp4", "mkv", "webm",
        "mov", "avi", "srt", "vtt", "mp3", "wav", "flac", "ogg", "m4a", "aac", "opus", "html", "7z", "tar", "gz",
        "md", "odt", "ods", "odp", "epub"};
    return file.isDir() || formats.contains(suffix);
}

QVariantMap inspect(const QFileInfo &directory, QVariantMap item)
{
    const QFileInfo file(item.value("path").toString());
    const bool contained = isTaskOutput(directory, file);
    const auto recordedSize = item.value("bytes", -1).toLongLong();
    const bool knownType = item.contains("folder") || recordedSize >= 0 || item.contains("modifiedMs");
    const bool typeChanged = contained && knownType && file.isDir() != item.value("folder").toBool();
    const bool available = contained && !typeChanged && file.isReadable();
    const bool sizeChanged = available && file.isFile() && recordedSize >= 0 && recordedSize != file.size();
    const bool timeChanged = available && file.isFile() && item.contains("modifiedMs") &&
        (!file.lastModified().isValid() || item.value("modifiedMs").toLongLong() != file.lastModified().toMSecsSinceEpoch());
    item.insert("typeChanged", typeChanged);
    item.insert("available", available);
    item.insert("canOpen", available && canOpenResult(file));
    item.insert("sizeChanged", sizeChanged);
    item.insert("timeChanged", timeChanged);
    item.insert("canReuse", available && !sizeChanged && !timeChanged);
    item.insert("pdf", available && file.isFile() && file.suffix().compare("pdf", Qt::CaseInsensitive) == 0);
    if (available && !item.contains("folder")) item.insert("folder", file.isDir());
    // Disambiguate nested names without displaying or searching the absolute
    // destination or a scan's original source path, including on missing rows.
    const auto relative = QDir(comparableTaskPath(directory.filePath())).relativeFilePath(comparableTaskPath(file.filePath()));
    item.insert("relativeName", file.isAbsolute() && directory.isAbsolute() && !QDir::isAbsolutePath(relative) &&
                relative != "." && relative != ".." && !relative.startsWith("../") ? relative : file.fileName());
    return item;
}

QString localSpelling(const QString &input)
{
    if (input.isEmpty() || input.size() > 32767) return {};
    for (qsizetype i = 0; i < input.size(); ++i) {
        const auto unit = input.at(i);
        if (unit.unicode() < 32 || unit.isLowSurrogate()) return {};
        if (unit.isHighSurrogate() && (++i == input.size() || !input.at(i).isLowSurrogate()))
            return {};
    }
    // Do not strip a device/UNC prefix, resolve a URL, or follow dot
    // components. The same ordinary absolute path goes to the viewer.
    const auto path = QDir::fromNativeSeparators(input);
    if (path.startsWith("//") || QDir::cleanPath(path) != path) return {};
#ifdef Q_OS_WIN
    if (path.size() < 3 || path.at(1) != u':' || path.at(2) != u'/' ||
            path.at(0).toUpper() < u'A' || path.at(0).toUpper() > u'Z')
        return {};
    for (const auto part : QStringView(path).sliced(3).split(u'/', Qt::SkipEmptyParts)) {
        if (part.back() == u'.' || part.back() == u' ' || part.contains(u':') ||
                part.contains(u'*') || part.contains(u'?') || part.contains(u'"') ||
                part.contains(u'<') || part.contains(u'>') || part.contains(u'|'))
            return {};
        const auto dot = part.indexOf(u'.');
        const auto base = part.left(dot < 0 ? part.size() : dot).trimmed().toString().toUpper();
        if (base == "CON" || base == "NUL" || base == "PRN" || base == "AUX" ||
                base == "CONIN$" || base == "CONOUT$" ||
                (base.size() == 4 && (base.startsWith("COM") || base.startsWith("LPT")) &&
                 QStringLiteral("123456789\u00b9\u00b2\u00b3").contains(base.back())))
            return {};
    }
#else
    if (!path.startsWith(u'/')) return {};
#endif
    return path;
}

QString exactDiskSpelling(QString path)
{
    path = comparableTaskPath(path);
#ifdef Q_OS_WIN
    // Drive letters are insensitive, but individual NTFS directories can be
    // case-sensitive. Never case-fold a returned pathname into another path.
    if (path.size() >= 3 && path.at(1) == u':') path[0] = path.at(0).toUpper();
#endif
    return path;
}

bool ordinaryEntry(const QFileInfo &entry, bool directory)
{
#ifdef Q_OS_WIN
    const auto native = QStringLiteral("\\\\?\\") + QDir::toNativeSeparators(entry.filePath());
    const auto attrs = GetFileAttributesW(reinterpret_cast<LPCWSTR>(native.utf16()));
    if (attrs == INVALID_FILE_ATTRIBUTES || (attrs & (FILE_ATTRIBUTE_REPARSE_POINT | FILE_ATTRIBUTE_DEVICE)))
        return false;
#endif
    return !entry.isSymLink() && !entry.isJunction() && (directory ? entry.isDir() : entry.isFile());
}

bool localRoot(const QString &root)
{
#ifdef Q_OS_WIN
    auto current = root.left(3);
    const auto native = QDir::toNativeSeparators(current);
    const auto drive = GetDriveTypeW(reinterpret_cast<LPCWSTR>(native.utf16()));
    // A mapped share is also remote, even though it has a drive letter.
    if (drive != DRIVE_FIXED && drive != DRIVE_REMOVABLE && drive != DRIVE_RAMDISK && drive != DRIVE_CDROM)
        return false;
    const auto relative = QStringView(root).sliced(3);
#else
    auto current = QStringLiteral("/");
    const auto relative = QStringView(root).sliced(1);
#endif
    if (!ordinaryEntry(QFileInfo(current), true)) return false;
    for (const auto part : relative.split(u'/', Qt::SkipEmptyParts)) {
        current = QDir(current).filePath(part.toString());
        if (!ordinaryEntry(QFileInfo(current), true)) return false;
    }
    const auto canonical = QFileInfo(root).canonicalFilePath();
    return !canonical.isEmpty() && exactDiskSpelling(canonical) == exactDiskSpelling(root);
}
}

QVariantList review(const QVariantMap &job)
{
    const QFileInfo directory(job.value("directory").toString());
    QVariantList items;
    for (const auto &value : job.value("outputs").toList())
        items.append(inspect(directory, value.toMap()));
    return items;
}

QVariantList checkedPaths(const QVariantMap &job, const QVariantList &paths, Use use)
{
    if (paths.isEmpty()) return {};
    QSet<QString> pending;
    for (const auto &path : paths) pending.insert(path.toString());
    if (pending.contains(QString{}) || pending.size() != paths.size()) return {};
    const QFileInfo directory(job.value("directory").toString());
    QVariantList selected;
    for (const auto &value : job.value("outputs").toList()) {
        const auto item = value.toMap();
        const auto path = item.value("path").toString();
        if (!pending.remove(path)) continue;
        // Only stat requested rows, and never return a valid subset on failure.
        if (!inspect(directory, item).value(use == Use::Open ? "canOpen" : "canReuse").toBool()) return {};
        selected.append(path);
    }
    return pending.isEmpty() ? selected : QVariantList{};
}

bool isDocumentName(const QString &fileName, const QStringList &formatFilters)
{
    return DocumentFormatMatch::knownName(fileName, formatFilters);
}

QVariantList readableDocuments(const QVariantMap &job, const QString &taskId, const QVariantList &paths,
                               const QStringList &formatFilters)
{
    const auto state = job.value("state").toString();
    if (taskId.isEmpty() || taskId != job.value("taskId").toString() ||
            !BatchFeedback::terminalWithOutputs(state) || paths.isEmpty() || paths.size() > 32) return {};
    if (state == QStringLiteral("部分成功")) {
        const auto batch = BatchFeedback::checked(QJsonObject::fromVariantMap(job.value("batch").toMap()),
                                                  job.value("inputCount", -1).toInt());
        if (batch.value("failed").toInt() < 1 || !BatchFeedback::matchesOutputs(batch,
                job.value("directory").toString(), job.value("outputs").toList())) return {};
    }
    const auto root = exactDiskSpelling(localSpelling(job.value("directory").toString()));
    if (root.isEmpty()) return {};
    auto scope = root;
    if (!scope.endsWith(u'/')) scope += u'/';
    QHash<QString, QString> relativePaths;
    QSet<QString> seen;
    for (const auto &value : paths) {
        if (value.typeId() != QMetaType::QString) return {};
        const auto raw = value.toString();
        const auto path = exactDiskSpelling(localSpelling(raw));
        const auto key = normalizedTaskPathKey(path);
        if (path.size() <= scope.size() || !path.startsWith(scope) || seen.contains(key) ||
                !isDocumentName(path.section(u'/', -1), formatFilters))
            return {};
        seen.insert(key);
        relativePaths.insert(raw, path.mid(scope.size()));
    }

    struct Recorded { QString path; QString relative; qint64 bytes; qint64 modified; };
    QList<Recorded> ordered;
    ordered.reserve(paths.size());
    constexpr auto unknownTime = std::numeric_limits<qint64>::min();
    for (const auto &value : job.value("outputs").toList()) {
        const auto row = value.toMap();
        const auto path = row.value("path").toString();
        const auto found = relativePaths.constFind(path);
        if (found == relativePaths.cend()) continue;
        const auto relative = found.value();
        const auto bytes = QJsonValue::fromVariant(row.value("bytes")).toInteger(-1);
        const auto modified = QJsonValue::fromVariant(row.value("modifiedMs")).toInteger(unknownTime);
        // Older task rows without either snapshot field can still use the
        // existing file/directory actions, but are not a checked document set.
        if (relative.isEmpty() || relative == "." || relative == ".." || relative.startsWith("../") ||
                QDir::isAbsolutePath(relative) || row.value("folder").toBool() ||
                bytes < 0 || modified == unknownTime)
            return {};
        ordered.append({path, relative, bytes, modified});
        // Reject a second record for a selected path instead of silently
        // preferring one of two inconsistent historical rows.
        relativePaths[path].clear();
    }
    if (ordered.size() != paths.size() || !localRoot(root)) return {};

    QVariantList validated;
    validated.reserve(ordered.size());
    for (const auto &record : ordered) {
        auto current = root;
        const auto parts = record.relative.split(u'/');
        for (qsizetype i = 0; i < parts.size() - 1; ++i) {
            current = QDir(current).filePath(parts.at(i));
            if (!ordinaryEntry(QFileInfo(current), true)) return {};
        }
        const QFileInfo file(QDir(current).filePath(parts.constLast()));
        if (!ordinaryEntry(file, false) || !file.isReadable() || file.size() != record.bytes)
            return {};
        const auto modified = file.lastModified();
        const auto canonical = file.canonicalFilePath();
        if (!modified.isValid() || modified.toMSecsSinceEpoch() != record.modified ||
                canonical.isEmpty() || exactDiskSpelling(canonical) != exactDiskSpelling(record.path))
            return {};
        validated.append(record.path);
    }
    return validated;
}

QVariantMap validate(const QString &outputPath, const QJsonObject &reply, const QString &commitId)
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
    QVariantMap result{{"state", "完成"}, {"progress", 1.0}, {"directory", directory.absoluteFilePath()},
                             {"message", message}, {"outputs", outputs}};
    if (reply.contains("batch")) {
        const auto batch = BatchFeedback::checked(reply.value("batch"));
        if (!BatchFeedback::matchesOutputs(batch, directory.absoluteFilePath(), outputs)) return {};
        BatchFeedback::apply(result, batch);
    }
    if (!commitId.isEmpty()) {
        const auto receipt = CommittedOutput::read({{"taskId", commitId}, {"commitRoot", requestedOutput.absoluteFilePath()}});
        if (!receipt.matches(result)) return {};
    }
    return result;
}
}
