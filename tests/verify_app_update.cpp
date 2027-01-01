#include "appupdate.h"

#include <QCoreApplication>
#include <QCryptographicHash>
#include <QDateTime>
#include <QDir>
#include <QElapsedTimer>
#include <QFile>
#include <QJsonDocument>
#include <QProcessEnvironment>
#include <QSettings>
#include <QStandardPaths>
#include <QTemporaryDir>
#include <QThread>

namespace {
constexpr auto fileName = "Omnora-" TEST_OMNORA_NEWER "-Windows-x64-Full-Setup.exe";
constexpr auto official = "https://github.com/astra-xr/Omnora/releases/download/v" TEST_OMNORA_NEWER "/Omnora-" TEST_OMNORA_NEWER "-Windows-x64-Full-Setup.exe";

int respond(const QString &mode)
{
    const auto fixture = qEnvironmentVariable("OMNORA_UPDATE_TEST_RESPONSE");
    QFile sysout;
    sysout.open(stdout, QIODevice::WriteOnly);
    auto emitReply = [&](const QJsonObject &reply) {
        sysout.write(QJsonDocument(reply).toJson(QJsonDocument::Compact) + '\n');
        sysout.flush();
    };
    if (mode == "formabox.update_check") {
        if (fixture == "older") {
            emitReply({{"status", "current"}, {"version", "3.0.6"}});
        } else if (fixture == "network") {
            emitReply({{"status", "error"}, {"message", "offline"}, {"notes", "unexpected"}});
        } else if (fixture == "manual") {
            emitReply({{"status", "manual"}, {"version", TEST_OMNORA_NEWER}, {"notes_truncated", true},
                       {"notes", QStringLiteral("新版\u202e\n<img>\u2066")}, {"published_at", "2024-12-31T23:45:06Z"}});
        } else {
            const auto digest = fixture.startsWith("reuse")
                ? QString::fromLatin1(QCryptographicHash::hash("testfile", QCryptographicHash::Sha256).toHex())
                : QString(64, 'a');
            QJsonObject asset{{"version", TEST_OMNORA_NEWER}, {"name", fileName},
                              {"size", 8}, {"sha256", digest},
                              {"url", fixture == "wrongHost" ? "https://invalid.test/untrusted.exe" : official}};
            if (fixture.startsWith("signed")) {
                // Simulated trusted-worker response tests desktop policy only.
                // Real test-key verification lives in test_update_signature.py.
                const auto now = QDateTime::currentSecsSinceEpoch();
                asset.insert("proof", QJsonObject{{"issued", now - (fixture == "signedReplay" ? 7200 : 60)},
                                                   {"expires", now + 3600}, {"signature", QString(128, 'a')}});
                if (fixture == "signedChanged") asset.insert("sha256", QString(64, 'b'));
            }
            emitReply({{"status", "update"}, {"version", TEST_OMNORA_NEWER},
                {"notes", fixture == "oversize" ? QString(4097, 'a') : QStringLiteral("可用说明")},
                {"notes_truncated", fixture == "oversize"}, {"published_at", "2024-02-30T25:00:00Z"},
                {"asset", asset}});
        }
        return 0;
    }
    if (mode != "formabox.update_download") return 1;
    QFile sysin;
    sysin.open(stdin, QIODevice::ReadOnly);
    const auto request = QJsonDocument::fromJson(sysin.readLine()).object();
    const QDir staging(request.value("output").toString());
    if (fixture == "reuse") {
        // Run the production JSONL downloader, substituting only the network
        // transport. Neither an installer nor a live URL is ever opened.
        auto python = qEnvironmentVariable("FORMABOX_PYTHON");
        if (python.isEmpty()) python = QStandardPaths::findExecutable("python");
        if (python.isEmpty()) python = QStandardPaths::findExecutable("python3");
        QProcess worker;
        worker.setWorkingDirectory(QFileInfo(QString::fromUtf8(__FILE__)).dir().absoluteFilePath("../worker"));
        worker.start(python, {"-B", "-c", R"(
from email.message import Message
from io import BytesIO
from formabox.update_download import main
def fixture(url, timeout):
    stream = BytesIO(b'testfile')
    stream.status = 200
    stream.headers = Message()
    return stream
raise SystemExit(main(transport=fixture))
)"});
        if (!worker.waitForStarted(3000)) return 1;
        worker.write(QJsonDocument(request).toJson(QJsonDocument::Compact) + '\n');
        worker.closeWriteChannel();
        if (!worker.waitForFinished(4000) || worker.exitStatus() != QProcess::NormalExit) return 1;
        sysout.write(worker.readAllStandardOutput());
        sysout.flush();
        return worker.exitCode();
    }
    if (fixture.startsWith("reuse")) {
        const auto hint = request.value("cache_id").toString();
        if (fixture == "reuseAfterProgress")
            emitReply({{"event", "progress"}, {"received", 4}, {"total", 8}});
        const auto name = fixture == "reuseWrongPath" ? QString("update-Bad123") : hint;
        const auto expected = QFileInfo(staging.path()).dir().filePath(name + "/" + fileName);
        emitReply({{"event", "result"}, {"path", expected}, {"reused", true}});
        return 0;
    }
    if (fixture == "cancel") {
        QFile partial(staging.filePath("incomplete.part"));
        if (!partial.open(QIODevice::WriteOnly)) return 1;
        partial.write("partial");
        partial.close();
        const auto marker = request.value("cancel").toString();
        for (int i = 0; i < 300 && !QFile::exists(marker); ++i) QThread::msleep(10);
        if (!QFile::exists(marker)) return 1;
        emitReply({{"event", "cancelled"}, {"message", "cancelled"}});
        return 2;
    }
    QFile payload(staging.filePath(fileName));
    if (!payload.open(QIODevice::WriteOnly | QIODevice::NewOnly) || payload.write("testfile") != 8)
        return 1;
    payload.close();
    emitReply({{"event", "progress"}, {"received", 4}, {"total", 8}});
    if (fixture == "regress") emitReply({{"event", "progress"}, {"received", 3}, {"total", 8}});
    if (fixture == "fraction") emitReply({{"event", "progress"}, {"received", 6.75}, {"total", 8}});
    if (fixture == "wrongSize") emitReply({{"event", "progress"}, {"received", 6}, {"total", 9}});
    emitReply({{"event", "progress"}, {"received", 8}, {"total", 8}});
    emitReply({{"event", "result"}, {"path", payload.fileName()}});
    return 0;
}

bool waitFor(const std::function<bool()> &done)
{
    QElapsedTimer time;
    time.start();
    while (time.elapsed() < 6000) {
        QCoreApplication::processEvents();
        if (done()) return true;
        QThread::msleep(5);
    }
    return false;
}
}

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    app.setApplicationVersion(TEST_OMNORA_CURRENT);
    const auto args = app.arguments();
    if (args.size() > 3 && args[1] == "-B" && args[2] == "-m") return respond(args[3]);
    QTemporaryDir root;
    if (!root.isValid()) return 1;
    app.setOrganizationName("UpdateTest");
    app.setApplicationName("UpdateTest");
    QSettings::setDefaultFormat(QSettings::IniFormat);
    QSettings::setPath(QSettings::IniFormat, QSettings::UserScope, root.path());
    const auto lastCheckKey = QStringLiteral("updates/lastSuccessfulCheckUtc");
    const auto cacheKey = QStringLiteral("updates/lastVerifiedFolder");
    auto make = [&](const QString &fixture, bool mayDownload) {
        return std::make_unique<AppUpdate>(true, [fixture](QProcess &p) {
            auto env = QProcessEnvironment::systemEnvironment();
            env.insert("OMNORA_UPDATE_TEST_RESPONSE", fixture);
            p.setProcessEnvironment(env);
            p.setProgram(QCoreApplication::applicationFilePath());
        }, mayDownload, root.filePath(fixture.startsWith("reuse") ? "reuse" : fixture));
    };
#define REQUIRE(expr) do { if (!(expr)) { qCritical("Update check failed at line %d", __LINE__); return 1; } } while (false)
    QSettings().setValue(lastCheckKey, "not-a-time");
    REQUIRE(make("idle", true)->lastCheckedAt().isEmpty());
    QSettings().setValue(lastCheckKey, "2999-01-01T00:00:00Z");
    REQUIRE(make("idle", true)->lastCheckedAt().isEmpty());
    QSettings().remove(lastCheckKey);
    auto older = make("older", true);
    REQUIRE(older->lastCheckedAt().isEmpty() && older->retrySeconds() == 0);
    REQUIRE(older->canCheck() && !older->busy() && older->status() == "idle");
    older->check();
    REQUIRE(waitFor([&]{ return !older->busy(); }) && older->status() == "current");
    REQUIRE(older->version() == "3.0.6" && !older->canDownload() && !older->canCheck());
    REQUIRE(older->retrySeconds() > 0 && older->retrySeconds() <= 60);
    REQUIRE(!older->lastCheckedAt().isEmpty());
    auto restarted = make("restart", true);
    REQUIRE(restarted->lastCheckedAt() == older->lastCheckedAt() && restarted->version().isEmpty());
    REQUIRE(!restarted->hasDownload() && !restarted->canDownload() && restarted->packageBytes() == 0);

    const auto savedTime = QStringLiteral("2001-01-02T03:04:05Z");
    QSettings().setValue(lastCheckKey, savedTime);
    auto offline = make("network", true);
    const auto previous = offline->lastCheckedAt();
    offline->check();
    REQUIRE(waitFor([&]{ return !offline->busy(); }) && offline->status() == "error");
    REQUIRE(offline->releaseNotes().isEmpty() && offline->publishedAt().isEmpty());
    REQUIRE(!previous.isEmpty() && offline->lastCheckedAt() == previous && QSettings().value(lastCheckKey) == savedTime);

    auto wrongHost = make("wrongHost", true);
    wrongHost->check();
    REQUIRE(waitFor([&]{ return !wrongHost->busy(); }) && wrongHost->status() == "error");
    REQUIRE(!wrongHost->canDownload() && wrongHost->version().isEmpty() && wrongHost->packageDigest().isEmpty());
    REQUIRE(QSettings().value(lastCheckKey) == savedTime);
    REQUIRE(wrongHost->releaseNotes().isEmpty() && wrongHost->publishedAt().isEmpty());

    auto manual = make("manual", true);
    manual->check();
    REQUIRE(waitFor([&]{ return !manual->busy(); }) && manual->status() == "manual");
    REQUIRE(!manual->canDownload() && manual->canBrowseRelease());
    REQUIRE(manual->releaseNotes() == QStringLiteral("新版\n<img>") && manual->notesTruncated());
    REQUIRE(manual->publishedAt() == QDateTime::fromString("2024-12-31T23:45:06Z", Qt::ISODate)
            .toLocalTime().toString("yyyy-MM-dd HH:mm:ss"));
    REQUIRE(QSettings().allKeys() == QStringList{lastCheckKey});
    auto fresh = make("fresh", true);
    REQUIRE(fresh->releaseNotes().isEmpty() && fresh->publishedAt().isEmpty() && !fresh->notesTruncated());

    auto oversize = make("oversize", true);
    oversize->check();
    REQUIRE(waitFor([&]{ return !oversize->busy(); }) && oversize->canDownload());
    REQUIRE(oversize->releaseNotes().isEmpty() && !oversize->notesTruncated() && oversize->publishedAt().isEmpty());

    auto unregistered = make("unregistered", false);
    unregistered->check();
    REQUIRE(waitFor([&]{ return !unregistered->busy(); }) && unregistered->status() == "update");
    REQUIRE(unregistered->canBrowseRelease() && !unregistered->canDownload());
    unregistered->download();
    REQUIRE(!unregistered->busy() && !QDir(root.filePath("unregistered/verified-updates")).exists());

    const auto versionKey = QStringLiteral("updates/highestVerifiedVersion");
    for (const auto &floor : {QStringLiteral("999999999.0.0"), QStringLiteral("broken")}) {
        QSettings().setValue(versionKey, floor);
        auto stale = make("stale", true);
        stale->check();
        REQUIRE(waitFor([&]{ return !stale->busy(); }) && stale->status() == "manual");
        REQUIRE(stale->canBrowseRelease() && !stale->canDownload() && stale->packageDigest().isEmpty());
        REQUIRE(QSettings().value(versionKey).toString() == floor);
    }
    QSettings().remove(versionKey);
    auto staleBeforeConfirm = make("late", true);
    staleBeforeConfirm->check();
    REQUIRE(waitFor([&]{ return !staleBeforeConfirm->busy(); }) && staleBeforeConfirm->canDownload());
    QSettings().setValue(versionKey, "999999999.0.0");
    staleBeforeConfirm->download();
    REQUIRE(!staleBeforeConfirm->busy() && staleBeforeConfirm->status() == "manual");
    QSettings().remove(versionKey);
    auto works = make("works", true);
    works->check();
    REQUIRE(waitFor([&]{ return !works->busy(); }) && works->status() == "update");
    REQUIRE(works->canDownload() && !works->hasDownload());
    REQUIRE(works->packageBytes() == 8 && works->downloadedBytes() == 0 && works->packageDigest() == QString(64, 'a'));
    bool sawHalf = false, sawVerify = false;
    QObject::connect(works.get(), &AppUpdate::changed, &app, [&]{
        if (works->busy() && !works->hasDownload() && works->downloadedBytes() == 4 && works->progress() == .5)
            sawHalf = true;
        if (works->busy() && works->status() == "verifying" && works->downloadedBytes() == 8
            && !works->hasDownload() && !works->canDownload()) sawVerify = true;
    });
    works->download();
    REQUIRE(waitFor([&]{ return !works->busy(); }) && works->status() == "downloaded");
    REQUIRE(QSettings().value(versionKey).toString() == TEST_OMNORA_NEWER);
    REQUIRE(works->releaseNotes() == QStringLiteral("可用说明") && !works->notesTruncated());
    REQUIRE(works->hasDownload() && !works->canDownload() && works->progress() == 1);
    REQUIRE(sawHalf && sawVerify && works->downloadedBytes() == 8);
    const QDir prepared(root.filePath("works/verified-updates"));
    const auto folders = prepared.entryList(QDir::Dirs | QDir::NoDotAndDotDot);
    REQUIRE(folders.size() == 1 && QFile::remove(prepared.filePath(folders.first() + "/" + fileName)));
    works->openDownloadFolder();
    REQUIRE(!works->hasDownload() && works->canDownload() && works->status() == "error");
    works->download();
    REQUIRE(waitFor([&]{ return !works->busy(); }) && works->status() == "downloaded");

    for (const auto bad : {"regress", "fraction", "wrongSize"}) {
        auto corrupt = make(bad, true);
        corrupt->check();
        REQUIRE(waitFor([&]{ return !corrupt->busy(); }) && corrupt->canDownload());
        corrupt->download();
        REQUIRE(waitFor([&]{ return !corrupt->busy(); }) && corrupt->status() == "error");
        REQUIRE(!corrupt->hasDownload() && QDir(root.filePath(QString(bad) + "/verified-updates")).isEmpty());
    }

    auto cancel = make("cancel", true);
    cancel->check();
    REQUIRE(waitFor([&]{ return !cancel->busy(); }) && cancel->status() == "update");
    cancel->download();
    REQUIRE(waitFor([&]{
        const QDir out(root.filePath("cancel/verified-updates"));
        const auto dirs = out.entryList(QDir::Dirs | QDir::NoDotAndDotDot);
        return dirs.size() == 1 && QFile::exists(out.filePath(dirs.first() + "/incomplete.part"));
    }));
    cancel->cancel();
    REQUIRE(waitFor([&]{ return !cancel->busy(); }) && cancel->status() == "cancelled");
    REQUIRE(!cancel->hasDownload() && QDir(root.filePath("cancel/verified-updates")).isEmpty());
    REQUIRE(cancel->canDownload());

    // Warm a private cache; a new AppUpdate cannot see or use it until a fresh
    // official check and a second explicit download request.
    QSettings().remove(cacheKey);
    auto first = make("reuse", true);
    first->check();
    REQUIRE(waitFor([&]{ return !first->busy(); }) && first->canDownload());
    first->download();
    REQUIRE(waitFor([&]{ return !first->busy(); }) && first->hasDownload() && first->downloadedBytes() == 8);
    const auto id = QSettings().value(cacheKey).toString();
    const QDir cache(root.filePath("reuse/verified-updates"));
    const auto inCache = [&]{ return cache.entryList(QDir::Dirs | QDir::NoDotAndDotDot); };
    REQUIRE(inCache() == QStringList{id} && id.size() == 13 && id.startsWith("update-"));
    const auto package = cache.filePath(id + "/" + fileName);
    REQUIRE(QFileInfo(package).size() == 8);
    first.reset();
    auto next = make("reuse", true);
    REQUIRE(!next->canDownload() && !next->hasDownload() && next->packageDigest().isEmpty());
    next->download();
    REQUIRE(!next->busy() && inCache() == QStringList{id});
    next->check();
    REQUIRE(waitFor([&]{ return !next->busy(); }) && next->canDownload() && !next->hasDownload());
    next->download();
    REQUIRE(next->busy() && next->status() == "rechecking");
    REQUIRE(waitFor([&]{ return !next->busy(); }) && next->hasDownload() && next->status() == "downloaded");
    REQUIRE(next->downloadedBytes() == 0 && next->progress() == 1 && next->message().contains(QStringLiteral("复用")));
    REQUIRE(inCache() == QStringList{id} && QSettings().value(cacheKey).toString() == id);
    for (const auto bad : {"reuseWrongPath", "reuseAfterProgress", "reuseInvalidHint"}) {
        if (QString(bad) == "reuseInvalidHint") QSettings().setValue(cacheKey, "../" + id);
        auto rejected = make(bad, true);
        rejected->check();
        REQUIRE(waitFor([&]{ return !rejected->busy(); }) && rejected->canDownload());
        rejected->download();
        if (QString(bad) == "reuseInvalidHint") REQUIRE(rejected->status() == "downloading");
        REQUIRE(waitFor([&]{ return !rejected->busy(); }) && rejected->status() == "error");
        REQUIRE(!rejected->hasDownload() && inCache() == QStringList{id});
    }
    QSettings().setValue(cacheKey, id);
    QFile changed(package);
    REQUIRE(changed.open(QIODevice::WriteOnly) && changed.write("badbytes") == 8 && changed.flush());
    REQUIRE(changed.setFileTime(QDateTime::currentDateTimeUtc().addSecs(-60), QFileDevice::FileModificationTime));
    changed.close();
    next->openDownloadFolder();
    REQUIRE(next->status() == "error" && !next->hasDownload() && next->canDownload());
    next->download();
    REQUIRE(waitFor([&]{ return !next->busy(); }) && next->hasDownload() && next->downloadedBytes() == 8);
    REQUIRE(inCache().size() == 2 && QSettings().value(cacheKey).toString() != id);
    REQUIRE(changed.open(QIODevice::ReadOnly) && changed.readAll() == "badbytes");
    changed.close();
    REQUIRE(next->message().contains(QStringLiteral("未验证发布者身份")));
    const auto receiptKey = QStringLiteral("updates/verifiedSignatureV1");
    auto authenticated = make("signed", true);
    authenticated->check();
    REQUIRE(waitFor([&]{ return !authenticated->busy(); }) && authenticated->canDownload());
    REQUIRE(!QSettings().contains(receiptKey));
    authenticated->download();
    REQUIRE(waitFor([&]{ return !authenticated->busy(); }) && authenticated->hasDownload());
    REQUIRE(authenticated->message().contains("Ed25519") && QSettings().contains(receiptKey));
    for (const auto bad : {"unsigned", "signedReplay", "signedChanged"}) {
        auto rejected = make(bad, true);
        rejected->check();
        REQUIRE(waitFor([&]{ return !rejected->busy(); }) && rejected->status() == "manual");
        REQUIRE(!rejected->canDownload());
    }
    auto receipt = QJsonDocument::fromJson(QSettings().value(receiptKey).toByteArray()).object();
    receipt.insert("verified", QDateTime::currentSecsSinceEpoch() + 3600);
    QSettings().setValue(receiptKey, QJsonDocument(receipt).toJson());
    authenticated->openDownloadFolder();
    REQUIRE(authenticated->status() == "manual" && !authenticated->hasDownload());
    qInfo("Update bridge passed: explicit check/download, verified reuse after restart, stale fallback, path guards, temp cleanup and cancel.");
    return 0;
}
