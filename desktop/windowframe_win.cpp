#include "windowframe_win.h"

#include <QCoreApplication>
#include <QDebug>
#include <QQuickItem>
#include <QQuickWindow>
#include <cmath>

#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <commctrl.h>
#include <dwmapi.h>
#include <windowsx.h>

namespace {
constexpr UINT_PTR frameId = 1;

struct ResizeBorder {
    int horizontal;
    int vertical;
};

ResizeBorder resizeBorder(HWND hwnd)
{
    const auto dpi = GetDpiForWindow(hwnd);
    const auto padding = GetSystemMetricsForDpi(SM_CXPADDEDBORDER, dpi);
    return {GetSystemMetricsForDpi(SM_CXSIZEFRAME, dpi) + padding,
            GetSystemMetricsForDpi(SM_CYSIZEFRAME, dpi) + padding};
}

LRESULT hitTest(HWND hwnd, LPARAM position, const QQuickWindow &window, const QQuickItem &dragArea)
{
    if (IsIconic(hwnd))
        return HTCLIENT;

    POINT point{GET_X_LPARAM(position), GET_Y_LPARAM(position)};
    if (!IsZoomed(hwnd)) {
        RECT frame{};
        GetWindowRect(hwnd, &frame);
        const auto border = resizeBorder(hwnd);
        const bool left = point.x < frame.left + border.horizontal;
        const bool right = point.x >= frame.right - border.horizontal;
        if (point.y < frame.top + border.vertical)
            return left ? HTTOPLEFT : right ? HTTOPRIGHT : HTTOP;
        if (point.y >= frame.bottom - border.vertical)
            return left ? HTBOTTOMLEFT : right ? HTBOTTOMRIGHT : HTBOTTOM;
        if (left || right)
            return left ? HTLEFT : HTRIGHT;
    }

    ScreenToClient(hwnd, &point);
    const auto scale = window.devicePixelRatio();
    const auto local = dragArea.mapFromScene({point.x / scale, point.y / scale});
    return dragArea.isEnabled() && dragArea.contains(local) ? HTCAPTION : HTCLIENT;
}

void extendFrame(HWND hwnd)
{
    const MARGINS margins{1, 1, 1, 1};
    DwmExtendFrameIntoClientArea(hwnd, &margins);
}

LRESULT CALLBACK windowFrameProc(HWND hwnd, UINT message, WPARAM wParam, LPARAM lParam,
                                 UINT_PTR id, DWORD_PTR data)
{
    const auto &dragArea = *reinterpret_cast<QQuickItem *>(data);
    switch (message) {
    case WM_NCCALCSIZE:
        // Qt was told the window is frameless before HWND creation. Let the
        // entire HWND remain client area when Windows applies the resize style.
        return 0;
    case WM_GETMINMAXINFO: {
        const auto result = DefSubclassProc(hwnd, message, wParam, lParam);
        MONITORINFO monitor{sizeof(MONITORINFO)};
        if (GetMonitorInfoW(MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST), &monitor)) {
            auto &limits = *reinterpret_cast<MINMAXINFO *>(lParam);
            const auto &work = monitor.rcWork;
            const auto &screen = monitor.rcMonitor;
            limits.ptMaxPosition = {work.left - screen.left, work.top - screen.top};
            limits.ptMaxSize = {work.right - work.left, work.bottom - work.top};
        }
        return result;
    }
    case WM_NCHITTEST:
        if (const auto *window = dragArea.window())
            return hitTest(hwnd, lParam, *window, dragArea);
        break;
    case WM_DWMCOMPOSITIONCHANGED:
        extendFrame(hwnd);
        break;
    case WM_NCDESTROY:
        RemoveWindowSubclass(hwnd, windowFrameProc, id);
        break;
    }
    return DefSubclassProc(hwnd, message, wParam, lParam);
}

LPARAM screenPosition(HWND hwnd, QPoint point)
{
    POINT screen{point.x(), point.y()};
    ClientToScreen(hwnd, &screen);
    return MAKELPARAM(screen.x, screen.y);
}

LRESULT hitAt(HWND hwnd, QPoint point)
{
    return SendMessageW(hwnd, WM_NCHITTEST, 0, screenPosition(hwnd, point));
}

bool rendersToClientEdges(HWND hwnd, const QQuickWindow &window)
{
    RECT client{}, frame{};
    if (!GetClientRect(hwnd, &client) || !GetWindowRect(hwnd, &frame))
        return false;
    const QSize nativeSize(client.right - client.left, client.bottom - client.top);
    const QSize outerSize(frame.right - frame.left, frame.bottom - frame.top);
    const auto scale = window.devicePixelRatio();
    const QSize rendered(qRound(window.width() * scale), qRound(window.height() * scale));
    // Qt can round the logical dimensions when a physical pixel falls between them.
    const int tolerance = static_cast<int>(std::ceil(scale));
    const bool passes = outerSize == nativeSize && std::abs(rendered.width() - nativeSize.width()) <= tolerance &&
                        std::abs(rendered.height() - nativeSize.height()) <= tolerance;
    if (!passes)
        qWarning() << "Client area does not match the rendered window:" << outerSize << nativeSize
                   << rendered << "DPI scale:" << scale;
    return passes;
}
}

bool installWindowFrame(QQuickWindow &window)
{
    auto *dragArea = window.findChild<QQuickItem *>("windowDragArea");
    if (!dragArea)
        return false;

    // Starting with Qt's regular frame leaves cached non-client margins even
    // after Windows reports a full client area, which slices the scene at high DPI.
    const auto flags = window.flags();
    window.setFlags(flags | Qt::FramelessWindowHint);
    const auto hwnd = reinterpret_cast<HWND>(window.winId());
    if (!SetWindowSubclass(hwnd, windowFrameProc, frameId, reinterpret_cast<DWORD_PTR>(dragArea))) {
        window.setFlags(flags);
        return false;
    }

    constexpr LONG_PTR nativeControls = WS_THICKFRAME | WS_SYSMENU | WS_MAXIMIZEBOX | WS_MINIMIZEBOX;
    SetLastError(ERROR_SUCCESS);
    const auto style = GetWindowLongPtrW(hwnd, GWL_STYLE);
    if (!SetWindowLongPtrW(hwnd, GWL_STYLE, style | nativeControls) && GetLastError() != ERROR_SUCCESS) {
        RemoveWindowSubclass(hwnd, windowFrameProc, frameId);
        window.setFlags(flags);
        return false;
    }

    QObject::connect(dragArea, &QObject::destroyed, &window, [hwnd] {
        RemoveWindowSubclass(hwnd, windowFrameProc, frameId);
    });
    extendFrame(hwnd);
    const DWM_WINDOW_CORNER_PREFERENCE corners = DWMWCP_ROUND;
    DwmSetWindowAttribute(hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, &corners, sizeof(corners));
    const COLORREF border = DWMWA_COLOR_NONE;
    DwmSetWindowAttribute(hwnd, DWMWA_BORDER_COLOR, &border, sizeof(border));
    SetWindowPos(hwnd, nullptr, 0, 0, 0, 0,
                 SWP_FRAMECHANGED | SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE);
    return true;
}

void toggleNativeMaximize(QWindow &window)
{
    // Frameless QWindows use Qt's synthetic maximization. Use the same native
    // state change as a caption double-click so restore and the work area agree.
    const auto hwnd = reinterpret_cast<HWND>(window.winId());
    SendMessageW(hwnd, WM_SYSCOMMAND, IsZoomed(hwnd) ? SC_RESTORE : SC_MAXIMIZE, 0);
}

bool verifyWindowFrame(QQuickWindow &window)
{
    auto *area = window.findChild<QQuickItem *>("windowDragArea");
    auto *minimize = window.findChild<QQuickItem *>("minimizeWindowButton");
    auto *maximize = window.findChild<QQuickItem *>("maximizeWindowButton");
    auto *close = window.findChild<QQuickItem *>("closeWindowButton");
    if (!area || !minimize || !maximize || !close) {
        qWarning() << "Window controls unavailable:" << area << minimize << maximize << close;
        return false;
    }

    const auto hwnd = reinterpret_cast<HWND>(window.winId());
    // A smoke test process can start with SW_HIDE in STARTUPINFO. Qt will
    // render it, but Win32 refuses state changes until the HWND is shown.
    if (!IsWindowVisible(hwnd))
        ShowWindow(hwnd, SW_SHOWNOACTIVATE);
    QCoreApplication::processEvents();
    const auto scale = window.devicePixelRatio();
    area->parentItem()->ensurePolished();
    minimize->parentItem()->ensurePolished();
    const auto pointOn = [scale](const QQuickItem *item) {
        return (item->mapToScene({item->width() / 2, item->height() / 2}) * scale).toPoint();
    };
    RECT client{};
    GetClientRect(hwnd, &client);
    const auto caption = hitAt(hwnd, pointOn(area));
    const auto minButton = hitAt(hwnd, pointOn(minimize));
    const auto maxButton = hitAt(hwnd, pointOn(maximize));
    const auto closeButton = hitAt(hwnd, pointOn(close));
    const auto topLeft = hitAt(hwnd, {0, 0});
    const auto bottomRight = hitAt(hwnd, {client.right - 1, client.bottom - 1});
    const auto right = hitAt(hwnd, {client.right - 1, client.bottom / 2});
    if (!rendersToClientEdges(hwnd, window) || !(GetWindowLongPtrW(hwnd, GWL_STYLE) & WS_THICKFRAME) || caption != HTCAPTION ||
        minButton != HTCLIENT || maxButton != HTCLIENT || closeButton != HTCLIENT ||
        topLeft != HTTOPLEFT || bottomRight != HTBOTTOMRIGHT || right != HTRIGHT) {
        qWarning() << "Window hit test failed:" << caption << minButton << maxButton << closeButton
                   << topLeft << bottomRight << right << "DPI scale:" << scale << client.right << client.bottom
                   << "title:" << area->size() << pointOn(area)
                   << "buttons:" << minimize->size() << pointOn(minimize) << pointOn(maximize) << pointOn(close)
                   << "visible:" << minimize->isVisible() << window.size();
        return false;
    }

    const auto originalSize = window.size();
    window.resize(originalSize - QSize(29, 27));
    QCoreApplication::processEvents();
    const bool resized = window.size() != originalSize && rendersToClientEdges(hwnd, window);
    window.resize(originalSize);
    QCoreApplication::processEvents();

    const auto matchesMaximizedArea = [&] {
        MONITORINFO monitor{sizeof(MONITORINFO)};
        RECT frame{};
        if (!IsZoomed(hwnd) || window.visibility() != QWindow::Maximized ||
            !GetMonitorInfoW(MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST), &monitor) ||
            !GetWindowRect(hwnd, &frame))
            return false;
        const bool correct = EqualRect(&frame, &monitor.rcWork) && rendersToClientEdges(hwnd, window);
        if (!correct)
            qWarning() << "Maximized frame does not match the monitor work area:"
                       << QRect(QPoint(frame.left, frame.top), QPoint(frame.right, frame.bottom))
                       << QRect(QPoint(monitor.rcWork.left, monitor.rcWork.top),
                                QPoint(monitor.rcWork.right, monitor.rcWork.bottom));
        return correct;
    };
    SendMessageW(hwnd, WM_NCLBUTTONDBLCLK, HTCAPTION, screenPosition(hwnd, pointOn(area)));
    QCoreApplication::processEvents();
    const bool doubleClickMaximized = matchesMaximizedArea() && hitAt(hwnd, pointOn(area)) == HTCAPTION;
    SendMessageW(hwnd, WM_NCLBUTTONDBLCLK, HTCAPTION, screenPosition(hwnd, pointOn(area)));
    QCoreApplication::processEvents();
    const bool doubleClickRestored = !IsZoomed(hwnd) && rendersToClientEdges(hwnd, window);

    if (!QMetaObject::invokeMethod(maximize, "clicked"))
        return false;
    QCoreApplication::processEvents();
    const bool maximized = matchesMaximizedArea() && hitAt(hwnd, pointOn(area)) == HTCAPTION;
    if (!QMetaObject::invokeMethod(maximize, "clicked"))
        return false;
    QCoreApplication::processEvents();
    const bool restored = !IsZoomed(hwnd) && hitAt(hwnd, {0, 0}) == HTTOPLEFT && rendersToClientEdges(hwnd, window);
    if (!QMetaObject::invokeMethod(minimize, "clicked"))
        return false;
    QCoreApplication::processEvents();
    const bool minimized = IsIconic(hwnd);
    window.showNormal();
    QCoreApplication::processEvents();
    const bool passed = resized && doubleClickMaximized && doubleClickRestored && maximized && restored &&
                        minimized && !IsIconic(hwnd) && rendersToClientEdges(hwnd, window);
    if (passed)
        qInfo() << "Window frame checks passed at scale" << window.devicePixelRatio()
                << ": client edges, resize, caption, buttons, maximize, restore and minimize.";
    else
        qWarning() << "Window transitions failed:" << resized << doubleClickMaximized << doubleClickRestored
                   << maximized << restored << minimized << !IsIconic(hwnd);
    return passed;
}
