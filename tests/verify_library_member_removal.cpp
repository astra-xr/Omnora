#include "projectcatalog.h"
#include <QCoreApplication>
#include <QDebug>
#include <QDir>
#include <QFile>
#include <QTemporaryDir>

#define VERIFY(condition) do { if (!(condition)) { qCritical() << __LINE__ << #condition; return 1; } } while (false)

static QVariantMap member(const ProjectCatalog &catalog, const QString &library, const QString &asset = {})
{
    for (const auto &value : catalog.libraryView().value("libraries").toList()) {
        const auto row = value.toMap();
        if (row.value("id").toString() != library) continue;
        for (const auto &file : row.value("members").toList())
            if (asset.isEmpty() || file.toMap().value("assetId").toString() == asset) return file.toMap();
    }
    return {};
}

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    QTemporaryDir files; VERIFY(files.isValid());
    const auto store = files.filePath("store");
    const auto oldPath = files.filePath(QStringLiteral("旧讲义.txt"));
    const auto newPath = files.filePath(QStringLiteral("新位置.txt"));
    const QByteArray original = QByteArray::fromHex("efbbbf") + QByteArray("source\r\n");
    QFile file(oldPath); VERIFY(file.open(QIODevice::WriteOnly | QIODevice::NewOnly));
    VERIFY(file.write(original) == original.size()); file.close();
    ProjectCatalog first(store), second(store);
    const auto a = first.createLibrary("A").value("id").toString();
    const auto b = second.createLibrary("B").value("id").toString();
    VERIFY(!a.isEmpty() && !b.isEmpty());
    VERIFY(first.addLibraryMembers(a, {oldPath}, {}, {}).isEmpty());
    VERIFY(first.addLibraryMembers(b, {oldPath}, {}, {}).isEmpty());
    const auto id = member(first,a).value("assetId").toString();
    VERIFY(!id.isEmpty());
    VERIFY(second.changeMemberTag(a,id,"one",true).isEmpty());
    VERIFY(second.changeMemberTag(b,id,"B-only",true).isEmpty());
    // Nothing was removed by opening the prompt; concurrent tag changes must not be lost.
    const auto displayed = member(first,a,id);
    const auto initial = first.libraryCatalogRevision(); VERIFY(!initial.isEmpty());
    VERIFY(second.changeMemberTag(a,id,"two",true).isEmpty());
    VERIFY(!first.removeReviewedLibraryMember(a,id,oldPath,displayed.value("tags").toStringList(),initial).isEmpty());
    const auto tags = member(first,a,id).value("tags").toStringList();
    VERIFY(tags == QStringList({"one","two"}));
    // A repair in another catalog instance may move this shared asset in both libraries.
    VERIFY(QFile::rename(oldPath,newPath)); QVariantList projects;
    VERIFY(second.relinkLibraryReference(b,id,oldPath,newPath,projects).isEmpty());
    VERIFY(!first.removeReviewedLibraryMember(a,id,oldPath,tags,first.libraryCatalogRevision()).isEmpty());
    VERIFY(member(first,a,id).value("path").toString() == newPath);
    VERIFY(!first.removeReviewedLibraryMember(a,id,{},tags,first.libraryCatalogRevision()).isEmpty());
    // Reference removal is still possible when the underlying file is offline.
    const auto offline = files.filePath("temporarily-unmounted.txt");
    VERIFY(QFile::rename(newPath,offline));
    VERIFY(first.removeReviewedLibraryMember(a,id,newPath,tags,first.libraryCatalogRevision()).isEmpty());
    VERIFY(member(second,a,id).isEmpty());
    VERIFY(!first.removeReviewedLibraryMember(a,id,newPath,tags,first.libraryCatalogRevision()).isEmpty());
    const auto unaffected = member(second,b,id);
    VERIFY(unaffected.value("path").toString() == newPath);
    VERIFY(unaffected.value("tags").toStringList() == QStringList{"B-only"});
    // Re-add the same path and restore the exact same tags. IDs are deterministic:
    // an old prompt must not be able to remove a newly-created reference.
    VERIFY(QFile::rename(offline,newPath));
    const auto stableId = member(second,b,id).value("assetId").toString();
    // Use an unrelocated file for this case: its deterministic path id remains identical on re-add.
    const auto abaLib = first.createLibrary("ABA").value("id").toString();
    VERIFY(!abaLib.isEmpty() && !stableId.isEmpty());
    VERIFY(first.addLibraryMembers(abaLib,{newPath},{},{}).isEmpty());
    const auto abaId = member(first,abaLib).value("assetId").toString();
    VERIFY(!abaId.isEmpty());
    const auto preDelete = first.libraryCatalogRevision();
    VERIFY(second.removeLibraryMember(abaLib,abaId).isEmpty());
    VERIFY(second.addLibraryMembers(abaLib,{newPath},{},{}).isEmpty());
    VERIFY(member(first,abaLib).value("assetId") == abaId);
    VERIFY(!first.removeReviewedLibraryMember(abaLib,abaId,newPath,{},preDelete).isEmpty());
    VERIFY(first.removeReviewedLibraryMember(abaLib,abaId,newPath,{},first.libraryCatalogRevision()).isEmpty());
    QFile originalFile(newPath); VERIFY(originalFile.open(QIODevice::ReadOnly));
    VERIFY(originalFile.readAll() == original);
    return 0;
}
