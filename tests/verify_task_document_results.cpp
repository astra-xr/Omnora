#include "taskresultoutputs.h"
#include <QCoreApplication>
#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QTemporaryDir>
#include <QUrl>
#include <cstdio>

#ifdef Q_OS_UNIX
#include <sys/stat.h>
#endif

#define CHECK(expr) do { if (!(expr)) { std::fprintf(stderr, "%d: %s\n", __LINE__, #expr); return 1; } } while (false)

static bool writeBytes(const QString &path, const QByteArray &bytes)
{
    QFile file(path);
    return file.open(QIODevice::WriteOnly | QIODevice::NewOnly) && file.write(bytes) == bytes.size();
}

static QByteArray readBytes(const QString &path)
{
    QFile file(path);
    return file.open(QIODevice::ReadOnly) ? file.readAll() : QByteArray();
}

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    using TaskResultOutputs::isDocumentName;
    using TaskResultOutputs::readableDocuments;

    // Test the exact shipped registry resource, not a parallel suffix list.
    QFile resource(":/viewer_formats.json");
    CHECK(resource.open(QIODevice::ReadOnly));
    const auto registry = QJsonDocument::fromJson(resource.readAll()).object();
    QStringList formatFilters;
    qsizetype extensionCount = 0, basenameCount = 0;
    for (const auto &value : registry) {
        const auto group = value.toObject();
        for (const auto &suffix : group.value("extensions").toArray()) {
            formatFilters.append("*" + suffix.toString());
            ++extensionCount;
        }
        for (const auto &name : group.value("filenames").toArray()) {
            formatFilters.append(name.toString());
            ++basenameCount;
        }
    }
    CHECK(extensionCount >= 80 && basenameCount >= 4);
    for (const auto &pattern : formatFilters)
        CHECK(isDocumentName(pattern.startsWith("*.") ? QStringLiteral("预览🎨") + pattern.mid(1).toUpper()
                                                       : pattern.toUpper(), formatFilters));
    CHECK(isDocumentName(".draft.txt", formatFilters));
    CHECK(isDocumentName("fixture.TAR.MD", {"*.tar.md"}));
    CHECK(!isDocumentName("fixture.OTHER.md", {"*.tar.md"}));
    CHECK(!isDocumentName("x.mp4", {"*", "?.mp4", "*.[m]p4"}));
    CHECK(!isDocumentName(".txt", formatFilters));
    CHECK(!isDocumentName("shown.PDF.exe", formatFilters));
    CHECK(!isDocumentName("old.doc", formatFilters));
    CHECK(!isDocumentName("elsewhere/Makefile", formatFilters));
    CHECK(!isDocumentName("elsewhere\\Makefile", formatFilters));
    CHECK(!isDocumentName("x.csv", {}));

    QTemporaryDir temp;
    CHECK(temp.isValid());
    const QDir anchor(QFileInfo(temp.path()).canonicalFilePath());
    const auto directory = anchor.filePath("outputs");
    const auto subdirectory = QDir(directory).filePath("nested");
    QDir fs;
    CHECK(fs.mkpath(subdirectory));
    const QDir scope(directory);
    const auto text = QDir(subdirectory).filePath(QStringLiteral("结论🎨.TXT"));
    const auto makefile = scope.filePath("Makefile");
    const auto json = scope.filePath("project.json");
    const auto disallowed = scope.filePath("video.mp4");
    const auto markedFolder = scope.filePath("folder.md");
    const auto unrecorded = scope.filePath("unrecorded.md");
    const auto outside = anchor.filePath("outputs-other/outside.md");
    CHECK(fs.mkdir(markedFolder) && fs.mkpath(QFileInfo(outside).absolutePath()));
    CHECK(writeBytes(text, "original") && writeBytes(makefile, "all:\n") &&
          writeBytes(json, "{\"test\":true}\n") && writeBytes(disallowed, "non-document") &&
          writeBytes(unrecorded, "# not an output") && writeBytes(outside, "outside"));

    const QString taskId(32, 'a');
    auto job = TaskResultOutputs::validate(anchor.path(),
        {{"directory", directory}, {"files", QJsonArray{text, makefile, json, disallowed, markedFolder}}});
    CHECK(job.size() > 1);
    job["taskId"] = taskId;
    // Use SQLite-style deserialized metadata as well as the in-memory rows.
    job = QJsonDocument::fromJson(QJsonDocument(QJsonObject::fromVariantMap(job)).toJson()).object().toVariantMap();
    const auto open = [&](const QVariantList &paths) { return readableDocuments(job, taskId, paths, formatFilters); };
    CHECK(open({json, makefile, text}) == (QVariantList{text, makefile, json}));
    CHECK(open({text}) == (QVariantList{text}));
    CHECK(open({makefile}) == (QVariantList{makefile}));
    CHECK(open({}).isEmpty() && open({text, text}).isEmpty());
    CHECK(open({text, disallowed}).isEmpty() && open({text, markedFolder}).isEmpty());
    CHECK(open({unrecorded}).isEmpty() && open({text, outside}).isEmpty());
    CHECK(open({QUrl::fromLocalFile(text)}).isEmpty());
    CHECK(open({QVariant(42)}).isEmpty() && open({QString()}).isEmpty());
    CHECK(readableDocuments(job, QString(32, 'b'), {text}, formatFilters).isEmpty());
    CHECK(readableDocuments(job, {}, {text}, formatFilters).isEmpty());
    auto failed = job;
    failed["state"] = QStringLiteral("失败");
    CHECK(readableDocuments(failed, taskId, {text}, formatFilters).isEmpty());
    const auto unit = scope.filePath("0001");
    CHECK(fs.mkdir(unit));
    const auto goodFile = QDir(unit).filePath("good.md");
    CHECK(writeBytes(goodFile, "good"));
    const QJsonObject bad{{"index", 1}, {"name", "bad.md"}, {"message", "无效输入"}, {"code", "invalid_argument"}};
    const QJsonObject summary{{"total", 2},{"succeeded",1},{"failed",1},{"failures",QJsonArray{bad}}};
    auto partial = TaskResultOutputs::validate(anchor.path(),
              {{"directory",directory},{"files",QJsonArray{goodFile}},{"batch",summary}});
    partial.insert("taskId",taskId);
    CHECK(partial.value("state") == QStringLiteral("部分成功"));
    CHECK(readableDocuments(partial,taskId,{goodFile},formatFilters) == QVariantList{goodFile});
    partial.remove("batch");
    CHECK(readableDocuments(partial,taskId,{goodFile},formatFilters).isEmpty());
    partial.insert("batch",summary.toVariantMap()); partial["inputCount"]=3;
    CHECK(readableDocuments(partial,taskId,{goodFile},formatFilters).isEmpty());
    auto rows = job.value("outputs").toList();
    auto withRows = [&](const QVariantList &outputs) {
        auto copy = job;
        copy["outputs"] = outputs;
        return copy;
    };
    auto repeated = rows;
    repeated.append(rows.first());
    CHECK(readableDocuments(withRows(repeated), taskId, {text, json}, formatFilters).isEmpty());
    // A bad row outside the selected scope cannot poison unrelated output rows.
    CHECK(readableDocuments(withRows(repeated), taskId, {json}, formatFilters) == (QVariantList{json}));

    // A path string alone is not authorization, even from a malformed record.
    const auto forgedRow = rows.first().toMap();
    for (const auto &path : QStringList{outside, directory + "/./project.json", subdirectory + "/../project.json",
             "project.json", "file:///any/project.json", "//network.invalid/share/result.md",
             "\\\\network.invalid\\share\\result.md", "//?/C:/output/result.md", ":/project.json",
             directory + "/nul" + QChar{} + ".txt"}) {
        auto row = forgedRow;
        row["path"] = path;
        CHECK(readableDocuments(withRows({row}), taskId, {path}, formatFilters).isEmpty());
    }
    auto remote = job;
    remote["directory"] = "//network.invalid/share";
    CHECK(readableDocuments(remote, taskId, {text}, formatFilters).isEmpty());
    for (const auto *field : {"bytes", "modifiedMs"}) {
        auto noSnapshot = rows.first().toMap();
        noSnapshot.remove(field);
        const auto older = withRows({noSnapshot});
        CHECK(readableDocuments(older, taskId, {text}, formatFilters).isEmpty());
        // The new strict shortcut does not take away established open/reuse routes.
        CHECK(TaskResultOutputs::checkedPaths(older, {text}) == (QVariantList{text}));
        noSnapshot[field] = 1.7;
        CHECK(readableDocuments(withRows({noSnapshot}), taskId, {text}, formatFilters).isEmpty());
    }

    const auto before = QFileInfo(text).lastModified();
    CHECK(open({text, makefile}).size() == 2);
    CHECK(readBytes(text) == "original" && readBytes(json) == "{\"test\":true}\n" &&
          QFileInfo(text).lastModified() == before);
    QFile change(text);
    CHECK(change.open(QIODevice::ReadWrite));
    CHECK(change.setFileTime(before.addSecs(-180), QFileDevice::FileModificationTime));
    change.close();
    CHECK(open({text, makefile}).isEmpty());
    CHECK(open({makefile}) == (QVariantList{makefile}));
    CHECK(TaskResultOutputs::checkedPaths(job, {text}, TaskResultOutputs::Use::Open) == (QVariantList{text}));
    CHECK(change.open(QIODevice::ReadWrite) && change.write("longer file") == 11);
    CHECK(change.setFileTime(before, QFileDevice::FileModificationTime));
    change.close();
    CHECK(open({text}).isEmpty());

    const auto beforeMove = open({makefile, json});
    const auto moved = json + ".moved";
    CHECK(beforeMove == (QVariantList{makefile, json}));
    CHECK(QFile::rename(json, moved) && open({makefile, json}).isEmpty());
    CHECK(fs.mkdir(json) && open({makefile, json}).isEmpty());
    CHECK(fs.rmdir(json));
#ifdef Q_OS_UNIX
    CHECK(QFile::link(moved, json));
    CHECK(open({makefile, json}).isEmpty() && QFile::remove(json));
    CHECK(::mkfifo(QFile::encodeName(json).constData(), 0600) == 0);
    CHECK(open({makefile, json}).isEmpty() && QFile::remove(json));
    const auto ancestor = anchor.filePath("ancestor");
    CHECK(QFile::link(anchor.path(), ancestor));
    auto staleDir = job;
    staleDir["directory"] = QDir(ancestor).filePath("outputs");
    auto fake = rows.value(1).toMap();
    const auto throughAncestor = QDir(staleDir.value("directory").toString()).filePath("Makefile");
    fake["path"] = throughAncestor;
    staleDir["outputs"] = QVariantList{fake};
    CHECK(readableDocuments(staleDir, taskId, {throughAncestor}, formatFilters).isEmpty());
    CHECK(QFile::remove(ancestor));
    const auto nestedLink = scope.filePath("alias");
    CHECK(QFile::link(subdirectory, nestedLink));
    const auto nestedDocument = QDir(nestedLink).filePath(QFileInfo(text).fileName());
    auto linkRow = rows.first().toMap();
    linkRow["path"] = nestedDocument;
    linkRow["modifiedMs"] = QFileInfo(text).lastModified().toMSecsSinceEpoch();
    linkRow["bytes"] = QFileInfo(text).size();
    CHECK(readableDocuments(withRows({linkRow}), taskId, {nestedDocument}, formatFilters).isEmpty());
    CHECK(QFile::remove(nestedLink));
#endif
    CHECK(QFile::rename(moved, json));
    CHECK(open({json, makefile}) == beforeMove);

    QJsonArray many;
    QVariantList selection;
    for (int i = 0; i < 33; ++i) {
        const auto path = scope.filePath(QStringLiteral("part-%1.md").arg(i));
        CHECK(writeBytes(path, "sample"));
        many.append(path);
        selection.prepend(path);
    }
    auto large = TaskResultOutputs::validate(anchor.path(), {{"directory", directory}, {"files", many}});
    large["taskId"] = taskId;
    CHECK(readableDocuments(large, taskId, selection, formatFilters).isEmpty());
    selection.removeFirst(); // Only the 33rd output was removed from the request.
    auto accepted = readableDocuments(large, taskId, selection, formatFilters);
    CHECK(accepted.size() == 32);
    for (qsizetype i = 0; i < accepted.size(); ++i)
        CHECK(accepted.at(i).toString() == many.at(i).toString());
    CHECK(readBytes(accepted.first().toString()) == "sample");
    std::printf("Checked task-document handoff passed; %lld extensions, %lld exact names, 32-file bound.\n",
                static_cast<long long>(extensionCount), static_cast<long long>(basenameCount));
}
