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
#include <QTemporaryDir>
#include <QPainter>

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
    auto *selection = catalog->findChild<QQuickItem *>("productionTabSelection");
    if (!selection || !waitForVerification([&] {
            auto *active = catalog->property("activeTab").value<QQuickItem *>();
            return active && active->objectName() == QStringLiteral("workspaceCategory-图片")
                && !selection->property("moving").toBool()
                && qAbs(selection->mapToItem(active, QPointF()).x()) < 1
                && qAbs(selection->width() - active->width()) < 1;
        }, 3000))
        return fail("category lens settles on the selected button");
    qml.setProperty("themeMode", "dark");
    if (!snap("03-production-catalog-dark")) return fail("dark tool catalogue");
    // Inspect the rendered strokes, not just Image.Ready. A changing SVG URL
    // can leave a transparent frame even when the next image loads promptly.
    auto *scroll = root->findChild<QQuickItem *>("allToolsCatalogScroll");
    auto *viewport = scroll ? scroll->property("contentItem").value<QQuickItem *>() : nullptr;
    if (!viewport || viewport->property("contentHeight").toReal() - viewport->height() < 80)
        return fail("scrollable image tools catalog");
    QList<QQuickItem *> icons;
    const auto collect = [&](auto &&self, QQuickItem *item) -> void {
        if (item->objectName() == QStringLiteral("lineIconImage") && item->isVisible())
            icons.append(item);
        for (auto *child : item->childItems()) self(self, child);
    };
    collect(collect, viewport);
    const QRectF clip = viewport->mapRectToScene(viewport->boundingRect());
    int samples = 0;
    for (int offset : {0, 13, 34, 57, 80, 62, 45, 21, 0}) {
        viewport->setProperty("contentY", offset);
        frameSettle(20);
        const QImage frame = window->grabWindow();
        if (frame.isNull()) return fail("scroll capture");
        const qreal scale = frame.width() / qreal(window->width());
        int seen = 0;
        for (auto *icon : icons) {
            const auto area = icon->mapRectToScene(icon->boundingRect());
            if (!clip.contains(area) || area.isEmpty()) continue;
            const auto rect = QRectF(area.topLeft() * scale, area.size() * scale)
                                  .toAlignedRect().intersected(frame.rect());
            int strokes = 0;
            for (int y = rect.top(); y <= rect.bottom(); ++y)
                for (int x = rect.left(); x <= rect.right(); ++x)
                    if (qGray(frame.pixel(x, y)) > 160) ++strokes;
            if (strokes < 4) return fail("missing catalog icon during scroll");
            ++seen;
        }
        if (seen < 4) return fail("catalog icon samples missing");
        samples += seen;
    }
    qInfo() << "Catalog scroll icon samples:" << samples;
    if (!invokeQml(qml, "showAutomation") || !snap("04-production-automation"))
        return fail("automation owns its formal surface");
    if (!go("showSettings", QStringLiteral("appearance")) || !snap("05-production-settings") ||
        root->findChild<QObject *>("openVisualLab") || root->findChild<QObject *>("visualLabLoader") ||
        qml.property("page").toString() != QStringLiteral("settings"))
        return fail("no experimental entry or preview stack");
    auto *visual = root->findChild<QQuickItem *>("productionVisuals");
    auto *picker = root->findChild<QQuickItem *>("chooseWindowWallpaper");
    if (!visual || !picker || !picker->isVisible()) return fail("wallpaper settings");
    auto ui = engine.newQObject(visual);
    auto choose = [&](const QString &url) {
        return ui.property("chooseWallpaper").callWithInstance(ui, {QJSValue(url)}).toBool();
    };
    QTemporaryDir photos;
    if (!photos.isValid()) return fail("wallpaper fixture directory");
    const auto path = photos.filePath(QStringLiteral("山海.png"));
    const auto url = QUrl::fromLocalFile(path).toString();
    QImage photo(960, 500, QImage::Format_RGB32);
    {
        QPainter painter(&photo);
        QLinearGradient gradient(0, 0, 960, 340);
        gradient.setColorAt(0, QColor("#366dcc"));
        gradient.setColorAt(.55, QColor("#896dd5"));
        gradient.setColorAt(1, QColor("#ed9872"));
        painter.fillRect(photo.rect(), gradient);
        painter.setBrush(QColor("#ffdc97"));
        painter.setPen(Qt::NoPen);
        painter.drawEllipse(QPoint(750, 190), 89, 89);
    }
    auto *strength = root->findChild<QQuickItem *>("windowWallpaperStrength");
    const auto defaultMuted = root->property("muted");
    if (!strength || strength->isVisible()) return fail("no wallpaper strength without a photo");
    const QImage before = window->grabWindow();
    if (!photo.save(path) || !choose(url) || !snap("07-wallpaper") ||
        !strength->isVisible() || root->property("muted") == defaultMuted ||
        before == window->grabWindow() || ui.property("wallpaperSource").toString() != url)
        return fail("apply wallpaper");
    if (choose(url + ".missing") || ui.property("wallpaperSource").toString() != url ||
        ui.property("wallpaperNotice").toString().isEmpty())
        return fail("reject missing wallpaper without changing selection");
    // A saved URL (as opposed to a rejected picker choice) may point to a
    // missing photo. Keep that preference while restoring the plain theme.
    ui.setProperty("wallpaperSource", url + ".missing");
    if (ui.property("wallpaperActive").toBool() || strength->isVisible() ||
        ui.property("wallpaperSource").toString() != url + ".missing" ||
        root->property("muted") != defaultMuted || !choose(url) || !strength->isVisible())
        return fail("missing saved wallpaper contrast and recovery");
    // Check the composed pixels, including any background behind the catalog.
    // A translucent child on top of a solid parent must fail this regression.
    auto *side = root->findChild<QQuickItem *>("allToolsCatalog");
    if (!go("showCategory", QStringLiteral("全部工具")) || !side ||
        !side->setProperty("filterMode", QStringLiteral("recent")) ||
        !snap("08-wallpaper-catalog-dark") || !side->isVisible())
        return fail("catalog wallpaper scene");
    const QPointF sample = side->mapToScene(QPointF(side->width() * .65, side->height() * .80));
    auto sampleRail = [&]() {
        const auto frame = window->grabWindow();
        return frame.pixelColor(qRound(sample.x() * frame.width() / window->width()),
                                qRound(sample.y() * frame.height() / window->height()));
    };
    const auto photoTint = sampleRail();
    if (!choose("") || !ui.property("wallpaperSource").toString().isEmpty() ||
        !ui.property("wallpaperNotice").toString().isEmpty())
        return fail("reset wallpaper");
    frameSettle();
    const auto plainTint = sampleRail();
    if (!photoTint.isValid() || !plainTint.isValid() ||
        qAbs(photoTint.red() - plainTint.red()) + qAbs(photoTint.green() - plainTint.green())
        + qAbs(photoTint.blue() - plainTint.blue()) < 24)
        return fail("wallpaper hidden behind the tools sidebar");
    qml.setProperty("themeMode", "light");
    if (!choose(url) || !snap("09-wallpaper-catalog-light") || !choose(""))
        return fail("light catalog wallpaper scene");
    side->setProperty("filterMode", QStringLiteral("all"));
    qml.setProperty("themeMode", "dark");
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
