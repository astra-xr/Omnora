import QtQuick
import QtQuick.Controls
import "visual" as Visual

Button {
    id: control
    property var visualUi: Window.window?.visualUi || null
    property bool selected: false
    property bool primary: false
    property bool grouped: false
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
    readonly property color foreground: danger ? Theme.error : glass.ink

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
            // Tint is part of the SVG URL. Sampling the moving glass here
            // would reload the image as the row passes over the wallpaper.
            tint: control.danger ? Theme.error : Theme.ink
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
                color: Theme.muted
                font.pixelSize: 11
                horizontalAlignment: control.centered ? Text.AlignHCenter : Text.AlignLeft
                elide: Text.ElideRight
            }
        }
    }
    background: Visual.GlassSurface {
        id: glass
        ui: control.visualUi
        kind: control.materialRole
        dark: control.dark
        convex: control.down || control.hovered || control.filled || control.checked
                || (control.selected && control.showSelectedSurface)
        pressed: control.down
        painted: !control.grouped
        subtle: control.quiet && !control.visualFocus
        opacity: control.enabled ? 1 : .45
        Rectangle {
            anchors.fill: parent
            visible: control.visualFocus || control.danger
            radius: glass.radius
            color: "transparent"
            border.color: control.danger ? Theme.error : Theme.focusRim
            border.width: control.visualFocus ? 2 : 1
        }
    }
}
