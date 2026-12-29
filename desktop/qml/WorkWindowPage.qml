pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "visual" as Visual
import "ToolHelpData.js" as HelpData

ScrollView {
    id: pane
    required property var manager
    required property var controller
    required property var visuals
    required property var entry
    readonly property var guide: HelpData.entry(controller, entry ? "page." + entry.id : "")
    readonly property var state: manager.states[entry?.id || ""] || ({phase: "idle"})
    readonly property bool active: ["opening", "running", "other"].includes(state.phase)
    readonly property bool compact: availableWidth < 620
    onEntryChanged: if (contentItem) contentItem.contentY = 0
    clip: true
    contentWidth: availableWidth
    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

    component Copy: Label {
        Layout.fillWidth: true
        wrapMode: Text.Wrap
        textFormat: Text.PlainText
        color: Theme.secondary
        font.pixelSize: 14
        lineHeight: 1.22
    }
    component Panel: Visual.ProductionSurface {
        id: panel
        default property alias content: column.data
        Layout.fillWidth: true
        implicitHeight: column.implicitHeight + 36
        visuals: pane.visuals
        kind: "panel"
        radius: Theme.panelRadius
        fillColor: Theme.surface
        borderColor: Theme.border
        property ColumnLayout columnItem: ColumnLayout {
            id: column
            parent: panel
            x: 18; y: 18
            width: Math.max(1, parent.width - 36)
            spacing: 12
        }
    }
    ColumnLayout {
        width: Math.max(1, Math.min(930, pane.availableWidth - (pane.compact ? 24 : 48)))
        x: Math.max(0, (pane.availableWidth - width) / 2)
        spacing: 16
        Item { implicitHeight: 4 }
        RowLayout {
            spacing: 14
            Image {
                source: pane.entry ? "qrc:/modules/" + pane.entry.name + "/icon.png" : ""
                Layout.preferredHeight: 48; Layout.preferredWidth: 48
                fillMode: Image.PreserveAspectFit
                mipmap: true
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 3
                Copy { text: pane.entry?.title || ""; font.pixelSize: 24; font.bold: true; color: Theme.ink }
                Copy { text: pane.entry ? pane.entry.brand + "  " + pane.entry.name + "  ·  " + pane.entry.version : "" }
            }
            ToolHelpButton {
                provider: pane.controller
                guideId: pane.entry ? "page." + pane.entry.id : ""
                toolTitle: pane.entry?.label || ""
            }
        }
        Panel {
            Copy { text: pane.guide.summary || ""; font.pixelSize: 17; font.weight: Font.DemiBold; color: Theme.ink }
            Copy { text: (pane.guide.scenarios || []).join(" ") }
            RowLayout {
                Layout.fillWidth: true
                spacing: 14
                GlowButton {
                    objectName: "openWorkWindow"
                    primary: true
                    enabled: !!pane.entry && !pane.active
                    text: pane.state.phase === "error" ? qsTr("重试") :
                          pane.state.phase === "opening" ? qsTr("正在连接…") :
                          pane.active ? qsTr("已打开") : qsTr("打开%1").arg(pane.entry?.brand || "")
                    onClicked: pane.manager.launch(pane.entry.id, Theme.dark)
                }
                Copy {
                    color: pane.state.error ? Theme.error : Theme.secondary
                    text: pane.state.error || (pane.state.phase === "opening" ? qsTr("正在等待浏览器连接本机服务。") :
                          pane.active ? qsTr("请切换到已有窗口。保存后点窗口内的「退出」即可重新打开。") :
                          qsTr("在独立窗口中操作，退出万象不会中断正在进行的工作。"))
                }
            }
        }
        Panel {
            Copy { text: qsTr("操作步骤"); font.weight: Font.DemiBold; font.pixelSize: 16; color: Theme.ink }
            Repeater {
                model: pane.guide.steps || []
                delegate: RowLayout {
                    required property int index
                    required property string modelData
                    Layout.fillWidth: true
                    spacing: 12
                    Label { text: String(index + 1).padStart(2, "0"); color: Theme.emphasis; font.bold: true; Layout.alignment: Qt.AlignTop }
                    Copy { text: parent.modelData; color: Theme.ink }
                }
            }
            Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.border }
            Copy { text: pane.guide.formats || "" }
        }
        Panel {
            Copy { text: qsTr("使用条件与隐私"); font.weight: Font.DemiBold; font.pixelSize: 16; color: Theme.ink }
            Copy { text: (pane.guide.limits || []).join(" ") }
            Copy { text: (pane.guide.cautions || []).join(" ") }
        }
        Item { implicitHeight: 8 }
    }
}
