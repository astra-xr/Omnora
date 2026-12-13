#pragma once

#include <QString>
#include <functional>

namespace DesktopWallpaper {
using Setter = std::function<QString(const QString &)>;

bool supported();
QString apply(const QString &imagePath);
QString prepareAndSet(const QString &imagePath, const QString &folder, const Setter &set);
}
