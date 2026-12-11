#pragma once

#include <QAbstractNativeEventFilter>
#include <QCoreApplication>
#include <functional>
#include <utility>

#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>

class PowerResumeFilter final : public QAbstractNativeEventFilter {
public:
    explicit PowerResumeFilter(std::function<void()> onResume) : m_onResume(std::move(onResume))
    {
        QCoreApplication::instance()->installNativeEventFilter(this);
    }

    bool nativeEventFilter(const QByteArray &eventType, void *message, qintptr *) override
    {
        if (eventType == "windows_generic_MSG") {
            const auto &event = *static_cast<const MSG *>(message);
            if (event.message == WM_POWERBROADCAST && event.wParam == PBT_APMRESUMEAUTOMATIC)
                m_onResume();
        }
        return false;
    }

private:
    const std::function<void()> m_onResume;
};
