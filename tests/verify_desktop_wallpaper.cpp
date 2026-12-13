#include "desktopwallpaper.h"

#include <QCoreApplication>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QImage>
#include <QTemporaryDir>

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    QTemporaryDir temp;
    if (!temp.isValid())
        return 1;
    const QString src = temp.filePath(QStringLiteral("中文和空格 原.png"));
    const QString cache = temp.filePath("Wallpapers");
    QImage image(17, 11, QImage::Format_ARGB32);
    image.fill(Qt::transparent);
    image.setPixelColor(1, 1, QColor(255, 20, 0));
    if (!image.save(src))
        return 2;
    QString applied;
    const auto verifyImage = [&](const QString &path) -> QString {
        const QImage staged(path);
        if (!path.endsWith(".bmp") || staged.isNull() || staged.size() != image.size() ||
            staged.pixelColor(1, 1) != QColor(255, 20, 0) ||
            staged.pixelColor(0, 0) != QColor(24, 28, 36))
            return "invalid BMP";
        applied = path;
        return {};
    };
    if (!DesktopWallpaper::prepareAndSet(src, cache, verifyImage).isEmpty() || !QFileInfo(applied).isFile())
        return 3;
    const auto current = applied;
    QString failedCopy;
    const auto fakeFailure = [&](const QString &path) -> QString {
        failedCopy = path;
        return "Windows refused";
    };
    if (DesktopWallpaper::prepareAndSet(src, cache, fakeFailure) != "Windows refused" ||
        failedCopy == current || QFileInfo::exists(failedCopy) || !QFileInfo::exists(current))
        return 4;
    if (DesktopWallpaper::prepareAndSet(temp.filePath("nonexistent.png"), cache, verifyImage).isEmpty() ||
        applied != current)
        return 5;
    QFile corrupt(temp.filePath("invalid.png"));
    if (!corrupt.open(QIODevice::WriteOnly) || corrupt.write("not an image") < 1)
        return 6;
    corrupt.close();
    if (DesktopWallpaper::prepareAndSet(corrupt.fileName(), cache, verifyImage).isEmpty() || applied != current)
        return 7;
    if (QImage(src).pixelColor(0, 0).alpha() != 0 || QDir(cache).entryList(QDir::Files).size() != 1)
        return 8;
#ifndef Q_OS_WIN
    if (DesktopWallpaper::supported() || DesktopWallpaper::apply(src).isEmpty())
        return 9;
    const auto alias = temp.filePath("alias.png");
    if (!QFile::link(src, alias) || DesktopWallpaper::prepareAndSet(alias, cache, verifyImage).isEmpty())
        return 10;
#endif
    for (int i = 0; i < 31; ++i) {
        QFile entry(QDir(cache).filePath(QStringLiteral("Wallpaper-extra-%1.bmp").arg(i)));
        if (!entry.open(QIODevice::WriteOnly))
            return 11;
    }
    if (DesktopWallpaper::prepareAndSet(src, cache, verifyImage).isEmpty() || applied != current ||
        QDir(cache).entryList(QDir::Files).size() != 32)
        return 12;
    return 0;
}
