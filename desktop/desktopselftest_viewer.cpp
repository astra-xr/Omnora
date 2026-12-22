#include "desktopselftest_helpers.h"
#include "selftestclipboard.h"
#include "controller.h"

#include <QClipboard>
#include <QDebug>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QGuiApplication>
#include <QPainter>
#include <QPdfWriter>
#include <QPointer>
#include <QQmlApplicationEngine>
#include <QScopeGuard>
#include <QTemporaryDir>
#include <QUrl>

namespace SelfTest {
bool verifyDocumentViewer(QQmlApplicationEngine &engine, QObject *root, Controller &controller,
                          const std::function<bool(const QString &)> &capture)
{
    QTemporaryDir samples;
    auto *dialog = root->findChild<QObject *>("documentViewer");
    auto *readerDialog = root->findChild<QObject *>("pdfReader");
    if (!samples.isValid() || !dialog || !readerDialog) return false;
    auto window = engine.newQObject(root);
    auto pane = engine.newQObject(dialog);
    auto pdf = engine.newQObject(readerDialog);
    const auto priorInputs = window.property("inputs");
    const auto jobCount = controller.jobs().size();
    const auto restore = qScopeGuard([&] { window.setProperty("inputs", priorInputs); });
    const auto suffixes = controller.documentViewer()->property("extensions").toStringList();
    if (suffixes.size() < 80 || !controller.documentViewer()->property("formatFilters").toStringList().contains("Makefile"))
        return false;
    for (const auto &ext : {".pdf", ".docx", ".xlsx", ".pptx", ".md", ".json", ".tsv", ".epub", ".py", ".toml"})
        if (!suffixes.contains(ext)) return false;
    const auto create = [&](const QString &name, const QByteArray &contents) {
        QFile f(samples.filePath(name));
        return f.open(QIODevice::NewOnly | QIODevice::WriteOnly) && f.write(contents) == contents.size()
            ? f.fileName() : QString{};
    };
    const auto notes = create(QStringLiteral("考试 计划.MD"), QStringLiteral("# 复习\n\n- 高数\n- 线代\n").toUtf8());
    const auto data = create("scores.json", R"({"n":9007199254740993,"n":1.2300})");
    const auto rows = create("subjects.tsv", QStringLiteral("科目\t进度\n高数\t复习中\n线代\t已完成\n").toUtf8());
    const auto legacy = create("legacy.doc", "unsupported");
    const auto web = create("sample.HTM",
        "<h1>Heading</h1><p>Visible paragraph.</p><script>LiteralOnly</script>"
        "<table><tr><td>first</td><td>second</td></tr></table>");
    const auto dataLarge = create("large.txt", QByteArray(2 * 1024 * 1024 + 4098, 'A') + "\n" +
                                               QStringLiteral("跨段命中").toUtf8());
    const auto binary = create("file.custom", QByteArray::fromHex("0100f1020002f400"));
    const auto unlabelled = create("unlabelledFile", QStringLiteral("无后缀正常文本").toUtf8());
    const auto changing = create("changing.txt", "before");
    if (changing.isEmpty() || web.isEmpty() || dataLarge.isEmpty() || binary.isEmpty() || unlabelled.isEmpty()) return false;
    if (notes.isEmpty() || data.isEmpty() || rows.isEmpty() || legacy.isEmpty()) return false;
    const auto path = samples.filePath(QStringLiteral("讲义.pdf"));
    {
        QPdfWriter writer(path);
        QPainter painter(&writer);
        if (!painter.isActive()) return false;
        painter.drawText(400, 400, "Omnora PDF reader");
        if (!writer.newPage()) return false;
        painter.drawText(400, 400, "Page 2");
    }
    const auto contents = [](const QString &file) {
        QFile source(file);
        return source.open(QIODevice::ReadOnly) ? source.readAll() : QByteArray{};
    };
    const auto originals = QDir(samples.path()).entryList(QDir::Files);
    QMap<QString, QByteArray> bytes;
    for (const auto &name : originals) bytes[name] = contents(samples.filePath(name));
    const auto ready = [&](const QString &file) {
        return waitForVerification([&] {
            return pane.property("ready").toBool() &&
                   pane.property("preview").property("name").toString() == QFileInfo(file).fileName();
        });
    };
    const auto mark = [&](const QString &label) {
        return pane.property("addMark").callWithInstance(pane, {QJSValue(label)}).toInt();
    };
    const auto jumpMark = [&](int identity) {
        return pane.property("goToMark").callWithInstance(pane, {QJSValue(identity)}).toBool();
    };
    window.setProperty("inputs", engine.toScriptValue(QVariantList{notes}));
    if (!invokeQml(window, "activateSearch", {QJSValue(QStringLiteral("万能文档查看器"))}) ||
        !ready(notes) || pane.property("preview").property("sections").property("length").toInt() != 2 ||
        !capture("viewer-markdown"))
        return false;
    pane.setProperty("part", 1);
    if (!pane.property("section").property("text").toString().startsWith("# ") ||
        !invokeQml(pane, "load", {QJSValue(rows)}) || !invokeQml(pane, "clearPreview") ||
        !invokeQml(pane, "load", {QJSValue(data)}) || !ready(data) ||
        !pane.property("section").property("text").toString().contains("9007199254740993") ||
        !pane.property("section").property("text").toString().contains("1.2300") ||
        !invokeQml(pane, "close"))
        return false;
    const auto selection = QVariantList{notes, rows, path};
    window.setProperty("inputs", engine.toScriptValue(selection));
    if (!invokeQml(window, "openWorkspace", {QJSValue("viewer")}) ||
        pane.property("choices").property("length").toInt() != selection.size() ||
        pane.property("waiting").toBool() || !invokeQml(pane, "load", {QJSValue(rows)}) ||
        !ready(rows) || !pane.property("isTable").toBool()) return false;
    auto *query = dialog->findChild<QObject *>("viewerQuery");
    if (!query || !query->setProperty("text", QStringLiteral("已完成")) ||
        !invokeQml(pane, "find", {QJSValue(1)}) ||
        pane.property("reader").property("coordinate").toString() != "B3" || !capture("viewer-table"))
        return false;
    pane.setProperty("textSize", 20);
    if (!invokeQml(pane, "load", {QJSValue(notes)}) || !ready(notes) ||
        !invokeQml(pane, "load", {QJSValue(rows)}) || !ready(rows) ||
        !waitForVerification([&] {
            return query->property("text").toString() == QStringLiteral("已完成") &&
                   pane.property("textSize").toInt() == 20 &&
                   pane.property("reader").property("coordinate").toString() == "B3";
        }) || !invokeQml(pane, "closeCurrent") ||
        !invokeQml(pane, "reopenClosed") || !ready(rows) ||
        pane.property("choices").property("length").toInt() != selection.size() ||
        !waitForVerification([&] {
            return pane.property("reader").property("coordinate").toString() == "B3";
        }) || !capture("viewer-session"))
        return false;
    const auto tableMark = mark(QStringLiteral("查看线代结果"));
    if (!tableMark || !invokeQml(pane, "load", {QJSValue(notes)}) || !ready(notes) ||
        !jumpMark(tableMark) || !ready(rows) ||
        !waitForVerification([&] {
            return pane.property("reader").property("coordinate").toString() == "B3";
        }) || !invokeQml(pane, "openMarks"))
        return false;
    auto *markDialog = dialog->findChild<QObject *>("viewerMarksDialog");
    if (!markDialog || !waitForVerification([&] { return markDialog->property("opened").toBool(); }) ||
        !capture("viewer-marks") || !invokeQml(engine.newQObject(markDialog), "close") ||
        !waitForVerification([&] { return !markDialog->property("visible").toBool(); })) return false;
    if (!invokeQml(pane, "load", {QJSValue(changing)}) || !ready(changing) ||
        !query->setProperty("text", QStringLiteral("before"))) return false;
    pane.setProperty("textSize", 24);
    const auto oldMark = mark(QStringLiteral("将被改写的临时样本"));
    if (!oldMark || !invokeQml(pane, "load", {QJSValue(rows)}) || !ready(rows)) return false;
    // Modify our temporary fixture outside the viewer to test revalidation.
    {
        QFile change(changing);
        if (!change.open(QIODevice::WriteOnly | QIODevice::Truncate) || change.write("after") != 5) return false;
        bytes["changing.txt"] = QByteArray("after");
    }
    if (!jumpMark(oldMark) || !ready(changing) ||
        !pane.property("viewNotice").toString().contains(QStringLiteral("未跳到旧标记")) ||
        !pane.property("markRows").property(0).property("stale").toBool() ||
        pane.property("textSize").toInt() != 16 || !query->property("text").toString().isEmpty() ||
        pane.property("section").property("text").toString() != "after")
        return false;
    if (!invokeQml(pane, "load", {QJSValue(legacy)}) || !waitForVerification([&] {
            return !pane.property("ready").toBool() && pane.property("errorText").toString().contains("DOCX");
        })) return false;
    if (!invokeQml(pane, "load", {QJSValue(web)}) || !ready(web) ||
        pane.property("preview").property("layout").toString() != "reflow" ||
        pane.property("outlineEntries").property("length").toInt() < 3 ||
        !capture("viewer-web-structure") ||
        !query->setProperty("text", QStringLiteral("LiteralOnly")) || !invokeQml(pane, "find", {QJSValue(1)}) ||
        !waitForVerification([&] { return pane.property("part").toInt() == 1; }))
        return false;
    if (!invokeQml(pane, "load", {QJSValue(dataLarge)}) || !ready(dataLarge) ||
        pane.property("preview").property("layout").toString() != "stream-text" ||
        pane.property("stream").property("next").toNumber() < 1 ||
        !query->setProperty("text", QStringLiteral("跨段命中")) || !invokeQml(pane, "find", {QJSValue(1)}) ||
        !waitForVerification([&] {
            return pane.property("stream").property("hitOffset").toNumber() > 2 * 1024 * 1024;
        }) || !pane.property("section").property("text").toString().contains(QStringLiteral("跨段命中")))
        return false;
    // Byte bookmarks restore an actual non-first segment, not just a saved
    // scrollbar or the most recent search hit.
    constexpr int fragment = 2 * 65536;
    if (!invokeQml(pane, "seek", {QJSValue(fragment)}) ||
        !waitForVerification([&] {
            return !pane.property("waiting").toBool() &&
                   int(pane.property("stream").property("offset").toNumber()) == fragment;
        })) return false;
    const auto rawMark = mark(QStringLiteral("大文件字节段"));
    if (!rawMark || !invokeQml(pane, "load", {QJSValue(notes)}) || !ready(notes) ||
        !jumpMark(rawMark) || !ready(dataLarge) ||
        int(pane.property("stream").property("offset").toNumber()) != fragment ||
        pane.property("markRows").property(0).property("stale").toBool()) return false;
    if (!invokeQml(pane, "load", {QJSValue(binary)}) || !ready(binary) ||
        pane.property("stream").property("mode").toString() != "hex" ||
        !pane.property("section").property("text").toString().toUpper().contains("01 00 F1 02") ||
        !invokeQml(pane, "load", {QJSValue(unlabelled)}) || !ready(unlabelled) ||
        pane.property("stream").property("mode").toString() != "text" ||
        !pane.property("section").property("text").toString().contains(QStringLiteral("无后缀正常文本")))
        return false;

    // The collection search uses the genuine Qt bridge and a separately
    // cancelable worker, rather than reading every file into the visible pane.
    QJSValue collection;
    const auto findAcross = [&](const QString &word) {
        if (!invokeQml(pane, "openCollectionSearch")) return false;
        auto *object = root->findChild<QObject *>("viewerCollectionSearch");
        if (!object) return false;
        collection = engine.newQObject(object);
        if (!waitForVerification([&] {
            return collection.property("opened").toBool();
        })) return false;
        collection.setProperty("query", QJSValue(word));
        return invokeQml(collection, "startSearch") && waitForVerification([&] {
            return !controller.documentViewer()->property("searchBusy").toBool() &&
                   collection.property("hits").property("length").toInt() == 1;
        }, 22000);
    };
    if (!findAcross(QStringLiteral("已完成")) || !ready(unlabelled) ||
        !capture("viewer-collection-search"))
        return false;
    // Exercise the real report controller and clipboard in this dedicated
    // test session; never copy a user document or write near an input.
    QTemporaryDir reportDir;
    if (!reportDir.isValid() || !invokeQml(collection, "openSummary")) return false;
    auto *summaryObject = root->findChild<QObject *>("viewerCollectionSummary");
    if (!summaryObject || !waitForVerification([&] { return summaryObject->property("opened").toBool(); }))
        return false;
    auto summary = engine.newQObject(summaryObject);
    const QPointer<QObject> summaryGuard(summaryObject);
    auto *textView = root->findChild<QObject *>("viewerCollectionSummaryPreview");
    if (!textView || !waitForVerification([&] {
            return textView->property("text").toString().contains("B3");
        }) || !capture("viewer-collection-summary"))
        return false;
    const auto previewText = textView->property("text").toString();
    if (previewText.contains(QStringLiteral("已完成")) || previewText.contains("subjects.tsv") ||
        previewText.contains(samples.path())) return false;
    // Never snapshot or "restore" someone else's text/MIME formats. An
    // explicitly enabled system test belongs on a disposable clipboard.
    if (!ExcerptClipboard::verify("viewer-search-summary", [&] {
            auto *clipboard = QGuiApplication::clipboard();
            return clipboard && summary.property("copyReport").callWithInstance(summary).toBool() &&
                   clipboard->text() == previewText;
        })) return false;
    const auto destination = reportDir.filePath(QStringLiteral("查找摘要.txt"));
    const auto destinationUrl = engine.toScriptValue(QUrl::fromLocalFile(destination));
    const auto saveReport = [&] {
        return summary.property("saveReport").callWithInstance(summary, {destinationUrl}).toBool();
    };
    if (!saveReport() ||
        contents(destination) != previewText.toUtf8() ||
        saveReport() || contents(destination) != previewText.toUtf8() ||
        !invokeQml(summary, "close") || !waitForVerification([&] {
            return !summaryGuard || !summaryGuard->property("visible").toBool();
        }))
        return false;
    qInfo("Viewer search summary verified: authentic search snapshot, no source name or excerpt by default, exact saved text, no overwrite.");
    if (!invokeQml(collection, "selectResult", {QJSValue(0)}) || !ready(rows) ||
        !waitForVerification([&] {
            return pane.property("reader").property("coordinate").toString() == "B3";
        }))
        return false;
    if (!findAcross(QStringLiteral("跨段命中")) ||
        !invokeQml(collection, "selectResult", {QJSValue(0)}) || !ready(dataLarge) ||
        !waitForVerification([&] {
            return pane.property("stream").property("hitOffset").toNumber() > 2 * 1024 * 1024;
        }))
        return false;
    if (!findAcross("after") || !ready(dataLarge)) return false;
    {
        QFile change(changing);
        if (!change.open(QIODevice::WriteOnly | QIODevice::Truncate) || change.write("other") != 5) return false;
        bytes["changing.txt"] = QByteArray("other");
    }
    if (!invokeQml(collection, "selectResult", {QJSValue(0)}) ||
        !waitForVerification([&] {
            return pane.property("errorText").toString().contains(QStringLiteral("重新查找")) ||
                   pane.property("viewNotice").toString().contains(QStringLiteral("重新查找"));
        }) || !ready(dataLarge))
        return false;
    qInfo("Open-document collection search verified: genuine worker table/stream jumps, unchanged task inputs, and stale result keeps the previous preview.");

    const auto sessionCount = pane.property("choices").property("length").toInt();
    if (!invokeQml(pane, "load", {QJSValue(path)}) ||
        !waitForVerification([&] { return pane.property("pdfCard").toBool(); }) ||
        !pane.property("visible").toBool() || pdf.property("visible").toBool() ||
        !invokeQml(pane, "launchPdf") || !waitForVerification([&] {
            const auto image = pdf.property("images").property(0).toVariant().toUrl().toLocalFile();
            return !pane.property("visible").toBool() && pdf.property("visible").toBool() &&
                   pdf.property("sizes").property("length").toInt() == 2 &&
                   QFileInfo(image).isFile() && !controller.inspecting();
        }, 20000) || !pdf.property("returnsToViewer").toBool() || !invokeQml(pdf, "leave") ||
        !waitForVerification([&] {
            return !pdf.property("visible").toBool() && pane.property("opened").toBool() &&
                   pane.property("pdfCard").toBool() && pane.property("requested").toString() == path;
        }) ||
        pane.property("choices").property("length").toInt() != sessionCount ||
        pane.property("marks").property("length").toInt() != 3 ||
        mark(QStringLiteral("PDF 应使用自身书签")) != 0 ||
        !invokeQml(pane, "close") || !waitForVerification([&] {
            return !pane.property("visible").toBool() &&
                   pane.property("choices").property("length").toInt() == 0 &&
                   pane.property("marks").property("length").toInt() == 0;
        }))
        return false;
    if (controller.jobs().size() != jobCount || window.property("inputs").toVariant().toList() != selection ||
        QDir(samples.path()).entryList(QDir::Files) != originals) return false;
    for (const auto &name : originals)
        if (bytes[name] != contents(samples.filePath(name))) return false;
    qInfo("Document viewer verified: Markdown, JSON, table, session restore, table and byte bookmarks, changed-source guard, HTML structure, streaming search, unknown text/hex, explicit PDF handoff, source integrity.");
    return true;
}
} // namespace SelfTest
