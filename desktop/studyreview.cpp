#include "studyreview.h"
#include "controller.h"
#include "outputpath.h"
#include "reportexports.h"

#include <QCryptographicHash>
#include <QJsonArray>
#include <QJsonDocument>
#include <QHash>
#include <QUuid>

namespace {
QString field(QString value)
{
    // A malicious filename or excerpt must not create fake checklist entries
    // or redirect the visual order of the following labels.
    for (qsizetype i = 0; i < value.size(); ++i) {
        const auto category = value.at(i).category();
        if (category == QChar::Other_Control || category == QChar::Other_Format ||
            category == QChar::Separator_Line || category == QChar::Separator_Paragraph)
            value[i] = QChar(' ');
    }
    return value.simplified();
}

QString clockTime(qint64 ms)
{
    return QStringLiteral("%1:%2:%3.%4").arg(ms / 3600000, 2, 10, QChar('0'))
        .arg(ms / 60000 % 60, 2, 10, QChar('0')).arg(ms / 1000 % 60, 2, 10, QChar('0'))
        .arg(ms % 1000, 3, 10, QChar('0'));
}

bool localMember(const QFileInfo &file, const QString &key, const QHash<QString, QString> &roots)
{
    if (normalizedTaskPathKey(file.canonicalFilePath()) != key) return false;
    if (roots.contains(key)) return true;
    // Only stat directory candidates that contain this file. Do not probe
    // hundreds of unrelated roots again for each selected result on the UI thread.
    for (auto it = roots.cbegin(); it != roots.cend(); ++it) {
        if (!key.startsWith(it.key())) continue;
        if (!it.key().endsWith('/') && key.at(it.key().size()) != '/') continue;
        if (isTaskOutput(QFileInfo(it.value()), file)) return true;
    }
    return false;
}

QString stale()
{
    return QStringLiteral("复习范围或内容已变化，请重新搜索并核对清单。");
}
}

QString StudyReview::capture(const QJsonObject &request, const QVariantMap &result)
{
    *this = {};
    const auto rows = result.value("matches").toList();
    if (rows.isEmpty() || rows.size() > 100) return {};
    library = request.value("libraryId").toString();
    filter = request.value("filter").toObject().toVariantMap();
    shown = request.value("shown").toVariant().toStringList();
    paths = request.value("paths").toVariant().toStringList();
    hits = rows;
    partial = result.value("limited").toBool() || result.value("skipped").toInt() > 0;
    revision = QUuid::createUuid().toString(QUuid::WithoutBraces);
    return revision;
}

QVariantMap StudyReview::preview(const QVariantMap &selection, const ProjectCatalog &catalog,
                                 const Controller &controller) const
{
    const QVariantMap invalid{{"error", stale()}};
    if (revision.isEmpty() || selection.value("revision") != revision ||
        selection.value("library") != library) return invalid;
    const auto rows = QJsonArray::fromVariantList(selection.value("rows").toList());
    if (rows.isEmpty() || rows.size() > hits.size())
        return {{"error", QStringLiteral("请先选择复习条目。")}};
    // One catalog read for the entire set. Never silently drop changed files,
    // widen a batch to the library or resolve by display name.
    const auto scope = catalog.librarySearchScope(library, filter, shown);
    if (scope.contains("error") || scope.value("paths").toStringList() != paths) return invalid;
    const bool names = selection.value("names").toBool();
    const bool excerpts = selection.value("excerpts").toBool();
    QHash<QString, QString> roots;
    for (const auto &path : paths) roots.insert(normalizedTaskPathKey(path), path);
    QHash<QString, int> numbers;
    QStringList lines;
    int previous = -1;
    int finished = 0;
    for (const auto &row : rows) {
        const auto item = row.toObject();
        const int index = item.value("index").toInt(-1);
        if (index <= previous || index >= hits.size() || !item.value("done").isBool()) return invalid;
        previous = index;
        const auto hit = hits.at(index).toMap();
        const auto path = comparableTaskPath(hit.value("path").toString());
        const auto key = normalizedTaskPathKey(path);
        if (path.startsWith("//") || path.startsWith(':') || !controller.isCurrentProjectHit(hit)) return invalid;
        const QFileInfo file(path);
        if (!numbers.contains(key)) {
            if (!localMember(file, key, roots)) return invalid;
            numbers.insert(key, int(numbers.size()) + 1);
        }
        const bool done = item.value("done").toBool();
        if (done) ++finished;
        QString line = (done ? QStringLiteral("[x] ") : QStringLiteral("[ ] ")) +
            QStringLiteral("资料 %1").arg(numbers.value(key));
        if (names) line += QStringLiteral(" · ") + field(file.fileName());
        if (auto page = hit.value("page").toInt(); page > 0)
            line += QStringLiteral(" · 第 %1 页").arg(page);
        else if (hit.contains("start_ms"))
            line += QStringLiteral(" · ") + clockTime(hit.value("start_ms").toLongLong()) +
                QStringLiteral(" – ") + clockTime(hit.value("end_ms").toLongLong());
        lines.append(line);
        if (excerpts) lines.append(QStringLiteral("    ") + field(hit.value("excerpt").toString()));
    }
    QString heading = QStringLiteral("万象 · 复习清单\n%1 · %2 份资料 · %3 条 · 已复习 %4 条\n")
        .arg(filter.contains("studyBatch") ? QStringLiteral("本批入库副本") : QStringLiteral("资料库正文检索"))
        .arg(numbers.size()).arg(rows.size()).arg(finished);
    if (partial) heading += QStringLiteral("本次搜索存在跳过项或达到上限，仅列出所选命中。\n");
    // The anonymous text may be identical across distinct selections.
    const QJsonObject spec{{"revision", revision}, {"rows", rows}, {"names", names}, {"excerpts", excerpts}};
    const auto stamp = QCryptographicHash::hash(QJsonDocument(spec).toJson(QJsonDocument::Compact),
                                               QCryptographicHash::Sha256).toHex();
    return {{"text", heading + '\n' + lines.join('\n') + '\n'}, {"stamp", QString::fromLatin1(stamp)}};
}

QVariantMap Controller::studyReviewPreview(const QVariantMap &selection) const
{
    return studyReview.preview(selection, projectCatalog, *this);
}

QString Controller::copyStudyReview(const QVariantMap &selection, const QVariantMap &preview)
{
    const auto current = studyReviewPreview(selection);
    if (current.contains("error") || current != preview) return stale();
    return copyText(current.value("text").toString());
}

QString Controller::saveStudyReview(const QVariantMap &selection, const QVariantMap &preview, const QUrl &destination) const
{
    const auto current = studyReviewPreview(selection);
    if (current.contains("error") || current != preview) return stale();
    const auto path = comparableTaskPath(destination.toLocalFile());
    if (!destination.isLocalFile() || !destination.host().isEmpty() || destination.hasQuery() ||
        destination.hasFragment() || path.startsWith("//") || path.startsWith(':') ||
        path.mid(2).contains(':'))
        return QStringLiteral("请选择本地 TXT 文件位置。");
    const QFileInfo target(path);
    const auto folder = target.absoluteDir();
    if (normalizedTaskPathKey(folder.canonicalPath()) != normalizedTaskPathKey(folder.absolutePath()))
        return QStringLiteral("请选择不经过链接的本地文件夹。");
    return ReportExports::writeNewTextReport(target, current.value("text").toString().toUtf8(),
                                              QStringLiteral("无法保存清单，请核对目录和权限。"));
}
