#include "folderintakeservice.h"

#include <QCoreApplication>
#include <QDebug>
#include <QDir>
#include <QEventLoop>
#include <QFile>
#include <QTemporaryDir>
#include <QTimer>
#include <functional>
#ifndef Q_OS_WIN
#include <sys/stat.h>
#include <unistd.h>
#endif

namespace {
bool write(const QString &path, const QByteArray &bytes = {})
{
    QFile file(path);
    return file.open(QIODevice::WriteOnly | QIODevice::NewOnly) && file.write(bytes) == bytes.size();
}

QVariantMap awaitResult(FolderIntakeService &service, const QString &id,
                        const std::function<void()> &start, QStringList *seen = nullptr)
{
    QEventLoop loop;
    QVariantMap result;
    QObject::connect(&service, &FolderIntakeService::finished, &loop,
                     [&](const QString &rid, const QVariantMap &row) {
        if (seen) seen->append(rid);
        if (rid == id) { result = row; loop.quit(); }
    });
    QTimer::singleShot(15000, &loop, &QEventLoop::quit);
    start(); loop.exec();
    return result;
}

bool rejected(const QVariantMap &r)
{
    return r.contains("ok") && !r.value("ok").toBool() &&
        !r.value("error").toString().isEmpty() && r.value("files").toStringList().isEmpty();
}

#define CHECK(condition) do { if (!(condition)) { qCritical() << "line" << __LINE__ << #condition; return 1; } } while (false)
int verify()
{
    QTemporaryDir temp;
    CHECK(temp.isValid());
    QDir dir(temp.path());
    CHECK(dir.mkpath("input/Z"));
    CHECK(dir.mkpath("input/.private"));
    CHECK(dir.mkpath("empty"));
    const auto input = dir.filePath("input");
    const QString unicode = QStringLiteral("讲义 空格-😀.txt");
    const QByteArray original("A\r\nB\0END", 8);
    CHECK(write(input + "/" + unicode, original));
    CHECK(write(input + "/Z/" + unicode, original));
    CHECK(write(input + "/.hidden.md"));
    CHECK(write(input + "/.private/never-listed.txt"));
#ifndef Q_OS_WIN
    CHECK(::symlink(QFile::encodeName(dir.filePath("empty")).constData(),
                    QFile::encodeName(input + "/alias").constData()) == 0);
    CHECK(::mkfifo(QFile::encodeName(input + "/pipe").constData(), 0600) == 0);
#endif

    FolderIntakeService service;
    const auto scan = [&](const QString &path, bool recursive = false) {
        return awaitResult(service, "current", [&]{ service.scan(path, recursive, "current"); });
    };
    auto r = scan(input + "/");
    CHECK(r["ok"].toBool() && r["files"].toStringList() == QStringList{unicode});
    CHECK(r["skippedHidden"].toInt() == 2 && r["skippedFolders"].toInt() == 1);
#ifndef Q_OS_WIN
    CHECK(r["skippedLinks"].toInt() == 1 && r["skippedOther"].toInt() == 1);
    CHECK(rejected(scan(input + "/alias", true)));
#endif
    r = scan(input, true);
    const QStringList expected{"Z/" + unicode, unicode};
    CHECK(r["ok"].toBool() && r["files"].toStringList() == expected);
    CHECK(r["skippedHidden"].toInt() == 2 && r["skippedFolders"].toInt() == 0);
    QFile originalFile(input + "/" + unicode);
    CHECK(originalFile.open(QIODevice::ReadOnly) && originalFile.readAll() == original);
    originalFile.close();
    CHECK(rejected(scan(input + "/not-here")));
    CHECK(rejected(scan(input + "/" + unicode)));
    CHECK(rejected(scan("relative/path")));
    CHECK(rejected(scan("//")));
    r = scan(dir.filePath("empty"), true);
    CHECK(r["ok"].toBool() && r["files"].toStringList().isEmpty());
    CHECK(write(input + "/new"));
    CHECK(scan(input)["files"].toStringList().size() == 2);

#ifndef Q_OS_WIN
    // chmod is not a meaningful negative test when invoked as root.
    if (::geteuid() != 0) {
        CHECK(dir.mkdir("input/locked"));
        CHECK(::chmod(QFile::encodeName(input + "/locked").constData(), 0000) == 0);
        auto refused = scan(input, true);
        CHECK(::chmod(QFile::encodeName(input + "/locked").constData(), 0700) == 0);
        CHECK(rejected(refused));
        const auto encoded = QFile::encodeName(input + "/" + unicode);
        CHECK(::chmod(encoded.constData(), 0000) == 0);
        refused = scan(input);
        CHECK(::chmod(encoded.constData(), 0600) == 0);
        CHECK(rejected(refused));
    }
#endif
    CHECK(dir.mkdir("deep"));
    QString nested = "deep";
    for (int i = 0; i < 32; ++i) nested += "/d";
    CHECK(dir.mkpath(nested)); CHECK(write(dir.filePath(nested + "/ok")));
    CHECK(scan(dir.filePath("deep"), true)["ok"].toBool());
    CHECK(dir.mkdir(nested + "/d"));
    CHECK(rejected(scan(dir.filePath("deep"), true)));

    CHECK(dir.mkdir("many"));
    for (int i = 0; i < 4096; ++i)
        CHECK(write(dir.filePath("many/" + QString::number(i))));
    r = scan(dir.filePath("many"));
    CHECK(r["ok"].toBool() && r["files"].toStringList().size() == 4096);
    CHECK(write(dir.filePath("many/one-more")));
    CHECK(rejected(scan(dir.filePath("many"))));
    CHECK(dir.remove("many/one-more"));
    // Count even skipped entries: the bound is on traversal, not just output.
    for (int i = 4096; i < 16384; ++i)
        CHECK(write(dir.filePath("many/." + QString::number(i))));
    r = scan(dir.filePath("many"));
    CHECK(r["ok"].toBool() && r["files"].toStringList().size() == 4096 &&
          r["skippedHidden"].toInt() == 16384 - 4096);
    CHECK(write(dir.filePath("many/.one-more")));
    CHECK(rejected(scan(dir.filePath("many"))));

#ifndef Q_OS_WIN
    // Bound result memory separately from count (paths above MAX_PATH are
    // exercised here without assuming a Windows host's long-path policy).
    const QString component(200, u'p');
    QString prefix = QStringLiteral("long/") + component + u'/' + component + u'/' + component;
    CHECK(dir.mkpath(prefix));
    for (int i = 0; i < 3450; ++i)
        CHECK(write(dir.filePath(prefix + "/hello-" + QString::number(i))));
    CHECK(rejected(scan(dir.filePath("long"), true)));
#endif

    // Multiple requests arrive before the event loop can deliver the first
    // result. The last replaces pending work even if an id is reused.
    QStringList seen;
    r = awaitResult(service, "last", [&] {
        service.scan(dir.filePath("many"), true, "last");
        service.scan(input, true, "unused");
        service.cancel();
        service.scan(dir.filePath("empty"), false, "last");
    }, &seen);
    CHECK(seen == QStringList{"last"} && r["ok"].toBool() && r["files"].toStringList().isEmpty());
    {
        FolderIntakeService next;
        bool received = false;
        QEventLoop wait;
        QObject::connect(&next, &FolderIntakeService::finished, &wait,
                         [&] { received = true; wait.quit(); });
        next.scan(input, true, "cancel");
        next.cancel();
        QTimer::singleShot(100, &wait, &QEventLoop::quit); wait.exec();
        CHECK(!received);
    }
    {
        FolderIntakeService abandoned;
        abandoned.scan(dir.filePath("many"), true, "abandoned");
    }
    CHECK(scan(dir.filePath("empty"))["ok"].toBool());
    qInfo("Folder intake: real listings, order, limits, cancel and replacement passed.");
    return 0;
}
}

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    return verify();
}
