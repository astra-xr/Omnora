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
        enabled: tray.magnify && tray.ui.hoverLight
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
        pointerX: trayHover.hovered ? trayHover.point.position.x : -1
        pointerY: trayHover.hovered ? trayHover.point.position.y : -1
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
            x: 5
            width: strip.implicitWidth
            height: viewer.height
            Item {
                id: selection
                objectName: "productionTabSelection"
                visible: !!tray.activeTab
                readonly property LabMaterial opticalMaterial: magnifier.item as LabMaterial
                readonly property real targetX: tray.activeTab ? tray.activeTab.x : 0
                readonly property real targetWidth: tray.activeTab ? tray.activeTab.width : 0
                readonly property bool moving: travel.running
                readonly property bool animate: visible && tray.magnify && tray.ui.duration > 0
                property bool initialized: false
                property real startX: 0
                property real startWidth: 0
                property real endX: 0
                property real endWidth: 0
                property real phase: 1
                // Travel and settle share a single clock. Overshoot is limited in
                // logical pixels even when jumping from the first to the last tab.
                readonly property real amount: tray.magnify ? (tray.ui.settings.transition ?? .65) : 0
                readonly property real recoil: Math.sign(endX - startX) * amount *
                                                Math.min(4, Math.abs(endX - startX) * .065)
                function place() {
                    const progress = ease(Math.min(1, phase / (amount > 0 ? .73 : 1)))
                    const kick = phase <= .73 ? progress : 1 - ease((phase - .73) / .27)
                    x = startX + (endX - startX) * progress + kick * recoil
                    width = startWidth + (endWidth - startWidth) * progress
                }
                onPhaseChanged: place()
                y: tray.magnify ? 2 : 5
                height: Math.max(0, parent.height - 2 * y)
                function ease(t) { return t * t * (3 - 2 * t) }
                function moveToTarget() {
                    if (!initialized) return
                    // Snapshot both interpolated values before interrupting the last
                    // flight; rapid clicks must continue from the currently drawn lens.
                    const here = x, span = width
                    travel.stop()
                    startX = here; startWidth = span
                    endX = targetX; endWidth = targetWidth
                    if (animate && span > 0 && targetWidth > 0 &&
                            (Math.abs(here - endX) > .1 || Math.abs(span - endWidth) > .1)) {
                        phase = 0
                        travel.start()
                    } else {
                        phase = 1
                        x = endX; width = endWidth
                    }
                }
                onTargetXChanged: moveToTarget()
                onTargetWidthChanged: moveToTarget()
                onAnimateChanged: if (initialized && !animate) {
                    travel.stop(); phase = 1; x = endX; width = endWidth
                }
                Component.onCompleted: {
                    x = endX = targetX; width = endWidth = targetWidth
                    initialized = true
                }
                NumberAnimation {
                    id: travel
                    target: selection; property: "phase"; from: 0; to: 1
                    duration: Math.round(tray.ui.duration * (tray.magnify ? 1.6 : 1))
                    easing.type: Easing.Linear
                }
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
                        readonly property real localX: trayHover.point.position.x - 5 - selection.x + viewer.contentX
                        readonly property real localY: trayHover.point.position.y - selection.y
                        readonly property bool inside: trayHover.hovered && localX >= 0 && localX <= width &&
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
