#include "viewersearchreport.h"
#include "outputpath.h"
#include "reportexports.h"

#include <QDir>
#include <QFileInfo>
#include <QStringList>
#include <array>
#include <utility>

#ifdef Q_OS_WIN
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#endif

namespace {
constexpr int maximumFiles = 32;
// Bound numeric coordinates by the current readers, not by untrusted array
// dimensions. Collection streams are limited to 8 MiB, not the 2 GiB viewer.
constexpr int sectionCount = 100;
constexpr int sectionUnits = 500000; // 250,000 Unicode characters, up to 2 units each
constexpr int tableRows = 5000;
constexpr int tableColumns = 100;
constexpr int collectionBytes = 8 * 1024 * 1024;

int indexValue(const QJsonValue &value, int limit)
{
    const auto n = value.toInteger(-1);
    return n >= 0 && n < limit ? int(n) : -1;
}

QString singleLine(QStringView source, int limit)
{
    QString value;
    value.reserve(qMin<qsizetype>(source.size(), limit));
    for (qsizetype i = 0; i < source.size() && i < limit; ++i) {
        const auto c = source.at(i);
        if (c.isHighSurrogate() && i + 1 < source.size() && i + 1 < limit &&
                source.at(i + 1).isLowSurrogate()) {
            value.append(c);
            value.append(source.at(++i));
            continue;
        }
        const auto category = c.category();
        // Untrusted strings must not create new rows or visually reorder labels.
        if (c.isSurrogate() || category == QChar::Other_Control || category == QChar::Other_Format ||
                category == QChar::Separator_Line || category == QChar::Separator_Paragraph)
            value.append(QLatin1Char(' '));
        else
            value.append(c);
    }
    return value.trimmed();
}

QString requestedBasename(QString path)
{
    // A worker name can contain any text. Only use the lexical last component
    // from the initiating tab list, with both separator conventions stripped.
    path.replace(QLatin1Char('\\'), QLatin1Char('/'));
    if (path.startsWith(QStringLiteral("//")) ||
            (!path.startsWith(QLatin1Char('/')) &&
             !(path.size() > 2 && path.at(0).isLetter() && path.at(1) == QLatin1Char(':') &&
                 path.at(2) == QLatin1Char('/'))))
        return {};
    const auto name = QStringView(path).sliced(path.lastIndexOf(QLatin1Char('/')) + 1);
    if (name == u"." || name == u"..")
        return {};
    return singleLine(name, 400);
}

QString cellLabel(int row, int column)
{
    QString letters;
    for (int n = column + 1; n > 0; n = (n - 1) / 26)
        letters.prepend(QChar(u'A' + (n - 1) % 26));
    return letters + QString::number(row + 1);
}

QString targetPath(const QUrl &destination)
{
    if (!destination.isValid() || !destination.isLocalFile() || !destination.authority().isEmpty() ||
            destination.hasQuery() || destination.hasFragment())
        return {};
    auto path = QDir::fromNativeSeparators(destination.toLocalFile());
    if (path.isEmpty() || path.size() > 32767 || path.contains(QChar{}) ||
            path.startsWith(QStringLiteral("//")) || path.endsWith(QLatin1Char('/')))
        return {};
#ifdef Q_OS_WIN
    if (path.size() < 4 || path.at(1) != QLatin1Char(':') || path.at(2) != QLatin1Char('/') ||
            !(path.at(0).toUpper() >= QLatin1Char('A') && path.at(0).toUpper() <= QLatin1Char('Z')) ||
            QStringView(path).sliced(3).contains(QLatin1Char(':')))
        return {};
#else
    if (!path.startsWith(QLatin1Char('/'))) return {};
#endif
    for (const auto &segment : path.split(QLatin1Char('/'), Qt::SkipEmptyParts)) {
        if (segment == "." || segment == "..") return {};
#ifdef Q_OS_WIN
        // Do not let Win32 normalize trailing characters or resolve device
        // names (including CON.txt, COM1, or LPT\u00b2 as a parent component).
        if (segment.endsWith(QLatin1Char('.')) || segment.endsWith(QLatin1Char(' ')))
            return {};
        const auto name = segment.section(QLatin1Char('.'), 0, 0).trimmed().toUpper();
        if (name == "CON" || name == "PRN" || name == "AUX" || name == "NUL" ||
                name == "CONIN$" || name == "CONOUT$" ||
                ((name.startsWith("COM") || name.startsWith("LPT")) && name.size() == 4 &&
                    QStringLiteral("123456789\u00b9\u00b2\u00b3").contains(name.back())))
            return {};
#endif
    }
#ifdef Q_OS_WIN
    const auto root = QDir::toNativeSeparators(path.left(3));
    const auto drive = GetDriveTypeW(reinterpret_cast<LPCWSTR>(root.utf16()));
    if (drive != DRIVE_FIXED && drive != DRIVE_REMOVABLE && drive != DRIVE_RAMDISK)
        return {};
#endif
    return path;
}

#ifdef Q_OS_WIN
DWORD localAttributes(const QString &absolutePath)
{
    // Paths are already local drive-letter paths, without dot components.
    const auto native = QStringLiteral("\\\\?\\") + QDir::toNativeSeparators(absolutePath);
    return GetFileAttributesW(reinterpret_cast<LPCWSTR>(native.utf16()));
}
#endif

bool plainDirectory(const QFileInfo &dir)
{
#ifdef Q_OS_WIN
    const auto attributes = localAttributes(dir.absoluteFilePath());
    if (attributes == INVALID_FILE_ATTRIBUTES || (attributes & FILE_ATTRIBUTE_REPARSE_POINT))
        return false;
#endif
    return !dir.isSymLink() && !dir.isJunction() && dir.isDir();
}

bool plainParent(const QFileInfo &target)
{
    const auto absolute = target.absolutePath();
#ifdef Q_OS_WIN
    auto current = absolute.left(3);
    const auto relative = QStringView(absolute).sliced(3);
#else
    auto current = QStringLiteral("/");
    const auto relative = QStringView(absolute).sliced(1);
#endif
    // Check each component before inspecting a deeper path, so a directory
    // link is rejected without resolving it or traversing through it.
    if (!plainDirectory(QFileInfo(current))) return false;
    for (const auto &part : relative.split(QLatin1Char('/'), Qt::SkipEmptyParts)) {
        current = QDir(current).filePath(part.toString());
        if (!plainDirectory(QFileInfo(current))) return false;
    }
    const auto canonical = QFileInfo(absolute).canonicalFilePath();
    return !canonical.isEmpty() && normalizedTaskPathKey(canonical) == normalizedTaskPathKey(absolute);
}
}

void ViewerSearchReport::clear()
{
    m_requestId = 0;
    m_rows.clear();
}

bool ViewerSearchReport::capture(quint32 requestId, const QJsonArray &paths, const QJsonObject &result)
{
    clear();
    const auto files = result.value("files").toArray();
    if (!requestId || files.isEmpty() || files.size() > maximumFiles || files.size() != paths.size())
        return false;

    QVector<Row> rows(files.size());
    std::array<bool, maximumFiles> seen{};
    int matches = 0, skipped = 0;
    bool limited = false;
    for (const auto &entry : files) {
        const auto value = entry.toObject();
        const auto index = indexValue(value.value("index"), int(rows.size()));
        if (index < 0 || seen[index] || !paths.at(index).isString() || !value.value("limited").isBool())
            return false;
        seen[index] = true;
        auto &row = rows[index];
        row.limited = value.value("limited").toBool();
        limited |= row.limited;

        const auto status = value.value("status").toString();
        const auto scope = value.value("scope").toString();
        if (status == "skipped") {
            if (scope != "none" || !row.limited || value.contains("hit")) return false;
            ++skipped;
            continue;
        }
        if (scope != "preview" && scope != "stream") return false;
        row.scope = scope == "preview" ? Scope::Preview : Scope::Stream;
        if (status == "miss") {
            if (value.contains("hit")) return false;
            row.status = Status::Miss;
            continue;
        }
        if (status != "match") return false;
        row.status = Status::Match;
        row.name = requestedBasename(paths.at(index).toString());
        ++matches;
        const auto hit = value.value("hit").toObject();
        const auto kind = hit.value("kind").toString();
        row.part = indexValue(hit.value("part"), sectionCount);
        row.start = indexValue(hit.value("start"), sectionUnits);
        if (row.part < 0 || row.start < 0) return false;
        if (row.scope == Scope::Stream) {
            row.byteOffset = indexValue(hit.value("byteOffset"), collectionBytes);
            if (kind != "stream" || row.part != 0 || row.byteOffset < 0) return false;
        } else if (kind == "table") {
            row.row = indexValue(hit.value("row"), tableRows);
            row.column = indexValue(hit.value("column"), tableColumns);
            if (row.row < 0 || row.column < 0) return false;
        } else if (kind != "text") {
            return false;
        }
        row.excerpt = singleLine(hit.value("snippet").toString(), 660);
    }
    if (result.value("matchCount").toInteger(-1) != matches ||
            result.value("skipCount").toInteger(-1) != skipped ||
            !result.value("limited").isBool() || result.value("limited").toBool() != limited)
        return false;
    m_rows = std::move(rows);
    m_requestId = requestId;
    return true;
}

QString ViewerSearchReport::preview(quint32 requestId, const QVariantList &indices, bool names, bool excerpts) const
{
    if (!requestId || requestId != m_requestId || indices.isEmpty() || indices.size() > m_rows.size())
        return {};
    std::array<bool, maximumFiles> selected{};
    for (const auto &entry : indices) {
        const auto index = indexValue(QJsonValue::fromVariant(entry), int(m_rows.size()));
        if (index < 0 || selected[index] || m_rows.at(index).status != Status::Match) return {};
        selected[index] = true;
    }

    QStringList lines;
    bool limited = false;
    for (qsizetype i = 0; i < m_rows.size(); ++i) {
        const auto &row = m_rows.at(i);
        limited |= row.limited;
        if (!selected[i]) continue;
        auto line = QStringLiteral("文档 %1").arg(i + 1);
        if (names)
            line += QStringLiteral(" · 文件名：") + (row.name.isEmpty() ? QStringLiteral("未命名文档") : row.name);
        line += row.scope == Scope::Stream ? QStringLiteral(" · 分段原文") : QStringLiteral(" · 有限预览");
        if (row.limited) line += QStringLiteral(" · 内容有截断");
        if (row.scope == Scope::Stream)
            line += QStringLiteral(" · 字节偏移 %1").arg(row.byteOffset);
        else if (row.row >= 0)
            line += QStringLiteral(" · 第 %1 张表 · %2（第 %3 行，第 %4 列） · 单元格内 UTF-16 偏移 %5")
                .arg(row.part + 1).arg(cellLabel(row.row, row.column))
                .arg(row.row + 1).arg(row.column + 1).arg(row.start);
        else
            line += QStringLiteral(" · 第 %1 节 · 预览内 UTF-16 偏移 %2").arg(row.part + 1).arg(row.start);
        lines.append(line);
        if (excerpts)
            lines.append(QStringLiteral("    原文片段：") +
                         (row.excerpt.isEmpty() ? QStringLiteral("无可展示片段") : row.excerpt));
    }
    auto header = QStringLiteral("万象 · 跨文档查找摘要\n仅本次所选命中：%1 份 · 文件名：%2 · 原文片段：%3\n")
        .arg(indices.size())
        .arg(names ? QStringLiteral("已包含") : QStringLiteral("未包含"),
             excerpts ? QStringLiteral("已包含") : QStringLiteral("未包含"));
    header += QStringLiteral("这是本次查找的记录，不重新读取源文件。每份只列第一处可定位匹配；有限预览不等于全文。"
                             "文档序号对应查找时的标签顺序；位置偏移从 0 计。\n");
    if (limited)
        header += QStringLiteral("本次查找存在跳过或截断，摘要并非完整索引。\n");
    if (excerpts)
        header += QStringLiteral("片段可能含关键词、路径或其他敏感内容，分享前请核对。\n");
    return header + QLatin1Char('\n') + lines.join(QLatin1Char('\n')) + QLatin1Char('\n');
}

QString ViewerSearchReport::save(quint32 requestId, const QVariantList &indices, bool names, bool excerpts,
                                 const QString &reviewedText, const QUrl &destination) const
{
    const auto report = preview(requestId, indices, names, excerpts);
    if (report.isEmpty() || reviewedText != report)
        return QStringLiteral("查找结果或摘要已变化，请重新核对。");
    const auto path = targetPath(destination);
    const auto target = QFileInfo(path);
    if (path.isEmpty() || !target.isAbsolute() || target.suffix().compare("txt", Qt::CaseInsensitive) != 0)
        return QStringLiteral("请选择本机 TXT 文件位置。");
    if (!plainParent(target))
        return QStringLiteral("请选择已存在且不经过链接的本机文件夹。");
#ifdef Q_OS_WIN
    const auto attributes = localAttributes(target.absoluteFilePath());
    if (attributes != INVALID_FILE_ATTRIBUTES && (attributes & FILE_ATTRIBUTE_REPARSE_POINT))
        return QStringLiteral("目标已存在，请选择新文件名");
#endif
    if (target.isSymLink() || target.isJunction())
        return QStringLiteral("目标已存在，请选择新文件名");
    return ReportExports::writeNewTextReport(target, report.toUtf8(), QStringLiteral("无法保存摘要，请核对目录和权限。"));
}
