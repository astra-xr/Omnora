#include "appupdate.h"
#include "outputpath.h"

#include <QCoreApplication>
#include <QDateTime>
#include <QDesktopServices>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonDocument>
#include <QLockFile>
#include <QRegularExpression>
#include <QSettings>
#include <QStandardPaths>
#include <QSysInfo>
#include <QUrl>
#include <QVersionNumber>
#include <utility>

namespace {
const QString releaseRoot = QStringLiteral("https://github.com/astra-xr/Omnora/releases");
const QRegularExpression versionPattern(QStringLiteral(R"(^(?:0|[1-9][0-9]{0,8})\.(?:0|[1-9][0-9]{0,8})\.(?:0|[1-9][0-9]{0,8})\z)"));
const QRegularExpression shaPattern(QStringLiteral(R"(^[0-9a-f]{64}\z)"));
constexpr qsizetype maxReplies = 2 * 1024 * 1024;
const auto lastCheckKey = QStringLiteral("updates/lastSuccessfulCheckUtc");
const auto cacheKey = QStringLiteral("updates/lastVerifiedFolder");
const auto verifiedVersionKey = QStringLiteral("updates/highestVerifiedVersion");
const auto signedReceiptKey = QStringLiteral("updates/verifiedSignatureV1");
const QRegularExpression cachePattern(QStringLiteral(R"(^update-[a-zA-Z0-9]{6}\z)"));

// A rollback guard for this Windows user, independent of the cache hint.
// Never promote an advertised release until the complete package was checked.
bool meetsVerifiedVersion(const QString &version, const QJsonObject &asset)
{
    QSettings settings;
    settings.sync();
    const auto previous = settings.value(verifiedVersionKey, QStringLiteral("0.0.0")).toString();
    const auto candidate = QVersionNumber::fromString(version);
    if (settings.status() != QSettings::NoError || !versionPattern.match(previous).hasMatch()
        || !versionPattern.match(version).hasMatch()
        || QVersionNumber::compare(candidate, QVersionNumber::fromString(previous)) < 0) return false;
    // Only the packaged worker verifies Ed25519. This receipt enforces continuity
    // across checks, downloads, cache reuse and builds for this Windows profile.
    const bool required = settings.contains(signedReceiptKey);
    if (!asset.contains("proof")) return !required;
    const auto proof = asset.value("proof").toObject();
    const auto issued = proof.value("issued").toInteger(-1);
    const auto expires = proof.value("expires").toInteger(-1);
    const auto now = QDateTime::currentSecsSinceEpoch();
    static const QRegularExpression signaturePattern(QStringLiteral(R"(^[0-9a-f]{128}\z)"));
    if (issued < 0 || issued > now || expires <= now || expires - issued > 90 * 86400
        || proof.size() != 3 || !signaturePattern.match(proof.value("signature").toString()).hasMatch())
        return false;
    if (!required) return true;
    const auto receipt = QJsonDocument::fromJson(settings.value(signedReceiptKey).toByteArray()).object();
    const auto oldVersion = receipt.value("version").toString();
    const auto oldDigest = receipt.value("sha256").toString();
    const auto oldIssued = receipt.value("issued").toInteger(-1);
    const auto verified = receipt.value("verified").toInteger(-1);
    if (settings.status() != QSettings::NoError || !versionPattern.match(oldVersion).hasMatch()
        || !shaPattern.match(oldDigest).hasMatch() || oldIssued < 0 || oldIssued > verified
        || verified > now || issued < oldIssued) return false;
    const int order = QVersionNumber::compare(candidate, QVersionNumber::fromString(oldVersion));
    return order > 0 || (order == 0 && oldDigest == asset.value("sha256").toString());
}

const auto rollbackWarning = QStringLiteral("版本、签名、系统时间或本机核验记录不符合更新要求。已停止内置下载，请核对官方发布。");

bool plainDirectory(const QString &path)
{
    if (!QDir::isAbsolutePath(path) || comparableTaskPath(path).startsWith("//")) return false;
    for (auto dir = QFileInfo(path); ; dir = QFileInfo(dir.absolutePath())) {
        if (dir.isSymLink() || dir.isJunction()) return false;
        if (dir.absolutePath() == dir.absoluteFilePath()) return true;
    }
}

bool validPackage(const QFileInfo &file, qint64 size)
{
    return plainDirectory(file.absolutePath()) && !file.isSymLink() && !file.isJunction()
        && file.isFile() && file.size() == size && file.lastModified().isValid()
        && normalizedTaskPathKey(file.canonicalFilePath()) == normalizedTaskPathKey(file.absoluteFilePath());
}

QString timeLabel(const QDateTime &utc)
{
    if (!utc.isValid() || utc.timeSpec() != Qt::UTC || utc > QDateTime::currentDateTimeUtc()) return {};
    return utc.toLocalTime().toString(QStringLiteral("yyyy-MM-dd HH:mm:ss"));
}

QString releaseNotesPreview(const QJsonObject &reply)
{
    // The worker already clips the release body. Discard out-of-contract
    // optional metadata here without changing the independently checked asset.
    const auto notes = reply.value("notes").toString();
    if (notes.size() > 8192 || notes.count('\n') >= 100) return {};
    const auto chars = notes.toUcs4();
    if (chars.size() > 4096) return {};
    QString out;
    out.reserve(notes.size());
    for (const auto ch : chars) {
        const auto category = QChar::category(ch);
        if (ch != '\n' && (category == QChar::Other_Control || category == QChar::Other_Format
                           || category == QChar::Separator_Line || category == QChar::Separator_Paragraph)) continue;
        out.append(QChar::fromUcs4(ch));
    }
    return out.trimmed();
}

bool supportsInstaller()
{
#ifdef Q_OS_WIN
    if (QSysInfo::buildCpuArchitecture() != QStringLiteral("x86_64"))
        return false;
    // Same per-user identity as the official installers.
    const QSettings install(QStringLiteral(
        R"(HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Uninstall\FormaBox)"),
        QSettings::NativeFormat);
    const auto location = install.value(QStringLiteral("InstallLocation")).toString();
    if (!QDir::isAbsolutePath(location)) return false;
    const QFileInfo target(location);
    const auto registered = target.canonicalFilePath();
    const auto running = QFileInfo(QCoreApplication::applicationDirPath()).canonicalFilePath();
    return target.isDir() && !registered.isEmpty()
        && registered.compare(running, Qt::CaseInsensitive) == 0
        && QFileInfo(QDir(registered).filePath(QStringLiteral("Uninstall.exe"))).isFile();
#else
    return false;
#endif
}

QString safeMessage(const QJsonObject &reply, const QString &fallback)
{
    auto text = reply.value("message").toString().left(320);
    text.remove(QRegularExpression(QStringLiteral("[\\x{0000}-\\x{001f}\\x{007f}-\\x{009f}\\x{202a}-\\x{202e}\\x{2066}-\\x{2069}]")));
    return text.trimmed().isEmpty() ? fallback : text.trimmed();
}
}

AppUpdate::AppUpdate(bool enabled)
    : AppUpdate(enabled, {}, supportsInstaller(), {})
{}
AppUpdate::AppUpdate(bool enabled, ConfigureProcess configure, bool platformDownload, QString localDirectory)
    : m_enabled(enabled), m_platformDownload(platformDownload), m_configure(std::move(configure)),
      m_localDirectory(std::move(localDirectory)), m_engine(QCoreApplication::applicationDirPath())
{
    // Only read a display timestamp at startup. Never recover an asset, trust
    // an old hash or schedule a network request based on local preferences.
    if (enabled)
        m_lastCheckedAt = timeLabel(QDateTime::fromString(QSettings().value(lastCheckKey).toString(), Qt::ISODate));
    m_timeout.setSingleShot(true);
    m_checkCooldown.setSingleShot(true);
    m_checkCooldown.setTimerType(Qt::PreciseTimer);
    connect(&m_countdown, &QTimer::timeout, this, &AppUpdate::cooldownChanged);
    connect(&m_checkCooldown, &QTimer::timeout, this, [this]{
        m_countdown.stop();
        emit cooldownChanged();
        emit changed();
    });
    connect(&m_timeout, &QTimer::timeout, this, [this]{
        m_timedOut = !m_cancelled;
        m_process.killTree();
    });
    connect(&m_process, &QProcess::started, this, [this]{
        if (!m_request.isEmpty())
            m_process.write(QJsonDocument(m_request).toJson(QJsonDocument::Compact) + '\n');
        m_process.closeWriteChannel();
    });
    connect(&m_process, &QProcess::readyReadStandardOutput, this, &AppUpdate::receive);
    connect(&m_process, &QProcess::readyReadStandardError, this, [this]{
        // Never use raw exception text, which can include credentials or a path.
        m_process.readAllStandardError();
    });
    connect(&m_process, &QProcess::finished, this, &AppUpdate::finish);
    connect(&m_process, &QProcess::errorOccurred, this, [this](QProcess::ProcessError error){
        if (error == QProcess::FailedToStart) finish(-1, QProcess::CrashExit);
    });
}

AppUpdate::~AppUpdate()
{
    m_process.disconnect(this);
    m_process.stop();
}

bool AppUpdate::canDownload() const
{
    return m_enabled && m_platformDownload && !busy() && m_savedDir.isEmpty() && !m_asset.isEmpty()
        && (m_configure || supportsInstaller());
}

void AppUpdate::setState(QString status, QString message)
{
    m_status = std::move(status);
    m_message = std::move(message);
    emit changed();
}

void AppUpdate::check()
{
    if (!canCheck()) return;
    m_checkCooldown.start(60000);
    m_countdown.start(1000);
    emit cooldownChanged();
    m_asset = {};
    m_page.clear();
    m_version.clear();
    m_publishedAt.clear();
    m_releaseNotes.clear();
    m_notesTruncated = false;
    m_savedDir.clear();
    m_status = "checking";
    m_message = QStringLiteral("正在查询 GitHub 上的万象正式版…");
    begin(Check, {"-B", "-m", "formabox.update_check", "--current", QCoreApplication::applicationVersion()}, {}, 35000);
}

void AppUpdate::download()
{
    if (!canDownload()) return;
    if (!meetsVerifiedVersion(m_version, m_asset)) {
        m_asset = {};
        setState("manual", rollbackWarning);
        return;
    }
    const auto base = m_localDirectory.isEmpty()
        ? QStandardPaths::writableLocation(QStandardPaths::AppLocalDataLocation) : m_localDirectory;
    const auto parent = QDir(base).absoluteFilePath(QStringLiteral("verified-updates"));
    if (base.isEmpty() || !plainDirectory(parent) || !QDir().mkpath(parent) || !plainDirectory(parent)) {
        setState("error", QStringLiteral("无法创建本地更新目录。可改到官方发布页下载。"));
        return;
    }
    m_pending = std::make_unique<QTemporaryDir>(QDir(parent).filePath("update-XXXXXX"));
    if (!m_pending->isValid()) {
        m_pending.reset();
        setState("error", QStringLiteral("无法创建本地更新暂存目录。"));
        return;
    }
    m_savedDir.clear();
    QJsonObject request{{"asset", m_asset}, {"output", m_pending->path()},
                        {"cancel", m_pending->filePath("cancel.request")},
                        {"current", QCoreApplication::applicationVersion()}};
    // Only after fresh metadata and explicit consent. This is a single opaque
    // subdirectory hint, never a trusted path, digest, URL or download receipt.
    const auto hint = QSettings().value(cacheKey).toString();
    if (cachePattern.match(hint).hasMatch()
        && hint.compare(QFileInfo(m_pending->path()).fileName(), Qt::CaseInsensitive) != 0) {
        request.insert("cache_id", hint);
        m_status = "rechecking";
        m_message = QStringLiteral("正在按本次官方校验值重新核对本地安装包…");
    } else {
        m_status = "downloading";
        m_message = QStringLiteral("正在下载，完成后核对大小和 SHA-256…");
    }
    begin(Download, {"-B", "-m", "formabox.update_download"}, request, 31 * 60 * 1000);
}

void AppUpdate::begin(Operation operation, const QStringList &args, const QJsonObject &request, int timeout)
{
    m_operation = operation;
    m_request = request;
    m_reply = {};
    m_buffer.clear();
    m_receivedBytes = 0;
    m_downloadedBytes = 0;
    m_progress = 0;
    m_cancelled = false;
    m_timedOut = false;
    m_invalid = false;
    if (m_configure) m_configure(m_process);
    else configureWorkerProcess(m_process, m_engine);
    m_process.setArguments(args);
    m_timeout.start(timeout);
    emit changed();
    m_process.startManaged();
}

void AppUpdate::cancel()
{
    if (!busy() || m_cancelled) return;
    m_cancelled = true;
    if (m_operation == Download && m_pending) {
        QFile marker(m_pending->filePath("cancel.request"));
        if (marker.open(QIODevice::WriteOnly | QIODevice::NewOnly)) {
            marker.close();
            setState("cancelling", QStringLiteral("正在取消下载并清理未完成的文件…"));
            m_timeout.start(16000);
            return;
        }
    }
    m_process.killTree();
}

void AppUpdate::receive()
{
    const auto chunk = m_process.readAllStandardOutput();
    m_receivedBytes += chunk.size();
    if (m_receivedBytes > maxReplies) {
        m_invalid = true;
        if (busy()) m_process.killTree();
        return;
    }
    if (m_operation == Idle) return;
    m_buffer += chunk;
    if (m_operation == Check) return; // one JSON object, consumed on process exit
    while (true) {
        const auto newline = m_buffer.indexOf('\n');
        if (newline < 0) break;
        line(m_buffer.left(newline));
        m_buffer.remove(0, newline + 1);
    }
}

void AppUpdate::line(const QByteArray &data)
{
    const auto value = QJsonDocument::fromJson(data).object();
    if (value.isEmpty()) { m_invalid = true; return; }
    const auto event = value.value("event").toString();
    if (event == "progress" && m_reply.isEmpty()) {
        if (m_cancelled) return;
        const auto received = value.value("received").toInteger(-1);
        const auto total = value.value("total").toInteger(-1);
        if (total != packageBytes() || received < m_downloadedBytes || received > total || total <= 0) {
            m_invalid = true;
            return;
        }
        m_downloadedBytes = received;
        m_progress = double(received) / total;
        if (received == total)
            setState("verifying", QStringLiteral("已收到全部字节，正在核验安装包大小和 SHA-256…"));
        else if (m_status == "rechecking")
            setState("downloading", QStringLiteral("没有可复用的安装包，正在从官方发布页下载…"));
        else emit changed();
    } else if ((event == "result" || event == "error" || event == "cancelled") && m_reply.isEmpty()) {
        m_reply = value;
    } else {
        m_invalid = true;
    }
}

bool AppUpdate::acceptCheck()
{
    const auto status = m_reply.value("status").toString();
    if (status != "current" && status != "update" && status != "manual") return false;
    const auto version = m_reply.value("version").toString();
    if (!versionPattern.match(version).hasMatch()) return false;
    const auto own = QVersionNumber::fromString(QCoreApplication::applicationVersion());
    const auto newer = QVersionNumber::compare(QVersionNumber::fromString(version), own) > 0;
    if ((status == "current") == newer) return false;
    if (status == "update") {
        const auto asset = m_reply.value("asset").toObject();
        const auto name = "Omnora-" + version + "-Windows-x64-Full-Setup.exe";
        const auto size = asset.value("size").toInteger(-1);
        if (asset.value("version").toString() != version || asset.value("name").toString() != name
            || asset.value("url").toString() != releaseRoot + "/download/v" + version + "/" + name
            || !shaPattern.match(asset.value("sha256").toString()).hasMatch()
            || size <= 0 || size > 2LL * 1024 * 1024 * 1024) {
            return false;
        }
        if (!meetsVerifiedVersion(version, asset)) {
            m_version = version;
            m_page = releaseRoot + "/tag/v" + version;
            m_asset = {};
            setState("manual", rollbackWarning);
            return true;
        }
        m_asset = asset;
    }
    m_version = version;
    m_page = releaseRoot + "/tag/v" + version;
    const auto published = m_reply.value("published_at").toString();
    if (published.size() == 20) {
        const auto utc = QDateTime::fromString(published, Qt::ISODate);
        if (utc.toString(Qt::ISODate) == published) m_publishedAt = timeLabel(utc);
    }
    m_releaseNotes = releaseNotesPreview(m_reply);
    m_notesTruncated = !m_releaseNotes.isEmpty() && m_reply.value("notes_truncated").toBool();
    const auto checked = QDateTime::currentDateTimeUtc();
    m_lastCheckedAt = timeLabel(checked);
    QSettings().setValue(lastCheckKey, checked.toString(Qt::ISODate));
    setState(status, safeMessage(m_reply, newer ? QStringLiteral("发现正式版 %1。").arg(version)
                                                : QStringLiteral("没有比当前版本更新的正式版。")));
    return true;
}

bool AppUpdate::acceptDownload()
{
    if (!m_pending || m_reply.value("event").toString() != "result") return false;
    if (!m_configure && !supportsInstaller()) return false;
    const auto reused = m_reply.value("reused").toBool();
    auto directory = m_pending->path();
    if (reused) {
        const auto hint = m_request.value("cache_id").toString();
        if (m_status != "rechecking" || !cachePattern.match(hint).hasMatch() || m_downloadedBytes != 0)
            return false;
        directory = QFileInfo(directory).dir().filePath(hint);
    } else if (m_reply.contains("reused") || m_downloadedBytes != packageBytes()) return false;
    const QFileInfo file(QDir(directory).filePath(m_asset.value("name").toString()));
    // Compare with the expected path before doing any filesystem lookup. Never
    // probe or reveal an arbitrary path supplied by the worker.
    if (comparableTaskPath(m_reply.value("path").toString()) != file.absoluteFilePath()
        || !validPackage(file, packageBytes())) return false;
    QLockFile lock(QFileInfo(directory).dir().filePath("verified-version.lock"));
    if (!lock.tryLock(0) || !meetsVerifiedVersion(m_version, m_asset)) {
        m_asset = {};
        setState("manual", QStringLiteral("无法确认本机已核验的最高版本，请稍后重新检查更新。"));
        return true;
    }
    QSettings settings;
    if (m_asset.contains("proof")) {
        const QJsonObject receipt{{"version", m_version}, {"sha256", packageDigest()},
                                  {"issued", m_asset.value("proof").toObject().value("issued")},
                                  {"verified", QDateTime::currentSecsSinceEpoch()}};
        settings.setValue(signedReceiptKey, QJsonDocument(receipt).toJson(QJsonDocument::Compact));
    }
    settings.setValue(verifiedVersionKey, m_version);
    settings.sync();
    if (settings.status() != QSettings::NoError) return false;
    lock.unlock();
    m_savedDir = directory;
    m_savedModified = file.lastModified().toMSecsSinceEpoch();
    if (!reused) {
        m_pending->setAutoRemove(false);
        QSettings().setValue(cacheKey, QFileInfo(directory).fileName());
    }
    m_progress = 1;
    const auto identity = m_asset.contains("proof")
        ? QStringLiteral("更新清单 Ed25519 签名已验证。")
        : QStringLiteral("仅核验摘要，未验证发布者身份。");
    setState("downloaded", identity + (reused
        ? QStringLiteral("本地安装包大小和 SHA-256 复核通过，已复用原包，无需重复下载。")
        : QStringLiteral("安装包大小和 SHA-256 已核对。请先等任务结束并退出万象，再手动运行安装包原位升级。")));
    return true;
}

void AppUpdate::finish(int code, QProcess::ExitStatus exitStatus)
{
    if (!busy()) return;
    const auto operation = m_operation;
    receive();
    m_timeout.stop();
    if (operation == Check) m_reply = QJsonDocument::fromJson(m_buffer).object();
    else if (!m_buffer.trimmed().isEmpty()) line(m_buffer);
    m_operation = Idle;
    if (m_cancelled) setState("cancelled", QStringLiteral("操作已取消。"));
    else if (m_timedOut) setState("error", QStringLiteral("连接或下载超时，请重试。"));
    else if (!m_invalid && exitStatus == QProcess::NormalExit && code == 0
             && (operation == Check ? acceptCheck() : acceptDownload())) {}
    else {
        const auto fallback = QStringLiteral("更新检查或下载未完成。请检查网络，或到官方发布页查看。");
        const bool explicitError = m_reply.value("status").toString() == "error"
            || m_reply.value("event").toString() == "error";
        setState("error", !m_invalid && explicitError ? safeMessage(m_reply, fallback) : fallback);
    }
    m_pending.reset();
    m_request = {};
    m_buffer.clear();
}

void AppUpdate::openRelease()
{
    if (m_enabled) QDesktopServices::openUrl(QUrl(m_page.isEmpty() ? releaseRoot : m_page));
}

void AppUpdate::openDownloadFolder()
{
    if (m_savedDir.isEmpty() || busy()) return;
    if (!meetsVerifiedVersion(m_version, m_asset)) {
        m_savedDir.clear();
        m_asset = {};
        setState("manual", rollbackWarning);
        return;
    }
    const QFileInfo package(QDir(m_savedDir).filePath(m_asset.value("name").toString()));
    if ((!m_configure && !supportsInstaller()) || !validPackage(package, packageBytes())
        || package.lastModified().toMSecsSinceEpoch() != m_savedModified) {
        m_savedDir.clear();
        m_downloadedBytes = 0;
        m_progress = 0;
        setState("error", QStringLiteral("安装包已被移动或发生变化，请重新下载并核验。"));
        return;
    }
    if (!QDesktopServices::openUrl(QUrl::fromLocalFile(m_savedDir)))
        setState("error", QStringLiteral("无法打开安装包所在文件夹，请重试。"));
}
