pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: filter
    readonly property var modeKeys: ["all", "suffix", "folder", "noSuffix", "unknown"]
    property string mode: "all"
    property alias query: search.text
    property alias extension: suffix.text
    required property int total
    required property int shown
    required property int hiddenConflicts
    required property bool filtered
    property string locationNote: ""
    property bool batchActive: false
    property bool canStartBatch: false
    property int batchLimit: 4096
    signal batchRequested()
    property bool manualAvailable: false
    signal manualRequested()
    property bool orderAvailable: false
    property bool undoAvailable: false
    property int orderLimit: 4096
    signal orderRequested()
    signal undoRequested()
    spacing: 4

    function reset() {
        search.clear()
        suffix.clear()
        mode = "all"
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 5
        FilterField {
            id: search
            objectName: "workspaceInputQuery"
            Layout.fillWidth: true
            Layout.minimumWidth: 48
            placeholderText: qsTr("查找文件名")
            Accessible.description: qsTr("按文件名中的文字查找，不搜索完整路径")
        }
        ViewerChoice {
            objectName: "workspaceInputFilterMode"
            Layout.preferredWidth: 105
            Layout.minimumWidth: 84
            model: [qsTr("全部类型"), qsTr("扩展名"), qsTr("文件夹"), qsTr("无后缀"), qsTr("不可确认")]
            currentIndex: filter.modeKeys.indexOf(filter.mode)
            Accessible.name: qsTr("按输入类型筛选显示")
            onActivated: index => filter.mode = filter.modeKeys[index]
        }
        GlowButton {
            objectName: "workspaceClearInputFilter"
            text: qsTr("清除筛选")
            Accessible.name: qsTr("清除显示筛选，保留全部输入")
            compact: true; quiet: true
            enabled: filter.filtered
            onClicked: filter.reset()
        }
    }

    FilterField {
        id: suffix
        objectName: "workspaceInputSuffix"
        Layout.fillWidth: true
        visible: filter.mode === "suffix"
        placeholderText: qsTr("精确扩展名，例如 .pdf；留空看所有有后缀的文件")
        Accessible.name: qsTr("扩展名筛选")
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 4
        Label {
            objectName: "workspaceInputFilterCount"
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            text: qsTr("显示 %1 / 共 %2 项").arg(filter.shown).arg(filter.total)
            color: Theme.secondary
            font.pixelSize: 11
            wrapMode: Text.Wrap
        }
        GlowButton {
            objectName: "workspacePickInputBatch"
            text: qsTr("勾选成批…")
            compact: true; quiet: true
            visible: filter.manualAvailable
            Accessible.name: qsTr("从全部输入中勾选临时批次")
            Accessible.description: qsTr("可跨文件名筛选挑选；只在确认后改变输入范围，不执行工具")
            onClicked: if (filter.manualAvailable) filter.manualRequested()
        }
        GlowButton {
            objectName: "workspaceInputOrder"
            text: qsTr("排序…")
            Accessible.name: qsTr("预览文件名自然排序或反转全部输入")
            compact: true; quiet: true
            visible: enabled
            enabled: filter.orderAvailable
            onClicked: if (enabled) filter.orderRequested()
        }
        GlowButton {
            objectName: "workspaceUndoInputOrder"
            text: qsTr("撤销排序")
            compact: true; quiet: true
            visible: enabled
            enabled: filter.undoAvailable
            onClicked: if (enabled) filter.undoRequested()
        }
    }
    Label {
        Layout.fillWidth: true
        visible: !filter.filtered && filter.total > 1 && (filter.batchActive || filter.total > filter.orderLimit)
        text: filter.batchActive ? qsTr("临时批次可逐项移动。要批量排序，请先返回原队列或留用本批。") :
                                   qsTr("超过 %1 项，可逐项移动，不支持批量排序。").arg(filter.orderLimit)
        color: Theme.muted
        font.pixelSize: 11
        wrapMode: Text.Wrap
    }
    Label {
        objectName: "workspaceInputFilterScope"
        Layout.fillWidth: true
        visible: filter.filtered
        text: filter.batchActive ? qsTr("仅筛选显示。任务仍使用临时批次的全部输入；请清除筛选后调整顺序。") :
                                   qsTr("仅筛选显示，仍处理全部导入文件。请清除筛选后调整顺序。")
        color: Theme.secondary
        font.pixelSize: 11
        wrapMode: Text.Wrap
    }
    GlowButton {
        objectName: "workspaceStartInputBatch"
        visible: filter.filtered && !filter.batchActive && filter.total <= filter.batchLimit
        enabled: filter.canStartBatch
        compact: true
        quiet: true
        Layout.maximumWidth: filter.width
        text: qsTr("用匹配项创建临时批次…")
        Accessible.description: qsTr("确认后切换任务输入，不会执行工具")
        onClicked: if (enabled) filter.batchRequested()
    }
    Label {
        objectName: "workspaceInputBatchLimit"
        Layout.fillWidth: true
        visible: filter.filtered && !filter.batchActive && filter.total > filter.batchLimit
        text: qsTr("原队列超过 %1 项，只能筛选显示，不能创建临时批次。").arg(filter.batchLimit)
        color: Theme.muted
        font.pixelSize: 11
        wrapMode: Text.Wrap
    }
    Label {
        objectName: "workspaceHiddenInputConflicts"
        Layout.fillWidth: true
        visible: filter.hiddenConflicts > 0
        text: qsTr("有 %1 处不兼容输入被筛选隐藏。定位到这些项时会清除筛选。").arg(filter.hiddenConflicts)
        color: Theme.warning
        font.pixelSize: 11
        wrapMode: Text.Wrap
    }
    Label {
        objectName: "workspaceInputLocateNotice"
        Layout.fillWidth: true
        visible: !!filter.locationNote
        text: filter.locationNote
        color: Theme.secondary
        font.pixelSize: 11
        wrapMode: Text.Wrap
    }

    component FilterField: TextField {
        id: field
        implicitHeight: 32
        leftPadding: 9
        rightPadding: 9
        maximumLength: 255
        font.pixelSize: 12
        selectByMouse: true
        color: Theme.ink
        placeholderTextColor: Theme.muted
        selectionColor: Theme.primary
        selectedTextColor: "white"
        Accessible.name: placeholderText
        background: Rectangle {
            color: Theme.canvas
            radius: Theme.radius
            border.color: field.activeFocus ? Theme.focusRim : Theme.border
        }
    }
}
