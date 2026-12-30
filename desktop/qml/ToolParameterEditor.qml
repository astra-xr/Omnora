pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

GridLayout {
    id: editor
    objectName: "toolParameterEditor"
    required property var parameter
    property var value
    property string hint: ""
    property var choiceLabels: parameter?.choices || []
    property bool inlineLabel: false
    property int labelWidth: 160
    property bool defaultChoice: true
    property string assistanceLabel: ""
    property bool assistanceReady: false
    readonly property var control: input.item
    signal edited(string value)
    signal assistanceRequested()
    columns: inlineLabel ? 2 : 1
    rowSpacing: 3
    columnSpacing: 8

    RowLayout {
        Layout.fillWidth: true
        Layout.preferredWidth: editor.inlineLabel ? editor.labelWidth : -1
        spacing: 3
        Label {
            Layout.fillWidth: true
            text: editor.parameter?.label || ""
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            color: Theme.ink
        }
        GlowButton {
            id: info
            objectName: "toolParameterHelpButton"
            visible: !!editor.hint
            compact: true
            quiet: true
            text: "?"
            Accessible.name: qsTr("说明：%1").arg(editor.parameter?.label || "")
            Accessible.description: editor.hint
            onClicked: reveal.restart()
        }
    }
    RowLayout {
        Layout.fillWidth: true
        spacing: 4
        Loader {
            id: input
            Layout.fillWidth: true
            sourceComponent: editor.parameter?.kind === "choice" ? choice :
                             editor.parameter?.kind === "bool" ? flag : field
        }
        GlowButton {
            objectName: "toolParameterAssist_" + (editor.parameter?.key || "")
            visible: !!editor.assistanceLabel
            enabled: editor.assistanceReady
            compact: true
            quiet: true
            text: editor.assistanceLabel
            Accessible.name: qsTr("%1：%2").arg(editor.parameter?.label || "").arg(text)
            Accessible.description: enabled ? qsTr("只读取预览，确认后修改这一个参数。") :
                                              qsTr("请先选择符合此工具的输入文件。")
            onClicked: editor.assistanceRequested()
        }
    }
    Timer { id: reveal; interval: 9000; repeat: false }
    onParameterChanged: reveal.stop()
    ToolHelpTip {
        // ToolHelpTip is zero-size; keep it out of the grid cell allocation.
        parent: input
        target: input.item
        description: editor.hint
        requested: reveal.running || info.hovered
    }
    Component {
        id: choice
        ComboBox {
            hoverEnabled: !!editor.hint
            readonly property var values: editor.parameter.choices || []
            model: editor.choiceLabels
            currentIndex: {
                const index = values.indexOf(String(editor.value ?? ""))
                return editor.defaultChoice ? Math.max(0, index) : index
            }
            Accessible.name: editor.parameter.label
            Accessible.description: editor.hint
            onActivated: index => editor.edited(values[index])
        }
    }
    Component {
        id: flag
        CheckBox {
            hoverEnabled: !!editor.hint
            checked: String(editor.value) === "true"
            Accessible.name: editor.parameter.label
            Accessible.description: editor.hint
            onToggled: editor.edited(checked ? "true" : "false")
        }
    }
    Component {
        id: field
        TextField {
            hoverEnabled: !!editor.hint
            text: String(editor.value ?? "")
            placeholderText: editor.parameter.key === "terms" ? "仅限本次任务，不保存到预设或工作流" : ""
            inputMethodHints: editor.parameter.key === "terms" || editor.parameter.kind === "password"
                              ? Qt.ImhSensitiveData | Qt.ImhNoPredictiveText : Qt.ImhNone
            echoMode: editor.parameter.kind === "password" ? TextInput.Password : TextInput.Normal
            Accessible.name: editor.parameter.label
            Accessible.description: editor.hint
            onTextEdited: editor.edited(text)
        }
    }
}
