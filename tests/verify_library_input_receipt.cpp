#include "projectcatalog.h"
#include "libraryinputidentity.h"
#include <QCoreApplication>
#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QTemporaryDir>
#include <cstdio>

#define CHECK(expr) do { if (!(expr)) { std::fprintf(stderr, "%d: %s\n", __LINE__, #expr); return 1; } } while (false)

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    QTemporaryDir files, data;
    CHECK(files.isValid() && data.isValid());
    ProjectCatalog ui(data.path()), other(data.path());
    const auto path = files.filePath(QStringLiteral("同名.txt"));
    const auto sub = files.filePath(QStringLiteral("子目录"));
    CHECK(QDir().mkdir(sub));
    const auto second = QDir(sub).filePath(QStringLiteral("同名.txt"));
    const auto write = [](const QString &p, const QByteArray &bytes) {
        QFile f(p); return f.open(QIODevice::NewOnly | QIODevice::WriteOnly) && f.write(bytes) == bytes.size();
    };
    CHECK(write(path, "1234") && write(second, "book"));
    const auto id = ui.createLibrary("inputs").value("id").toString();
    CHECK(!id.isEmpty() && ui.addLibraryMembers(id, {path, sub, second}, {}, {}).isEmpty());
    const auto row = ui.libraryView().value("libraries").toList().first().toMap();
    const auto members = row.value("members").toList();
    const auto key = [&members](int i) { return members.at(i).toMap().value("assetId").toString(); };
    const auto a = key(0), b = key(1), c = key(2);
    const QStringList shown{a, b, c};
    const QVariantMap filter{{"source", ""}}, selection{{c, second}, {a, path}};
    const auto check = [&] { return ui.libraryInputReceipt(id, filter, shown, selection); };
    const auto first = check();
    CHECK(!first.contains("error") && first.value("paths").toStringList() == QStringList({path, second}));
    CHECK(first.value("inputStamps").toStringList().size() == 2 && !first.value("catalogStamp").toString().isEmpty());
    CHECK(first == check()); // A second read changes neither catalog nor files.
    const auto all = ui.libraryInputReceipt(id, filter, shown, {{a, path}, {b, sub}, {c, second}});
    CHECK(all.value("paths").toStringList() == QStringList({path, sub, second}));
    CHECK(ui.libraryInputReceipt(id, filter, {c,a,b}, selection).contains("error"));
    CHECK(ui.libraryInputReceipt(id, filter, {a,b,b}, selection).contains("error"));
    CHECK(ui.libraryInputReceipt(id, filter, shown, {{a, second}}).contains("error"));
    CHECK(ui.libraryInputReceipt(id, filter, shown, {{a, path}, {"not-shown", second}}).contains("error"));
    CHECK(ui.libraryInputReceipt(id, {{"source","other"}}, shown, selection).contains("error"));
    CHECK(!LibraryInputIdentity::localPath("relative.txt") && !LibraryInputIdentity::localPath(":/resource.txt") &&
          !LibraryInputIdentity::localPath("//example.invalid/remote"));

    // A same-length replacement with the old advertised mtime is a different
    // file even on filesystems with coarse ctimes. Hold the original elsewhere.
    const auto originalTime = QFileInfo(path).lastModified();
    CHECK(QFile::rename(path, path + ".original") && write(path, "5678"));
    {
        QFile f(path);
        CHECK(f.open(QIODevice::ReadWrite) && f.setFileTime(originalTime, QFileDevice::FileModificationTime));
    }
    CHECK(QFileInfo(path).size() == 4 && QFileInfo(path).lastModified() == originalTime);
    const auto changed = check();
    CHECK(changed.value("paths") == first.value("paths") && changed.value("catalogStamp") == first.value("catalogStamp") &&
          changed.value("inputStamps") != first.value("inputStamps"));
    CHECK(QFile::remove(path) && !check().contains("paths"));
    CHECK(QFile::rename(path + ".original", path));

    const QVariantMap tags{{"source", ""}, {"tag","picked"}};
    CHECK(other.changeMemberTag(id, c, "picked", true).isEmpty());
    CHECK(ui.libraryInputReceipt(id, tags, {c}, {{c,second}}).value("paths").toStringList() == QStringList{second});
    CHECK(other.changeMemberTag(id, c, "picked", false).isEmpty());
    CHECK(ui.libraryInputReceipt(id, tags, {c}, {{c,second}}).contains("error"));

    // Deterministic direct-file asset IDs can reappear after remove/re-add.
    // Refuse the old generation even if the order, IDs, files/bytes all match.
    const auto beforeReadd = check();
    CHECK(other.removeLibraryMember(id, c).isEmpty() && check().contains("error"));
    CHECK(other.addLibraryMembers(id, {second}, {}, {}).isEmpty());
    const auto afterReadd = check();
    CHECK(beforeReadd.value("paths") == afterReadd.value("paths") &&
          beforeReadd.value("inputStamps") == afterReadd.value("inputStamps") &&
          beforeReadd.value("catalogStamp") != afterReadd.value("catalogStamp"));
    // Distinct references to the same path each participate in revalidation,
    // but only one queue input is proposed.
    const QVariantMap output{{"path", path}, {"bytes", 4},
                             {"modifiedMs", QFileInfo(path).lastModified().toMSecsSinceEpoch()}};
    const QVariantMap task{{"taskId","producer"}, {"state",QStringLiteral("完成")}, {"directory",files.path()},
                           {"outputs",QVariantList{output}}};
    CHECK(other.addLibraryTaskResults(id, {path}, task).isEmpty());
    const auto full = ui.libraryView().value("libraries").toList().first().toMap().value("members").toList();
    CHECK(full.size() == 4);
    const auto artifact = full.at(3).toMap().value("assetId").toString();
    const auto dual = [&] { return ui.libraryInputReceipt(id, filter, {a,b,c,artifact}, {{a,path},{artifact,path}}); };
    const auto dualSnapshot = dual();
    CHECK(dualSnapshot.value("paths").toStringList() == QStringList{path} &&
          dualSnapshot.value("inputStamps").toStringList().size() == 2);
    {
        QFile f(path);
        CHECK(f.open(QIODevice::Append) && f.write("!") == 1);
    }
    CHECK(dual().contains("error") && !dual().contains("paths"));

    // No recursive scan/content hash: modifying bytes in an existing child
    // does not change the observed identity of its parent directory.
    const auto folderStamp = LibraryInputIdentity::observe(sub);
    {
        QFile f(second);
        CHECK(f.open(QIODevice::Append) && f.write("+") == 1);
    }
    CHECK(!folderStamp.isEmpty() && LibraryInputIdentity::observe(sub) == folderStamp);
    return 0;
}
