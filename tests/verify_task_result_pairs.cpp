#include "taskresultpairs.h"
#include "taskresultoutputs.h"
#include "outputpath.h"

#include <QCoreApplication>
#include <QDir>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QTemporaryDir>
#include <cstdio>
#include <filesystem>

#define CHECK(expr) do { if (!(expr)) { std::fprintf(stderr, "%d: %s\n", __LINE__, #expr); return 1; } } while (false)

namespace {
const QString oldId(32, u'a');
const QString newId(32, u'b');

QStringList formats()
{
    QFile file(":/viewer_formats.json");
    QStringList list;
    if (!file.open(QIODevice::ReadOnly)) return list;
    const auto registry = QJsonDocument::fromJson(file.readAll()).object();
    for (const auto &value : registry) {
        for (const auto &ext : value.toObject().value("extensions").toArray())
            list.append("*" + ext.toString());
        for (const auto &name : value.toObject().value("filenames").toArray())
            list.append(name.toString());
    }
    return list;
}

QVariantMap makeJob(const QString &id, const QDir &dir, const QVariantList &rows)
{
    return {{"taskId", id}, {"state", "完成"}, {"directory", dir.path()}, {"outputs", rows}};
}

QVariantMap row(const QString &path)
{
    return taskOutputRow(QFileInfo(path));
}

QVariantMap virtualRow(const QString &path)
{
    return {{"path", path}, {"bytes", 10LL}, {"modifiedMs", 10000LL}, {"folder", false}};
}

bool writeBytes(const QString &path, const QByteArray &bytes)
{
    QFile file(path);
    return file.open(QIODevice::WriteOnly | QIODevice::NewOnly) && file.write(bytes) == bytes.size();
}

QByteArray readBytes(const QString &path)
{
    QFile file(path);
    return file.open(QIODevice::ReadOnly) ? file.readAll() : QByteArray{};
}

QStringList relativeNames(const QVariantMap &view)
{
    QStringList names;
    for (const auto &pair : view.value("pairs").toList())
        names.append(pair.toMap().value("relativeName").toString());
    return names;
}
}

int main(int argc, char *argv[])
{
    QCoreApplication app(argc, argv);
    using TaskResultPairs::candidates;
    using TaskResultPairs::checkedPair;
    const auto filters = formats();
    CHECK(filters.size() >= 80 && filters.contains("Dockerfile"));
    QTemporaryDir temp;
    CHECK(temp.isValid());
    const QDir base(QFileInfo(temp.path()).canonicalFilePath());
    const QDir oldDir(base.filePath("older"));
    const QDir newDir(base.filePath("newer"));
    CHECK(base.mkpath("older/notes") && base.mkpath("newer/notes"));
    const QString relative = QStringLiteral("notes/复习🎨.TXT");
    const auto old = oldDir.filePath(relative), update = newDir.filePath(relative);
    const auto oldName = oldDir.filePath("Dockerfile"), newName = newDir.filePath("Dockerfile");
    const auto oldVideo = oldDir.filePath("video.mp4"), newVideo = newDir.filePath("video.mp4");
    CHECK(writeBytes(old, "old\n") && writeBytes(update, "new\n") &&
          writeBytes(oldName, "FROM scratch\n") && writeBytes(newName, "FROM scratch\n\n") &&
          writeBytes(oldVideo, "video fixture") && writeBytes(newVideo, "video fixture"));
    auto oldJob = makeJob(oldId, oldDir, {row(old), row(oldName), row(oldVideo)});
    auto newJob = makeJob(newId, newDir, {row(newVideo), row(newName), row(update)});
    const QVariantList jobs{newJob, oldJob};
    const auto view = candidates(jobs, oldId, newId, filters);
    CHECK(view.value("available").toBool() && view.value("total").toInt() == 2 && !view.value("truncated").toBool());
    CHECK(relativeNames(view) == (QStringList{"Dockerfile", relative}));
    const QVariantMap sameSize{{"relativeName", relative}, {"beforeBytes", 4LL}, {"afterBytes", 4LL}};
    CHECK(view.value("pairs").toList()[1].toMap() == sameSize);
    const auto serialized = QJsonDocument::fromVariant(view).toJson(QJsonDocument::Compact);
    CHECK(!serialized.contains(base.path().toUtf8()) && !serialized.contains("old\n"));
    CHECK(checkedPair(jobs, oldId, newId, relative, filters) == (QVariantList{old, update}));
    CHECK(checkedPair(jobs, newId, oldId, relative, filters) == (QVariantList{update, old}));
    CHECK(checkedPair(jobs, oldId, newId, "Dockerfile", filters) == (QVariantList{oldName, newName}));
    CHECK(checkedPair(jobs, oldId, newId, "video.mp4", filters).isEmpty());
    CHECK(checkedPair(jobs, oldId, newId, update, filters).isEmpty());
    CHECK(checkedPair(jobs, oldId, newId, "notes/./" + QFileInfo(old).fileName(), filters).isEmpty());
    CHECK(checkedPair(jobs, oldId, newId, relative.toLower(), filters).isEmpty());
    CHECK(readBytes(old) == "old\n" && readBytes(update) == "new\n");

    // No speculative filesystem check: even missing paths can be shown only
    // as historical candidates, and neither side is returned at open time.
    const auto missingOld = oldDir.filePath("missing.txt");
    const auto missingNew = newDir.filePath("missing.txt");
    const QVariantList missing{makeJob(oldId, oldDir, {virtualRow(missingOld)}),
                               makeJob(newId, newDir, {virtualRow(missingNew)})};
    CHECK(relativeNames(candidates(missing, oldId, newId, filters)) == QStringList{"missing.txt"});
    CHECK(checkedPair(missing, oldId, newId, "missing.txt", filters).isEmpty());
    CHECK(!QFileInfo::exists(missingOld) && !QFileInfo::exists(missingNew));

    auto legacy = virtualRow(missingOld);
    legacy.remove("modifiedMs");
    auto forged = oldJob;
    forged["outputs"] = QVariantList{legacy, virtualRow(base.filePath("older-other/missing.txt")),
                                    virtualRow(oldDir.filePath("notes/../missing.txt"))};
    CHECK(relativeNames(candidates({forged, missing[1]}, oldId, newId, filters)).isEmpty());
    forged = newJob;
    forged["state"] = "失败";
    CHECK(!candidates({oldJob, forged}, oldId, newId, filters).value("available").toBool());
    CHECK(!candidates({oldJob, newJob, oldJob}, oldId, newId, filters).value("available").toBool());
    CHECK(!candidates(jobs, oldId, oldId, filters).value("available").toBool());
    CHECK(!candidates({oldJob, makeJob(newId, oldDir, {row(old)})}, oldId, newId, filters)
          .value("available").toBool());

    auto collision = virtualRow(oldDir.filePath("DUP.TXT"));
    collision["folder"] = true;  // An ineligible duplicate must not nominate the other row.
    const auto composed = QStringLiteral("café.md");
    const auto decomposed = QStringLiteral("cafe\u0301.md");
    const QVariantList ambiguous{
        makeJob(oldId, oldDir, {virtualRow(oldDir.filePath("dup.txt")), collision,
            virtualRow(oldDir.filePath(composed)), virtualRow(oldDir.filePath(decomposed)), row(old), row(old)}),
        makeJob(newId, newDir, {virtualRow(newDir.filePath("dup.txt")),
            virtualRow(newDir.filePath(composed)), row(update)})};
    CHECK(relativeNames(candidates(ambiguous, oldId, newId, filters)).isEmpty());
    CHECK(checkedPair(ambiguous, oldId, newId, relative, filters).isEmpty());

    QFile edited(update);
    CHECK(edited.open(QIODevice::WriteOnly | QIODevice::Append) && edited.write("longer") == 6);
    edited.close();
    CHECK(candidates(jobs, oldId, newId, filters) == view); // still a snapshot
    CHECK(checkedPair(jobs, oldId, newId, relative, filters).isEmpty());
    CHECK(readBytes(old) == "old\n" && readBytes(update) == "new\nlonger");
    CHECK(edited.open(QIODevice::ReadWrite | QIODevice::Truncate) && edited.write("alt\n") == 4);
    const auto previous = QDateTime::fromMSecsSinceEpoch(row(old).value("modifiedMs").toLongLong());
    CHECK(edited.flush() && edited.setFileTime(previous.addSecs(60), QFileDevice::FileModificationTime));
    edited.close();
    CHECK(checkedPair(jobs, oldId, newId, relative, filters).isEmpty());

#ifndef Q_OS_WIN
    // A linked filesystem object cannot become one of two originals. A
    // symlink fails the R10 guard and a same-inode hard link fails equivalence.
    const auto oldAlias = oldDir.filePath("alias.txt"), newAlias = newDir.filePath("alias.txt");
    CHECK(writeBytes(oldAlias, "one original"));
    std::error_code error;
    std::filesystem::create_hard_link(QFile::encodeName(oldAlias).toStdString(),
                                      QFile::encodeName(newAlias).toStdString(), error);
    CHECK(!error);
    const auto oldAliasJob = makeJob(oldId, oldDir, {row(oldAlias)});
    const auto newAliasJob = makeJob(newId, newDir, {row(newAlias)});
    CHECK(TaskResultOutputs::readableDocuments(oldAliasJob, oldId, {oldAlias}, filters) == QVariantList{oldAlias});
    CHECK(TaskResultOutputs::readableDocuments(newAliasJob, newId, {newAlias}, filters) == QVariantList{newAlias});
    CHECK(checkedPair({oldAliasJob, newAliasJob}, oldId, newId, "alias.txt", filters).isEmpty());
    CHECK(QFile::remove(newAlias) && QFile::link(oldAlias, newAlias));
    CHECK(checkedPair({oldAliasJob, makeJob(newId, newDir, {row(newAlias)})}, oldId, newId,
                      "alias.txt", filters).isEmpty());
#endif

    QVariantList oldMany, newMany;
    for (int i = 0; i < TaskResultPairs::maximumPairs + 2; ++i) {
        const auto path = QStringLiteral("candidate-%1.md").arg(i, 3, 10, QLatin1Char('0'));
        oldMany.append(virtualRow(oldDir.filePath(path)));
        newMany.append(virtualRow(newDir.filePath(path)));
    }
    const auto hidden = QStringLiteral("candidate-129.md");
    const auto hiddenOld = oldDir.filePath(hidden), hiddenNew = newDir.filePath(hidden);
    CHECK(writeBytes(hiddenOld, "left") && writeBytes(hiddenNew, "right"));
    oldMany.back() = row(hiddenOld);
    newMany.back() = row(hiddenNew);
    const auto oldManyJob = makeJob(oldId, oldDir, oldMany);
    const auto newManyJob = makeJob(newId, newDir, newMany);
    const auto many = candidates({oldManyJob, newManyJob}, oldId, newId, filters);
    CHECK(many.value("total").toInt() == 130 && many.value("truncated").toBool());
    CHECK(relativeNames(many).size() == 128 && relativeNames(many).back() == "candidate-127.md");
    CHECK(TaskResultOutputs::readableDocuments(oldManyJob, oldId, {hiddenOld}, filters) == QVariantList{hiddenOld});
    CHECK(checkedPair({oldManyJob, newManyJob}, oldId, newId, hidden, filters).isEmpty());
    std::puts("Task result document pairs verified: same-size and exact basename, read-only snapshot, scope, links, listing limit, originals.");
    return 0;
}
