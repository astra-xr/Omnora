import QtQuick
import QtQuick.Controls
import QtTest
import "../../desktop/qml" as C
import "../../desktop/qml/ToolNavigation.js" as Navigation

Item {
    width: 900
    height: 680

    ApplicationWindow {
        id: win
        width: 820
        height: 620
        visible: true
        property string chosen: ""
        C.SurfaceMenu {
            id: staticMenu
            MenuItem { id: normalRow; text: "模板" }
            MenuItem { id: resizingRow; text: "文件" }
        }
        C.GlowButton {
            id: trigger
            anchors.right: parent.right
            anchors.rightMargin: 8
            anchors.top: parent.top
            text: "工作台"
            glyph: "grid"
            onClicked: menu.open()
            C.SurfaceMenu {
                id: menu
                y: trigger.height + 3
                Repeater {
                    model: Navigation.workspaceCommands()
                    delegate: MenuItem {
                        required property var modelData
                        text: modelData.label
                        onTriggered: win.chosen = modelData.id
                    }
                }
            }
        }
    }

    TestCase {
        name: "SurfaceMenuGeometry"
        when: windowShown

        function cleanup() {
            menu.close()
            staticMenu.close()
            resizingRow.text = "文件"
            tryCompare(menu, "visible", false)
            win.chosen = ""
        }

        function test_staticItemsAndChangingLabel() {
            win.width = 900
            staticMenu.open()
            tryCompare(staticMenu, "opened", true)
            const initial = staticMenu.width
            verify(normalRow.width >= normalRow.implicitContentWidth)
            resizingRow.text = "Long dynamic menu label ".repeat(3)
            tryVerify(() => staticMenu.width > initial)
            verify(resizingRow.width >= resizingRow.implicitContentWidth + resizingRow.leftPadding
                                        + resizingRow.rightPadding)
            resizingRow.text = "文件"
            tryCompare(staticMenu, "width", initial)
        }

        function test_itemsAreVisibleAndClickable_data() {
            return [{tag: "narrow", windowWidth: 640}, {tag: "wide", windowWidth: 1150}]
        }

        function test_itemsAreVisibleAndClickable(data) {
            win.width = data.windowWidth
            win.requestActivate()
            waitForRendering(trigger)
            mouseClick(trigger)
            tryCompare(menu, "opened", true)
            const commands = Navigation.workspaceCommands()
            const target = commands.find(command => command.id === "viewer")
            verify(!!target)
            let viewer = null
            for (let i = 0; i < commands.length; ++i) {
                const row = menu.itemAt(i)
                verify(!!row)
                compare(row.text, commands[i].label)
                if (row.text === target.label) viewer = row
            }
            verify(!!viewer)
            // An opened popup with a 0 px row is not a usable menu.
            verify(viewer.width >= viewer.implicitContentWidth + viewer.leftPadding + viewer.rightPadding,
                   "popup width=" + menu.width + ", viewer row width=" + viewer.width +
                   ", text width=" + viewer.implicitContentWidth + ", entries=" + menu.count)
            const corner = viewer.mapToItem(win.contentItem, 0, 0)
            verify(corner.x >= -1 && corner.x + viewer.width <= win.contentItem.width + 1)
            mouseClick(viewer)
            tryCompare(win, "chosen", "viewer")
            tryCompare(menu, "visible", false)
            mouseClick(trigger)
            tryCompare(menu, "opened", true)
            keyClick(Qt.Key_Escape)
            tryCompare(menu, "visible", false)
        }
    }
}
