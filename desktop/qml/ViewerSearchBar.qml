pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

RowLayout {
    id: bar
    required property var sections
    required property int part
    required property int outlineCount
    required property bool outlineOpen
    required property bool waiting
    required property bool compact
    required property bool canScan
    required property bool wholeSearch
    required property bool canSearch
    required property string status
    required property bool found
    property string scopeHelp: ""
    property string hitTitle: ""
    property alias query: field
    signal outlineToggled(bool open)
    signal sectionChosen(int index)
    signal scopeChosen(bool whole)
    signal queryUpdated()
    signal searchRequested(int direction)
    function closeChoices() {
        parts.popup.close()
        scope.popup.close()
    }
    spacing: 5
    GlowButton {
        objectName: "viewerOutlineToggle"
        visible: bar.outlineCount > 1
        text: "目录"
        glyph: "panels"
        checkable: true; checked: bar.outlineOpen
        compact: true
        onClicked: bar.outlineToggled(checked)
    }
    ViewerChoice {
        id: parts
        objectName: "viewerSections"
        Accessible.name: "选择阅读模式、工作表或章节"
        Layout.minimumWidth: 88
        Layout.preferredWidth: bar.compact ? 124 : 190
        enabled: count > 1 && !bar.waiting
        model: bar.sections.map(s => s.title)
        currentIndex: bar.part
        onActivated: index => bar.sectionChosen(index)
    }
    ViewerChoice {
        id: scope
        objectName: "viewerSearchScope"
        hoverEnabled: !!bar.scopeHelp
        Accessible.description: bar.scopeHelp
        ToolHelpTip { target: scope; description: bar.scopeHelp }
        visible: bar.sections.length > 1 || bar.canScan
        Layout.preferredWidth: 100
        enabled: !bar.waiting
        model: [bar.canScan ? "全文" : "全部预览", "当前部分"]
        currentIndex: bar.wholeSearch ? 0 : 1
        Accessible.name: "查找范围"
        onActivated: index => bar.scopeChosen(index === 0)
    }
    TextField {
        id: field
        objectName: "viewerQuery"
        Layout.minimumWidth: 66
        Layout.fillWidth: true
        maximumLength: 256
        Layout.preferredHeight: 32
        leftPadding: 10; rightPadding: 10
        color: Theme.ink
        placeholderTextColor: Theme.muted
        selectionColor: Theme.primary
        selectedTextColor: "white"
        background: Rectangle {
            color: Theme.canvas
            border.color: field.activeFocus ? Theme.focusRim : Theme.border
            radius: Theme.radius
        }
        selectByMouse: true
        readOnly: bar.waiting
        placeholderText: "查找 · Ctrl+F"
        Accessible.name: "按原文查找，区分大小写"
        onTextChanged: bar.queryUpdated()
        onAccepted: bar.searchRequested(1)
        Keys.onPressed: event => {
            if ((event.key === Qt.Key_Return || event.key === Qt.Key_Enter)
                    && (event.modifiers & Qt.ShiftModifier)) {
                bar.searchRequested(-1)
                event.accepted = true
            }
        }
    }
    Label {
        objectName: "viewerSearchStatus"
        visible: !!text
        text: bar.status
        color: bar.found ? Theme.emphasis : Theme.secondary
        Accessible.name: bar.hitTitle ? text + " · " + bar.hitTitle : text
        ToolTip {
            text: bar.hitTitle
            visible: hovered.hovered && !!text
            contentItem: Label { text: bar.hitTitle; textFormat: Text.PlainText }
        }
        HoverHandler { id: hovered }
    }
    GlowButton {
        objectName: "viewerPreviousHit"; glyph: "back"; compact: true
        enabled: bar.canSearch
        Accessible.name: "上一处"
        onClicked: bar.searchRequested(-1)
    }
    GlowButton {
        objectName: "viewerNextHit"; glyph: "chevron"; compact: true
        enabled: bar.canSearch
        Accessible.name: "下一处"
        onClicked: bar.searchRequested(1)
    }
}
