#pragma once

#include <QByteArrayView>
#include <QDebug>
#include <QGuiApplication>
#include <QStringView>
#include <utility>

namespace SelfTest::ExcerptClipboard {
// Place both acquiring the clipboard and invoking the real copy action inside
// the callback: even reading/restoring the former "text" can destroy image,
// file-list, HTML or delayed-rendered formats belonging to another process.
template<class Check>
bool whenAllowed(QStringView platform, QByteArrayView optIn, const char *stage, Check &&check)
{
    if (platform != u"offscreen" && optIn != QByteArrayView("1")) {
        qInfo() << "SKIP clipboard" << stage << "on" << platform
                << "(dedicated test desktop only; set OMNORA_VERIFY_EXCERPT_CLIPBOARD=1)";
        return true;
    }
    if (!std::forward<Check>(check)()) return false;
    qInfo() << "PASS clipboard" << stage << "on" << platform << "(same process)";
    return true;
}

template<class Check>
bool verify(const char *stage, Check &&check)
{
    return whenAllowed(QGuiApplication::platformName(), qgetenv("OMNORA_VERIFY_EXCERPT_CLIPBOARD"),
                       stage, std::forward<Check>(check));
}
} // namespace SelfTest::ExcerptClipboard
