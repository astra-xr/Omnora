import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtTest
import "../../desktop/qml" as C

Item {
    id: testRoot
    width: 684
    height: 510
    property var selected: provider.tools[0]
    property string value: ""
    QtObject {
        id: provider
        property var tools: [
            {id: "pdf.reverse_pages", label: "倒序整理页面", description: "按逆序输出", params: []},
            {id: "pdf.rotate", label: "旋转 PDF 页面", description: "另存副本", params: []}
        ]
        function helpEntry(id) {
            if (!id.startsWith("pdf.") && id !== "page.viewer") return {}
            const second = id === "pdf.rotate"
            return {summary: second ? "旋转指定页面，不改原件。" : "文档 <img src='noop.png'> 只显示文字",
                    formats: id === "page.viewer" ? "本地文档" : "",
                    steps: [second ? "输入角度" : "选入 PDF 然后检查顺序", "选择目录后生成副本"],
                    scenarios: ["反序扫描"], cautions: ["确认原始顺序"], limits: ["不能处理未知密码的加密文件"],
                    tips: {angle: "按需要选择 90、180 或 270 度。"},
                    params: [{label: "查找", detail: "Ctrl+F 定位可选文字。"}]}
        }
        function helpParameters(tool) {
            return [{key:"password", label:"文档密码", kind:"password", detail:"不得出现在说明中的值", tip:"填写文档已有密码。"},
                    {key:"angle", label:"旋转角度", kind:"choice", detail:"90、180、270 度可选", tip:"向右旋转"}]
        }
        function helpFormat(tool) { return "输入 PDF（.pdf）" }
        function helpTip(tool, key) { return helpEntry(tool.id).tips[key] || "" }
    }
    Rectangle { anchors.fill: parent; color: C.Theme.canvas }
    ColumnLayout {
        width: 240
        anchors.left: parent.left
        anchors.leftMargin: 15
        anchors.top: parent.top
        anchors.topMargin: 10
        C.ToolHelp {
            id: guide
            Layout.fillWidth: true
            provider: provider
            tool: testRoot.selected
        }
        C.ToolParameterEditor {
            id: editor
            Layout.fillWidth: true
            parameter: ({key: "angle", label: "旋转角度", kind: "choice", choices: ["90", "180", "270"]})
            value: testRoot.value
            hint: provider.helpTip(testRoot.selected, parameter.key)
            onEdited: value => testRoot.value = value
        }
        C.ToolParameterEditor {
            id: hidden
            Layout.fillWidth: true
            parameter: ({key: "flag", label: "未知选项", kind: "bool"})
            value: "false"
        }
    }
    C.SurfaceDialog {
        id: dialog
        helpProvider: provider
        helpId: "page.viewer"
        title: "万能文档查看器"
        anchors.centerIn: Overlay.overlay
        width: 380
        height: 280
        modal: true
        contentItem: Label { text:"文档仍留在这里" }
    }
    TestCase {
        name: "ToolHelp"
        when: windowShown
        function init() { C.Theme.dark = true; testRoot.selected = provider.tools[0]; testRoot.value = "90"; guide.expanded = false }
        function cleanup() { dialog.close() }
        function child(base, name) {
            const found = findChild(base, name)
            verify(!!found, name)
            return found
        }
        function test_expandAndChangeTool() {
            const summary = child(guide, "toolHelpSummary")
            compare(summary.textFormat, Text.PlainText)
            compare(summary.text, "文档 <img src='noop.png'> 只显示文字")
            verify(!guide.expanded)
            const loader = child(guide, "toolHelpDetails")
            verify(!loader.active)
            keyClick(Qt.Key_Tab)
            child(guide, "toolHelpToggle").forceActiveFocus()
            keyClick(Qt.Key_Space)
            tryCompare(guide, "expanded", true)
            verify(loader.active)
            tryVerify(() => loader.item.height > 80)
            verify(loader.width <= 240)
            testRoot.selected = provider.tools[1]
            tryCompare(guide, "expanded", false)
            compare(summary.text, "旋转指定页面，不改原件。")
        }
        function test_parameterTipAndEditor() {
            const control = editor.control
            verify(!!control)
            const button = child(editor, "toolParameterHelpButton")
            verify(button.visible)
            compare(control.Accessible.description, editor.hint)
            mouseMove(testRoot, 300, 250)
            mouseMove(control)
            wait(530)
            const tip = child(editor, "toolParameterHelpTip")
            tryCompare(tip, "visible", true)
            compare(tip.text, editor.hint)
            compare(child(tip, "toolParameterHelpText").textFormat, Text.PlainText)
            control.forceActiveFocus()
            keyClick(Qt.Key_Down)
            compare(testRoot.value, "180")
            verify(!child(hidden, "toolParameterHelpButton").visible)
        }
        function test_standaloneDialogHelp() {
            C.Theme.dark = false
            dialog.open()
            tryCompare(dialog, "opened", true)
            const subtitle = child(dialog, "workbenchHelpSummary")
            verify(subtitle.visible)
            const button = child(dialog, "toolHelpButton")
            mouseClick(button)
            tryVerify(() => !!findChild(button, "toolHelpPopup"))
            const popup = child(button, "toolHelpPopup")
            tryCompare(popup, "opened", true)
            verify(dialog.visible)
            const scroll = child(popup, "toolHelpScroll")
            verify(scroll.clip)
            keyClick(Qt.Key_Escape)
            tryVerify(() => !findChild(button, "toolHelpPopup"))
            verify(dialog.visible)
        }
    }
}
