#pragma once

#include <QDir>
#include <QFile>
#include <QStringList>
#ifdef Q_OS_WIN
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#else
#include <sys/stat.h>
#endif

// An in-memory observation, not a persistent ID or a content hash. No bytes,
// directory contents or potentially lossy JavaScript integers enter the receipt.
namespace LibraryInputIdentity {
inline bool localPath(const QString &path)
{
    if (path.isEmpty() || path.size() > 32767 || path.contains(QChar::Null) ||
        !QDir::isAbsolutePath(path) || QDir::cleanPath(path) != path || path.startsWith("//"))
        return false;
#ifdef Q_OS_WIN
    if (path.size() < 3 || path.at(1) != u':' || path.at(2) != u'/' || path.mid(2).contains(u':'))
        return false;
    const auto root = QDir::toNativeSeparators(path.left(3)).toStdWString();
    const auto drive = GetDriveTypeW(root.c_str());
    return drive == DRIVE_FIXED || drive == DRIVE_REMOVABLE || drive == DRIVE_RAMDISK || drive == DRIVE_CDROM;
#else
    return path.startsWith(u'/');
#endif
}

inline QString observe(const QString &path)
{
    if (!localPath(path)) return {};
#ifdef Q_OS_WIN
    const auto native = (QStringLiteral("\\\\?\\") + QDir::toNativeSeparators(path)).toStdWString();
    const HANDLE handle = CreateFileW(native.c_str(), FILE_READ_ATTRIBUTES,
        FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, nullptr, OPEN_EXISTING,
        FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OPEN_REPARSE_POINT, nullptr);
    if (handle == INVALID_HANDLE_VALUE) return {};
    FILE_ID_INFO id{};
    FILE_BASIC_INFO basic{};
    FILE_STANDARD_INFO size{};
    const bool ok = GetFileType(handle) == FILE_TYPE_DISK &&
        GetFileInformationByHandleEx(handle, FileIdInfo, &id, sizeof(id)) &&
        GetFileInformationByHandleEx(handle, FileBasicInfo, &basic, sizeof(basic)) &&
        GetFileInformationByHandleEx(handle, FileStandardInfo, &size, sizeof(size)) &&
        !(basic.FileAttributes & (FILE_ATTRIBUTE_REPARSE_POINT | FILE_ATTRIBUTE_DEVICE)) &&
        !size.DeletePending;
    CloseHandle(handle);
    if (!ok) return {};
    const QByteArray fileId(reinterpret_cast<const char *>(id.FileId.Identifier), sizeof(id.FileId.Identifier));
    if (fileId == QByteArray(fileId.size(), '\0')) return {};
    return QStringList{QString::number(id.VolumeSerialNumber), QString::fromLatin1(fileId.toHex()),
        QString::number(size.Directory), QString::number(size.EndOfFile.QuadPart),
        QString::number(basic.CreationTime.QuadPart), QString::number(basic.LastWriteTime.QuadPart),
        QString::number(basic.ChangeTime.QuadPart)}.join(u'/');
#else
    struct stat entry{};
    if (::lstat(QFile::encodeName(path).constData(), &entry) != 0 ||
        (!S_ISREG(entry.st_mode) && !S_ISDIR(entry.st_mode)) || !entry.st_ino) return {};
#ifdef Q_OS_DARWIN
    const auto modified = entry.st_mtimespec, changed = entry.st_ctimespec;
#else
    const auto modified = entry.st_mtim, changed = entry.st_ctim;
#endif
    return QStringList{QString::number(entry.st_dev), QString::number(entry.st_ino),
        QString::number(entry.st_mode), QString::number(entry.st_size), QString::number(modified.tv_sec),
        QString::number(modified.tv_nsec), QString::number(changed.tv_sec), QString::number(changed.tv_nsec)}.join(u'/');
#endif
}
} // namespace LibraryInputIdentity
