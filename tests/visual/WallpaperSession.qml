// Run by wallpaper_session.cmake. Each named step is a new Qt process using
// only the private copy of this fixture, its PNG and its Appearance settings.
import QtQuick
import QtQuick.Window
import QtCore
import QtTest
import "../../desktop/qml/visual" as V

Item {
    width: 120; height: 80
    Window {
        id: win
        width: 620; height: 360; visible: true
        V.ProductionVisuals { id: scene; width: 256; height: 192 }
        Settings {
            location: Qt.resolvedUrl("session.ini")
            category: "Appearance"
            property alias wallpaper: scene.wallpaperSource
            property alias wallpaperStrength: scene.wallpaperStrength
        }
        V.ProductionTabTray {
            id: tray; x: 12; y: 208
            ui: scene
            labels: ["全部工具", "图片", "PDF"]
            onChosen: index => currentIndex = index
        }
    }
    // On Qt Quick's software backend grabImage() may crop in logical rather
    // than physical coordinates. Sample both scenes at their window origin.
    Window {
        x: win.x + win.width + 12; y: win.y
        width: 256; height: 192; visible: true
        screen: win.screen
        V.ProductionVisuals { id: plain; anchors.fill: parent }
    }
    TestCase {
        name: "WindowWallpaper"
        when: windowShown
        readonly property string image: Qt.resolvedUrl("山海 sample.png").toString()
        readonly property string moved: Qt.resolvedUrl("移走.png").toString()

        function check(source, active, strength) {
            tryCompare(scene, "renderMode", "cached-textured")
            tryCompare(plain, "renderMode", "cached-textured")
            tryVerify(() => plain.Screen.devicePixelRatio === scene.Screen.devicePixelRatio)
            compare(scene.wallpaperSource, source)
            compare(scene.wallpaperStrength, strength)
            tryCompare(scene, "wallpaperActive", active)
            compare(!!scene.wallpaperNotice, !!source && !active)
            // Compare the rendered background to an untouched scene, not just the URL.
            tryVerify(() => grabImage(scene).equals(grabImage(plain)) === !active)
        }
        function test_choose() {
            check("", false, 32)
            verify(scene.chooseWallpaper(image))
            scene.wallpaperStrength = 41
            check(image, true, 41)
        }
        function test_present() {
            check(image, true, 41)
            verify(!scene.chooseWallpaper(moved))
            verify(!!scene.wallpaperNotice)
            verify(scene.wallpaperActive)
            compare(scene.wallpaperSource, image)
            verify(!grabImage(scene).equals(grabImage(plain)))
        }
        function test_missing() {
            check(image, false, 41)
            scene.dark = plain.dark = true
            check(image, false, 41)
        }
        function test_reselect() {
            check(image, false, 41)
            verify(scene.chooseWallpaper(moved))
            check(moved, true, 41)
        }
        function test_reset() {
            check(moved, true, 41)
            verify(scene.chooseWallpaper(""))
            scene.wallpaperStrength = 32
            check("", false, 32)
        }
        function test_default() { check("", false, 32) }
        function test_screens() {
            const screens = Qt.application.screens
            compare(screens.length, 2)
            const lens = findChild(tray, "productionTabSelection")
            for (const index of [0, 1, 0]) {
                const scr = screens[index]
                win.screen = scr
                win.x = scr.virtualX + 40
                win.y = scr.virtualY + 40
                tryVerify(() => win.screen.name === scr.name)
                tryVerify(() => scene.Screen.devicePixelRatio === (index ? 1.5 : 1))
                win.width = index ? 716 : 620
                win.height = index ? 400 : 360
                check(image, true, 41)
                const tab = findChild(tray, "productionCategory-" + tray.labels[index + 1])
                mouseClick(tab)
                tryCompare(tray, "currentIndex", index + 1)
                tryVerify(() => tray.magnify && !lens.moving &&
                          Math.abs(lens.mapToItem(tab, 0, 0).x) < 1 &&
                          Math.abs(lens.width - tab.width) < 1)
                console.log("Window DPI", scene.Screen.devicePixelRatio, win.width, win.height)
            }
        }
    }
}
