import QtQuick
import QtQuick.Controls
import "visual" as Visual

Menu {
    id: menu
    property var visualUi: background?.Window.window?.visualUi || null
    // Fusion normally gets its 200 px fallback from Menu.background. Our
    // paint-only material has no implicit width, and the menu's ListView
    // measures height, not width. Measure the rows, including their padding,
    // without depending on the width the popup will later assign to them.
    contentWidth: {
        let widest = 0
        for (let i = 0; i < count; ++i) {
            const row = itemAt(i)
            if (row)
                widest = Math.max(widest, row.implicitWidth)
        }
        return Math.ceil(widest)
    }
    background: Visual.ProductionSurface {
        visuals: menu.visualUi
        kind: "popover"
        dark: Theme.dark
        radius: Theme.controlRadius
        fillColor: Theme.surface
        borderColor: Theme.border
    }
}
