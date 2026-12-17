pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "ViewerTools.js" as Tools

RowLayout {
    id: controls
    required property var stream
    required property var encodings
    required property string encoding
    required property string encodingLabel
    required property bool canOverride
    required property bool waiting
    property string encodingHelp: ""
    signal offsetChosen(double offset)
    signal variantChosen(string mode, string encoding)
    signal cancelled()

    readonly property var formats: [{key: "auto", name: "自动格式"}, {key: "text", name: "纯文本"},
                                     {key: "hex", name: "十六进制"}]

    spacing: 5
    ViewerChoice {
        id: format
        objectName: "viewerFallback"
        visible: controls.canOverride
        enabled: !controls.waiting
        Layout.preferredWidth: 116
        model: controls.formats.map(row => row.name)
        currentIndex: controls.stream?.mode === "hex" ? 2 : controls.stream?.mode === "text" ? 1 : 0
        Accessible.name: "查看模式"
        onActivated: index => {
            controls.variantChosen(controls.formats[index].key, index === 2 ? "auto" : controls.encoding)
            currentIndex = Qt.binding(() => controls.stream?.mode === "hex" ? 2 : controls.stream?.mode === "text" ? 1 : 0)
        }
    }
    ViewerChoice {
        id: codec
        objectName: "viewerEncoding"
        hoverEnabled: !!controls.encodingHelp
        Accessible.description: controls.encodingHelp
        ToolHelpTip { target: codec; description: controls.encodingHelp }
        visible: controls.encodings.length > 1
        enabled: !controls.waiting
        Layout.preferredWidth: 122
        model: controls.encodings.map(Tools.encodingName)
        // The auto label remains available when the identified codec is displayed elsewhere.
        currentIndex: Math.max(0, controls.encodings.indexOf(controls.encoding))
        Accessible.name: "文字编码"
        onActivated: index => {
            controls.variantChosen(controls.stream?.mode ? "text" : "auto", controls.encodings[index])
            currentIndex = Qt.binding(() => Math.max(0, controls.encodings.indexOf(controls.encoding)))
        }
    }
    Label {
        visible: !!controls.encodingLabel && controls.stream?.mode !== "hex"
        text: controls.encodingLabel
        textFormat: Text.PlainText
        color: Theme.muted
        elide: Text.ElideRight
        Layout.maximumWidth: 92
    }
    Item { Layout.fillWidth: true }
    Label {
        objectName: "viewerStreamPosition"
        visible: !!controls.stream
        text: controls.stream ? Tools.byteSize(controls.stream.start ?? controls.stream.offset) +
            (controls.stream.end >= 0 ? "–" + Tools.byteSize(controls.stream.end) : "") + " / " +
            Tools.byteSize(controls.stream.total) : ""
        color: Theme.secondary
        elide: Text.ElideRight
        Layout.maximumWidth: 162
    }
    GlowButton {
        objectName: "viewerStreamPrev"
        visible: !!controls.stream
        enabled: !controls.waiting && controls.stream?.previous >= 0
        text: "上一段"
        compact: true
        onClicked: controls.offsetChosen(controls.stream.previous)
    }
    GlowButton {
        objectName: "viewerStreamNext"
        visible: !!controls.stream
        enabled: !controls.waiting && controls.stream?.next >= 0
        text: "下一段"
        compact: true
        onClicked: controls.offsetChosen(controls.stream.next)
    }
    GlowButton {
        objectName: "viewerCancelUpdate"
        visible: controls.waiting
        text: "停止"
        compact: true
        onClicked: controls.cancelled()
    }
}
