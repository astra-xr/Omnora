pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic as Basic
import QtQuick.Window
import ".." as App

Item {
    id: tray
    objectName: "productionTabTray"
    required property ProductionVisuals ui
    required property var labels
    property var icons: []
    property var descriptions: []
    property int currentIndex: 0
    property string buttonNamePrefix: "productionCategory-"
    readonly property Item activeTab: currentIndex >= 0 && currentIndex < buttons.count ? buttons.itemAt(currentIndex) : null
    // Use the same stationary geometry as the buttons. Pointer movement only
    // previews a category. Clicking or keyboard activation still owns selection.
    readonly property Item lensTab: {
        if (!trayHover.hovered || !magnify || viewer.dragging) return activeTab
        const x = trayHover.point.position.x + viewer.contentX - ribbon.x
        let last = null
        for (let i = 0; i < buttons.count; ++i) {
            const button = buttons.itemAt(i)
            if (!button?.visible || !button.enabled) continue
            last = button
            if (x <= button.x + button.width + strip.spacing / 2) return button
        }
        return last ?? activeTab
    }
    readonly property bool lightOn: trayHover.hovered && ui.hoverLight
    readonly property bool magnify: ui.opticsActive && tray.Window.window === ui.hostWindow
    readonly property color ink: magnify ? surface.foreground : ui.ink
    signal chosen(int index)
    implicitWidth: strip.implicitWidth + 10
    implicitHeight: 40

    function reveal(tab) {
        if (!tab) return
        if (tab.x + 5 < viewer.contentX)
            viewer.contentX = Math.max(0, tab.x)
        else if (tab.x + tab.width + 10 > viewer.contentX + viewer.width)
            viewer.contentX = Math.min(viewer.contentWidth - viewer.width, tab.x + tab.width + 10 - viewer.width)
    }

    // Observe the whole tray, including the buttons and gaps. No click or
    // scroll grab: buttons and the horizontal Flickable still own their gestures.
    HoverHandler {
        id: trayHover
        enabled: tray.magnify
        blocking: false
    }

    // One fixed ribbon, with a single independently moving selection above it.
    LabMaterial {
        id: surface
        objectName: "productionTabSurface"
        anchors.fill: parent
        visible: tray.magnify
        scene: tray.magnify ? tray.ui.scene : null
        settings: Object.assign({}, tray.ui.settings, {clearRibbon: true})
        dark: tray.ui.dark
        externalHover: true
        pointerX: tray.lightOn ? trayHover.point.position.x : -1
        pointerY: tray.lightOn ? trayHover.point.position.y : -1
    }
    Rectangle {
        anchors.fill: parent
        visible: !tray.magnify
        radius: 10
        color: tray.ui.pane
        border.width: 1
        border.color: tray.ui.line
    }
    Flickable {
        id: viewer
        objectName: "productionTabViewport"
        anchors.fill: parent
        clip: true
        contentWidth: Math.max(width, tray.implicitWidth)
        contentHeight: height
        boundsBehavior: Flickable.StopAtBounds
        flickableDirection: Flickable.HorizontalFlick
        Basic.ScrollBar.horizontal: Basic.ScrollBar { policy: Basic.ScrollBar.AsNeeded; height: 4 }
        Item {
            id: ribbon
            x: 5
            width: strip.implicitWidth
            height: viewer.height
            ElasticLens {
                id: selection
                objectName: "productionTabSelection"
                visible: !!tray.lensTab
                readonly property LabMaterial opticalMaterial: magnifier.item as LabMaterial
                readonly property real inset: tray.magnify ? 2 : 5
                animate: visible && tray.magnify && tray.ui.duration > 0
                bounds: Qt.size(parent.width, parent.height)
                destination: Qt.rect(tray.lensTab?.x ?? 0, inset, tray.lensTab?.width ?? 0,
                                     Math.max(0, parent.height - 2 * inset))
                Rectangle {
                    anchors.fill: parent
                    visible: !tray.magnify
                    radius: Math.min(height / 2, 8)
                    color: tray.ui.selected
                }
                Loader {
                    id: magnifier
                    anchors.fill: parent
                    active: tray.magnify && selection.visible
                    sourceComponent: LabMaterial {
                        objectName: "productionSelectionLens"
                        scene: tray.ui.scene
                        settings: Object.assign({}, tray.ui.settings, {convexSelection: true})
                        dark: tray.ui.dark
                        externalHover: true
                        readonly property real localX: trayHover.point.position.x - ribbon.x - selection.x + viewer.contentX
                        readonly property real localY: trayHover.point.position.y - selection.y
                        readonly property bool inside: tray.lightOn && localX >= 0 && localX <= width &&
                                                       localY >= 0 && localY <= height
                        pointerX: inside ? localX : -1
                        pointerY: inside ? localY : -1
                    }
                }
            }
            Row {
                id: strip
                anchors.verticalCenter: parent.verticalCenter
                spacing: 2
                Repeater {
                    id: buttons
                    model: tray.labels
                    delegate: Basic.Button {
                        id: tab
                        required property int index
                        required property string modelData
                        readonly property bool activeTab: tray.currentIndex === index
                        readonly property string categoryIcon: tray.icons[index] ?? ""
                        readonly property string description: tray.descriptions[index] ?? ""
                        objectName: tray.buttonNamePrefix + modelData
                        text: modelData
                        hoverEnabled: true
                        focusPolicy: Qt.StrongFocus
                        horizontalPadding: 11
                        verticalPadding: 0
                        implicitWidth: Math.max(45, contentItem.implicitWidth + horizontalPadding * 2)
                        implicitHeight: 28
                        Accessible.name: tab.text
                        Accessible.description: activeTab ? description ? "当前分类 · " + description : "当前分类" : description
                        Basic.ToolTip.visible: hovered && description.length > 0
                        Basic.ToolTip.delay: 550
                        Basic.ToolTip.text: description
                        onClicked: tray.chosen(index)
                        onActiveFocusChanged: if (activeFocus) tray.reveal(this)
                        contentItem: Item {
                            id: tabContents
                            implicitWidth: titleRow.implicitWidth
                            implicitHeight: titleRow.implicitHeight
                            // Use the actual footprint, not the new index: the labels
                            // underneath the travelling lens swell and return in turn.
                            readonly property real focusAmount: !tray.magnify || !selection.visible ? 0 :
                                Math.max(0, 1 - Math.abs(tab.x + tab.width / 2 - selection.x -
                                    selection.width / 2) / Math.max(1, selection.width / 2 + tab.width * .28))
                            readonly property color labelColor: focusAmount > .5 && selection.opticalMaterial ?
                                selection.opticalMaterial.foreground : tray.ink
                            Row {
                                id: titleRow
                                anchors.centerIn: parent
                                scale: 1 + .14 * selection.ease(tabContents.focusAmount)
                                spacing: 6
                                App.LineIcon {
                                    anchors.verticalCenter: parent.verticalCenter
                                    name: tab.categoryIcon
                                    tint: tabContents.labelColor
                                }
                                Text {
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: tab.text
                                    color: tabContents.labelColor
                                    font.pixelSize: 13
                                    font.weight: tray.magnify ? Font.Medium : tab.activeTab ? Font.DemiBold : Font.Normal
                                }
                            }
                        }
                        background: Rectangle {
                            radius: 8
                            // Let the one shared reflection provide hover feedback under
                            // glass. A per-button tint would obscure it on bright backdrops.
                            color: tab.down || (tab.hovered && !tab.activeTab &&
                                   (tray.ui.settings.level<2 || !tray.ui.settings.glass)) ?
                                   (tray.ui.dark ? Qt.rgba(1,1,1,.07) : Qt.rgba(.08,.18,.27,.06)) : "transparent"
                            border.width: tab.visualFocus ? 1 : 0
                            border.color: tray.ink
                        }
                    }
                }
            }
        }
    }
}
