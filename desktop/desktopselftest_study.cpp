#include "controller.h"
#include "desktopselftest_helpers.h"
#include "studyarchiverecord.h"
#include <QClipboard>
#include <QGuiApplication>
#include <QCryptographicHash>
#include <QDir>
#include <QDragEnterEvent>
#include <QFile>
#include <QImage>
#include <QMimeData>
#include <QPainter>
#include <QPdfWriter>
#include <QQmlApplicationEngine>
#include <QQmlComponent>
#include <QQuickItem>
#include <QQuickWindow>
#include <QTemporaryDir>
#include <memory>

namespace SelfTest {
namespace {
// Nothing is drawn as PDF text. This test must cross the real OCR boundary.
bool writeScans(const QString &path, const QString &second)
{
    QPdfWriter pdf(path);
    pdf.setResolution(144);
    QPainter out(&pdf);
    if (!out.isActive()) return false;
    for (int i = 0; i < 2; ++i) {
        if (i && !pdf.newPage()) return false;
        QImage image(1200, 1680, QImage::Format_RGB32);
        image.fill(Qt::white);
        QPainter ink(&image);
        auto font = ink.font();
        font.setPixelSize(76);
        ink.setFont(font);
        ink.drawText(image.rect(), Qt::AlignCenter, i ? second : QStringLiteral("Study notes"));
        ink.end();
        out.drawImage(out.viewport(), image);
    }
    return out.end();
}

QByteArray fingerprint(const QString &path)
{
    QFile file(path);
    if (!file.open(QIODevice::ReadOnly)) return {};
    QCryptographicHash hash(QCryptographicHash::Sha256);
    return hash.addData(&file) ? hash.result() : QByteArray{};
}

// Two real hits: a saved note and page two of a Tesseract-processed PDF.
bool verifyStudyReview(QQmlApplicationEngine &engine, QObject *root, Controller &controller,
                       const QTemporaryDir &files, const QString &previous, const QString &query)
{
    const auto child = [root](const char *name) { return root->findChild<QObject *>(name); };
    const auto click = [&](const char *name) {
        auto *button = child(name);
        return button && button->property("visible").toBool() && button->property("enabled").toBool() &&
               QMetaObject::invokeMethod(button, "clicked");
    };
    if (!child("studyReview")) return false;
    auto deck = engine.newQObject(child("studyReview"));
    auto search = engine.newQObject(child("libraryBodySearch"));
    const auto fail = [&](const char *stage) {
        qWarning() << "Study review failed:" << stage << deck.property("notice").toString();
        return false;
    };
    if (click("openStudyReview") || !click("selectStudyHits") || !click("openStudyReview") ||
        deck.property("rows").property("length").toInt() != 2 ||
        !click("previousStudyItem") || deck.property("cursor").toInt() != 1 ||
        !click("nextStudyItem") || deck.property("cursor").toInt() != 0 ||
        !click("markStudyItem") || deck.property("doneCount").toInt() != 1 ||
        deck.property("cursor").toInt() != 1) return fail("selection, wrap, advance");
    deck.setProperty("practice", true);
    const auto displayed = [&] { return child("studyReviewText")->property("text").toString(); };
    if (displayed().contains(query, Qt::CaseInsensitive) || !displayed().contains(QStringLiteral("［　　］")) ||
        !click("revealStudyItem") || !displayed().contains(query, Qt::CaseInsensitive) ||
        !click("previousStudyItem") || deck.property("revealed").toBool()) return fail("cloze practice and recall");
    // Keep an already completed hit in the hard subset. A shuffled two-card
    // session must reverse playback but still submit ascending IDs for TXT.
    if (!click("markStudyHard") || deck.property("hardCount").toInt() != 1 ||
        !deck.property("done").toBool()) return fail("hard mark independent of progress");
    deck.setProperty("hardOnly", true);
    if (!child("studyHardOnly") || !child("studyHardOnly")->property("checked").toBool() ||
        deck.property("rows").property("length").toInt() != 1 || !click("previewStudyList") ||
        !deck.property("ready").toBool() || !displayed().contains(QStringLiteral("1 条 · 已复习 1 条")) ||
        !invokeQml(deck, "resetPreview")) return fail("hard subset preview");
    deck.setProperty("hardOnly", false);
    if (!click("studyShuffle") || deck.property("index").toInt() != 1 ||
        deck.property("revealed").toBool() || !click("previewStudyList") || !deck.property("ready").toBool() ||
        !displayed().contains(QStringLiteral("[x] 资料 1")) || !displayed().contains(QStringLiteral("[ ] 资料 2")) ||
        !invokeQml(deck, "resetPreview")) return fail("shuffled practice and canonical export");
    // Self-assessment is a temporary overlay on that same order. The hard,
    // completed item (ID 0) is the only one we miss, then retry successfully.
    if (!click("startStudyRound") || click("studyKnew") || click("previewStudyList") ||
        deck.property("index").toInt() != 1 || displayed().contains(query, Qt::CaseInsensitive) ||
        !click("revealStudyItem") || !displayed().contains(query, Qt::CaseInsensitive) ||
        !click("studyKnew") || deck.property("index").toInt() != 0 || click("studyForgot") ||
        !click("revealStudyItem") || !click("studyForgot") || !deck.property("roundFinished").toBool() ||
        !child("studyRoundSummary") || !child("studyRoundSummary")->property("text").toString().contains(QStringLiteral("没记住 1 条")) ||
        !click("retryStudyMisses") || deck.property("index").toInt() != 0 || deck.property("revealed").toBool() ||
        !click("revealStudyItem") || !click("studyKnew") || !deck.property("roundFinished").toBool() ||
        click("retryStudyMisses") || !click("exitStudyRound") || !deck.property("round").isNull() ||
        deck.property("index").toInt() != 1 || deck.property("doneCount").toInt() != 1 ||
        !click("studyShuffle") || deck.property("index").toInt() != 0 || !deck.property("hard").toBool() ||
        !deck.property("done").toBool()) return fail("self-rating, missed-only retry and restore");
    deck.setProperty("practice", false);
    deck.setProperty("cursor", 0);
    deck.setProperty("remaining", true);
    if (deck.property("rows").property("length").toInt() != 1 || !click("markStudyItem") ||
        deck.property("rows").property("length").toInt() || click("previewStudyList"))
        return fail("remaining and completed");
    deck.setProperty("remaining", false);
    if (!click("markStudyItem") || !click("previewStudyList") || !deck.property("ready").toBool())
        return fail("undo and preview");
    const auto selection = [&] { return deck.property("selection").callWithInstance(deck).toVariant().toMap(); };
    const auto preview = [&] { return deck.property("reviewed").toVariant().toMap(); };
    const auto anonymous = preview();
    const auto text = anonymous.value("text").toString();
    // The Chinese query “资料” is also a fixed label. Compare the whole
    // private-by-default report, rather than banning that literal substring.
    const bool pdfFirst = deck.property("hits").property(0).property("page").toInt() == 2;
    const auto page = QStringLiteral(" · 第 2 页");
    const auto expected = QStringLiteral("万象 · 复习清单\n资料库正文检索 · 2 份资料 · 2 条 · 已复习 1 条\n\n") +
        QStringLiteral("[ ] 资料 1") + (pdfFirst ? page : QString{}) +
        QStringLiteral("\n[x] 资料 2") + (pdfFirst ? QString{} : page) + '\n';
    if (text != expected) return fail("anonymous page checklist");
    auto invalid = selection();
    invalid["library"] = "another";
    if (!controller.studyReviewPreview(invalid).contains("error")) return fail("library identity");
    invalid = selection();
    auto row = invalid.value("rows").toList().first();
    invalid["rows"] = QVariantList{row, row};
    if (!controller.studyReviewPreview(invalid).contains("error")) return fail("duplicate row refusal");
    deck.setProperty("includeNames", true);
    deck.setProperty("includeExcerpts", true);
    if (!invokeQml(deck, "refreshPreview")) return fail("opt in");
    const auto rich = preview();
    const auto richText = rich.value("text").toString();
    const auto reviewed = selection();
    const auto destination = files.filePath(QStringLiteral("复习清单.txt"));
    const auto url = QUrl::fromLocalFile(destination);
    const auto save = [&] { return deck.property("saveReview").callWithInstance(deck, {engine.toScriptValue(url)}).toBool(); };
    const auto parked = files.filePath("held.txt");
    if (!richText.contains("\n    ") || !richText.contains(QFileInfo(previous).fileName()) ||
        richText.contains(files.path()) || controller.saveStudyReview(reviewed, anonymous, url).isEmpty() ||
        !QFile::rename(previous, parked) || save() || controller.copyStudyReview(reviewed, rich).isEmpty() ||
        QFileInfo::exists(destination) || !QFile::rename(parked, previous)) return fail("opt-in and stale source");
    if (!save() || save()) return fail("fresh destination only");
    QFile output(destination);
    if (!output.open(QIODevice::ReadOnly) || output.readAll() != richText.toUtf8())
        return fail("preview equals bytes");
    if (QGuiApplication::platformName() == "offscreen" &&
        (!deck.property("copyReview").callWithInstance(deck).toBool() ||
         QGuiApplication::clipboard()->text() != richText)) return fail("Qt clipboard");
    if (!invokeQml(deck, "close") || !click("selectStudyHits") ||
        !invokeQml(search, "selectRow", {0, true}) || !click("openStudyReview") ||
        deck.property("rows").property("length").toInt() != 1 || deck.property("includeNames").toBool() ||
        deck.property("includeExcerpts").toBool() || !invokeQml(deck, "close") ||
        !invokeQml(search, "conditionsEdited") || controller.copyStudyReview(reviewed, rich).isEmpty() ||
        !deck.property("revision").toString().isEmpty() || deck.property("doneCount").toInt() ||
        deck.property("hardRows").property("length").toInt())
        return fail("selection change, privacy reset and expired preview");
    qInfo("Study review verified: two sources, navigation, progress, hard subset, shuffle, self-rating, missed-only retry, private preview, exact TXT, stale refusal.");
    return true;
}

} // namespace

bool verifyStudyArchive(QQmlApplicationEngine &engine, QObject *root, Controller &controller, const QString &taskDirectory)
{
    QTemporaryDir files;
    const auto child = [root](const char *name) { return root->findChild<QObject *>(name); };
    const auto click = [&](const char *name) {
        auto *control = child(name);
        return control && control->property("visible").toBool() && control->property("enabled").toBool() &&
               QMetaObject::invokeMethod(control, "clicked");
    };
    for (const auto *name : {"projectWorkbench", "libraryWorkbench", "studyArchive", "studyArchiveLanguage",
                             "studyArchiveOutput", "libraryIntakePreview", "libraryBodySearch", "pdfReader",
                             "libraryBodyQuery", "toggleStudySearchScope"})
        if (!child(name)) { qWarning() << "Missing study archive control" << name; return false; }
    auto library = engine.newQObject(child("libraryWorkbench"));
    auto archive = engine.newQObject(child("studyArchive"));
    auto intake = engine.newQObject(child("libraryIntakePreview"));
    auto search = engine.newQObject(child("libraryBodySearch"));
    auto reader = engine.newQObject(child("pdfReader"));
    const auto fail = [&](const char *stage) {
        qWarning() << "Study archive check failed:" << stage << archive.property("notice").toString()
                   << intake.property("notice").toString() << search.property("notice").toString();
        return false;
    };

    const bool chinese = qEnvironmentVariableIntValue("FORMABOX_VERIFY_STUDY_ZH") == 1;
    const auto phrase = chinese ? QStringLiteral("中文资料搜索测试") : QStringLiteral("ARCHIVE TARGET");
    const auto query = chinese ? QStringLiteral("资料") : QStringLiteral("archive");
    const auto good = files.filePath(QStringLiteral("扫描资料 甲.pdf"));
    const auto bad = files.filePath(QStringLiteral("扫描资料 乙.pdf"));
    const auto skipped = files.filePath(QStringLiteral("扫描资料 丙.pdf"));
    const auto moved = files.filePath(QStringLiteral("原件已移动.pdf"));
    const auto output = files.filePath("archive");
    const auto previous = files.filePath(QStringLiteral("已有笔记.txt"));
    if (!files.isValid()) return fail("prepare temporary directory");
    QFile note(previous);
    const auto noteBytes = phrase.toUtf8();
    if (!note.open(QIODevice::WriteOnly) || note.write(noteBytes) != noteBytes.size()) return fail("create earlier note");
    note.close();
    QFile broken(bad);
    if (!writeScans(good, phrase) || !broken.open(QIODevice::WriteOnly) ||
        broken.write("%PDF-1.7\ninvalid") < 0) return fail("create input fixtures");
    broken.close();
    if (!QFile::copy(bad, skipped)) return fail("prepare a second damaged PDF");
    const auto sourceHash = fingerprint(good);
    const auto project = controller.saveProject({}, "Archive project", {good, bad, skipped}).value("id").toString();
    const auto other = controller.createLibrary("Other library").value("id").toString();
    const auto target = controller.createLibrary("Study archive").value("id").toString();
    if (project.isEmpty() || other.isEmpty() || target.isEmpty() || !controller.activateProject(project) ||
        !controller.addLibraryMembers(target, {previous}, {}, {}).isEmpty() ||
        !controller.configureLibraryIndex(target, true, false).isEmpty() ||
        !invokeQml(engine.newQObject(root), "openWorkspace", {QJSValue("projects")}) ||
        !invokeQml(engine.newQObject(child("projectWorkbench")), "openLibraries", {"", "", ""}))
        return fail("open library from project");
    library.setProperty("selectedId", target);
    const auto select = [&](const QStringList &paths) {
        return invokeQml(archive, "choose", {engine.toScriptValue(paths)});
    };
    const auto preview = [&] {
        return click("previewStudyArchive") && waitForVerification([&] {
            return !controller.inspecting() && !archive.property("pending").toBool();
        }, 45000) && archive.property("ready").toBool();
    };
    const auto dropFiles = [](QObject *host, const QJSValue &dialog, const QStringList &paths) {
        auto *area = host->findChild<QQuickItem *>("studyArchiveDrop");
        if (!area || !waitForVerification([&] { return area->window() && area->isVisible() &&
                area->width() > 0 && area->height() > 0 && dialog.property("opened").toBool(); })) return false;
        QMimeData data;
        QList<QUrl> urls;
        for (const auto &path : paths) urls.append(QUrl::fromLocalFile(path));
        data.setUrls(urls);
        const auto point = area->mapToScene(area->boundingRect().center());
        QDragEnterEvent enter(point.toPoint(), Qt::CopyAction, &data, Qt::LeftButton, Qt::NoModifier);
        QCoreApplication::sendEvent(area->window(), &enter);
        QDropEvent drop(point, Qt::CopyAction, &data, Qt::LeftButton, Qt::NoModifier);
        QCoreApplication::sendEvent(area->window(), &drop);
        return drop.isAccepted() && drop.dropAction() == Qt::CopyAction;
    };
    const auto append = [&](const QStringList &paths) { return dropFiles(root, archive, paths); };
    const auto count = [&](const char *property) { return archive.property(property).property("length").toInt(); };
    const auto before = controller.jobs().size();
    if (!click("openStudyArchive") || !child("studyArchiveLanguage")->setProperty("currentIndex", chinese ? 0 : 2) ||
        !child("studyArchiveOutput")->setProperty("text", output) || !select({good, bad, good}) ||
        !click("previewStudyArchive") || archive.property("ready").toBool() ||
        !click("clearStudyInputs") || count("files") || !append({good}) || !append({good, bad}) || count("files") != 2 ||
        append({skipped, previous}) || count("files") != 2 || append(QStringList(13, skipped)) ||
        !preview() || !invokeQml(archive, "removeFile", {1}) || archive.property("ready").toBool() ||
        count("files") != 1 || !append({bad, skipped}) || count("files") != 3 || !preview() ||
        !QFile::rename(good, moved) || !click("confirmStudyArchive") ||
        archive.property("ready").toBool() || controller.jobs().size() != before || QFileInfo::exists(output) ||
        !QFile::rename(moved, good) || !preview()) return fail("read-only preview, duplicate and moved original");
    if (!runTask(controller, [&] { return click("confirmStudyArchive"); }, 120000) ||
        count("copies") != 1 || count("failures") != 2 || sourceHash.isEmpty() || fingerprint(good) != sourceHash)
        return fail("OCR raster PDF and report damaged PDF");
    const auto initial = archive.property("taskId").toString();
    if (!invokeQml(archive, "close")) return fail("close archive");
    library.setProperty("selectedId", other);
    if (!click("openStudyArchive") || count("batches") || !archive.property("taskId").toString().isEmpty() ||
        !invokeQml(archive, "close")) return fail("isolate libraries");
    library.setProperty("selectedId", target);
    if (!click("openStudyArchive") || initial.isEmpty() || archive.property("taskId").toString() != initial ||
        !writeScans(bad, chinese ? QStringLiteral("修复后的练习册") : QStringLiteral("REPAIRED SOURCE")) || !child("studyArchiveOutput")->setProperty("text", output))
        return fail("resume target archive");
    // The worker returns native separators on Windows. Use the exact keys the
    // delegates receive; normalize only for comparing with our Qt fixtures.
    const auto retryKey = archive.property("failures").property(0).property("path").toString();
    const auto skipKey = archive.property("failures").property(1).property("path").toString();
    if (QDir::fromNativeSeparators(retryKey) != bad || QDir::fromNativeSeparators(skipKey) != skipped ||
        !writeScans(skipped, "DEFERRED") || count("retryPaths") != 2 ||
        !click("toggleStudyRetries") || count("retryPaths") != 0 || !click("toggleStudyRetries") || count("retryPaths") != 2 ||
        !invokeQml(archive, "selectRetry", {skipKey, false}) || !invokeQml(archive, "selectRetry", {retryKey, false}) ||
        count("retryPaths") != 0 || click("retryStudyArchive") || !invokeQml(archive, "selectRetry", {retryKey, true}) ||
        count("retryPaths") != 1) return fail("select one failed PDF and block empty retry");
    const auto repairedHash = fingerprint(bad);
    const auto skippedHash = fingerprint(skipped);
    if (!runTask(controller, [&] { return click("retryStudyArchive"); }, 120000) ||
        archive.property("taskId").toString() == initial || count("copies") != 2 || count("failures") != 1 ||
        archive.property("failures").property(0).property("path").toString() != skipKey)
        return fail("retry only the failed scan");
    const auto repaired = archive.property("taskId").toString();
    const auto linkedReport = archive.property("report").property("path").toString();
    const auto switchBatch = [&](int index, const QString &expected) {
        auto *picker = child("studyArchiveBatches");
        return picker && picker->property("visible").toBool() &&
               QMetaObject::invokeMethod(picker, "activated", Q_ARG(int, index)) &&
               archive.property("taskId").toString() == expected;
    };
    if (count("batches") != 2 || !click("newStudyBatch") || !append({good}) || !preview() ||
        !switchBatch(2, initial) || count("retryPaths") != 1 ||
        archive.property("retryPaths").property(0).toString() != retryKey ||
        click("searchStudyCopies") || !click("newStudyBatch") || count("files") != 1 ||
        archive.property("ready").toBool() || click("confirmStudyArchive") ||
        !switchBatch(1, repaired) || count("retryPaths") != 1 ||
        archive.property("retryPaths").property(0).toString() != skipKey || controller.jobs().size() != before + 2)
        return fail("return to older batch, keep retry choices and draft but not approval");
    if (!click("reviewStudyArchive") || !waitForVerification([&] { return intake.property("ready").toBool(); }) ||
        intake.property("libraryId").toString() != target || intake.property("addPaths").property("length").toInt() != 2 ||
        library.property("shownMembers").toVariant().toList().size() != 1)
        return fail("retry only the failed scan and preview PDF copies");
    // Confirm just one of two copies; the earlier note has the same keyword.
    auto picked = engine.newArray(1);
    const auto copy = intake.property("addPaths").property(0).toString();
    picked.setProperty(0, copy);
    intake.setProperty("picked", picked);
    if (!click("confirmLibraryIntake") || !search.property("visible").toBool() ||
        !search.property("batchOnly").toBool() || library.property("shownMembers").toVariant().toList().size() != 2)
        return fail("retain confirmed copies only");
    const auto shown = search.property("memberIds").callWithInstance(search).toVariant().toStringList();
    auto batch = search.property("batch").toVariant().toMap();
    if (shown.size() != 2 || batch.value("selection").toMap().size() != 1)
        return fail("capture only confirmed members");
    const auto parked = files.filePath("parked-copy.pdf");
    if (!invokeQml(search, "close") || !click("openStudyArchive") ||
        archive.property("taskId").toString() != repaired || count("files") != 1 ||
        archive.property("batch").property("joined").toInt() != 1 ||
        count("waiting") != 1 || count("shownRows") != 2 ||
        !child("onlyPendingStudyRows")->setProperty("checked", false) || count("shownRows") != 3 ||
        !child("onlyPendingStudyRows")->setProperty("checked", true) || count("shownRows") != 2 ||
        !click("reviewStudyArchive") || !waitForVerification([&] { return intake.property("ready").toBool(); }) ||
        intake.property("rows").property("length").toInt() != 1 ||
        intake.property("addPaths").property("length").toInt() != 1 ||
        intake.property("addPaths").property(0).toString() == copy || !invokeQml(intake, "close") ||
        !click("openStudyArchive") || !QFile::rename(copy, parked) || !click("searchStudyCopies") ||
        search.property("visible").toBool() || !archive.property("visible").toBool() ||
        archive.property("notice").toString().isEmpty() || !QFile::rename(parked, copy) ||
        !click("searchStudyCopies") || !search.property("visible").toBool() || !search.property("batchOnly").toBool() ||
        search.property("batch").toVariant().toMap() != batch)
        return fail("resume unconfirmed copies, reject missing reference, search only the linked copy");
    const auto rejected = [&] {
        return !controller.searchLibrary(target, {{"studyBatch", batch}}, shown, query).isEmpty();
    };
    batch["library"] = other;
    if (!rejected()) return fail("do not widen stale batch to another library");
    batch["library"] = target;
    batch["task"] = initial;
    if (!rejected()) return fail("reject earlier scan task");
    const auto hits = [&] { return search.property("hits"); };
    const auto run = [&] {
        return click("runLibraryBodySearch") && waitForVerification([&] {
            return !controller.inspecting() && !search.property("pending").toBool();
        });
    };
    const auto noticeStarts = [&](const QString &prefix) { return search.property("notice").toString().startsWith(prefix); };
    const auto switchScope = [&] {
        return click("toggleStudySearchScope") && !hits().property("length").toInt() &&
            child("libraryBodyQuery")->property("text").toString() == query;
    };
    if (!child("libraryBodyQuery")->setProperty("text", query) || !run() || !noticeStarts(QStringLiteral("已读取 1 份")) ||
        hits().property("length").toInt() != 1 || QDir::fromNativeSeparators(hits().property(0).property("path").toString()) != copy ||
        !switchScope() || !run() || !noticeStarts(QStringLiteral("复用 0 份 · 提取 2 份")) || hits().property("length").toInt() != 2)
        return fail("batch-only read, then explicit indexed library search");
    const auto earlier = hits().property(hits().property(0).property("suffix").toString() == "txt" ? 0 : 1);
    if (!verifyStudyReview(engine, root, controller, files, previous, query)) return fail("cross-file study review");
    if (QDir::fromNativeSeparators(earlier.property("path").toString()) != previous || !switchScope() ||
        search.property("openHit").callWithInstance(search, {earlier}).toBool() || !run() ||
        !switchScope() || !run() || !noticeStarts(QStringLiteral("复用 2 份 · 提取 0 份")) ||
        !switchScope() || !run() || !noticeStarts(QStringLiteral("已读取 1 份")) || hits().property("length").toInt() != 1)
        return fail("refuse out-of-batch hits, preserve whole-library index and selection");
    const auto hit = search.property("hits").property(0);
    const auto origin = [&] { return search.property("openOrigin").callWithInstance(search, {hit}).toBool(); };
    if (hit.property("page").toInt() != 2 || !QFile::rename(good, moved) || origin() ||
        !search.property("notice").toString().contains(QStringLiteral("原件已移动或修改")) ||
        !controller.relocateProjectInput(project, good, QUrl::fromLocalFile(moved)).value("error").toString().isEmpty() ||
        !click("selectStudyHits") || !click("openStudyReview") || !click("previewStudyList") ||
        !child("studyReviewText")->property("text").toString().contains(QStringLiteral("本批入库副本")) ||
        !invokeQml(engine.newQObject(child("studyReview")), "resetPreview") ||
        !click("visitStudyOrigin") || !waitForVerification([&] {
            return !controller.inspecting() && reader.property("shownDocument").toBool() &&
                reader.property("currentPage").toInt() == 1 &&
                QDir::fromNativeSeparators(reader.property("sourcePath").toString()) == QDir::fromNativeSeparators(moved);
        }) || !invokeQml(reader, "close") || fingerprint(moved) != sourceHash ||
        repairedHash.isEmpty() || fingerprint(bad) != repairedHash ||
        skippedHash.isEmpty() || fingerprint(skipped) != skippedHash)
        return fail("reject missing original, relink, open original page 2, preserve all originals");
    if (count("files") || !search.property("batch").isNull() || !invokeQml(engine.newQObject(child("projectWorkbench")), "openLibraries", {"", "", ""}))
        return fail("clear temporary search scope");
    library.setProperty("selectedId", target);
    if (!click("openLibraryBodySearch") || search.property("batchOnly").toBool() || child("toggleStudySearchScope")->property("visible").toBool() ||
        !child("libraryBodyQuery")->property("text").toString().isEmpty())
        return fail("ordinary library search remains independent");
    if (!invokeQml(search, "close") || !invokeQml(library, "close")) return fail("close first library session");

    // A batch with no successful copies cannot have a library artifact link.
    const auto orphan = files.filePath(QStringLiteral("未能识别.pdf"));
    QFile raw(orphan);
    if (!raw.open(QIODevice::WriteOnly) || raw.write("%PDF-1.7\ninvalid") < 0) return fail("write damaged original");
    raw.close();
    if (!runTask(controller, [&] {
        return !controller.submit("pdf.scan_library", {orphan}, {{"language", chinese ? "chi_sim" : "eng"}}, output).isEmpty();
    }, 120000)) return fail("produce a report with no readable scans");
    const auto failedTask = controller.jobs().constLast().toMap();
    const auto failedId = failedTask.value("taskId").toString();
    const auto failedOutputs = failedTask.value("outputs").toList();
    if (failedOutputs.size() != 1 || failedOutputs.first().toMap().value("scanFailures").toList().size() != 1)
        return fail("record-only task");
    const auto record = failedOutputs.first().toMap().value("path").toString();
    const auto duplicate = files.filePath(QFileInfo(record).fileName());
    if (!QFile::copy(record, duplicate) || !writeScans(orphan, phrase)) return fail("repair the original offline");
    const auto repairedSource = fingerprint(orphan);

    // A second controller and a fresh dialog re-read the real temporary SQLite
    // history and catalog. No in-memory archive IDs or retry choices are reused.
    Controller restored(taskDirectory);
    if (restored.jobs().isEmpty()) return fail("reload task history");
    const auto persisted = restored.jobs().constLast().toMap();
    if (!restored.historyWarning().isEmpty() || persisted.value("taskId") != failedId ||
        !persisted.value("toolId").toString().isEmpty()) return fail("reopen completed task without request");
    const auto catalog = restored.libraryView();
    const auto inspect = [&](const QVariantList &jobs) {
        return StudyArchiveRecord::inspect(jobs, catalog, target, record);
    };
    auto outside = persisted;
    outside["directory"] = files.filePath("not-the-task");
    auto unsignedJob = persisted;
    auto unsignedRow = failedOutputs.first().toMap();
    unsignedRow.remove("scanReportSha256");
    unsignedJob["outputs"] = QVariantList{unsignedRow};
    auto crossTask = persisted;
    auto wrongSource = failedOutputs.first().toMap();
    wrongSource["scanFailures"] = QVariantList{QVariantMap{{"path", skipped}}};
    crossTask["outputs"] = QVariantList{wrongSource};
    if (inspect({persisted}).value("task") != failedId || !inspect({}).contains("error") ||
        !inspect({outside}).contains("error") || !inspect({unsignedJob}).contains("error") ||
        !inspect({crossTask}).contains("error") || !inspect({persisted, persisted}).contains("error") ||
        restored.checkStudyArchiveRecord(target, linkedReport).value("task") != repaired)
        return fail("match report only to exact local task, directory, digest and failed sources");
    auto *window = qobject_cast<QQuickWindow *>(root);
    if (!window) return fail("find library host window");
    QQmlComponent component(&engine);
    component.loadFromModule("Omnora", "LibraryWorkbench");
    std::unique_ptr<QObject> fresh(component.createWithInitialProperties({
        {"workspaceInputs", QVariantList{}}, {"workspaceRevision", QStringLiteral("[\"\",0]")},
        {"temporaryBatch", false},
        {"parent", QVariant::fromValue(window->contentItem())}, {"controller", QVariant::fromValue(&restored)}}));
    if (!fresh) { qWarning() << component.errors(); return fail("recreate library UI"); }
    auto freshLibrary = engine.newQObject(fresh.get());
    auto freshArchive = engine.newQObject(fresh->findChild<QObject *>("studyArchive"));
    auto freshSearch = engine.newQObject(fresh->findChild<QObject *>("libraryBodySearch"));
    auto freshIntake = engine.newQObject(fresh->findChild<QObject *>("libraryIntakePreview"));
    const auto dropRecord = [&](const QString &path) { return dropFiles(fresh.get(), freshArchive, {path}); };
    const auto freshClick = [&](const char *name) {
        auto *control = fresh->findChild<QObject *>(name);
        return control && control->property("visible").toBool() && control->property("enabled").toBool() &&
               QMetaObject::invokeMethod(control, "clicked");
    };
    if (!invokeQml(freshLibrary, "show", {"", "", ""})) return fail("open restored library");
    freshLibrary.setProperty("selectedId", other);
    if (!invokeQml(freshLibrary, "openStudyArchive") || freshArchive.property("batches").property("length").toInt() ||
        dropRecord(linkedReport) || freshArchive.property("notice").toString().isEmpty() ||
        !invokeQml(freshArchive, "close")) return fail("no restored or hand-picked linked batches in unrelated library");
    freshLibrary.setProperty("selectedId", target);
    if (!invokeQml(freshLibrary, "openStudyArchive") || freshArchive.property("batches").property("length").toInt() != 1 ||
        !invokeQml(freshArchive, "selectBatch", {repaired}) || freshArchive.property("taskId").toString() != repaired ||
        !invokeQml(freshArchive, "searchCopies") || !freshSearch.property("batchOnly").toBool() ||
        freshSearch.property("batch").property("selection").toVariant().toMap() != batch.value("selection").toMap())
        return fail("restore only the linked task and its confirmed PDF");
    if (!invokeQml(freshSearch, "search", {query}) || !waitForVerification([&] {
            return !restored.inspecting() && !freshSearch.property("pending").toBool();
        }) || !freshSearch.property("notice").toString().startsWith(QStringLiteral("已读取 1 份")) ||
        freshSearch.property("hits").property("length").toInt() != 1 ||
        freshSearch.property("hits").property(0).property("page").toInt() != 2 ||
        !invokeQml(freshSearch, "close") || !invokeQml(freshLibrary, "openStudyArchive"))
        return fail("re-read just the linked copy after reload");
    const auto asset = batch.value("selection").toMap().firstKey();
    if (!restored.removeLibraryMember(target, asset).isEmpty() || !invokeQml(freshArchive, "searchCopies") ||
        freshSearch.property("visible").toBool() || freshArchive.property("batches").property("length").toInt() ||
        !QFileInfo::exists(copy) || !invokeQml(freshArchive, "close") || !invokeQml(freshLibrary, "close"))
        return fail("reject a removed library reference without deleting the copy");
    if (!invokeQml(freshLibrary, "show", {"", "", ""})) return fail("open manual recovery");
    freshLibrary.setProperty("selectedId", target);
    freshLibrary.setProperty("archiveDestination", output);
    const auto jobsBefore = restored.jobs().size();
    const auto unchanged = [&] {
        return restored.jobs().size() == jobsBefore && !freshIntake.property("visible").toBool() &&
            freshLibrary.property("shownMembers").toVariant().toList().size() == 1;
    };
    if (!freshClick("openStudyArchive") || dropRecord(duplicate) || !unchanged() ||
        !freshArchive.property("taskId").toString().isEmpty() || !dropRecord(record) ||
        freshArchive.property("taskId").toString() != failedId || freshClick("reviewStudyArchive") ||
        freshClick("retryStudyArchive") || freshClick("searchStudyCopies") || !unchanged())
        return fail("reject duplicate, open original record with zero implicitly selected failures");
    freshLibrary.setProperty("selectedId", other);
    if (!freshArchive.property("ticket").isNull() || !freshClick("openStudyArchive") ||
        freshArchive.property("batches").property("length").toInt() || !invokeQml(freshArchive, "close"))
        return fail("switch libraries discards explicit recovery");
    freshLibrary.setProperty("selectedId", target);
    if (!freshClick("openStudyArchive") || !dropRecord(record) || !freshClick("newStudyBatch") ||
        !invokeQml(freshArchive, "selectBatch", {failedId}) || freshClick("retryStudyArchive"))
        return fail("no implied retry on returning to a hand-picked batch");
    const auto recoveredPath = freshArchive.property("failures").property(0).property("path").toString();
    if (QDir::fromNativeSeparators(recoveredPath) != orphan ||
        !invokeQml(freshArchive, "selectRetry", {recoveredPath, true})) return fail("select recovered source");
    const auto displaced = files.filePath("moved-failed.pdf");
    if (!QFile::rename(orphan, displaced) || !freshClick("retryStudyArchive") || !unchanged() ||
        !freshArchive.property("notice").toString().contains(QStringLiteral("原位置")) ||
        !QFile::rename(displaced, orphan)) return fail("no retry from a missing historical path");
    QFile changed(record);
    const auto flipFirst = [&](bool restore) {
        if (!changed.open(QIODevice::ReadWrite)) return false;
        const auto byte = changed.read(1);
        if (byte.isEmpty() || !changed.seek(0) || changed.write(restore ? "{" : "!", 1) != 1) return false;
        changed.close();
        return true;
    };
    if (!flipFirst(false) || !freshClick("retryStudyArchive") || !unchanged() ||
        !freshArchive.property("notice").toString().contains(QStringLiteral("记录内容已变化")) ||
        !flipFirst(true) || fingerprint(record) != fingerprint(duplicate))
        return fail("reject a same-size report edit between recovery and retry");
    if (!runTask(restored, [&] { return freshClick("retryStudyArchive"); }, 120000) ||
        freshArchive.property("copies").property("length").toInt() != 1 ||
        freshArchive.property("failures").property("length").toInt() != 0 ||
        !freshClick("reviewStudyArchive") || !waitForVerification([&] { return freshIntake.property("ready").toBool(); }) ||
        freshIntake.property("addPaths").property("length").toInt() != 1 ||
        freshLibrary.property("shownMembers").toVariant().toList().size() != 1 ||
        !freshClick("confirmLibraryIntake") || !freshSearch.property("batchOnly").toBool() ||
        !invokeQml(freshSearch, "search", {query}) || !waitForVerification([&] {
            return !restored.inspecting() && !freshSearch.property("pending").toBool();
        }) || freshSearch.property("hits").property("length").toInt() != 1 ||
        freshSearch.property("hits").property(0).property("page").toInt() != 2 ||
        repairedSource.isEmpty() || fingerprint(orphan) != repairedSource ||
        !invokeQml(freshSearch, "close") || !invokeQml(freshLibrary, "close"))
        return fail("retry repaired original after reload; preview, confirm, find page two without changing original");
    qInfo("Study archive passed: %s raster OCR, drop/append, batch return, selective retry/intake, pending filter, scoped search, FTS cache isolation, relocation, page 2, source hashes, controller reload, explicit all-failed recovery and report tamper rejection.",
          chinese ? "chi_sim" : "eng");
    return true;
}
} // namespace SelfTest
