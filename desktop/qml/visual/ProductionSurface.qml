import QtQuick
import QtQuick.Window

// A single translucent backing tint lets the window texture show through
// without allocating a separate optical scene for each large panel.
Rectangle {
    id: root
    property ProductionVisuals visuals
    property string kind: "control"
    property bool dark: visuals ? visuals.dark : false
    property color fillColor: "transparent"
    property color borderColor: "transparent"
    property bool hovered: false
    property bool pressed: false
    property bool focused: false
    property bool active: false
    property bool interactive: true
    property real strokeWidth: 1
    readonly property bool enhanced: visuals !== null && visuals.available &&
                                    root.Window.window === visuals.hostWindow && kind !== "content"
    readonly property bool sheen: enhanced && visuals.hoverLight && interactive && (hovered || pressed)
    readonly property bool primary: kind === "primary"
    readonly property bool pane: kind === "chrome" || kind === "rail" || kind === "panel"
    readonly property bool selected: active || kind === "navigationSelection"
    readonly property color lift: dark ? "#C8DCF7" : "#FFFFFF"
    readonly property color shade: dark ? "#0A111E" : "#5C7391"
    readonly property color body: {
        if (!enhanced) return fillColor
        const base = fillColor
        if (primary)
            return mix(base, pressed ? shade : lift, pressed ? .09 : sheen ? .08 : .025, base.a)
        if (pane && base.a > 0) {
            const opacity = kind === "rail" ? .28 : kind === "chrome" ? .40 : .38
            return mix(base, dark ? "#375473" : "#D9E6F5", dark ? .14 : .11,
                       base.a * (active ? .70 : opacity + (dark ? 0 : .08)))
        }
        if (kind === "search" && base.a > 0)
            return mix(base, lift, sheen ? .08 : .02, base.a * (focused ? .76 : .54))
        if (kind === "popover" && base.a > 0)
            return mix(base, lift, dark ? .045 : .07, Math.max(base.a, .97))
        if (selected && base.a > 0)
            return mix(base, dark ? "#50658E" : "#DFE9FA", .17, base.a)
        if (sheen)
            return mix(base.a > 0 ? base : lift, pressed ? shade : lift, dark ? .08 : .14,
                       base.a > 0 ? base.a : pressed ? .14 : .10)
        return base
    }
    readonly property bool reflect: enhanced && body.a > 0 && (pane || sheen || selected || primary ||
                                        kind === "search" || kind === "popover")

    function mix(a: color, b: color, f: real, opacity: real): color {
        return Qt.rgba(a.r + (b.r-a.r)*f, a.g + (b.g-a.g)*f, a.b + (b.b-a.b)*f, opacity)
    }

    radius: 8
    color: body
    border.width: borderColor.a > 0 || reflect || (focused && enhanced) ? strokeWidth : 0
    border.color: !enhanced ? borderColor : (focused ? visuals.accent :
        borderColor.a > 0 ? mix(borderColor, lift, dark ? .065 : .38, borderColor.a) :
        reflect ? mix(lift, shade, .22, dark ? .17 : .25) : "transparent")
    gradient: reflect ? glassStops : null
    Gradient {
        id: glassStops
        GradientStop {
            position: 0
            color: root.mix(root.body, root.lift,
                            root.primary ? .08 : root.sheen ? .14 : root.pane ? .075 : .046,
                            root.body.a)
        }
        GradientStop { position: .41; color: root.body }
        GradientStop {
            position: 1
            color: root.mix(root.body, root.shade, root.dark ? .055 : .022, root.body.a)
        }
    }
}
