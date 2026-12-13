import QtQuick
import QtQuick.Controls
import "visual" as Visual

Menu {
    id: menu
    property var visualUi: background?.Window.window?.visualUi || null
    background: Visual.ProductionSurface {
        visuals: menu.visualUi
        kind: "popover"
        dark: Theme.dark
        radius: Theme.controlRadius
        fillColor: Theme.surface
        borderColor: Theme.border
    }
}
