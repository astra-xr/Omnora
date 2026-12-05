import QtQuick
import QtQuick.Controls

Button {
    id: control
    property bool selected: false
    property bool primary: false
    property bool destructive: false
    property bool centered: true
    property bool compact: false
    property bool quiet: false
    property string glyph: ""
    property int glyphSize: 16
    property string caption: ""
    readonly property bool dark: Theme.dark
    readonly property bool filled: primary || highlighted
    readonly property bool danger: destructive && enabled && (hovered || down)
    readonly property color foreground: filled ? "#ffffff" : danger ? Theme.error : selected ? Theme.emphasis : Theme.ink

    implicitWidth: Math.max(compact ? 30 : 54, implicitContentWidth + leftPadding + rightPadding)
    implicitHeight: Math.max(compact ? 28 : 34, implicitContentHeight + topPadding + bottomPadding)
    horizontalPadding: compact ? 7 : 11
    verticalPadding: compact ? 3 : 5
    hoverEnabled: true
    font.weight: filled || selected ? Font.DemiBold : Font.Normal
    Accessible.description: caption

    contentItem: Item {
        implicitWidth: iconWidth + Math.max(title.implicitWidth, subtitle.visible ? subtitle.implicitWidth : 0)
        implicitHeight: Math.max(glyphItem.visible ? control.glyphSize : 0, words.implicitHeight)
        readonly property int iconWidth: glyphItem.visible ? control.glyphSize + (control.text ? 8 : 0) : 0
        opacity: control.enabled ? 1 : 0.48
        LineIcon {
            id: glyphItem
            anchors.verticalCenter: parent.verticalCenter
            x: control.text || !control.centered ? 0 : (parent.width - width) / 2
            name: control.glyph
            width: control.glyphSize
            height: width
            tint: control.filled || control.selected || control.danger ? control.foreground : Theme.muted
        }
        Column {
            id: words
            x: parent.iconWidth
            width: Math.max(0, parent.width - x)
            anchors.verticalCenter: parent.verticalCenter
            spacing: 2
            Label {
                id: title
                width: parent.width
                visible: text !== ""
                text: control.text
                textFormat: Text.PlainText
                color: control.foreground
                font: control.font
                horizontalAlignment: control.centered ? Text.AlignHCenter : Text.AlignLeft
                elide: Text.ElideRight
            }
            Label {
                id: subtitle
                width: parent.width
                visible: text !== ""
                text: control.caption
                textFormat: Text.PlainText
                color: control.filled ? "#ffffff" : Theme.muted
                font.pixelSize: 11
                horizontalAlignment: control.centered ? Text.AlignHCenter : Text.AlignLeft
                elide: Text.ElideRight
            }
        }
    }
    background: Rectangle {
        radius: Theme.radius
        border.width: control.visualFocus ? 2 : control.quiet && !control.selected ? 0 : 1
        border.color: control.visualFocus ? Theme.emphasis : control.filled ? Theme.primary : Theme.border
        color: control.filled ? (control.down ? Qt.darker(Theme.primary, 1.14)
                                              : control.hovered ? Qt.lighter(Theme.primary, 1.11) : Theme.primary)
             : control.down || control.selected ? Theme.selection
             : control.hovered || control.visualFocus ? Theme.hover
             : control.quiet ? "transparent" : Theme.surface
        Behavior on color {
            enabled: !Theme.reduceMotion
            ColorAnimation { duration: control.down ? 100 : 120 }
        }
    }
}
