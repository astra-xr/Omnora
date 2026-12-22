import QtQuick
import QtQuick.Controls
import QtTest
import "../../desktop/qml" as C
import "../../desktop/qml/ToolNavigation.js" as Nav

Item {
    width: 900
    height: 670

    ApplicationWindow {
        id: win
        visible: true
        width: 684
        height: 510
        property string commandId: ""
        property int activations: 0
        QtObject {
            id: provider
            function helpEntry(id) {
                return { summary: "名称、编号或关键词", steps: Array(15).fill("阅读指南，然后输入名称。"),
                         scenarios: ["查找工作台"], limits: ["不检索文件全文。"] }
            }
        }
        Button {
            id: trigger
            text: "Ctrl K"
            onClicked: palette.show("")
        }
        C.CommandPalette {
            id: palette
            helpProvider: provider
            entries: Nav.workspaceCommands()
            onChosen: entry => { win.commandId = entry.id; win.activations++ }
        }
    }
    TestCase {
        name: "CommandPaletteSession"
        when: windowShown
        function part(name) {
            const item = findChild(palette, name)
            verify(!!item, name)
            return item
        }
        function open() {
            win.requestActivate()
            mouseClick(trigger)
            tryCompare(palette, "opened", true)
            tryCompare(part("commandInput"), "activeFocus", true)
        }
        function cleanup() {
            palette.close()
            tryCompare(palette, "visible", false)
            win.commandId = ""
            win.activations = 0
        }
        function test_longHelpKeepsResultsReachable_data() {
            return [{tag:"minimum", width:684, height:510},
                    {tag:"desktop", width:1180, height:790}]
        }
        function test_longHelpKeepsResultsReachable(data) {
            win.width = data.width
            win.height = data.height
            open()
            const list = part("commandResults")
            const input = part("commandInput")
            const help = part("toolHelp")
            mouseClick(part("toolHelpToggle"))
            tryCompare(help, "expanded", true)
            tryVerify(() => !!list.itemAtIndex(0))
            const scroll = part("commandGuideScroll")
            const viewport = scroll.contentItem
            tryVerify(() => viewport.contentHeight > viewport.height)
            verify(list.height >= list.itemAtIndex(0).height)
            const center = input.mapToItem(win.contentItem, 0, input.height / 2)
            verify(center.y > 0 && center.y < win.height)
            // Wheel over the actual guide; its scroll does not steal result selection.
            mouseWheel(viewport, viewport.width / 2, viewport.height / 2, 0, -120)
            tryVerify(() => viewport.contentY > 0)
            compare(list.currentIndex, 0)
            const row = list.itemAtIndex(0)
            const target = row.mapToItem(win.contentItem, row.width / 2, row.height / 2)
            verify(target.y >= 0 && target.y < win.height)
            mouseClick(row)
            tryCompare(win, "commandId", Nav.workspaceCommands()[0].id)
            compare(win.activations, 1)
            tryCompare(palette, "visible", false)
            open()
            compare(help.expanded, false)
        }
        function test_newSessionAndFilteredKeyboard() {
            open()
            const list = part("commandResults")
            const input = part("commandInput")
            keyClick(Qt.Key_Up)
            tryCompare(list, "currentIndex", list.count - 1)
            keyClick(Qt.Key_Escape)
            tryCompare(palette, "visible", false)
            compare(win.activations, 0)
            open()
            tryCompare(list, "currentIndex", 0)
            tryVerify(() => list.contentY <= list.originY + 1)
            keyClick(Qt.Key_Return)
            tryCompare(palette, "visible", false)
            compare(win.commandId, Nav.workspaceCommands()[0].id)
            compare(win.activations, 1)
            open()
            input.text = "zzzxxyy"
            tryCompare(list, "count", 0)
            keyClick(Qt.Key_Down)
            keyClick(Qt.Key_Return)
            compare(palette.opened, true)
            compare(win.activations, 1)
            input.text = "viewer"
            tryCompare(list, "count", 1)
            keyClick(Qt.Key_Return)
            tryCompare(win, "commandId", "viewer")
            compare(win.activations, 2)
        }
    }
}
