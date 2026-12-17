pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "ToolHelpData.js" as HelpData

GlowButton {
    id: button
    objectName: "toolHelpButton"
    property var provider: null
    property var tool: null
    property string guideId: tool?.id || ""
    property var guideEntry: HelpData.entry(provider, guideId)
    property string toolTitle: tool?.label || ""
    visible: !!guideEntry?.summary && !!guideEntry?.steps?.length
    compact: true
    quiet: true
    text: qsTr("使用说明")
    onClicked: popupLoader.active = true
    onVisibleChanged: if (!visible && popupLoader.item) popupLoader.item.close()

    Loader {
        id: popupLoader
        active: false
        onLoaded: item.open()
        sourceComponent: Dialog {
            id: popup
            objectName: "toolHelpPopup"
            parent: Overlay.overlay
            anchors.centerIn: parent
            width: Math.min(560, parent.width - 32)
            height: Math.min(520, parent.height - 32)
            modal: true
            focus: true
            closePolicy: Popup.CloseOnEscape
            onClosed: popupLoader.active = false
            title: qsTr("使用说明")
            padding: 16
            header: Label {
                leftPadding: 16
                rightPadding: 16
                topPadding: 13
                bottomPadding: 6
                text: button.toolTitle || popup.title
                textFormat: Text.PlainText
                elide: Text.ElideRight
                color: Theme.ink
                font.pixelSize: 17
                font.weight: Font.DemiBold
            }
            background: Rectangle {
                color: Theme.surface
                radius: Theme.panelRadius
                border.color: Theme.border
            }
            Overlay.modal: Rectangle { color: Theme.mask }
            contentItem: ScrollView {
                id: guideView
                objectName: "toolHelpScroll"
                contentWidth: availableWidth
                ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                clip: true
                ToolHelp {
                    width: guideView.availableWidth
                    provider: button.provider
                    tool: button.tool
                    guideId: button.guideId
                    guideEntry: popup.visible ? button.guideEntry : ({})
                    expandable: false
                }
            }
            footer: RowLayout {
                Item { Layout.fillWidth: true }
                GlowButton {
                    objectName: "toolHelpClose"
                    text: qsTr("返回")
                    Layout.rightMargin: 16
                    Layout.bottomMargin: 10
                    onClicked: popup.close()
                }
            }
        }
    }
}
