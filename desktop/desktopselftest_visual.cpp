#include "desktopselftest_helpers.h"
#include "controller.h"

#include <QCoreApplication>
#include <QDebug>
#include <QDir>
#include <QEventLoop>
#include <QImage>
#include <QMouseEvent>
#include <QQmlApplicationEngine>
#include <QQuickItem>
#include <QQuickWindow>
#include <QTimer>

namespace SelfTest {
namespace {
void frameSettle(int ms = 220)
{
    QEventLoop loop;
    QTimer::singleShot(ms, &loop, &QEventLoop::quit);
    loop.exec();
}
}

bool verifyVisualUi(QQmlApplicationEngine &engine, QObject *root, Controller &controller)
{
    auto *window = qobject_cast<QQuickWindow *>(root);
    if (!window) return false;
    auto qml = engine.newQObject(root);
    auto fail = [](const char *stage) {
        qWarning() << "Production visual check failed:" << stage;
        return false;
    };
    const QString folder = qEnvironmentVariable("OMNORA_VERIFY_VISUAL_CAPTURES");
    if (!folder.isEmpty() && !QDir().mkpath(folder)) return fail("create screenshot directory");
    auto snap = [&](const QString &name) {
        frameSettle();
        const QImage frame = window->grabWindow();
        return !frame.isNull() && (folder.isEmpty() || frame.save(QDir(folder).filePath(name + ".png")));
    };
    auto go = [&](const char *method, const QString &arg) {
        return invokeQml(qml, method, {QJSValue(arg)});
    };
    const auto jobs = controller.jobs().size();
    const auto inputs = qml.property("inputs").toVariant();
    window->resize(1440, 880);
    qml.setProperty("themeMode", "light");
    if (!go("showCategory", QStringLiteral("常用")) ||
        !waitForVerification([&] {
            auto *scene = root->findChild<QQuickItem *>("productionVisualScene");
            auto *visual = root->findChild<QQuickItem *>("productionVisuals");
            return scene && scene->isVisible() && scene->width() > 200 &&
                   visual && visual->property("renderMode").toString() == QStringLiteral("cached-textured");
        }) || !snap("01-production-home-light"))
        return fail("formal shared scene and home surface");
    if (!go("showCategory", QStringLiteral("全部工具")) ||
        !waitForVerification([&] {
            auto *ribbon = root->findChild<QQuickItem *>("workspaceCategories");
            return ribbon && ribbon->isVisible() && ribbon->width() > 60;
        }) || !snap("02-production-catalog-light"))
        return fail("real tools category glass ribbon");
    auto *catalog = root->findChild<QQuickItem *>("workspaceCategories");
    auto *picture = catalog->findChild<QQuickItem *>(QStringLiteral("workspaceCategory-图片"));
    // Qt Repeater visual delegates may not be QObject descendants of the tray.
    if (!picture) {
        const auto findVisual = [](auto &&self, QQuickItem *parent, const QString &name) -> QQuickItem * {
            if (parent->objectName() == name) return parent;
            for (auto *child : parent->childItems())
                if (auto *hit = self(self, child, name)) return hit;
            return nullptr;
        };
        picture = findVisual(findVisual, catalog, QStringLiteral("workspaceCategory-图片"));
    }
    if (!picture || !picture->isVisible()) return fail("picture category remains a native button");
    const auto center = picture->mapToScene(QPointF(picture->width()/2,picture->height()/2));
    for (const auto type : {QEvent::MouseButtonPress, QEvent::MouseButtonRelease}) {
        QMouseEvent event(type,center,window->mapToGlobal(center),Qt::LeftButton,
                          type==QEvent::MouseButtonPress?Qt::LeftButton:Qt::NoButton,Qt::NoModifier);
        QCoreApplication::sendEvent(window,&event);
    }
    if (!waitForVerification([&] { return qml.property("category").toString()==QStringLiteral("图片"); },2000))
        return fail("real picture category click still selects its tools");
    qml.setProperty("themeMode", "dark");
    if (!snap("03-production-catalog-dark")) return fail("dark tool catalogue");
    if (!invokeQml(qml, "showAutomation") || !snap("04-production-automation"))
        return fail("automation owns its formal surface");
    if (!go("showSettings", QStringLiteral("appearance")) || !snap("05-production-settings") ||
        root->findChild<QObject *>("openVisualLab") || root->findChild<QObject *>("visualLabLoader") ||
        qml.property("page").toString() != QStringLiteral("settings"))
        return fail("no experimental entry or preview stack");
    window->resize(688, 525);
    qml.setProperty("motionMode", "reduce");
    qml.setProperty("hoverLight", false);
    if (!go("showCategory", QStringLiteral("全部工具")) || !snap("06-production-compact"))
        return fail("compact layout and reduced motion settings");
    auto *tray = root->findChild<QQuickItem *>("workspaceCategories");
    if (!tray || !tray->isVisible() || tray->width() < 40 ||
        tray->mapToScene(QPointF(tray->width(), 0)).x() > window->width()+2)
        return fail("cropped or missing compact category ribbon");
    if (controller.jobs().size()!=jobs || qml.property("inputs").toVariant()!=inputs)
        return fail("theme/navigation altered user inputs or task queue");
    qInfo("Production visual checks passed: formal shared glass, real categories, dark/light shells, settings without experiment, reduced motion and compact layout.");
    return true;
}
} // namespace SelfTest
