#include "folderintakeservice.h"
#include "libraryinputidentity.h"

#include <QFile>
#include <QPromise>
#include <QThreadPool>
#include <filesystem>
#ifndef Q_OS_WIN
#include <unistd.h>
#endif

namespace {
namespace fs = std::filesystem;
constexpr int maxFiles = 4096, maxEntries = 16384, maxDepth = 32;
constexpr qsizetype maxNameUnits = 2 * 1024 * 1024;

struct Listing {
    QStringList files;
    QString error;
    int hidden = 0, links = 0, folders = 0, other = 0;
    int visited = 0;
    qsizetype units = 0;

    QVariantMap asResult() const {
        return {{"ok", error.isEmpty()}, {"error", error},
                {"files", error.isEmpty() ? files : QStringList{}},
                {"skippedHidden", hidden}, {"skippedLinks", links},
                {"skippedFolders", folders}, {"skippedOther", other}};
    }
    bool fail(const QString &reason) { error = reason; return false; }
};

struct Entry {
    bool link = false, hidden = false, folder = false, regular = false;
};

// Keep Qt and filesystem representations distinct. In particular, native POSIX
// names are byte strings: never introduce a replacement character into an input.
bool nameOf(const fs::path &path, QString &name)
{
#ifdef Q_OS_WIN
    name = QString::fromStdWString(path.filename().native());
    return !name.isEmpty();
#else
    const auto bytes = QByteArray::fromStdString(path.filename().native());
    name = QFile::decodeName(bytes);
    return !name.isEmpty() && QFile::encodeName(name) == bytes;
#endif
}

bool attributes(const fs::path &path, Entry &e)
{
#ifdef Q_OS_WIN
    const DWORD attr = GetFileAttributesW(path.c_str());
    if (attr == INVALID_FILE_ATTRIBUTES) return false;
    e.link = (attr & FILE_ATTRIBUTE_REPARSE_POINT) ||
       (!(attr & FILE_ATTRIBUTE_DIRECTORY) &&
        QString::fromStdWString(path.extension().native()).compare(QStringLiteral(".lnk"), Qt::CaseInsensitive) == 0);
    // Reparse points include junctions and cloud placeholders. A .lnk shell
    // shortcut is also omitted; its target is never resolved.
    e.hidden = attr & (FILE_ATTRIBUTE_HIDDEN | FILE_ATTRIBUTE_SYSTEM);
    e.folder = attr & FILE_ATTRIBUTE_DIRECTORY;
    e.regular = !e.folder && !(attr & FILE_ATTRIBUTE_DEVICE);
    return true;
#else
    std::error_code ec;
    const auto status = fs::symlink_status(path, ec);
    if (ec || !fs::exists(status)) return false;
    e.link = fs::is_symlink(status);
    e.folder = fs::is_directory(status);
    e.regular = fs::is_regular_file(status);
    return true;
#endif
}

// Test read access without consuming file bytes. Attributes alone do not prove
// a Windows ACL or an existing sharing mode permits later use.
bool readableFile(const fs::path &path)
{
#ifdef Q_OS_WIN
    const HANDLE handle = CreateFileW(path.c_str(), FILE_READ_DATA | FILE_READ_ATTRIBUTES,
        FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, nullptr, OPEN_EXISTING,
        FILE_FLAG_OPEN_REPARSE_POINT, nullptr);
    if (handle == INVALID_HANDLE_VALUE) return false;
    BY_HANDLE_FILE_INFORMATION info{};
    const bool ok = GetFileInformationByHandle(handle, &info) &&
        !(info.dwFileAttributes & (FILE_ATTRIBUTE_REPARSE_POINT | FILE_ATTRIBUTE_DIRECTORY | FILE_ATTRIBUTE_DEVICE));
    CloseHandle(handle);
    return ok;
#else
    return ::access(path.c_str(), R_OK) == 0;
#endif
}

struct Scanner {
    bool recursive;
    const std::atomic_bool &stopped;
    Listing listing;

    bool walk(const fs::path &dir, const QString &prefix, int depth)
    {
        Entry current;
        if (!attributes(dir, current) || !current.folder || current.link)
            return listing.fail(QStringLiteral("目录已变化、不可读取或属于链接；请重新选择普通文件夹。"));

        std::error_code ec;
        fs::directory_iterator it(dir, fs::directory_options::none, ec), end;
        if (ec) return listing.fail(QStringLiteral("无法读取所选目录或其子目录，请检查访问权限后重试。"));
        while (it != end && !stopped.load(std::memory_order_relaxed)) {
            if (++listing.visited > maxEntries)
                return listing.fail(QStringLiteral("目录超过 16384 个条目；请改选较小的文件夹。"));
            const auto path = it->path();
            QString name;
            if (!nameOf(path, name))
                return listing.fail(QStringLiteral("目录含无法无损表示的文件名；请调整文件名后重试。"));
            Entry entry;
            if (!attributes(path, entry))
                return listing.fail(QStringLiteral("扫描期间条目消失或无法读取；请检查目录后重试。"));
            if (entry.link) {
                ++listing.links;
            } else if (entry.hidden || name.startsWith(u'.')) {
                ++listing.hidden;
            } else if (entry.folder && !recursive) {
                ++listing.folders;
            } else if (entry.folder) {
                if (depth >= maxDepth)
                    return listing.fail(QStringLiteral("子目录深度超过 32 层；请改选更靠近文件的目录。"));
                if (!walk(path, prefix + name + u'/', depth + 1)) return false;
            } else if (entry.regular) {
                if (listing.files.size() >= maxFiles)
                    return listing.fail(QStringLiteral("目录超过 4096 个文件；请分批选择更小的文件夹。"));
                if (prefix.size() + name.size() > maxNameUnits - listing.units)
                    return listing.fail(QStringLiteral("文件路径清单过长；请分批选择较小的文件夹。"));
                if (!readableFile(path))
                    return listing.fail(QStringLiteral("目录内有不可读取的文件；请检查权限或改选更小的目录。"));
                listing.units += prefix.size() + name.size();
                listing.files.append(prefix + name);
            } else {
                ++listing.other;
            }
            it.increment(ec);
            if (ec) return listing.fail(QStringLiteral("未能完整读取目录，不会导入部分清单。"));
        }
        return !stopped.load(std::memory_order_relaxed);
    }
};

QVariantMap enumerate(const QString &input, bool recursive, const std::atomic_bool &stopped)
{
    Scanner scanner{recursive, stopped, {}};
    if (stopped.load(std::memory_order_relaxed)) return {};
    QString folder = QDir::fromNativeSeparators(input);
    if (folder.startsWith(QStringLiteral("//")) || folder.size() > 32767) {
        scanner.listing.fail(QStringLiteral("请选择普通的本地文件夹，不支持 UNC 或超长路径。"));
        return scanner.listing.asResult();
    }
    // File pickers and drag sources may return a final separator. Accept that
    // variation without resolving aliases or normalizing any '..' component.
    while (folder.size() > 1 && folder.endsWith(u'/')
#ifdef Q_OS_WIN
            && !(folder.size() == 3 && folder.at(1) == u':')
#endif
            ) folder.chop(1);
    if (!LibraryInputIdentity::localPath(folder)) {
        scanner.listing.fail(QStringLiteral("请选择普通的本地绝对文件夹路径。"));
    } else {
#ifdef Q_OS_WIN
        const fs::path path((QStringLiteral("\\\\?\\") + QDir::toNativeSeparators(folder)).toStdWString());
#else
        const fs::path path(QFile::encodeName(folder).toStdString());
#endif
        if (scanner.walk(path, {}, 0))
            scanner.listing.files.sort(Qt::CaseSensitive);
    }
    return scanner.listing.asResult();
}
}

FolderIntakeService::FolderIntakeService(QObject *parent) : QObject(parent)
{
    connect(&watcher_, &QFutureWatcher<QVariantMap>::finished, this, [this] {
        const auto token = std::move(running_);
        const auto id = std::move(runningId_);
        if (pending_) { launchNext(); return; }
        if (token && !token->load(std::memory_order_relaxed))
            emit finished(id, watcher_.result());
    });
}

FolderIntakeService::~FolderIntakeService() { cancel(); }

void FolderIntakeService::cancel()
{
    pending_.reset();
    if (running_) running_->store(true, std::memory_order_relaxed);
}

void FolderIntakeService::scan(const QString &folderPath, bool recursive, const QString &requestId)
{
    cancel();
    pending_ = Request{folderPath, recursive, requestId};
    if (!running_) launchNext();
}

void FolderIntakeService::launchNext()
{
    const auto request = std::move(*pending_);
    pending_.reset();
    runningId_ = request.id;
    running_ = std::make_shared<std::atomic_bool>(false);
    auto promise = std::make_shared<QPromise<QVariantMap>>();
    promise->start();
    watcher_.setFuture(promise->future());
    QThreadPool::globalInstance()->start([request, stop = running_, promise] {
        // No callback captures the service, so closing a window never waits on
        // a filesystem call and an unfinished scan cannot access a dead QObject.
        try {
            promise->addResult(enumerate(request.folder, request.recursive, *stop));
        } catch (const std::exception &) {
            Listing failure;
            failure.fail(QStringLiteral("目录扫描失败，没有导入任何文件。"));
            promise->addResult(failure.asResult());
        }
        promise->finish();
    });
}
