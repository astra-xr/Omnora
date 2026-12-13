import QtQuick
import QtQuick.Controls
import "visual" as Visual

Button {
    id: control
    property var visualUi: Window.window?.visualUi || null
    property bool selected: false
    property bool primary: false
    // Faux-glass highlights are reserved for actions, not every dense list row.
    property string materialRole: primary || highlighted ? "primary" : "control"
    property bool showSelectedSurface: true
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
    background: Visual.ProductionSurface {
        visuals: control.visualUi
        kind: control.materialRole
        dark: control.dark
        radius: control.visualUi?.effectsEnabled ? Theme.controlRadius : Theme.radius
        hovered: control.hovered
        pressed: control.down
        focused: control.visualFocus
        strokeWidth: control.visualFocus ? 2 : 1
        active: control.selected && control.showSelectedSurface
        interactive: control.enabled && (!control.quiet || control.selected && control.showSelectedSurface
                                        || control.hovered || control.down || control.visualFocus)
        borderColor: control.visualFocus ? Theme.focusRim
                     : control.quiet && (!control.selected || !control.showSelectedSurface) ? "transparent"
                     : control.filled ? Theme.primary : Theme.border
        fillColor: control.filled ? (control.down ? Qt.darker(Theme.primary, 1.14)
                                                  : control.hovered ? Qt.lighter(Theme.primary, 1.11) : Theme.primary)
                 : control.down || (control.selected && control.showSelectedSurface) ? Theme.selection
                 : control.hovered || control.visualFocus ? Theme.hover
                 : control.quiet ? "transparent" : Theme.surface
        Behavior on fillColor {
            enabled: !Theme.reduceMotion && !control.visualUi?.effectsEnabled
            ColorAnimation { duration: control.down ? 100 : 120 }
        }
    }
}
