#include "desktopwallpaper.h"

#include <QDir>
#include <QFileInfo>
#include <QImage>
#include <QImageReader>
#include <QImageWriter>
#include <QPainter>
#include <QStandardPaths>
#include <QTemporaryFile>

#ifdef Q_OS_WIN
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#endif

namespace {
constexpr qint64 MiB = 1024 * 1024;
constexpr qint64 maxPixels = 24'000'000;
constexpr qint64 maxStoredBytes = 512 * MiB;
constexpr qsizetype maxStoredFiles = 32;

bool plainAbsolutePath(const QString &path)
{
    if (!QDir::isAbsolutePath(path))
        return false;
    auto current = QDir::cleanPath(path);
    while (true) {
        const QFileInfo entry(current);
        if (entry.isSymLink() || entry.isJunction())
            return false;
        const auto parent = entry.absolutePath();
        if (parent == current)
            return true;
        current = parent;
    }
}

bool validSize(const QSize &size)
{
    return size.width() > 0 && size.height() > 0 &&
           size.width() <= 12000 && size.height() <= 12000 &&
           qint64(size.width()) * size.height() <= maxPixels;
}
}

namespace DesktopWallpaper {
bool supported()
{
#ifdef Q_OS_WIN
    return true;
#else
    return false;
#endif
}

QString prepareAndSet(const QString &imagePath, const QString &folder, const Setter &set)
{
    if (!set)
        return QStringLiteral("系统壁纸接口不可用");
    const QFileInfo file(imagePath);
    if (!plainAbsolutePath(imagePath) || !file.isFile() || file.size() <= 0 || file.size() > 96 * MiB)
        return QStringLiteral("预览文件无效或超过 96 MiB，请调整图片");
    QImageReader reader(imagePath);
    reader.setDecideFormatFromContent(true);
    reader.setAutoTransform(true);
    if (!validSize(reader.size()))
        return QStringLiteral("无法读取图片尺寸或图片超过 2400 万像素；可切换 PNG/JPG 或缩小后重试");
    const QImage original = reader.read();
    if (original.isNull() || !validSize(original.size()))
        return QStringLiteral("无法解码当前预览，请切换为 PNG/JPG 后重试");

    if (!plainAbsolutePath(folder) || !QDir().mkpath(folder) || !plainAbsolutePath(folder))
        return QStringLiteral("无法创建本机壁纸保存目录");
    const QDir directory(folder);
    const auto previous = directory.entryInfoList({QStringLiteral("Wallpaper-*.bmp")}, QDir::Files | QDir::NoSymLinks);
    qint64 bytes = 0;
    for (const auto &entry : previous) {
        if (entry.size() >= maxStoredBytes || bytes > maxStoredBytes - entry.size())
            return QStringLiteral("壁纸副本目录已满，请先在 Windows 个性化更换背景，再整理旧副本");
        bytes += entry.size();
    }
    // Reserve space conservatively: Qt writes a 24/32-bit uncompressed BMP.
    if (previous.size() >= maxStoredFiles ||
        bytes > maxStoredBytes - (qint64(original.width()) * original.height() * 4 + 4096))
        return QStringLiteral("壁纸副本目录已满，请先在 Windows 个性化更换背景，再整理旧副本");

    QImage canvas(original.size(), QImage::Format_RGB32);
    if (canvas.isNull())
        return QStringLiteral("无法创建壁纸图像，内存不足");
    canvas.fill(QColor(24, 28, 36));
    {
        QPainter painter(&canvas);
        painter.drawImage(QPoint(0, 0), original);
    }
    QTemporaryFile persistent(directory.filePath(QStringLiteral("Wallpaper-XXXXXX.bmp")));
    if (!persistent.open())
        return QStringLiteral("无法保存壁纸副本");
    QImageWriter writer(&persistent, "bmp");
    if (!writer.write(canvas) || !persistent.flush())
        return QStringLiteral("无法保存壁纸副本");
    const auto path = persistent.fileName();
    persistent.close();

    const auto error = set(path);
    if (error.isEmpty())
        persistent.setAutoRemove(false);
    // On failure QTemporaryFile removes only the new file; never delete a prior wallpaper.
    return error;
}

QString apply(const QString &imagePath)
{
#ifdef Q_OS_WIN
    const auto localData = QStandardPaths::writableLocation(QStandardPaths::AppLocalDataLocation);
    if (localData.isEmpty())
        return QStringLiteral("无法定位本机壁纸保存目录");
    return prepareAndSet(imagePath, QDir(localData).filePath(QStringLiteral("Wallpapers")), [](const QString &path) -> QString {
        auto native = QDir::toNativeSeparators(path).toStdWString();
        // SPI_SETDESKWALLPAPER takes a writable void pointer in the Win32 signature.
        if (!::SystemParametersInfoW(SPI_SETDESKWALLPAPER, 0, native.data(),
                                     SPIF_UPDATEINIFILE | SPIF_SENDCHANGE)) {
            const auto code = ::GetLastError();
            return QStringLiteral("Windows 未接受壁纸设置，请检查系统个性化或组织策略（错误 %1）").arg(qulonglong(code));
        }
        return {};
    });
#else
    Q_UNUSED(imagePath);
    return QStringLiteral("设置桌面壁纸仅支持 Windows");
#endif
}
}
