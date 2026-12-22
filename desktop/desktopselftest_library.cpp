#include <QDebug>
#include <QClipboard>
#include <QDateTime>
#include <QDir>
#include <QEventLoop>
#include <QFile>
#include <QFileInfo>
#include <QFont>
#include <QFontDatabase>
#include <QApplication>
#include <QIcon>
#include <QImage>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJSValue>
#include <QDragEnterEvent>
#include <QMimeData>
#include <QMouseEvent>
#include <QMenu>
#include <QPainter>
#include <QPdfWriter>
#include <QQmlApplicationEngine>
#include <QQmlContext>
#include <QQuickItem>
#include <QQuickStyle>
#include <QQuickWindow>
#include <QScopeGuard>
#include <QSet>
#include <QSettings>
#include <QStandardPaths>
#include <QSystemTrayIcon>
#include <QSqlQuery>
#include <QTimer>
#include <QUuid>
#include <algorithm>
#include <functional>
#include <barrier>
#include <thread>
#include "controller.h"
#include "workerprotocol.h"
#include "desktopselftest.h"
#include "desktopselftest_helpers.h"
#ifdef Q_OS_WIN
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <psapi.h>
#endif

namespace SelfTest {
// A Library load is direct only for an empty ordinary workspace. An existing
// input list must still be intact when the user is asked to replace it.
static bool finishLibraryReplacement(QQmlApplicationEngine &engine, QObject *root, const QStringList &previous)
{
    auto *review = root->findChild<QObject *>("libraryInputReview");
    auto *replace = root->findChild<QObject *>("replaceWithLibraryInputs");
    if (!review || !replace) return false;
    if (previous.isEmpty()) return !review->property("visible").toBool();
    if (!review->property("visible").toBool() ||
        engine.newQObject(root).property("inputs").toVariant().toStringList() != previous ||
        !replace->property("enabled").toBool()) return false;
    return QMetaObject::invokeMethod(replace, "clicked") && !review->property("visible").toBool();
}

static bool verifyLibraries(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    QTemporaryDir files;
    auto *projectObject = root->findChild<QObject *>("projectWorkbench");
    auto *libraryObject = root->findChild<QObject *>("libraryWorkbench");
    if (!files.isValid() || !projectObject || !libraryObject) return false;
    auto projects = engine.newQObject(projectObject);
    auto view = engine.newQObject(libraryObject);
    const auto fail = [&](const char *stage) {
        qWarning() << "Library verification failed:" << stage << view.property("message").toString();
        return false;
    };
    const auto note = files.filePath(QStringLiteral("共享原件.txt"));
    const auto extra = files.filePath(QStringLiteral("乙库独有.txt"));
    const auto moved = files.filePath(QStringLiteral("新位置.txt"));
    for (const auto &path : {note, extra}) {
        QFile file(path);
        if (!file.open(QIODevice::NewOnly | QIODevice::WriteOnly) || file.write("library sample") != 14)
            return fail("write fixture");
    }
    auto window = engine.newQObject(root);
    if (!invokeQml(window, "openWorkspace", {QJSValue("projects")}) ||
        !invokeQml(projects, "openLibraries", {QJSValue(""), QJSValue(""), QJSValue("")}) ||
        !libraryObject->property("visible").toBool()) return fail("open library manager");
    const auto call = [&](const char *name, const QJSValueList &args) {
        return view.property(QString::fromLatin1(name)).callWithInstance(view, args).toBool();
    };
    const auto add = [&](const QStringList &paths, const QString &project = {}, const QString &task = {}) {
        return call("add", {engine.toScriptValue(paths), QJSValue(project), QJSValue(task)});
    };
    const auto members = [&] { return view.property("selected").property("members"); };
    if (!call("create", {QJSValue("Library A")}) || !add({note})) return fail("first file reference");
    const auto first = view.property("selectedId").toString();
    const auto personal = QStringLiteral("甲库自用");
    const auto review = QStringLiteral("待复习");
    const auto firstAsset = members().property(0).property("assetId").toString();
    if (!controller.changeMemberTag(first, firstAsset, personal, true).isEmpty()) return fail("tag standalone reference");
    const auto saved = controller.saveProject({}, QStringLiteral("资料库来源"), {note});
    const auto owner = saved.value("id").toString();
    if (!saved.value("error").toString().isEmpty() || !controller.activateProject(owner) ||
        !runTask(controller, [&] { controller.submit("file.hash", {note}, {}, files.filePath("result")); return true; }))
        return fail("produce real artifact");
    const auto task = controller.jobs().constLast().toMap().value("taskId").toString();
    const auto trace = controller.projectTaskTrace(owner, task);
    const auto inputId = trace.value("sources").toList().value(0).toMap().value("assetId").toString();
    const auto output = trace.value("outputs").toList().value(0).toMap();
    const auto outputPath = output.value("path").toString();
    auto *join = libraryObject->findChild<QObject *>("addSelectedLibrarySource");
    if (inputId.size() != 32 || output.value("assetId").toString().size() != 32 ||
        !call("create", {QJSValue("Library B")}) || !add({note}, owner) || !add({note, extra}) ||
        !invokeQml(view, "close") || !invokeQml(projects, "openLibraries", {owner, task, outputPath}) ||
        !join || !join->property("visible").toBool() || !QMetaObject::invokeMethod(join, "clicked"))
        return fail("project inputs and artifact to second library");
    const auto second = view.property("selectedId").toString();
    if (members().property("length").toInt() != 3 ||
        members().property(0).property("assetId").toString() != inputId ||
        members().property(2).property("assetId").toString() != output.value("assetId").toString())
        return fail("existing asset IDs and duplicate prevention");
    const auto artifactId = output.value("assetId").toString();
    const auto extraId = members().property(1).property("assetId").toString();
    if (!runTask(controller, [&] { controller.submit("file.hash", {outputPath}, {}, files.filePath("reuse")); return true; }))
        return fail("reuse library artifact in downstream task");
    const auto downstream = controller.jobs().constLast().toMap().value("taskId").toString();
    const auto origin = controller.projectTaskTrace(owner, downstream).value("sources").toList().value(0).toMap();
    if (origin.value("assetId") != artifactId || origin.value("producerTaskId") != task ||
        members().property(2).property("taskId").toString() != task) return fail("match downstream provenance");
    auto *tagEditor = libraryObject->findChild<QObject *>("libraryTagEditor");
    auto *tagInput = libraryObject->findChild<QObject *>("libraryTagInput");
    auto *addTag = libraryObject->findChild<QObject *>("libraryAddTag");
    auto *sourceFilter = libraryObject->findChild<QObject *>("librarySourceFilter");
    auto *tagFilter = libraryObject->findChild<QObject *>("libraryTagFilter");
    if (!tagEditor || !tagInput || !addTag || !sourceFilter || !tagFilter) return fail("tag controls");
    const auto tagMember = [&](const QString &id) {
        if (!invokeQml(view, "editTags", {id}) || !tagEditor->property("visible").toBool()) return false;
        tagInput->setProperty("text", " " + review + " ");
        if (!QMetaObject::invokeMethod(addTag, "clicked") ||
            !call("changeTag", {review, true}) || !invokeQml(engine.newQObject(tagEditor), "close")) return false;
        return true;
    };
    const auto shownIds = [&] {
        QStringList ids;
        for (const auto &row : view.property("shownMembers").toVariant().toList())
            ids.append(row.toMap().value("assetId").toString());
        return ids;
    };
    const auto choose = [](QObject *control, int index) {
        return QMetaObject::invokeMethod(control, "activated", Q_ARG(int, index));
    };
    if (members().property(0).property("tags").property("length").toInt() != 0 ||
        !tagMember(inputId) || !tagMember(artifactId) ||
        members().property(2).property("tags").toVariant().toStringList() != QStringList{review} ||
        controller.changeMemberTag(second, inputId, "a\nb", true).isEmpty())
        return fail("edit and deduplicate local tags");
    if (!choose(tagFilter, 1) || shownIds() != QStringList{extraId} ||
        !choose(sourceFilter, 3) || shownIds() != QStringList{extraId} ||
        !choose(tagFilter, 2) || !shownIds().isEmpty() ||
        !choose(sourceFilter, 0) || shownIds() != QStringList{inputId, artifactId} ||
        !choose(sourceFilter, 1) || shownIds() != QStringList{inputId} ||
        !choose(sourceFilter, 2) || shownIds() != QStringList{artifactId})
        return fail("source, untagged, tag and combined filters");
    const auto previousFiltered = window.property("inputs").toVariant().toStringList();
    if (!controller.changeMemberTag(second, artifactId, review, false).isEmpty() ||
        call("useMembers", {QJSValue(""), QJSValue(false)}) || !shownIds().isEmpty() ||
        !libraryObject->property("visible").toBool() ||
        !tagMember(artifactId) || shownIds() != QStringList{artifactId} ||
        !call("useMembers", {QJSValue(""), QJSValue(false)}) ||
        !finishLibraryReplacement(engine, root, previousFiltered) ||
        window.property("inputs").toVariant().toStringList() != QStringList{outputPath} ||
        !invokeQml(window, "openWorkspace", {QJSValue("projects")}) ||
        !invokeQml(projects, "openLibraries", {QJSValue(""), QJSValue(""), QJSValue("")}))
        return fail("recheck external tag edit and load only matches");
    view.setProperty("selectedId", first);
    if (members().property("length").toInt() != 1 || members().property(0).property("assetId").toString() != inputId ||
        members().property(0).property("tags").toVariant().toStringList() != QStringList{personal} ||
        add({extra, files.filePath("missing.txt")}) || members().property("length").toInt() != 1)
        return fail("independent scope and atomic add");
    if (!QFile::rename(note, moved) ||
        !controller.relocateProjectInput(owner, note, QUrl::fromLocalFile(moved)).value("error").toString().isEmpty() ||
        !controller.removeProject(owner).isEmpty() || !invokeQml(view, "close") ||
        !invokeQml(projects, "openLibraries", {QJSValue(""), QJSValue(""), QJSValue("")}))
        return fail("relocate then reopen after source project removal");
    auto *removal = root->findChild<QObject *>("libraryMemberRemoval");
    auto *confirmRemoval = root->findChild<QObject *>("confirmLibraryRemoval");
    if (!removal || !confirmRemoval) return fail("reference-only removal confirmation");
    if (members().property(0).property("path").toString() != moved ||
        members().property(0).property("originalPath").toString() != note ||
        !choose(sourceFilter, 1) || !choose(tagFilter, 2) || shownIds() != QStringList{inputId} ||
        !call("removeMember", {QJSValue(inputId)}) || !removal->property("visible").toBool() ||
        members().property("length").toInt() != 1 || !confirmRemoval->property("enabled").toBool() ||
        !QMetaObject::invokeMethod(confirmRemoval, "clicked") || removal->property("visible").toBool() ||
        members().property("length").toInt() != 0 ||
        !shownIds().isEmpty() || !add({moved}) || !shownIds().isEmpty() ||
        !members().property(0).property("tags").toVariant().toStringList().isEmpty() ||
        !call("removeLibrary", {QJSValue(first)}) || view.property("selectedId").toString() != second ||
        members().property("length").toInt() != 3 || members().property(0).property("path").toString() != moved ||
        members().property(0).property("tags").toVariant().toStringList() != QStringList{review} ||
        !choose(sourceFilter, 2) || !choose(tagFilter, 2) || shownIds() != QStringList{artifactId})
        return fail("remove only first library membership and list");
    view.property("resetFilters").callWithInstance(view);
    auto *preview = root->findChild<QObject *>("studioPreview");
    if (!preview || !call("useMembers", {QJSValue(inputId), QJSValue(true)}) ||
        !waitForVerification([&] { return !controller.inspecting() && preview->property("ready").toBool(); }) ||
        engine.newQObject(preview).property("paths").property(0).toString() != moved ||
        !invokeQml(engine.newQObject(preview), "close") || !invokeQml(window, "openWorkspace", {QJSValue("projects")}) ||
        !invokeQml(projects, "openLibraries", {QJSValue(""), QJSValue(""), QJSValue("")}))
        return fail("preview relocated member");
    const auto previousWhole = window.property("inputs").toVariant().toStringList();
    if (!call("useMembers", {QJSValue(""), QJSValue(false)}) ||
        !finishLibraryReplacement(engine, root, previousWhole) ||
        window.property("inputs").toVariant().toStringList() != QStringList{moved, extra, outputPath})
        return fail("load remaining library into workspace");
    {
        QFile changed(outputPath);
        if (!changed.open(QIODevice::Append) || changed.write(" ") != 1) return false;
    }
    auto *searchObject = root->findChild<QObject *>("libraryBodySearch");
    if (!searchObject || !invokeQml(window, "openWorkspace", {QJSValue("projects")}) ||
        !invokeQml(projects, "openLibraries", {QJSValue(""), QJSValue(""), QJSValue("")}) ||
        !call("openBodySearch", {})) return fail("open search with changed artifact");
    auto bodySearch = engine.newQObject(searchObject);
    if (!bodySearch.property("search").callWithInstance(bodySearch, {QJSValue("library sample")}).toBool() ||
        !waitForVerification([&] { return !controller.inspecting() && !bodySearch.property("pending").toBool(); }) ||
        bodySearch.property("hits").property("length").toInt() != 2 ||
        bodySearch.property("issues").property("length").toInt() != 1 ||
        QDir::fromNativeSeparators(bodySearch.property("issues").property(0).property("path").toString()) != outputPath ||
        !invokeQml(bodySearch, "close") || !invokeQml(view, "close") || !invokeQml(projects, "close"))
        return fail("exclude changed artifact and keep valid members searchable");
    if (!controller.libraryInputs(second, {}).contains("error") ||
        controller.libraryInputs(second, inputId).value("paths").toStringList() != QStringList{moved} ||
        !controller.removeLibrary(second).isEmpty() || !controller.libraryView().value("libraries").toList().isEmpty())
        return fail("changed artifact and final removal");
    QFile original(moved);
    if (!original.open(QIODevice::ReadOnly) || original.readAll() != "library sample" ||
        !QFileInfo::exists(extra) || !QFileInfo::exists(outputPath)) return fail("retain original files");
    qInfo("Library checks passed: shared asset ID, independent members, disk reopen, relocation, artifact validation, workspace load and non-destructive removal.");
    qInfo("Library tag checks passed: per-library labels, identity promotion, combined filters, downstream provenance, stale results, filtered load and membership cleanup.");
    return true;
}

static bool verifyLibrarySearch(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    QTemporaryDir files;
    auto *projectObject = root->findChild<QObject *>("projectWorkbench");
    auto *libraryObject = root->findChild<QObject *>("libraryWorkbench");
    auto *searchObject = root->findChild<QObject *>("libraryBodySearch");
    auto *openButton = root->findChild<QObject *>("openLibraryBodySearch");
    auto *queryInput = root->findChild<QObject *>("libraryBodyQuery");
    auto *runButton = root->findChild<QObject *>("runLibraryBodySearch");
    auto *readerObject = root->findChild<QObject *>("pdfReader");
    if (!files.isValid() || !projectObject || !libraryObject || !searchObject || !openButton ||
        !queryInput || !runButton || !readerObject) return false;
    auto window = engine.newQObject(root);
    auto projects = engine.newQObject(projectObject);
    auto library = engine.newQObject(libraryObject);
    auto search = engine.newQObject(searchObject);
    auto reader = engine.newQObject(readerObject);
    const auto fail = [&](const char *stage) {
        qWarning() << "Library body search failed:" << stage << search.property("notice").toString();
        return false;
    };
    const auto write = [](const QString &path, const QByteArray &body) {
        QFile file(path);
        return file.open(QIODevice::WriteOnly | QIODevice::Truncate) && file.write(body) == body.size();
    };
    const auto pdf = files.filePath(QStringLiteral("两页资料.pdf"));
    const auto moved = files.filePath(QStringLiteral("迁移资料.pdf"));
    const auto note = files.filePath(QStringLiteral("甲库.txt"));
    const auto folder = files.filePath(QStringLiteral("乙库"));
    const auto other = QDir(folder).filePath(QStringLiteral("笔记.md"));
    if (!QDir().mkpath(folder) || !write(note, "library needle in A") || !write(other, "library needle in B")) return false;
    {
        QPdfWriter writer(pdf);
        QPainter painter(&writer);
        if (!painter.isActive()) return false;
        painter.drawText(800, 600, "cover");
        if (!writer.newPage()) return false;
        painter.drawText(800, 600, "library needle in PDF");
    }
    const auto project = controller.saveProject({}, QStringLiteral("库内正文验收"), {pdf}).value("id").toString();
    const auto first = controller.createLibrary("Search A").value("id").toString();
    const auto second = controller.createLibrary("Search B").value("id").toString();
    if (project.isEmpty() || first.isEmpty() || second.isEmpty() ||
        !controller.addLibraryMembers(first, {pdf}, project, {}).isEmpty() ||
        !controller.addLibraryMembers(first, {note}, {}, {}).isEmpty() ||
        !controller.addLibraryMembers(second, {folder}, {}, {}).isEmpty()) return fail("fixtures");
    const auto openLibrary = [&](const QString &id) {
        if (!invokeQml(window, "openWorkspace", {QJSValue("projects")}) ||
            !invokeQml(projects, "openLibraries", {QJSValue(""), QJSValue(""), QJSValue("")})) return false;
        library.setProperty("selectedId", id);
        return library.property("selectedId").toString() == id;
    };
    const auto showSearch = [&] {
        return openButton->property("enabled").toBool() && QMetaObject::invokeMethod(openButton, "clicked") &&
               search.property("visible").toBool();
    };
    const auto start = [&](const QString &term) {
        return search.property("search").callWithInstance(search, {QJSValue(term)}).toBool();
    };
    const auto done = [&] {
        return waitForVerification([&] { return !controller.inspecting() && !search.property("pending").toBool(); });
    };
    const auto run = [&](const QString &term) { return start(term) && done(); };
    const auto hits = [&] { return search.property("hits"); };
    const auto openHit = [&](const QJSValue &hit) {
        return search.property("openHit").callWithInstance(search, {hit}).toBool();
    };
    const auto hitPath = [](const QJSValue &hit) { return QDir::fromNativeSeparators(hit.property("path").toString()); };
    if (!openLibrary(first)) return fail("select library");
    const auto members = library.property("shownMembers");
    const auto pdfId = members.property(0).property("assetId").toString();
    const auto noteId = members.property(1).property("assetId").toString();
    if (!controller.changeMemberTag(first, pdfId, "review", true).isEmpty() ||
        !controller.changeMemberTag(first, noteId, "review", true).isEmpty() || !showSearch()) return fail("tagged fixtures");
    queryInput->setProperty("text", "library needle");
    if (!runButton->property("enabled").toBool() || !QMetaObject::invokeMethod(runButton, "clicked") ||
        !done() || hits().property("length").toInt() != 2)
        return fail("whole library");
    QSet<QString> hitPaths{hitPath(hits().property(0)), hitPath(hits().property(1))};
    if (hitPaths != QSet<QString>{pdf, note}) return fail("exclude other library");
    const auto changeIndex = [&](bool enabled, bool clear) {
        return search.property("changeIndex").callWithInstance(search, {QJSValue(enabled), QJSValue(clear)}).toBool();
    };
    const auto counts = [&](const QString &prefix) { return search.property("notice").toString().startsWith(prefix); };
    if (!changeIndex(true, false) || !run("library needle") || !counts(QStringLiteral("复用 0 份 · 提取 2 份")) ||
        !run("library needle") || !counts(QStringLiteral("复用 2 份 · 提取 0 份")) ||
        !changeIndex(true, true) || !run("library needle") || !counts(QStringLiteral("复用 0 份 · 提取 2 份")))
        return fail("FTS5 index cold, warm and rebuild");
    library.setProperty("tagFilter", "review");
    library.setProperty("sourceFilter", "projectInput");
    if (search.property("visible").toBool() || hits().property("length").toInt() ||
        !queryInput->property("text").toString().isEmpty() || !showSearch() ||
        !run("library needle") || hits().property("length").toInt() != 1 ||
        !run("library needle") || !counts(QStringLiteral("复用 1 份 · 提取 0 份")) ||
        hits().property(0).property("page").toInt() != 2 || !openHit(hits().property(0)) ||
        !waitForVerification([&] {
            return !controller.inspecting() && reader.property("visible").toBool() &&
                   reader.property("shownDocument").toBool() && reader.property("currentPage").toInt() == 1 &&
                   QDir::fromNativeSeparators(reader.property("sourcePath").toString()) == pdf;
        }) || !invokeQml(reader, "close")) return fail("combined filter and real PDF page");
    if (!openLibrary(first) || !QFile::rename(pdf, moved) || !showSearch() || !changeIndex(false, false) ||
        !run("library needle") || !counts(QStringLiteral("已读取 1 份")) ||
        hits().property("length").toInt() != 1 || hitPath(hits().property(0)) != note ||
        search.property("issues").property("length").toInt() != 1) return fail("skip moved reference");
    const auto oldHit = hits().property(0);
    if (!write(note, "updated content") || openHit(oldHit) || !run("library needle") || hits().property("length").toInt() ||
        !run("updated content") || hitPath(hits().property(0)) != note) return fail("stale hit and fresh read");
    if (!controller.relocateProjectInput(project, pdf, QUrl::fromLocalFile(moved)).value("error").toString().isEmpty() ||
        !run("library needle") || hits().property("length").toInt() != 1 || hitPath(hits().property(0)) != moved)
        return fail("relocation");
    if (!start("library needle") || !controller.removeLibraryMember(first, pdfId).isEmpty() || !done() ||
        hits().property("length").toInt() || !search.property("notice").toString().contains(QStringLiteral("已变化")))
        return fail("remove during search");
    if (!invokeQml(search, "close") || !showSearch() || !run("updated content") ||
        hits().property("length").toInt() != 1 || !controller.removeLibraryMember(first, noteId).isEmpty() ||
        openHit(hits().property(0)) || !invokeQml(search, "close") || !invokeQml(library, "refresh"))
        return fail("remove before preview");
    library.setProperty("tagFilter", "review");
    if (openButton->property("enabled").toBool() || controller.searchLibrary(first, {{"tag","review"}}, {}, "library").isEmpty())
        return fail("empty scope");
    library.setProperty("selectedId", second);
    if (!showSearch() || !run("library needle") || hits().property("length").toInt() != 1 || hitPath(hits().property(0)) != other ||
        !openHit(hits().property(0))) return fail("folder member in second library");
    auto *preview = root->findChild<QObject *>("studioPreview");
    if (!preview || !waitForVerification([&] { return !controller.inspecting() && preview->property("ready").toBool(); }) ||
        QDir::fromNativeSeparators(engine.newQObject(preview).property("paths").property(0).toString()) != other ||
        !invokeQml(engine.newQObject(preview), "close") || !controller.removeLibrary(first).isEmpty() ||
        !controller.removeLibrary(second).isEmpty() || !controller.removeProject(project).isEmpty()) return fail("text preview and cleanup");
    qInfo("Library body search passed: two libraries, folder member, combined filters, PDF page 2, relocation, changed text, stale membership and empty scope.");
    qInfo("Library FTS5 checks passed: opt in, cold and warm searches, filtered PDF page hit, rebuild and disable.");
    return true;
}

static bool verifyLibraryFileSearch(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    QTemporaryDir files;
    const auto folderA = files.filePath(QStringLiteral("讲座甲"));
    const auto folderB = files.filePath(QStringLiteral("讲座乙"));
    const auto movedFolder = files.filePath(QStringLiteral("归档"));
    for (const auto &dir : {folderA, folderB, movedFolder})
        if (!QDir().mkpath(dir)) return false;
    const auto name = QStringLiteral("讲义.TxT");
    const auto first = QDir(folderA).filePath(name);
    const auto sameName = QDir(folderB).filePath(name);
    const auto outside = files.filePath(name);
    const auto moved = QDir(movedFolder).filePath(name);
    const auto readme = QDir(folderB).filePath("README");
    for (const auto &path : {first, sameName, readme, outside}) {
        const auto date = path == first ? QDate(2024, 6, 1) : QDate(2024, 6, 2);
        QFile file(path);
        if (!file.open(QIODevice::WriteOnly) ||
            (path != readme && file.write(path.toUtf8()) != path.toUtf8().size()) ||
            !file.flush() || !file.setFileTime(QDateTime(date, QTime(12, 0)), QFileDevice::FileModificationTime)) return false;
    }
    const auto projectId = controller.saveProject({}, "Metadata source", {first}).value("id").toString();
    const auto libraryId = controller.createLibrary("Metadata A").value("id").toString();
    const auto otherId = controller.createLibrary("Metadata B").value("id").toString();
    if (projectId.isEmpty() || libraryId.isEmpty() || otherId.isEmpty() ||
        !controller.addLibraryMembers(libraryId, {first}, projectId, {}).isEmpty() ||
        !controller.addLibraryMembers(libraryId, {folderB}, {}, {}).isEmpty() ||
        !controller.addLibraryMembers(otherId, {outside}, {}, {}).isEmpty()) return false;

    const auto child = [&](const char *name) { return root->findChild<QObject *>(name); };
    auto *libraryObject = child("libraryWorkbench"), *searchObject = child("libraryBodySearch");
    auto *open = child("openLibraryFileSearch"), *submit = child("runLibraryBodySearch");
    auto *fileName = child("libraryFindName"), *pathText = child("libraryFindPath");
    auto *extension = child("libraryFindExtension"), *noExtension = child("libraryFindNoExtension");
    auto *preview = child("studioPreview"), *projects = child("projectWorkbench");
    auto *minBytes = child("libraryFindMinBytes"), *maxBytes = child("libraryFindMaxBytes");
    auto *startDate = child("libraryFindStartDate"), *endDate = child("libraryFindEndDate");
    auto *saveFind = child("openSaveLibraryQuery"), *saveName = child("savedLibraryQueryName");
    auto *saveConfirm = child("confirmSaveLibraryQuery"), *queryPicker = child("savedLibraryQueryPicker");
    auto *replay = child("replaySavedLibraryQuery");
    if (!libraryObject || !searchObject || !open || !submit || !fileName || !pathText ||
        !extension || !noExtension || !preview || !projects || !minBytes || !maxBytes || !startDate || !endDate ||
        !saveFind || !saveName || !saveConfirm || !queryPicker || !replay) return false;
    auto library = engine.newQObject(libraryObject);
    auto search = engine.newQObject(searchObject);
    const auto fail = [&](const char *stage) {
        qWarning() << "Library metadata verification failed:" << stage << search.property("notice").toString();
        return false;
    };
    const auto showLibrary = [&](const QString &id) {
        if (!invokeQml(engine.newQObject(root), "openWorkspace", {QJSValue("projects")}) ||
            !invokeQml(engine.newQObject(projects), "openLibraries", {QJSValue(""), QJSValue(""), QJSValue("")})) return false;
        library.setProperty("selectedId", id);
        return library.property("selectedId").toString() == id;
    };
    const auto click = [](QObject *control) {
        return control->property("enabled").toBool() && QMetaObject::invokeMethod(control, "clicked");
    };
    const auto submitFind = [&] {
        return click(submit) && waitForVerification([&] { return !controller.inspecting() && !search.property("pending").toBool(); });
    };
    const auto openFind = [&] { return click(open) && search.property("visible").toBool() && search.property("metadata").toBool(); };
    const auto find = [&](const QString &fragment, const QString &location, const QString &suffix, bool noSuffix = false) {
        fileName->setProperty("text", fragment);
        pathText->setProperty("text", location);
        extension->setProperty("text", suffix);
        noExtension->setProperty("checked", noSuffix);
        return submitFind() &&
               search.property("notice").toString().startsWith(QStringLiteral("已检查"));
    };
    const auto paths = [&] {
        QStringList result;
        for (const auto &hit : search.property("hits").toVariant().toList())
            result.append(QDir::fromNativeSeparators(hit.toMap().value("path").toString()));
        result.sort();
        return result;
    };
    const auto openHit = [&](const QJSValue &hit) { return search.property("openHit").callWithInstance(search, {hit}).toBool(); };
    if (!showLibrary(libraryId)) return fail("library selection");
    const auto members = library.property("selected").property("members");
    const auto fileId = members.property(0).property("assetId").toString();
    const auto folderId = members.property(1).property("assetId").toString();
    if (!controller.changeMemberTag(libraryId, fileId, "review", true).isEmpty() ||
        !controller.changeMemberTag(libraryId, folderId, "review", true).isEmpty() || !openFind() ||
        submit->property("enabled").toBool()) return fail("empty conditions");
    QStringList both{first, sameName};
    both.sort();
    if (!find(QStringLiteral("讲义"), {}, ".tXt") || paths() != both ||
        !find({}, {}, {}, true) || paths() != QStringList{readme} ||
        !find(QStringLiteral("不存在"), {}, {}) || !paths().isEmpty()) return fail("names, suffix, extensionless and no matches");
    maxBytes->setProperty("text", "0");
    if (!find({}, {}, {}) || paths() != QStringList{readme}) return fail("zero-byte upper bound");
    minBytes->setProperty("text", "1");
    if (!submitFind() || !search.property("notice").toString().contains(QStringLiteral("最小文件大小")) || !paths().isEmpty())
        return fail("invalid reversed byte bounds");
    minBytes->setProperty("text", QString{});
    maxBytes->setProperty("text", QString{});
    startDate->setProperty("text", "2024-06-02");
    endDate->setProperty("text", "2024-06-02");
    if (!find(QStringLiteral("讲义"), QStringLiteral("讲座乙/讲"), "TXT") || paths() != QStringList{sameName} ||
        !openHit(search.property("hits").property(0)) ||
        !waitForVerification([&] { return !controller.inspecting() && preview->property("ready").toBool(); }) ||
        QDir::fromNativeSeparators(engine.newQObject(preview).property("paths").property(0).toString()) != sameName ||
        !invokeQml(engine.newQObject(preview), "close") || !showLibrary(libraryId)) return fail("exact preview");
    library.setProperty("tagFilter", "review");
    library.setProperty("sourceFilter", "projectInput");
    if (!openFind()) return fail("open filtered search");
    minBytes->setProperty("text", QString::number(QFileInfo(first).size()));
    endDate->setProperty("text", "2024-06-01");
    if (!find({}, {}, "txt") || paths() != QStringList{first}) return fail("member, size and date filters");
    if (!click(saveFind)) return fail("open saved query dialog");
    saveName->setProperty("text", QStringLiteral("六月讲义"));
    if (!click(saveConfirm)) return fail("save current conditions");
    const auto queryId = search.property("selectedQueryId").toString();
    if (queryId.size() != 32 || !invokeQml(search, "close")) return fail("saved query ID");
    library.setProperty("sourceFilter", "file");
    library.setProperty("tagFilter", "missing tag");
    auto *openCollection = child("openLibraryDynamicCollection"), *collectionObject = child("libraryDynamicCollection");
    auto *refreshCollection = child("refreshDynamicCollection"), *recentDays = child("dynamicCollectionRecentDays");
    if (!openCollection || !collectionObject || !refreshCollection || !recentDays) return fail("dynamic collection controls");
    auto collection = engine.newQObject(collectionObject);
    const auto collectionDone = [&] { return waitForVerification([&] {
        return !controller.inspecting() && !collection.property("pending").toBool();
    }); };
    const auto collectionMatchesFirst = [&] {
        const auto hits = collection.property("hits").toVariant().toList();
        return hits.size() == 1 && QDir::fromNativeSeparators(hits[0].toMap().value("path").toString()) == first;
    };
    if (!click(openCollection) || !collectionDone() || !collectionMatchesFirst() ||
        library.property("sourceFilter").toString() != "file" ||
        library.property("tagFilter").toString() != "missing tag")
        return fail("collection keeps main filter and executes saved query");
    recentDays->setProperty("value", 1);
    if (!click(refreshCollection) || !collectionDone() || !collection.property("hits").toVariant().toList().isEmpty() ||
        !collection.property("notice").toString().contains(QStringLiteral("没有交集")))
        return fail("rolling window intersects saved date");
    recentDays->setProperty("value", 0);
    if (!controller.changeMemberTag(libraryId, fileId, "review", false).isEmpty() ||
        !click(refreshCollection) || !collectionDone() || !collection.property("hits").toVariant().toList().isEmpty() ||
        !collection.property("notice").toString().contains(QStringLiteral("集合暂无")) ||
        !controller.changeMemberTag(libraryId, fileId, "review", true).isEmpty() ||
        !click(refreshCollection) || !collectionDone() || !collectionMatchesFirst() ||
        controller.openLibraryCollection(otherId, queryId, 0).isEmpty() ||
        !invokeQml(collection, "close"))
        return fail("collection refresh uses current members and never crosses libraries");
    qInfo("Dynamic library collections passed: actual saved query, live scope, local rolling bounds, and isolation.");
    if (!openFind() || !QMetaObject::invokeMethod(queryPicker, "activated", Q_ARG(int, 0)) || !click(replay) ||
        !waitForVerification([&] { return !controller.inspecting(); }) || paths() != QStringList{first} ||
        library.property("sourceFilter").toString() != "projectInput" || library.property("tagFilter").toString() != "review" ||
        minBytes->property("text").toString() != QString::number(QFileInfo(first).size()) ||
        endDate->property("text").toString() != "2024-06-01") return fail("reopen and replay saved metadata and member filters");
    if (!controller.changeMemberTag(libraryId, fileId, "review", false).isEmpty() ||
        !click(replay) || !paths().isEmpty() || controller.inspecting() ||
        !search.property("notice").toString().contains(QStringLiteral("当前范围没有可搜索的成员")) ||
        !controller.changeMemberTag(libraryId, fileId, "review", true).isEmpty() || !click(replay) ||
        !waitForVerification([&] { return !controller.inspecting(); }) || paths() != QStringList{first})
        return fail("replay reads current library memberships and tags");
    const auto oldHit = search.property("hits").property(0);
    if (!QFile::rename(first, moved) ||
        !controller.relocateProjectInput(projectId, first, QUrl::fromLocalFile(moved)).value("error").toString().isEmpty() ||
        openHit(oldHit) || !find({}, QStringLiteral("讲座甲"), "txt") || !paths().isEmpty() ||
        !find({}, QStringLiteral("归档"), "txt") || paths() != QStringList{moved} || !click(replay) ||
        !waitForVerification([&] { return !controller.inspecting(); }) ||
        paths() != QStringList{moved}) return fail("replay after relocation");
    const auto relocatedHit = search.property("hits").property(0);
    if (!controller.removeLibraryMember(libraryId, fileId).isEmpty() || openHit(relocatedHit) ||
        !invokeQml(search, "close") || !invokeQml(library, "refresh") || !openFind() ||
        !QMetaObject::invokeMethod(queryPicker, "activated", Q_ARG(int, 0)) || !click(replay) ||
        !paths().isEmpty() || controller.inspecting() ||
        controller.removeLibraryQuery(otherId, queryId).isEmpty() ||
        !search.property("deleteQuery").callWithInstance(search, {QJSValue(queryId)}).toBool() ||
        open->property("enabled").toBool())
        return fail("removed membership");
    library.setProperty("selectedId", otherId);
    if (!openFind() || !find(QStringLiteral("讲义"), {}, {}) || paths() != QStringList{outside} ||
        !invokeQml(search, "close") || !invokeQml(library, "close") || !invokeQml(engine.newQObject(projects), "close") ||
        !controller.removeLibrary(libraryId).isEmpty() || !controller.removeLibrary(otherId).isEmpty() ||
        !controller.removeProject(projectId).isEmpty()) return fail("other library and cleanup");
    qInfo("Library metadata checks passed: duplicate names, Unicode paths, extensions, exact preview, scoped filters, relocation and removal.");
    qInfo("Library metadata ranges passed: zero bytes, reversed bounds, inclusive local date and filters combined.");
    qInfo("Saved library query checks passed: UI save and reopen, restored bounds and filters, fresh membership and tags, scoped deletion.");
    return true;
}

static bool verifyLibraryOrigins(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    QTemporaryDir files;
    auto *projectObject = root->findChild<QObject *>("projectWorkbench");
    auto *libraryObject = root->findChild<QObject *>("libraryWorkbench");
    auto *searchObject = root->findChild<QObject *>("libraryBodySearch");
    auto *readerObject = root->findChild<QObject *>("pdfReader");
    auto *previewObject = root->findChild<QObject *>("studioPreview");
    if (!files.isValid() || !projectObject || !libraryObject || !searchObject || !readerObject || !previewObject) return false;
    auto projects = engine.newQObject(projectObject);
    auto library = engine.newQObject(libraryObject);
    auto search = engine.newQObject(searchObject);
    auto reader = engine.newQObject(readerObject);
    auto preview = engine.newQObject(previewObject);
    const auto fail = [&](const char *step) {
        qWarning() << "Library origin checks failed:" << step << search.property("notice").toString();
        return false;
    };
    const auto pdf = files.filePath(QStringLiteral("扫描原件.pdf"));
    const auto moved = files.filePath(QStringLiteral("原件移动后.pdf"));
    const auto scanFixture = qEnvironmentVariable("FORMABOX_VERIFY_ORIGIN_SCAN");
    if (scanFixture.isEmpty()) {
        QPdfWriter writer(pdf);
        QPainter painter(&writer);
        if (!painter.isActive()) return false;
        painter.drawText(800, 600, "Cover page");
        if (!writer.newPage()) return false;
        painter.drawText(800, 600, "ARCHIVE TARGET 402");
    } else if (!QFile::copy(scanFixture, pdf)) return fail("copy real scanned PDF fixture");

    const auto audioFixture = qEnvironmentVariable("FORMABOX_VERIFY_ORIGIN_AUDIO");
    const auto audio = files.filePath(QStringLiteral("原始录音.wav"));
    QVariantList inputs{pdf};
    if (!audioFixture.isEmpty()) {
        if (!QFile::copy(audioFixture, audio)) return fail("copy real speech fixture");
        inputs.append(audio);
    }
    const auto projectId = controller.saveProject({}, "Origin verification", inputs).value("id").toString();
    const auto libraryId = controller.createLibrary("Origin artifacts").value("id").toString();
    if (projectId.isEmpty() || libraryId.isEmpty() || !controller.activateProject(projectId)) return fail("new project and library");
    const auto addOutput = [&](const QString &expectedSuffix) {
        const auto job = controller.jobs().constLast().toMap();
        for (const auto &entry : job.value("outputs").toList()) {
            const auto item = entry.toMap();
            const auto path = item.value("path").toString();
            if (QFileInfo(path).suffix() == expectedSuffix && item.contains("searchOrigin") &&
                controller.addLibraryMembers(libraryId, {path}, projectId, job.value("taskId").toString()).isEmpty())
                return path;
        }
        return QString{};
    };
    if (!runTask(controller, [&] { controller.submit("pdf.ocr", {pdf}, {{"language", "eng"}}, files.filePath("ocr")); return true; },
                 90000)) return fail("run PDF OCR");
    const auto derivative = addOutput("pdf");
    if (derivative.isEmpty()) return fail("record OCR origin");

    const auto openSearch = [&] {
        if (!invokeQml(engine.newQObject(root), "openWorkspace", {QJSValue("projects")}) ||
            !invokeQml(projects, "openLibraries", {QJSValue(""), QJSValue(""), QJSValue("")})) return false;
        library.setProperty("selectedId", libraryId);
        return library.property("openBodySearch").callWithInstance(library).toBool();
    };
    const auto query = [&](const char *term) {
        return search.property("search").callWithInstance(search, {QJSValue(QString::fromLatin1(term))}).toBool() &&
               waitForVerification([&] { return !controller.inspecting() && !search.property("pending").toBool(); });
    };
    const auto firstHit = [&] { return search.property("hits").property(0); };
    const auto origin = [&] { return search.property("openOrigin").callWithInstance(search, {firstHit()}).toBool(); };
    const auto openedPage = [&](const QString &path) {
        return waitForVerification([&] {
            return !controller.inspecting() && reader.property("shownDocument").toBool() &&
                   reader.property("currentPage").toInt() == 1 &&
                   QDir::fromNativeSeparators(reader.property("sourcePath").toString()) == QDir::fromNativeSeparators(path);
        });
    };
    if (!openSearch() || !query("archive target") || firstHit().property("originKind").toString() != "pdf" ||
        !origin() || !openedPage(pdf) || !invokeQml(reader, "close")) return fail("follow OCR hit to original page 2");
    if (!QFile::rename(pdf, moved) ||
        !controller.relocateProjectInput(projectId, pdf, QUrl::fromLocalFile(moved)).value("error").toString().isEmpty() ||
        !openSearch() || !query("archive target") || !origin() || !openedPage(moved) ||
        !invokeQml(reader, "close")) return fail("follow relocated original");
    {
        QFile changed(moved);
        if (!changed.open(QIODevice::Append) || changed.write(" ") != 1) return false;
    }
    if (!openSearch() || !query("archive target") || origin() ||
        !search.property("notice").toString().contains(QStringLiteral("原件已移动或修改")) ||
        !search.property("openHit").callWithInstance(search, {firstHit()}).toBool() ||
        !openedPage(derivative) || !invokeQml(reader, "close")) return fail("reject stale original and preview derivative");

    if (!audioFixture.isEmpty()) {
        if (!runTask(controller, [&] { controller.submit("audio.transcribe", {audio}, {{"language", "en"}}, files.filePath("speech")); return true; },
                     90000) || addOutput("srt").isEmpty()) return fail("transcribe real speech and register subtitle");
        if (!openSearch() || !query("country") || firstHit().property("originKind").toString() != "transcript")
            return fail("find timed subtitle");
        const auto start = firstHit().property("start_ms").toNumber() / 1000;
        const auto end = firstHit().property("end_ms").toNumber() / 1000;
        if (!(start >= 0 && end > start) || !origin()) return fail("follow original audio hit");
        if (!waitForVerification([&] { return !controller.inspecting() && preview.property("ready").toBool(); })) {
            qWarning() << "Original audio could not be previewed:" << preview.property("note").toString();
            return fail("prepare original audio selection");
        }
        if (preview.property("toolId").toString() != "audio.timeline" ||
            QDir::fromNativeSeparators(preview.property("paths").property(0).toString()) != audio ||
            qAbs(preview.property("options").property("start").toNumber() - start) > 0.001 ||
            qAbs(preview.property("options").property("end").toNumber() - qMin(end, preview.property("mediaDuration").toNumber())) > 0.001 ||
            !invokeQml(preview, "close")) return fail("open original audio and select actual cue interval");
        qInfo("Library timed origin passed: real transcription, subtitle cue and original audio selection.");
    }
    if (!controller.removeLibrary(libraryId).isEmpty() || !controller.removeProject(projectId).isEmpty())
        return fail("cleanup verification catalog");
    qInfo("Library OCR origin passed: original PDF page 2, relocation, stale source and derivative preview.");
    return true;
}

static bool verifyScanLibrary(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    QTemporaryDir files;
    auto *taskResults = root->findChild<QObject *>("taskResults");
    auto *studioPreview = root->findChild<QObject *>("studioPreview");
    auto *pdfReader = root->findChild<QObject *>("pdfReader");
    auto *library = root->findChild<QObject *>("libraryWorkbench");
    if (!files.isValid() || !taskResults || !studioPreview || !pdfReader || !library)
        return false;
    const auto fail = [&](const char *stage) {
        qWarning() << "Scan retry verification failed:" << stage
                   << taskResults->property("notice").toString()
                   << controller.jobs().value(controller.jobs().size() - 1).toMap().value("message").toString();
        return false;
    };
    const auto good = files.filePath(QStringLiteral("资料 甲.pdf"));
    const auto bad = files.filePath(QStringLiteral("资料 乙.pdf"));
    const auto output = files.filePath("library");
    {
        QPdfWriter writer(good);
        QPainter painter(&writer);
        if (!painter.isActive())
            return false;
        painter.drawText(800, 600, "First catalogue sheet");
        if (!writer.newPage())
            return false;
        painter.drawText(800, 600, "Second searchable library sheet");
    }
    QFile broken(bad);
    if (!broken.open(QIODevice::WriteOnly) || broken.write("%PDF-1.7\ninvalid") < 0)
        return false;
    broken.close();
    const auto projectId = controller.saveProject({}, "Scan retry verification", {good, bad}).value("id").toString();
    const auto libraryId = controller.createLibrary("Retried scans").value("id").toString();
    if (projectId.isEmpty() || libraryId.isEmpty() || !controller.activateProject(projectId))
        return fail("create project and library");
    root->findChild<QObject *>("outputDirectory")->setProperty("text", output);
    if (!runTask(controller, [&] {
        controller.submit("pdf.scan_library", {good, bad}, {}, output);
        return true;
    }))
        return fail("process initial scan batch");

    const int job = controller.jobs().size() - 1;
    const auto items = controller.resultItems(job);
    const auto record = items.value(1).toMap();
    const auto reportPath = record.value("path").toString();
    if (items.size() != 3 || !items[0].toMap().value("scanIndex").toBool() ||
        record.value("scanFailures").toList().size() != 1 ||
        record.value("scanReportSha256").toString().size() != 64 ||
        record.value("scanSources").toStringList().size() != 1 ||
        controller.submitScanRetry(job, reportPath, {good}, output).isEmpty())
        return fail("read stored report and restrict the selected PDF");
    const auto showResults = [&] {
        return invokeQml(engine.newQObject(taskResults), "showJob",
            {QJSValue(job), QJSValue(controller.jobs()[job].toMap().value("directory").toString())});
    };
    auto results = engine.newQObject(taskResults);
    auto studio = engine.newQObject(studioPreview);
    auto reader = engine.newQObject(pdfReader);
    const auto waitUntil = [](const std::function<bool()> &ready) {
        if (ready())
            return true;
        QEventLoop loop;
        QTimer timer;
        QObject::connect(&timer, &QTimer::timeout, &loop, [&] { if (ready()) loop.quit(); });
        timer.start(25);
        QTimer::singleShot(8000, &loop, &QEventLoop::quit);
        loop.exec();
        return ready();
    };
    if (!showResults() || !invokeQml(results, "searchScan", {QJSValue(items[0].toMap().value("path").toString())}) ||
        !invokeQml(studio, "setOption", {QJSValue("query"), QJSValue("searchable library")}) ||
        !invokeQml(studio, "searchIndex") ||
        !waitUntil([&] { return !controller.inspecting() && studio.property("ready").toBool(); }))
        return fail("search scan index");
    const auto match = studio.property("rows").property(0);
    if (match.property("page").toInt() != 2 ||
        !invokeQml(studio, "openIndexedPage", {match}) ||
        !waitUntil([&] { return !controller.inspecting() && reader.property("currentPage").toInt() == 1 &&
                              reader.property("sizes").property("length").toInt() == 2; }) ||
        !invokeQml(reader, "leave") ||
        !waitUntil([&] { return !controller.inspecting() && !pdfReader->property("visible").toBool(); }))
        return fail("open indexed page");

    const auto retryFromResults = [&] {
        return showResults() && invokeQml(results, "reviewRetry", {engine.toScriptValue(record)}) &&
            invokeQml(results, "submitRetry");
    };
    QFile report(reportPath);
    if (!report.open(QIODevice::ReadWrite)) return fail("open report to replace it");
    const auto saved = report.readAll();
    auto replaced = saved;
    replaced.replace("\"layout\": \"6\"", "\"layout\": \"3\"");
    if (replaced == saved || !report.seek(0) || report.write(replaced) != replaced.size()) return fail("replace report");
    report.close();
    if (!QFile::remove(bad) || !QFile::copy(good, bad) || runTask(controller, retryFromResults))
        return fail("submit retry with replaced report");
    const auto rejected = controller.jobs().constLast().toMap();
    if (rejected.value("state") != QStringLiteral("失败") ||
        !rejected.value("message").toString().contains(QStringLiteral("扫描入库记录已变化")) ||
        !rejected.value("outputs").toList().isEmpty() ||
        !report.open(QIODevice::WriteOnly | QIODevice::Truncate) || report.write(saved) != saved.size())
        return fail("assert rejection and restore original report");
    report.close();
    if (!runTask(controller, retryFromResults)) return fail("retry with restored report");

    const auto retried = controller.resultItems(controller.jobs().size() - 1);
    if (retried.size() != 4 || !retried[0].toMap().value("scanIndex").toBool() ||
        retried[1].toMap().value("scanSucceeded").toInt() != 2 ||
        !retried[1].toMap().value("scanFailures").toList().isEmpty()) return fail("read successful retry output");
    const auto taskId = controller.jobs().constLast().toMap().value("taskId").toString();
    auto view = engine.newQObject(library);
    auto *selectPdfs = taskResults->findChild<QObject *>("selectScanPdfs");
    auto *openLibrary = taskResults->findChild<QObject *>("openLibraryForTaskResults");
    auto *addResults = library->findChild<QObject *>("addLibraryTaskResults");
    auto *intake = library->findChild<QObject *>("libraryIntakePreview");
    auto *confirmIntake = library->findChild<QObject *>("confirmLibraryIntake");
    auto *batchTags = library->findChild<QObject *>("libraryBatchTags");
    auto *tagEditor = library->findChild<QObject *>("libraryTagEditor");
    auto *tagInput = library->findChild<QObject *>("libraryTagInput");
    auto *addTag = library->findChild<QObject *>("libraryAddTag");
    auto *removeTag = library->findChild<QObject *>("libraryBatchRemoveTag");
    const QStringList paths{retried[2].toMap().value("path").toString(), retried[3].toMap().value("path").toString()};
    const auto members = [&] { return view.property("shownMembers").toVariant().toList(); };
    const auto click = [](QObject *control) {
        return control && control->property("visible").toBool() && control->property("enabled").toBool() &&
            QMetaObject::invokeMethod(control, "clicked");
    };
    const auto openResultLibrary = [&] {
        if (!invokeQml(results, "showJob", {QJSValue(int(controller.jobs().size() - 1)),
                   QJSValue(controller.jobs().constLast().toMap().value("directory").toString())}))
            return fail("open completed scan result");
        if (!click(selectPdfs)) return fail("click the scan PDF shortcut");
        if (results.property("selected").toVariant().toStringList() != paths)
            return fail("shortlist PDFs without sidecar files");
        if (!click(openLibrary)) return fail("click the result-to-library button");
        if (!library->property("visible").toBool()) return fail("show library from task result");
        view.setProperty("selectedId", libraryId);
        return view.property("selectedId").toString() == libraryId && view.property("resultTask").toString() == taskId;
    };
    if (!openResultLibrary() || !members().isEmpty() ||
        controller.addTaskResultsToLibrary(libraryId, taskId, {paths[0], good}).isEmpty())
        return fail("open library from selected scan PDFs, reject unrelated path");
    const auto moved = paths[1] + ".moved";
    if (!intake || !confirmIntake) return fail("find import preview controls");
    auto intakeWindow = engine.newQObject(intake);
    const auto ready = [&] { return waitUntil([&] { return intake->property("ready").toBool(); }); };
    if (!click(addResults) || !ready() || intakeWindow.property("addPaths").property("length").toInt() != 2 ||
        !members().isEmpty() || !QFile::rename(paths[1], moved) || !click(confirmIntake) ||
        !intake->property("needsRefresh").toBool() || !invokeQml(view, "refresh") || !members().isEmpty() ||
        !invokeQml(intakeWindow, "scan") || !ready() || intake->property("unavailable").toInt() != 1 ||
        !QFile::rename(moved, paths[1]) || !invokeQml(intakeWindow, "scan") || !ready() ||
        !click(confirmIntake) || members().size() != 2 || !invokeQml(view, "close") || !openResultLibrary() ||
        !click(addResults) || !ready() || confirmIntake->property("enabled").toBool() || members().size() != 2 ||
        !invokeQml(intakeWindow, "close"))
        return fail("verify previews, atomic import, retry and deduplication");
    QStringList shown;
    for (const auto &member : members()) {
        const auto ref = member.toMap();
        if (ref.value("taskId") != taskId || ref.value("projectId") != projectId || ref.value("kind") != "artifact")
            return fail("preserve task and project provenance");
        shown.append(ref.value("assetId").toString());
    }
    for (const auto &asset : shown)
        if (!invokeQml(view, "selectMember", {asset, true})) return fail("select library members");
    const auto batchLabel = QStringLiteral("复习资料");
    if (!tagInput || !tagEditor || !click(batchTags) ||
        controller.changeMemberTags(libraryId, {shown[0], "absent"}, batchLabel, true).isEmpty() ||
        !invokeQml(view, "refresh") || members().size() != 2 || !members().value(0).toMap().value("tags").toStringList().isEmpty())
        return fail("reject stale batch without saving");
    tagInput->setProperty("text", batchLabel);
    if (!click(addTag) || members().value(0).toMap().value("tags").toStringList() != QStringList{batchLabel} ||
        members().value(1).toMap().value("tags").toStringList() != QStringList{batchLabel})
        return fail("add tag to selected members");
    tagInput->setProperty("text", batchLabel);
    if (!click(removeTag) || members().size() != 2 || !members().value(0).toMap().value("tags").toStringList().isEmpty() ||
        !members().value(1).toMap().value("tags").toStringList().isEmpty() ||
        !invokeQml(engine.newQObject(tagEditor), "close") || !invokeQml(view, "close"))
        return fail("remove tag from selected members");
    for (int i = 2; i < retried.size(); ++i) {
        const auto copy = retried[i].toMap();
        const auto path = copy.value("path").toString();
        const QVariantMap hit{{"path", path}, {"bytes", copy.value("bytes")},
                              {"modified_ms", copy.value("modifiedMs")}, {"page", 2}};
        const auto origin = controller.libraryHitOrigin(libraryId, {}, shown, hit);
        if (origin.value("path").toString() != (i == 2 ? good : bad) || origin.value("page").toInt() != 2) {
            qWarning() << "Retried scan source could not be resolved:" << origin;
            return false;
        }
    }
    if (!controller.activateProject({}) || !runTask(controller, [&] {
        controller.submit("pdf.scan_library", {good}, {}, output);
        return true;
    })) return fail("scan without an active project");
    const auto standalone = controller.jobs().constLast().toMap();
    const auto standaloneCopy = standalone.value("outputs").toList().value(2).toMap();
    const auto standalonePath = standaloneCopy.value("path").toString();
    if (!controller.addTaskResultsToLibrary(libraryId, standalone.value("taskId").toString(), {standalonePath}).isEmpty() ||
        !invokeQml(view, "refresh") || members().size() != 3) return fail("import a standalone task result");
    shown.append(members().constLast().toMap().value("assetId").toString());
    const QVariantMap standaloneHit{{"path", standalonePath}, {"bytes", standaloneCopy.value("bytes")},
                                    {"modified_ms", standaloneCopy.value("modifiedMs")}, {"page", 2}};
    const auto standaloneOrigin = controller.libraryHitOrigin(libraryId, {}, shown, standaloneHit);
    if (standaloneOrigin.value("path").toString() != good || standaloneOrigin.value("page").toInt() != 2)
        return fail("resolve source page from a standalone task");
    if (!controller.removeLibrary(libraryId).isEmpty() || !controller.removeProject(projectId).isEmpty()) return false;
    qInfo("Scan retry origin passed: changed report rejected, restored report retried, both library copies resolve original page 2.");
    qInfo("Task-to-library intake passed: PDF shortlist, atomic imports, no duplicate references, bulk tags, standalone origins.");
    return true;
}

static bool verifyLibraryReferenceRepair(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    QTemporaryDir files;
    auto *project = root->findChild<QObject *>("projectWorkbench");
    auto *library = root->findChild<QObject *>("libraryWorkbench");
    auto *checkButton = root->findChild<QObject *>("openLibraryReferenceCheck");
    auto *check = root->findChild<QObject *>("libraryReferenceCheck");
    auto *relink = root->findChild<QObject *>("libraryReferenceRelink");
    auto *confirm = root->findChild<QObject *>("confirmLibraryReferenceRelink");
    if (!files.isValid() || !project || !library || !checkButton || !check || !relink || !confirm) return false;
    const auto fail = [&](const char *step) {
        qWarning() << "Library reference repair failed:" << step << check->property("notice") << relink->property("notice");
        return false;
    };
    const auto original = files.filePath(QStringLiteral("原笔记.txt"));
    const auto replacement = files.filePath(QStringLiteral("移动的笔记.txt"));
    const auto folder = files.filePath(QStringLiteral("附件目录"));
    QFile note(original);
    if (!note.open(QIODevice::WriteOnly) || note.write("reference repair") != 16 || !QDir().mkpath(folder))
        return fail("create local files");
    note.close();
    const auto projectId = controller.saveProject({}, QStringLiteral("引用修复验收"), {original}).value("id").toString();
    const auto first = controller.createLibrary(QStringLiteral("引用检查甲")).value("id").toString();
    const auto second = controller.createLibrary(QStringLiteral("引用检查乙")).value("id").toString();
    if (projectId.isEmpty() || first.isEmpty() || second.isEmpty() || !controller.activateProject(projectId) ||
        !controller.addLibraryMembers(first, {original}, projectId, {}).isEmpty() ||
        !controller.addLibraryMembers(second, {original}, projectId, {}).isEmpty() ||
        !controller.addLibraryMembers(first, {folder}, {}, {}).isEmpty() ||
        !runTask(controller, [&] {
            controller.submit("file.hash", {original}, {}, files.filePath("output"));
            return true;
        })) return fail("prepare shared reference and task output");
    const auto task = controller.jobs().constLast().toMap();
    const auto artifact = task.value("outputs").toList().value(0).toMap().value("path").toString();
    if (artifact.isEmpty() || !controller.addTaskResultsToLibrary(first, task.value("taskId").toString(), {artifact}).isEmpty())
        return fail("register task output");

    const auto row = [&](const QString &id) {
        for (const auto &value : controller.libraryView().value("libraries").toList())
            if (value.toMap().value("id") == id) return value.toMap();
        return QVariantMap{};
    };
    const auto memberId = [&](const QString &path) {
        for (const auto &value : row(first).value("members").toList())
            if (value.toMap().value("path") == path) return value.toMap().value("assetId").toString();
        return QString{};
    };
    const auto asset = memberId(original);
    const auto directoryAsset = memberId(folder);
    const auto artifactAsset = memberId(artifact);
    const auto tag = QStringLiteral("阅读");
    if (asset.isEmpty() || directoryAsset.isEmpty() || artifactAsset.isEmpty() ||
        !controller.changeMemberTag(first, asset, tag, true).isEmpty() ||
        !controller.changeMemberTag(second, asset, "shared", true).isEmpty() ||
        !controller.saveLibraryQuery(first, "notes", {{"source", "projectInput"}, {"tag", tag}},
            {{"extension", "txt"}}).value("error").toString().isEmpty()) return fail("save tags and query");

    QFile output(artifact);
    if (!output.open(QIODevice::Append) || output.write("changed") != 7 ||
        !QFile::rename(original, replacement) || !QDir().rmdir(folder)) return fail("change artifact and move inputs");
    output.close();
    auto view = engine.newQObject(library);
    auto checks = engine.newQObject(check);
    if (!invokeQml(engine.newQObject(root), "openWorkspace", {QJSValue("projects")}) ||
        !invokeQml(engine.newQObject(project), "openLibraries", {QJSValue(""), QJSValue(""), QJSValue("")}))
        return fail("open library");
    view.setProperty("selectedId", first);
    const auto waited = [&] { return waitForVerification([&] { return !check->property("pending").toBool(); }); };
    if (!QMetaObject::invokeMethod(checkButton, "clicked") || !check->property("visible").toBool() || !waited())
        return fail("start the async check");
    const auto issues = checks.property("issues").toVariant().toList();
    const auto lookup = [&](const QString &key) {
        for (const auto &issue : issues)
            if (issue.toMap().value("assetId") == key) return issue.toMap();
        return QVariantMap{};
    };
    if (issues.size() != 3 || lookup(asset).value("issue") != "missing" ||
        lookup(directoryAsset).value("issue") != "missing" || lookup(artifactAsset).value("issue") != "changed")
        return fail("differentiate missing files, missing folders and changed outputs");
    if (controller.relinkLibraryReference(first, artifactAsset, artifact, QUrl::fromLocalFile(replacement)).isEmpty() ||
        !invokeQml(checks, "reviewRelink", {engine.toScriptValue(lookup(asset))}))
        return fail("reject replacement for changed artifact and review valid relink");
    relink->setProperty("replacement", QUrl::fromLocalFile(replacement));
    if (!QMetaObject::invokeMethod(confirm, "clicked") || !waited() ||
        memberId(replacement) != asset ||
        controller.libraryInputs(second, asset).value("paths").toStringList() != QStringList{replacement} ||
        row(first).value("members").toList().value(0).toMap().value("tags").toStringList() != QStringList{tag} ||
        row(second).value("members").toList().value(0).toMap().value("tags").toStringList() != QStringList{"shared"} ||
        row(first).value("savedQueries").toList().size() != 1)
        return fail("relink in both libraries with existing tags and saved query");

    if (!QDir().mkpath(folder) ||
        controller.removeCheckedLibraryMembers(first, {{directoryAsset, folder}, {artifactAsset, artifact}}).isEmpty() ||
        row(first).value("members").toList().size() != 3 || !QDir().rmdir(folder))
        return fail("reject stale removals atomically");
    checks.setProperty("selected", engine.toScriptValue(QStringList{directoryAsset, artifactAsset}));
    auto *removeButton = check->findChild<QObject *>("reviewSelectedLibraryRemoval");
    auto *removal = check->findChild<QObject *>("libraryRemovalConfirmation");
    if (!removeButton || !removal || !QMetaObject::invokeMethod(removeButton, "clicked") ||
        !waitForVerification([&] { return removal->property("opened").toBool(); }) ||
        removal->property("width").toReal() <= 0 || removal->property("width").toReal() > check->property("width").toReal() ||
        !invokeQml(engine.newQObject(removal), "reject") ||
        !waitForVerification([&] { return !removal->property("visible").toBool(); }) ||
        checks.property("selected").property("length").toInt() != 2 || row(first).value("members").toList().size() != 3)
        return fail("sized reference removal confirmation and non-destructive cancel");
    if (!invokeQml(checks, "removeSelected") || !waited() ||
        row(first).value("members").toList().size() != 1 || !QFileInfo::exists(artifact) ||
        !QFileInfo::exists(replacement) || checks.property("issues").property("length").toInt() != 0 ||
        !invokeQml(checks, "close") || !invokeQml(view, "close") || !invokeQml(engine.newQObject(project), "close") ||
        !controller.removeLibrary(first).isEmpty() || !controller.removeLibrary(second).isEmpty() ||
        !controller.removeProject(projectId).isEmpty())
        return fail("remove checked references without removing disk files");
    qInfo("Library reference repair passed: asynchronous checks, shared relocation, tags and query retained, stale removal rejected, disk files preserved.");
    return true;
}

static bool verifyLibraryBatchRelocation(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    QTemporaryDir files;
    auto *project = root->findChild<QObject *>("projectWorkbench");
    auto *library = root->findChild<QObject *>("libraryWorkbench");
    auto *checkButton = root->findChild<QObject *>("openLibraryReferenceCheck");
    auto *check = root->findChild<QObject *>("libraryReferenceCheck");
    auto *open = root->findChild<QObject *>("openLibraryBatchRelocation");
    auto *batch = root->findChild<QObject *>("libraryBatchRelocation");
    auto *preview = root->findChild<QObject *>("previewLibraryBatchRelocation");
    auto *commit = root->findChild<QObject *>("commitLibraryBatchRelocation");
    auto *checkReport = root->findChild<QObject *>("exportLibraryCheckReport");
    auto *previewReport = root->findChild<QObject *>("exportLibraryPreviewReport");
    auto *committedReport = root->findChild<QObject *>("exportLibraryCommittedReport");
    auto *reportDialog = root->findChild<QObject *>("libraryMaintenanceReport");
    if (!files.isValid() || !project || !library || !checkButton || !check || !open || !batch || !preview || !commit ||
        !checkReport || !previewReport || !committedReport || !reportDialog)
        return false;
    const auto fail = [&](const char *step) {
        qWarning() << "Library batch relocation failed:" << step << batch->property("notice");
        return false;
    };
    const auto oldRoot = files.filePath(QStringLiteral("旧资料"));
    const auto newRoot = files.filePath(QStringLiteral("迁移后的资料"));
    const auto nested = QStringLiteral("笔记");
    const auto otherNested = QStringLiteral("笔记副本");
    const auto firstName = nested + QStringLiteral("/甲.txt");
    const auto secondName = otherNested + QStringLiteral("/甲.txt");
    const auto missingName = QStringLiteral("遗漏.txt");
    const auto duplicateName = QStringLiteral("重名.txt");
    const auto outside = files.filePath(QStringLiteral("旧资料旁.txt"));
    const QStringList relative{firstName, secondName, missingName, duplicateName};
    QVariantList originals;
    if (!QDir().mkpath(QDir(oldRoot).filePath(nested)) || !QDir().mkpath(QDir(oldRoot).filePath(otherNested)))
        return fail("create the original directories");
    const auto write = [](const QString &path, QIODevice::OpenMode mode = QIODevice::WriteOnly) {
        QFile file(path);
        return file.open(mode) && file.write("relocation data") == 15;
    };
    for (const auto &name : relative) {
        const auto path = QDir(oldRoot).filePath(name);
        if (!write(path)) return fail("write the original members");
        originals.append(path);
    }
    const auto firstPath = originals[0].toString();
    const auto secondPath = originals[1].toString();
    const auto projectId = controller.saveProject({}, QStringLiteral("批量关联验收"), originals).value("id").toString();
    const auto first = controller.createLibrary(QStringLiteral("搬迁资料甲")).value("id").toString();
    const auto second = controller.createLibrary(QStringLiteral("搬迁资料乙")).value("id").toString();
    if (projectId.isEmpty() || first.isEmpty() || second.isEmpty() || !controller.activateProject(projectId) ||
        !controller.addLibraryMembers(first, {firstPath, secondPath, originals[2].toString(), originals[3].toString()},
            projectId, {}).isEmpty() ||
        !controller.addLibraryMembers(second, {firstPath}, projectId, {}).isEmpty() ||
        !write(outside) || !controller.addLibraryMembers(first, {outside}, {}, {}).isEmpty() ||
        !runTask(controller, [&] {
            controller.submit("file.hash", {firstPath}, {}, QDir(oldRoot).filePath("output"));
            return true;
        })) return fail("prepare project references and an artifact");
    const auto task = controller.jobs().constLast().toMap();
    const auto artifact = task.value("outputs").toList().value(0).toMap().value("path").toString();
    if (artifact.isEmpty() || !controller.addTaskResultsToLibrary(first, task.value("taskId").toString(), {artifact}).isEmpty())
        return fail("register artifact");
    const auto shared = controller.libraryInputs(second, {}).value("paths").toStringList();
    if (shared != QStringList{firstPath}) return fail("check the original shared path");
    const auto movedArtifact = QDir(newRoot).filePath(QDir(oldRoot).relativeFilePath(artifact));
    const auto firstTarget = QDir(newRoot).filePath(firstName);
    const auto secondTarget = QDir(newRoot).filePath(secondName);
    if (!QDir().rename(oldRoot, newRoot) || !QFile::remove(QDir(newRoot).filePath(missingName)) ||
        !write(movedArtifact, QIODevice::Append) ||
        !controller.addLibraryMembers(first, {QDir(newRoot).filePath(duplicateName)}, {}, {}).isEmpty())
        return fail("move the directory and introduce unavailable or conflicting candidates");

    auto view = engine.newQObject(library);
    auto window = engine.newQObject(batch);
    if (!invokeQml(engine.newQObject(root), "openWorkspace", {QJSValue("projects")}) ||
        !invokeQml(engine.newQObject(project), "openLibraries", {QJSValue(""), QJSValue(""), QJSValue("")}))
        return fail("open the library");
    view.setProperty("selectedId", first);
    const auto click = [](QObject *control) {
        return control->property("enabled").toBool() && QMetaObject::invokeMethod(control, "clicked");
    };
    auto report = engine.newQObject(reportDialog);
    const auto saveReport = [&](const QString &name) {
        return invokeQml(report, "save", {engine.toScriptValue(QUrl::fromLocalFile(files.filePath(name)))});
    };
    const auto contents = [&](const QString &name) {
        QFile file(files.filePath(name));
        return file.open(QIODevice::ReadOnly) ? file.readAll() : QByteArray{};
    };
    const auto redacted = [&](const QByteArray &data) {
        const auto document = QJsonDocument::fromJson(data).object();
        return document.value("paths_included") == QJsonValue(false) && !data.contains(files.path().toUtf8()) &&
            !data.contains(QStringLiteral("甲.txt").toUtf8()) && !data.contains("assetId") && !data.contains("stamp");
    };
    if (!click(checkButton) || !waitForVerification([&] { return !check->property("pending").toBool(); }) ||
        !click(checkReport) || !reportDialog->property("visible").toBool() || !saveReport("check.json"))
        return fail("export the reference check summary");
    const auto checkBytes = contents("check.json");
    const auto checkJson = QJsonDocument::fromJson(checkBytes).object();
    if (!redacted(checkBytes) || checkJson.value("report") != QJsonValue("reference_check") ||
        checkJson.value("counts").toObject().value("checked") != QJsonValue(7) ||
        checkJson.value("issue_counts").toObject().value("missing") != QJsonValue(5))
        return fail("validate path-free check summary");
    reportDialog->setProperty("includePaths", true);
    if (!saveReport("check.json") || contents("check.json") != checkBytes ||
        !saveReport(QStringLiteral("检查详情.json")))
        return fail("refuse an overwrite and save an explicit detailed report");
    const auto detail = QJsonDocument::fromJson(contents(QStringLiteral("检查详情.json"))).object();
    const auto detailedEntries = detail.value("entries").toArray();
    if (detail.value("paths_included") != QJsonValue(true) || detailedEntries.size() != 5 ||
        detailedEntries.at(0).toObject().value("path") != QJsonValue(firstPath) ||
        detailedEntries.at(1).toObject().value("path") != QJsonValue(secondPath) ||
        !invokeQml(report, "close") || !click(open) || !batch->property("visible").toBool())
        return fail("distinguish Chinese same-name source files then open batch relocation");
    batch->setProperty("oldRoot", oldRoot);
    batch->setProperty("newRoot", QUrl::fromLocalFile(newRoot));
    const auto runPreview = [&] {
        return click(preview) && waitForVerification([&] { return !batch->property("pending").toBool(); }) &&
            batch->property("hasPreview").toBool();
    };
    if (!runPreview()) return fail("preview candidates");
    QHash<QString, QVariantMap> rows;
    for (const auto &value : window.property("rows").toVariant().toList())
        rows.insert(value.toMap().value("path").toString(), value.toMap());
    if (rows.size() != 5 || rows.value(firstPath).value("replacement") != firstTarget ||
        rows.value(secondPath).value("replacement") != secondTarget ||
        rows.value(originals[2].toString()).value("issue") != "missing" ||
        rows.value(originals[3].toString()).value("error").toString().isEmpty() ||
        rows.value(artifact).value("issue") != "changed" ||
        window.property("available").toVariant().toStringList().size() != 2 ||
        view.property("shownMembers").property("length").toInt() != 7)
        return fail("relative paths, missing file, copied artifact, duplicates and scope");
    const auto sharedAsset = rows.value(firstPath).value("assetId").toString();
    const auto secondAsset = rows.value(secondPath).value("assetId").toString();
    const auto tag = QStringLiteral("待整理");
    if (sharedAsset.isEmpty() || secondAsset.isEmpty() ||
        !controller.changeMemberTag(second, sharedAsset, tag, true).isEmpty() ||
        !controller.saveLibraryQuery(second, "notes", {{"source", "projectInput"}, {"tag", tag}},
            {{"extension", "txt"}}).value("error").toString().isEmpty())
        return fail("prepare shared tags and saved query");
    const auto select = [&] { window.setProperty("selected", window.property("available")); };
    select();
    if (!click(previewReport) || !reportDialog->property("visible").toBool() || !saveReport("preview.json"))
        return fail("export selected preview rows");
    const auto previewBytes = contents("preview.json");
    const auto previewJson = QJsonDocument::fromJson(previewBytes).object();
    const auto previewCounts = previewJson.value("counts").toObject();
    if (!redacted(previewBytes) || previewJson.value("report") != QJsonValue("relocation_preview") ||
        previewCounts.value("selected") != QJsonValue(2) || previewCounts.value("applied") != QJsonValue(0) ||
        previewCounts.value("blocked") != QJsonValue(3) || !invokeQml(report, "close"))
        return fail("distinguish a selected preview from applied results");
    if (!write(secondTarget, QIODevice::Append) || !click(commit) || batch->property("notice").toString().isEmpty() ||
        !batch->property("visible").toBool() || !engine.newQObject(check).property("lastRelocation").isNull() ||
        !controller.libraryInputs(second, sharedAsset).value("paths").toStringList().isEmpty())
        return fail("reject changed candidate without partial commit");
    if (!runPreview()) return fail("refresh candidates");
    select();
    if (!click(commit) || batch->property("visible").toBool() ||
        !waitForVerification([&] { return !check->property("pending").toBool(); }) ||
        controller.libraryInputs(first, secondAsset).value("paths").toStringList() != QStringList{secondTarget} ||
        controller.libraryInputs(second, sharedAsset).value("paths").toStringList() != QStringList{firstTarget} ||
        !QFileInfo::exists(movedArtifact) || !QFileInfo::exists(outside))
        return fail("commit the selected rows and retain original disk data");
    if (!click(committedReport) || !reportDialog->property("visible").toBool() || !saveReport("commit.json"))
        return fail("export committed rows after the follow-up scan");
    const auto committedBytes = contents("commit.json");
    const auto committedJson = QJsonDocument::fromJson(committedBytes).object();
    const auto committedCounts = committedJson.value("counts").toObject();
    if (!redacted(committedBytes) || committedJson.value("report") != QJsonValue("relocation_commit") ||
        committedCounts.value("applied") != QJsonValue(2) || committedCounts.value("blocked") != QJsonValue(3) ||
        !invokeQml(report, "close"))
        return fail("validate committed report counts and redaction");
    bool retained = false;
    for (const auto &value : controller.libraryView().value("libraries").toList()) {
        const auto row = value.toMap();
        if (row.value("id") != second) continue;
        retained = row.value("savedQueries").toList().size() == 1 &&
            row.value("members").toList().value(0).toMap().value("tags").toStringList() == QStringList{tag};
    }
    if (!retained || !invokeQml(engine.newQObject(check), "close") || !invokeQml(view, "close") ||
        !invokeQml(engine.newQObject(project), "close") || !controller.removeLibrary(first).isEmpty() ||
        !controller.removeLibrary(second).isEmpty() || !controller.removeProject(projectId).isEmpty())
        return fail("retain the shared label and query");
    qInfo("Library batch relocation passed: nested paths, blocked candidates, stale preview rollback, shared references and tags.");
    qInfo("Library reports passed: path-free summaries, explicit Chinese paths, distinct same-name files, no overwrite, preview versus commit.");
    return true;
}

static bool verifyLibraryFileIntake(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    QTemporaryDir files;
    auto *projects = root->findChild<QObject *>("projectWorkbench");
    auto *library = root->findChild<QObject *>("libraryWorkbench");
    auto *intake = root->findChild<QObject *>("libraryIntakePreview");
    auto *confirm = root->findChild<QObject *>("confirmLibraryIntake");
    if (!files.isValid() || !projects || !library || !intake || !confirm) return false;
    const auto fail = [&](const char *step) {
        qWarning() << "Library file intake failed:" << step << intake->property("notice");
        return false;
    };
    const auto first = files.filePath(QStringLiteral("甲/笔记.txt"));
    const auto second = files.filePath(QStringLiteral("乙/笔记.txt"));
    const auto already = files.filePath(QStringLiteral("已收藏.txt"));
    const auto missing = files.filePath(QStringLiteral("缺失.txt"));
    for (const auto &path : {first, second, already}) {
        QFile file(path);
        if (!QDir().mkpath(QFileInfo(path).absolutePath()) ||
            !file.open(QIODevice::WriteOnly) || file.write("material") != 8) return fail("create Unicode fixtures");
    }
    const auto id = controller.createLibrary(QStringLiteral("导入夹具")).value("id").toString();
    if (id.isEmpty() || !controller.addLibraryMembers(id, {already}, {}, {}).isEmpty())
        return fail("prepare a library with an existing member");
    const auto row = [&] {
        for (const auto &entry : controller.libraryView().value("libraries").toList())
            if (entry.toMap().value("id") == id) return entry.toMap();
        return QVariantMap{};
    };
    const auto asset = row().value("members").toList().value(0).toMap().value("assetId").toString();
    const auto tag = QStringLiteral("收藏");
    if (asset.isEmpty() || !controller.changeMemberTag(id, asset, tag, true).isEmpty() ||
        !controller.saveLibraryQuery(id, "notes", {{"source", "file"}, {"tag", tag}}, {{"extension", "txt"}})
            .value("error").toString().isEmpty())
        return fail("prepare a tag and saved query");
    auto pane = engine.newQObject(library);
    auto preview = engine.newQObject(intake);
    if (!invokeQml(engine.newQObject(projects), "openLibraries", {QJSValue(""), QJSValue(""), QJSValue("")}))
        return fail("open the library");
    pane.setProperty("selectedId", id);
    if (!invokeQml(pane, "previewImport", {engine.toScriptValue(QStringList{first, already, first, missing, second}), QJSValue("")}) ||
        !intake->property("visible").toBool() || !waitForVerification([&] { return intake->property("ready").toBool(); }))
        return fail("preview a mixed file batch");
    const auto rows = preview.property("rows").toVariant().toList();
    if (rows.size() != 5 || rows.value(0).toMap().value("status") != "add" ||
        rows.value(1).toMap().value("status") != "existing" || rows.value(2).toMap().value("status") != "duplicate" ||
        rows.value(3).toMap().value("status") != "unavailable" || rows.value(4).toMap().value("status") != "add" ||
        row().value("members").toList().size() != 1) return fail("verify per-row status and read-only preview");
    preview.setProperty("picked", engine.toScriptValue(QStringList{second}));
    if (!confirm->property("enabled").toBool() || !QMetaObject::invokeMethod(confirm, "clicked") ||
        intake->property("visible").toBool() || controller.libraryInputs(id, {}).value("paths").toStringList() !=
            QStringList{already, second} ||
        row().value("members").toList().value(0).toMap().value("tags").toStringList() != QStringList{tag} ||
        row().value("savedQueries").toList().size() != 1 || !QFileInfo::exists(first))
        return fail("commit only the selected path, retaining labels and queries");
    if (!invokeQml(pane, "close") || !controller.removeLibrary(id).isEmpty()) return fail("close fixture library");
    qInfo("Library file intake passed: mixed statuses, same names, selected subset, unchanged tags and saved query.");
    return true;
}

static bool verifySelectedLibraryInputs(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    QTemporaryDir files;
    auto *projectView = root->findChild<QObject *>("projectWorkbench");
    auto *library = root->findChild<QObject *>("libraryWorkbench");
    auto *load = root->findChild<QObject *>("loadSelectedLibraryMembers");
    auto *run = root->findChild<QObject *>("runSelectedTool");
    auto *output = root->findChild<QObject *>("outputDirectory");
    if (!files.isValid() || !projectView || !library || !load || !run || !output) return false;
    const auto fail = [&](const char *step) {
        qWarning() << "Selected library inputs failed:" << step << library->property("message");
        return false;
    };
    const auto one = files.filePath(QStringLiteral("资料甲.pdf"));
    const auto two = files.filePath(QStringLiteral("资料乙.pdf"));
    const auto three = files.filePath(QStringLiteral("资料丙.pdf"));
    const auto moved = files.filePath(QStringLiteral("移走的资料丙.pdf"));
    for (const auto &path : {one, two, three}) {
        QPdfWriter pdf(path);
        QPainter painter(&pdf);
        if (!painter.isActive()) return fail("write Unicode PDF samples");
        painter.drawText(600, 800, QFileInfo(path).baseName());
    }
    const auto owner = controller.saveProject({}, "Selected inputs", {one, two, three}).value("id").toString();
    const auto first = controller.createLibrary("Selection A").value("id").toString();
    const auto second = controller.createLibrary("Selection B").value("id").toString();
    if (owner.isEmpty() || first.isEmpty() || second.isEmpty() ||
        !controller.addLibraryMembers(first, {one, two, three}, owner, {}).isEmpty() ||
        !controller.addLibraryMembers(second, {one}, owner, {}).isEmpty()) return fail("create overlapping libraries");
    auto window = engine.newQObject(root);
    auto view = engine.newQObject(library);
    const auto open = [&] {
        return invokeQml(engine.newQObject(projectView), "openLibraries", {QJSValue(""), QJSValue(""), QJSValue("")});
    };
    const auto click = [](QObject *control) {
        return control->property("enabled").toBool() && QMetaObject::invokeMethod(control, "clicked");
    };
    const auto pick = [&](const QString &asset) { return invokeQml(view, "selectMember", {asset, true}); };
    const auto memberId = [&](int index) {
        return view.property("selected").property("members").property(index).property("assetId").toString();
    };
    QVariantMap tool;
    for (const auto &entry : controller.tools())
        if (entry.toMap().value("id") == "pdf.merge") tool = entry.toMap();
    if (tool.isEmpty() || !invokeQml(window, "chooseTool", {engine.toScriptValue(tool)}) || !open())
        return fail("open the PDF merging tool and library");
    view.setProperty("selectedId", first);
    const auto firstAsset = memberId(0);
    const auto secondAsset = memberId(1);
    const auto thirdAsset = memberId(2);
    const auto tag = QStringLiteral("待合并");
    if (firstAsset.isEmpty() || secondAsset.isEmpty() || thirdAsset.isEmpty() ||
        !controller.changeMemberTags(first, {firstAsset, secondAsset, thirdAsset}, tag, true).isEmpty() ||
        !invokeQml(view, "refresh") || !pick(firstAsset) || !load->property("enabled").toBool())
        return fail("tag a subset and select a member");
    view.setProperty("selectedId", second);
    if (load->property("enabled").toBool()) return fail("clear selection even when the next library shares its asset");
    view.setProperty("selectedId", first);
    if (!pick(firstAsset)) return fail("select in the original library");
    view.setProperty("tagFilter", tag);
    if (load->property("enabled").toBool() || !pick(thirdAsset) || !pick(firstAsset))
        return fail("clear selection on a filter change then select a subset");
    const auto previousInputs = window.property("inputs").toVariant().toStringList();
    if (!QFile::rename(three, moved) || !click(load) || !library->property("visible").toBool() ||
        !library->property("message").toString().contains(three) ||
        window.property("inputs").toVariant().toStringList() != previousInputs)
        return fail("report a missing selected path without changing inputs");
    if (!pick(thirdAsset) ||
        !controller.relocateProjectInput(owner, three, QUrl::fromLocalFile(moved)).value("error").toString().isEmpty() ||
        !invokeQml(view, "refresh") || !click(load) ||
        !library->property("message").toString().contains(moved) ||
        window.property("inputs").toVariant().toStringList() != previousInputs)
        return fail("reject a selected reference pointing to a different location");
    if (!pick(thirdAsset) || !pick(firstAsset) || !click(load) ||
        !finishLibraryReplacement(engine, root, previousInputs) || library->property("visible").toBool() ||
        window.property("inputs").toVariant().toStringList() != QStringList{one, moved} ||
        window.property("selected").property("id").toString() != "pdf.merge")
        return fail("load just selected PDFs in library order into the existing tool");
    output->setProperty("text", files.filePath("merge"));
    if (!waitForVerification([&] { return run->property("enabled").toBool(); }, 2000) ||
        !runTask(controller, [&] { return click(run); }, 20000)) {
        const auto job = controller.jobs().constLast().toMap();
        qWarning() << "Selected merge state:" << run->property("enabled") << root->property("selectedReady")
                   << root->property("inputCountValid") << controller.busy() << controller.status()
                   << job.value("title") << job.value("state") << job.value("message");
        return fail("run PDF merge with the selected inputs");
    }
    const auto finished = controller.jobs().constLast().toMap();
    const auto artifact = finished.value("outputs").toList().value(0).toMap().value("path").toString();
    QFile result(artifact);
    if (!result.open(QIODevice::ReadOnly) || result.read(5) != "%PDF-") return fail("read the merged PDF");
    result.close();
    if (!controller.addTaskResultsToLibrary(first, finished.value("taskId").toString(), {artifact}).isEmpty() || !open())
        return fail("include the real merge artifact in the library");
    view.setProperty("selectedId", first);
    const auto artifactId = memberId(3);
    if (artifactId.isEmpty() || !pick(firstAsset) || !pick(artifactId) ||
        !result.open(QIODevice::Append) || result.write("changed") != 7)
        return fail("modify a selected generated output");
    result.close();
    if (!click(load) || !library->property("visible").toBool() ||
        !library->property("message").toString().contains(artifact) ||
        !library->property("message").toString().contains(QStringLiteral("任务产物已变化")) ||
        window.property("inputs").toVariant().toStringList() != QStringList{one, moved} ||
        !invokeQml(view, "close") || !controller.removeLibrary(first).isEmpty() ||
        !controller.removeLibrary(second).isEmpty() || !controller.removeProject(owner).isEmpty())
        return fail("reject a changed artifact without loading the other selected member");
    qInfo("Selected library inputs passed: subset merge, scope resets, moved files, retargeted references and changed artifacts.");
    return true;
}

bool verifyLibraryWorkflow(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    QTemporaryDir files;
    auto *projects = root->findChild<QObject *>("projectWorkbench");
    auto *library = root->findChild<QObject *>("libraryWorkbench");
    auto *preview = root->findChild<QObject *>("libraryFlowPreview");
    auto *run = preview ? preview->findChild<QObject *>("runLibraryWorkflow") : nullptr;
    auto *results = root->findChild<QObject *>("taskResults");
    auto *intake = root->findChild<QObject *>("libraryIntakePreview");
    auto *review = root->findChild<QObject *>("addLibraryTaskResults");
    auto *confirm = root->findChild<QObject *>("confirmLibraryIntake");
    if (!files.isValid() || !projects || !library || !preview || !run || !results || !intake || !review || !confirm)
        return false;
    const auto fail = [&](const char *step) {
        qWarning() << "Library workflow failed:" << step << preview->property("notice") << library->property("message");
        return false;
    };
    const auto image = files.filePath(QStringLiteral("入库照片.png"));
    const auto notes = files.filePath(QStringLiteral("资料笔记.txt"));
    const auto excluded = files.filePath(QStringLiteral("未选择.png"));
    const auto moved = files.filePath("moved.png");
    const auto destination = files.filePath("results");
    const auto plan = QUrl::fromLocalFile(files.filePath(QStringLiteral("图文分支.json")));
    QImage photo(24, 18, QImage::Format_RGB32);
    photo.fill(QColor("#7570aa"));
    QFile text(notes);
    if (!photo.save(image) || !photo.save(excluded) || !text.open(QIODevice::WriteOnly) ||
        text.write("entry\nentry\n") != 12) return fail("create input files");
    text.close();
    const QString graph = R"({
      "version":1,
      "nodes":[
        {"id":"pictures","kind":"filter","from":["input"],"extensions":["png"]},
        {"id":"convert","kind":"tool","from":["pictures"],"tool":"image.convert","mode":"each","params":{"format":"jpg"}},
        {"id":"notes","kind":"filter","from":["input"],"extensions":["txt"]},
        {"id":"clean","kind":"tool","from":["notes"],"tool":"text.clean","mode":"each","params":{}}
      ]
    })";
    const auto id = controller.createLibrary(QStringLiteral("工作流资料")).value("id").toString();
    if (id.isEmpty() || !controller.writeWorkflow(plan, graph) ||
        !controller.addLibraryMembers(id, {image, notes, excluded}, {}, {}).isEmpty() ||
        !invokeQml(engine.newQObject(projects), "openLibraries", {QJSValue(""), QJSValue(""), QJSValue("")}))
        return fail("save a graph and open its source library");
    auto view = engine.newQObject(library);
    auto previewView = engine.newQObject(preview);
    view.setProperty("selectedId", id);
    const auto members = [&] { return view.property("shownMembers").toVariant().toList(); };
    for (int i : {0, 1}) {
        const auto asset = members().value(i).toMap().value("assetId").toString();
        if (asset.isEmpty() || !invokeQml(view, "selectMember", {asset, true})) return fail("select input subset");
    }
    root->findChild<QObject *>("outputDirectory")->setProperty("text", destination);
    const auto jobsBefore = controller.jobs().size();
    const auto ready = [&] { return waitForVerification([&] { return preview->property("ready").toBool(); }); };
    const auto scope = view.property("selectedScope").callWithInstance(view);
    if (!invokeQml(view, "previewSavedWorkflow", {engine.toScriptValue(plan), scope}) ||
        !preview->property("visible").toBool() || !ready() || controller.jobs().size() != jobsBefore ||
        QFileInfo::exists(destination)) return fail("preview the saved graph without submitting or writing output");
    auto *summary = preview->findChild<QObject *>("workflowPreviewSummary");
    if (!summary || !summary->property("visible").toBool() ||
        previewView.property("summary").property("routed").toInt() != 2 ||
        previewView.property("summary").property("no_tool_route").toInt() != 0 ||
        previewView.property("summary").property("uncertain").toInt() != 0)
        return fail("show exact source counts above the node details");
    QHash<QString, QVariantMap> rows;
    for (const auto &item : previewView.property("rows").toVariant().toList())
        rows.insert(item.toMap().value("id").toString(), item.toMap());
    const auto pathsIn = [&](const QString &node, const QString &field) {
        auto paths = rows.value(node).value(field).toStringList();
        for (auto &path : paths) path = QDir::fromNativeSeparators(path);
        return paths;
    };
    if (rows.size() != 4 || rows.value("pictures").value("incoming").toInt() != 2 ||
        pathsIn("pictures", "files") != QStringList{image} || pathsIn("convert", "input_files") != QStringList{image} ||
        pathsIn("notes", "files") != QStringList{notes} || pathsIn("clean", "input_files") != QStringList{notes})
        return fail("verify node input ranges and file type branches");
    const auto click = [](QObject *control) {
        return control->property("enabled").toBool() && QMetaObject::invokeMethod(control, "clicked");
    };
    auto *remember = preview->findChild<QObject *>("rememberLibraryWorkflow");
    const auto filePath = plan.toLocalFile();
    const auto favoritePath = QDir::fromNativeSeparators(filePath);
    const auto other = controller.createLibrary(QStringLiteral("另一资料库")).value("id").toString();
    if (!remember || !click(remember) || !preview->property("remembered").toBool() || other.isEmpty() ||
        controller.libraryWorkflow(id, favoritePath).contains("error") ||
        !controller.libraryWorkflow(other, favoritePath).contains("error") ||
        controller.jobs().size() != jobsBefore || !invokeQml(previewView, "close"))
        return fail("remember the previewed file in its library only");
    const auto notesAsset = members().value(1).toMap().value("assetId").toString();
    auto *favoritesButton = library->findChild<QObject *>("openLibraryFavoriteWorkflows");
    auto *favoritesDialog = library->findChild<QObject *>("libraryFavoriteWorkflows");
    if (!invokeQml(view, "selectMember", {notesAsset, false}) || !favoritesButton || !favoritesDialog ||
        !click(favoritesButton) || !favoritesDialog->property("visible").toBool() ||
        !invokeQml(view, "openFavoriteWorkflow", {favoritePath}) || !ready() ||
        previewView.property("files").property("length").toInt() != 1 ||
        previewView.property("summary").property("routed").toInt() != 1 || controller.jobs().size() != jobsBefore)
        return fail("favorite and summary use current selection and do not submit");
    QFile changedPlan(filePath);
    if (!changedPlan.open(QIODevice::Append) || changedPlan.write(" ") != 1)
        return fail("modify the saved workflow after preview");
    changedPlan.close();
    if (!click(run) || preview->property("ready").toBool() ||
        !preview->property("notice").toString().contains(QStringLiteral("已变化")) ||
        controller.jobs().size() != jobsBefore || !invokeQml(previewView, "scan") || !ready())
        return fail("require a new preview when the saved file changes");
    const auto relocatedPath = QDir::fromNativeSeparators(files.filePath(QStringLiteral("转存 工作流.json")));
    const auto relocatedUrl = QUrl::fromLocalFile(relocatedPath);
    const auto wrongUrl = QUrl::fromLocalFile(files.filePath(QStringLiteral("另一工作流.json")));
    auto wrongGraph = graph;
    wrongGraph.replace(QStringLiteral("jpg"), QStringLiteral("png"));
    if (!controller.rememberLibraryWorkflow(other, plan).isEmpty() || !controller.writeWorkflow(wrongUrl, wrongGraph) ||
        !QFile::rename(filePath, relocatedPath) || !click(run) || preview->property("ready").toBool() ||
        !preview->property("notice").toString().contains(favoritePath) || controller.jobs().size() != jobsBefore ||
        !controller.libraryWorkflow(id, favoritePath).contains("error") || !invokeQml(previewView, "close") ||
        !click(favoritesButton)) return fail("missing favorite blocks execution");
    // Editing a per-library display label must also work for a missing file.
    auto *labelDialog = library->findChild<QObject *>("libraryFavoriteLabelEditor");
    auto *labelInput = library->findChild<QObject *>("libraryFavoriteLabelInput");
    auto *saveLabel = library->findChild<QObject *>("saveLibraryFavoriteLabel");
    const auto displayName = [&](const QString &path) {
        return view.property("favoriteDisplayName").callWithInstance(view, {path}).toString();
    };
    const auto rename = [&](const QString &path, const QString &value) {
        if (!labelDialog || !labelInput || !saveLabel || !invokeQml(view, "openFavoriteLabel", {path}) ||
            !labelDialog->property("visible").toBool() || !labelInput->setProperty("text", value)) return false;
        return click(saveLabel) && !labelDialog->property("visible").toBool();
    };
    const auto alias = QStringLiteral("学习资料整理");
    if (displayName(favoritePath) != QFileInfo(favoritePath).fileName() ||
        !rename(favoritePath, alias) || displayName(favoritePath) != alias ||
        QFileInfo::exists(filePath) || controller.jobs().size() != jobsBefore)
        return fail("edit a missing favorite label without moving or executing the file");
    const auto relocate = [&](const QString &libraryId, const QUrl &candidate) {
        const auto result = view.property("finishRelocateWorkflow").callWithInstance(view,
            {libraryId, favoritePath, engine.toScriptValue(candidate)});
        return !result.isError() && result.toBool();
    };
    if (relocate(other, relocatedUrl) || relocate(id, wrongUrl) ||
        !library->property("message").toString().contains(QStringLiteral("不一致")) ||
        !view.property("savedWorkflows").toVariant().toStringList().contains(favoritePath) ||
        controller.jobs().size() != jobsBefore || QFileInfo::exists(destination))
        return fail("reject a stale library or unrelated graph without altering the favorite or running it");
    if (!relocate(id, relocatedUrl) || controller.libraryWorkflow(id, relocatedPath).contains("error") ||
        !controller.libraryWorkflow(id, favoritePath).contains("error") ||
        !controller.forgetLibraryWorkflow(other, favoritePath).isEmpty() ||
        preview->property("visible").toBool() || controller.jobs().size() != jobsBefore || QFileInfo::exists(destination))
        return fail("repair in place, preserve another library and never preview or run implicitly");
    if (displayName(relocatedPath) != alias || !rename(relocatedPath, {}) ||
        displayName(relocatedPath) != QFileInfo(relocatedPath).fileName() || controller.jobs().size() != jobsBefore)
        return fail("preserve a label on relocation, then restore the new filename");
    if (!invokeQml(view, "selectMember", {notesAsset, true}) ||
        !invokeQml(view, "openFavoriteWorkflow", {relocatedPath}) || !ready())
        return fail("explicitly reopen relocated favorite with both selected members");
    if (!QFile::rename(image, moved) || !click(run)) return fail("move an input and attempt to run");
    if (preview->property("ready").toBool() || !preview->property("notice").toString().contains(image) ||
        controller.jobs().size() != jobsBefore) return fail("reject the stale selection before creating a task");
    if (!QFile::rename(moved, image) || !invokeQml(previewView, "scan") || !ready())
        return fail("preview after restoring the file");
    const auto rewriteNote = [&](const QByteArray &content) {
        if (!text.open(QIODevice::WriteOnly | QIODevice::Truncate) || text.write(content) != content.size())
            return false;
        text.close();
        return true;
    };
    if (!rewriteNote("other\nother\n") || !click(run) ||
        !waitForVerification([&] { return !preview->property("pending").toBool(); }) ||
        preview->property("ready").toBool() || !preview->property("notice").toString().contains(QStringLiteral("已变化")) ||
        controller.jobs().size() != jobsBefore || QFileInfo::exists(destination))
        return fail("reject a same-size edit to a selected input after preview without queuing");
    if (!rewriteNote("entry\nentry\n") || !invokeQml(previewView, "scan") || !ready())
        return fail("require a fresh preview before entering the queue");
    if (!runTask(controller, [&] {
            return click(run) && waitForVerification([&] { return controller.jobs().size() == jobsBefore + 1; });
        }, 25000)) return fail("execute the explicitly reconfirmed workflow once");
    qInfo("Library flow rejected a same-size edit, rescanned and submitted exactly one verified workflow.");
    const int index = int(controller.jobs().size() - 1);
    const auto task = controller.jobs().constLast().toMap();
    auto resultView = engine.newQObject(results);
    if (!invokeQml(resultView, "showJob", {QJSValue(index), task.value("directory").toString()}))
        return fail("open task outputs");
    int picked = 0;
    for (const auto &item : controller.resultItems(index)) {
        const auto path = item.toMap().value("path").toString();
        const auto suffix = QFileInfo(path).suffix();
        if (suffix != "jpg" && suffix != "txt") continue;
        if (suffix == "jpg" && QImage(path).size() != photo.size()) return fail("read the converted image");
        if (suffix == "txt") {
            QFile clean(path);
            if (!clean.open(QIODevice::ReadOnly) || clean.readAll().trimmed() != "entry")
                return fail("read the cleaned text");
        }
        if (!invokeQml(resultView, "choose", {path, true})) return fail("select a produced artifact");
        ++picked;
    }
    if (picked != 2 || !invokeQml(resultView, "openLibrary")) return fail("send only generated outputs to the library");
    view.setProperty("selectedId", id);
    if (!click(review) || !waitForVerification([&] { return intake->property("ready").toBool(); }) ||
        !click(confirm) || members().size() != 5) return fail("confirm artifact intake");
    for (int i : {3, 4}) {
        const auto item = members().value(i).toMap();
        if (item.value("kind") != "artifact" || item.value("taskId") != task.value("taskId"))
            return fail("preserve workflow task provenance");
    }
    auto *palette = root->findChild<QObject *>("commandPalette");
    if (!palette || !invokeQml(view, "close") ||
        !controller.setLibraryWorkflowLabel(id, relocatedPath, alias).isEmpty())
        return fail("prepare named workflow command");
    auto paletteView = engine.newQObject(palette);
    const auto findFavorite = [&](const QString &query) {
        if (!invokeQml(paletteView, "show", {query})) return false;
        const auto match = paletteView.property("matches").property(0);
        if (match.property("kind").toString() != "workflowFavorite" || match.property("libraryId").toString() != id ||
            match.property("path").toString() != relocatedPath || !invokeQml(paletteView, "activate")) return false;
        return view.property("selectedId").toString() == id && favoritesDialog->property("visible").toBool() &&
            favoritesDialog->property("highlightedPath").toString() == relocatedPath &&
            !preview->property("visible").toBool() && controller.jobs().size() == jobsBefore + 1;
    };
    if (!findFavorite(alias) || !invokeQml(view, "close") ||
        !findFavorite(QFileInfo(relocatedPath).completeBaseName()))
        return fail("open the exact library favorite by alias or basename without previewing or starting a task");
    auto *comparison = library->findChild<QObject *>("libraryComparison");
    if (!comparison || !controller.addLibraryMembers(other, {image}, {}, {}).isEmpty())
        return fail("prepare real library comparison");
    auto comparisonView = engine.newQObject(comparison);
    if (!invokeQml(engine.newQObject(favoritesDialog), "close") ||
        !invokeQml(comparisonView, "open") ||
        !invokeQml(comparisonView, "reviewReferences", {other}) ||
        comparisonView.property("comparisonResult").property("intersection").toInt() != 1 ||
        comparisonView.property("samples").property("length").toInt() != 5 ||
        !invokeQml(comparisonView, "close") || controller.jobs().size() != jobsBefore + 1)
        return fail("view intersection and differences without submitting work");
    if (!invokeQml(view, "close") || !controller.removeLibrary(id).isEmpty() || !controller.removeLibrary(other).isEmpty())
        return fail("finish the library workflow fixture");
    qInfo("Library workflow passed: command palette, summary, labels, relocation, actual outputs, artifact intake and reference comparison.");
    return true;
}

bool verifyLibrarySuite(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    if (!verifyScanLibrary(engine, root, controller)) {
        qWarning("Scan library import, search page or isolated retry failed.");
        return false;
    }
    if (!verifyLibraries(engine, root, controller)) return false;
    if (!verifyLibraryFileIntake(engine, root, controller)) return false;
    if (!verifySelectedLibraryInputs(engine, root, controller)) return false;
    if (!verifyLibraryWorkflow(engine, root, controller)) return false;
    if (!verifyLibraryReferenceRepair(engine, root, controller)) return false;
    if (!verifyLibraryBatchRelocation(engine, root, controller)) return false;
    if (!verifyLibrarySearch(engine, root, controller)) return false;
    if (!verifyLibraryFileSearch(engine, root, controller)) return false;
    if (!verifyLibraryOrigins(engine, root, controller)) return false;
    return true;
}
} // namespace SelfTest
