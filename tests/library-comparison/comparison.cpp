#include "librarycomparison.h"
#include "projectcatalog.h"
#include "taskstore.h"
#include <QCoreApplication>
#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QTemporaryDir>
#include <cstdio>

#define CHECK(expr) do { if (!(expr)) { std::fprintf(stderr, "%d: %s\n", __LINE__, #expr); return 1; } } while (false)

bool fixture(const QString &path, const QByteArray &text)
{
    QFile file(path);
    return file.open(QIODevice::WriteOnly | QIODevice::NewOnly) && file.write(text) == text.size();
}
QByteArray readFile(const QString &path)
{
    QFile file(path);
    return file.open(QIODevice::ReadOnly) ? file.readAll() : QByteArray{};
}

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    QTemporaryDir temp;
    CHECK(temp.isValid());
    ProjectCatalog catalog(temp.path());
    const auto a = catalog.createLibrary("first").value("id").toString();
    const auto b = catalog.createLibrary("second").value("id").toString();
    CHECK(!a.isEmpty() && !b.isEmpty());
    const auto file = temp.filePath("private-name.txt"), different = temp.filePath("other.txt");
    CHECK(fixture(file, "shared") && fixture(different, "different"));
    CHECK(catalog.addLibraryMembers(a, {file}, {}, {}).isEmpty());
    CHECK(catalog.addLibraryMembers(b, {file, different}, {}, {}).isEmpty());
    const auto asset = catalog.libraryView().value("libraries").toList()[0].toMap().value("members")
        .toList()[0].toMap().value("assetId").toString();
    CHECK(catalog.changeMemberTag(a, asset, "review", true).isEmpty());
    const auto saved = catalog.saveLibraryQuery(a, "only text", {{"source", "file"}, {"tag", "review"}},
                                                {{"extension", "txt"}, {"startDate", "2024-01-01"}});
    const auto queryId = saved.value("id").toString();
    CHECK(!queryId.isEmpty());
    const auto collection = catalog.savedLibraryQueryScope(a, queryId);
    CHECK(!collection.contains("error") && collection.value("paths").toStringList() == QStringList{file});
    CHECK(collection.value("fields").toMap().value("startDate").toString() == "2024-01-01");
    CHECK(catalog.savedLibraryQueryScope(b, queryId).contains("error"));
    CHECK(catalog.changeMemberTag(a, asset, "review", false).isEmpty());
    CHECK(catalog.savedLibraryQueryScope(a, queryId).value("paths").toStringList().isEmpty());
    CHECK(catalog.changeMemberTag(a, asset, "review", true).isEmpty());
    CHECK(catalog.savedLibraryQueryScope(a, queryId).value("paths").toStringList() == QStringList{file});
    const auto view = catalog.libraryView();
    const auto refs = LibraryComparison::compareReferences(view, a, b);
    CHECK(refs.value("intersection").toInt() == 1 && refs.value("rightOnlyCount").toInt() == 1 &&
          refs.value("leftOnlyCount").toInt() == 0 && refs.value("common").toList().size() == 1);
    CHECK(LibraryComparison::compareReferences(view, a, a).contains("error"));
    const auto old = temp.filePath("old.json"), now = temp.filePath("new.json");
    CHECK(LibraryComparison::exportConfiguration(view, old).isEmpty());
    CHECK(!LibraryComparison::exportConfiguration(view, old).isEmpty());
    const auto backup = readFile(old);
    CHECK(!backup.isEmpty() && !backup.contains(file.toUtf8()) && !backup.contains("private-name") &&
          !backup.contains(asset.toUtf8()) && backup.contains("only text") && backup.contains("review"));
    CHECK(catalog.removeLibrary(b).isEmpty());
    CHECK(catalog.createLibrary("new").value("error").toString().isEmpty());
    CHECK(catalog.changeMemberTag(a, asset, "new-tag", true).isEmpty());
    CHECK(LibraryComparison::exportConfiguration(catalog.libraryView(), now).isEmpty());
    const auto diff = LibraryComparison::compareConfigurations(old, now);
    CHECK(diff.value("added").toInt() == 1 && diff.value("missing").toInt() == 1 &&
          diff.value("conflicts").toInt() == 1 && diff.value("samples").toList().size() == 3);
    CHECK(LibraryComparison::compareConfigurations(old, old).value("same").toInt() == 2);
    CHECK(LibraryComparison::compareConfigurations(file, old).contains("error"));
    CHECK(readFile(old) == backup && readFile(file) == "shared");

    QString project;
    QVariantList projects;
    CHECK(catalog.save(project, "Trace", {file}, projects).isEmpty());
    CHECK(!project.isEmpty());
    auto task = [&](const QString &id, const QVariantList &outputs) {
        return QVariantMap{{"projectId", project}, {"taskId", id}, {"title", id},
                           {"state", QStringLiteral("完成")}, {"outputs", outputs}};
    };
    auto artifact = [](const QString &path) {
        const QFileInfo info(path);
        return QVariantMap{{"path", path}, {"bytes", info.size()}, {"modifiedMs", info.lastModified().toMSecsSinceEpoch()}};
    };
    const auto otherDirectory = temp.filePath("nested");
    CHECK(QDir().mkpath(otherDirectory));
    const auto lookalike = otherDirectory + "/other.txt";
    CHECK(fixture(lookalike, "different but same filename"));
    const auto producer = TaskStore::newId(), consumer = TaskStore::newId(), unrelated = TaskStore::newId();
    CHECK(catalog.record(task(producer, {artifact(different)}), QStringList{file}, projects).isEmpty());
    CHECK(catalog.record(task(consumer, {}), QStringList{different, different}, projects).isEmpty());
    CHECK(catalog.record(task(unrelated, {}), QStringList{lookalike}, projects).isEmpty());
    const auto output = catalog.taskTrace(project, producer, {}).value("outputs").toList().at(0).toMap();
    const auto downstream = output.value("consumers").toList();
    CHECK(downstream.size() == 1 && downstream[0].toMap().value("taskId").toString() == consumer);
    const auto source = catalog.taskTrace(project, consumer, {}).value("sources").toList().at(0).toMap();
    CHECK(source.value("producerTaskId").toString() == producer && source.value("assetId") == output.value("assetId"));
    return 0;
}
