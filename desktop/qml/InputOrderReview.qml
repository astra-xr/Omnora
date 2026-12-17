pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "WorkspaceInputOrder.js" as Order

SurfaceDialog {
    id: review
    objectName: "inputOrderReview"
    required property var paths
    required property var rows
    required property string revision
    required property bool available
    signal ordered(var paths)

    property var source: null
    property var backup: null
    readonly property var plan: Order.plan(source, ["asc", "desc", "reverse"][mode.currentIndex])
    readonly property var sequence: Order.sequence(source)
    property bool showingSequence: false
    property var marked: []
    readonly property bool canConfirm: visible && available && !!plan?.changed
    readonly property bool canUndo: !visible && available && !!backup

    title: qsTr("核对输入顺序")
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(600, Math.max(0, (parent?.width || 0) - 28))
    height: Math.min(512, Math.max(0, (parent?.height || 0) - 28))
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape
    spacing: 8

    function invalidate() {
        source = null
        backup = null
    }
    onSourceChanged: {
        showingSequence = false
        marked = []
    }
    onRevisionChanged: invalidate()
    onPathsChanged: invalidate()
    onRowsChanged: invalidate()
    onAvailableChanged: invalidate()
    onClosed: source = null
    onOpened: cancel.forceActiveFocus()

    function locateIssue(index) {
        const issue = sequence?.issues[index]
        if (!showingSequence || !issue || !plan) return
        marked = issue.members
        showingSequence = false
        const position = plan.indices.indexOf(marked[0])
        preview.forceLayout()
        preview.currentIndex = position
        preview.positionViewAtIndex(position, ListView.Center)
        preview.forceActiveFocus()
    }

    function show() {
        if (visible || !available) return false
        mode.currentIndex = 0
        source = Order.capture(Array.from(paths), Array.from(rows))
        if (!source) return false
        open()
        return true
    }

    function confirmOrder() {
        if (!canConfirm) return false
        const next = Order.permute(Array.from(paths), source.paths, plan.indices)
        if (!next) {
            invalidate()
            return false
        }
        // The owner synchronously replaces the list and advances its revision.
        // Retain only the resulting queue and inverse in this session.
        ordered(next.paths.slice())
        if (available && next.paths.length === paths.length &&
                next.paths.every((path, i) => path === paths[i]))
            backup = next
        close()
        return true
    }

    function undo() {
        if (!canUndo) return false
        const previous = Order.permute(Array.from(paths), backup.paths, backup.inverse)
        backup = null
        if (!previous) return false
        ordered(previous.paths)
        return true
    }

    contentItem: ColumnLayout {
        spacing: 8
        ViewerChoice {
            id: mode
            objectName: "inputOrderMode"
            Layout.fillWidth: true
            enabled: !!review.source
            Accessible.name: qsTr("选择输入排序方式")
            model: [qsTr("文件名升序 · 1、2、10"), qsTr("文件名降序 · 10、2、1"), qsTr("反转当前顺序")]
        }
        Label {
            Layout.fillWidth: true
            text: qsTr("只调整队列，不改名、不运行。请核对合并顺序和左右表。编号提示不代表文件缺失或内容重复。")
            wrapMode: Text.Wrap
            color: Theme.secondary
        }
        RowLayout {
            Layout.fillWidth: true
            visible: !!review.sequence
            spacing: 6
            Label {
                id: summary
                objectName: "inputSequenceSummary"
                readonly property var report: review.sequence
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                text: !report ? "" : !report.groups ? qsTr("未找到可成组核对的文件编号") :
                    qsTr("编号 %1 组（%2 项） · 缺口 %3 段 · 重号 %4 个")
                        .arg(report.groups).arg(report.matched).arg(report.gaps).arg(report.duplicates)
                font.weight: Font.DemiBold
                color: report?.issues.length ? Theme.warning : Theme.secondary
                wrapMode: Text.Wrap
            }
            GlowButton {
                objectName: "inputSequenceToggle"
                visible: !!review.sequence?.issues.length
                text: review.showingSequence ? qsTr("返回排序") : qsTr("编号明细")
                compact: true
                onClicked: {
                    review.marked = []
                    review.showingSequence = !review.showingSequence
                }
            }
        }
        Label {
            objectName: "inputOrderNotice"
            Layout.fillWidth: true
            text: !review.plan ? qsTr("输入或工作区已变化，请关闭后重新预览。") :
                review.showingSequence ? qsTr("在同一目录按前后文字和扩展名分组，比对文件名主体的最后一段半角数字。") :
                !review.plan.changed ? qsTr("顺序与当前相同，可改选其他方式。") :
                qsTr("新顺序 · 共 %1 项（括号内为原序号）").arg(review.plan.indices.length)
            wrapMode: Text.Wrap
            color: review.plan ? Theme.ink : Theme.warning
            font.weight: Font.DemiBold
        }
        ListView {
            id: preview
            objectName: "inputOrderPreview"
            visible: !review.showingSequence
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            reuseItems: true
            model: review.plan?.indices || []
            onModelChanged: positionViewAtBeginning()
            ScrollBar.vertical: ScrollBar {}
            delegate: Label {
                id: row
                objectName: "inputOrderPreviewRow"
                required property int index
                required property int modelData
                property bool pooled: false
                readonly property bool canCheckPath: !pooled && visible && review.visible && review.available &&
                    preview.model[index] === modelData && (truncated || !!review.source?.sameName[modelData])
                activeFocusOnTab: canCheckPath
                Accessible.description: canCheckPath ? qsTr("悬停或聚焦可核对此项路径") : ""
                ListView.onPooled: { pooled = true; focus = false }
                ListView.onReused: pooled = false
                width: preview.width - 12
                height: 28
                verticalAlignment: Text.AlignVCenter
                elide: Text.ElideMiddle
                textFormat: Text.PlainText
                readonly property bool marked: review.marked.includes(modelData)
                color: marked ? Theme.emphasis : Theme.secondary
                font.weight: marked ? Font.DemiBold : Font.Normal
                text: (marked ? qsTr("● ") : "") + qsTr("%1（原 %2）  ").arg(index + 1).arg(modelData + 1) +
                    Order.safeDisplay(review.source?.names[modelData] || "")
                HoverHandler { id: pointer }
                ToolTip {
                    id: pathTip
                    objectName: "inputOrderPathTip"
                    delay: row.activeFocus ? 0 : 400
                    timeout: row.activeFocus ? -1 : 6500
                    visible: row.canCheckPath && (pointer.hovered || row.activeFocus)
                    // Read from the checked snapshot by original row, never by
                    // basename, sorted position or the currently focused tool.
                    text: visible ? Order.safeDisplay(review.source?.paths[row.modelData] || "") : ""
                    width: Math.min(440, review.width - 38)
                    contentItem: Label {
                        text: pathTip.text
                        textFormat: Text.PlainText
                        wrapMode: Text.WrapAnywhere
                        maximumLineCount: 4
                        elide: Text.ElideMiddle
                    }
                }
            }
        }
        ListView {
            id: details
            objectName: "inputSequenceList"
            visible: review.showingSequence
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            reuseItems: true
            model: review.sequence?.issues || []
            onModelChanged: positionViewAtBeginning()
            ScrollBar.vertical: ScrollBar {}
            delegate: RowLayout {
                id: detail
                required property var modelData
                required property int index
                readonly property var members: modelData.members
                readonly property bool gap: modelData.kind === "gap"
                width: details.width - 12
                height: 52
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2
                    Label {
                        id: issueTitle
                        objectName: "inputSequenceRow"
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        textFormat: Text.PlainText
                        text: (detail.gap ? qsTr("缺口 ") + detail.modelData.from +
                              (detail.modelData.from === detail.modelData.to ? "" : "–" + detail.modelData.to) :
                              qsTr("重号 %1（%2 项）").arg(detail.modelData.number).arg(detail.members.length)) +
                              qsTr(" · 原 %1、%2").arg(detail.members[0] + 1).arg(detail.members[1] + 1) +
                              (detail.members.length > 2 ? qsTr(" 等") : "")
                        color: Theme.ink
                        font.weight: Font.DemiBold
                        elide: Text.ElideMiddle
                    }
                    Label {
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        textFormat: Text.PlainText
                        text: Order.safeDisplay(review.source?.names[detail.members[0]] || "") + "  /  " +
                              Order.safeDisplay(review.source?.names[detail.members[1]] || "")
                        color: Theme.secondary
                        elide: Text.ElideMiddle
                    }
                }
                GlowButton {
                    objectName: "inputSequenceLocate"
                    compact: true
                    text: qsTr("定位")
                    Accessible.name: qsTr("定位") + issueTitle.text
                    onClicked: review.locateIssue(detail.index)
                }
            }
        }
        Label {
            Layout.fillWidth: true
            text: review.showingSequence ?
                qsTr("只检查组内最小到最大编号。定位会在排序预览中标出缺口两侧或全部重号项，不改变队列。") :
                qsTr("悬停或用 Tab 聚焦同名或截断的条目可核对路径。改动输入、筛选或切换工作区后不可撤销。")
            color: Theme.muted
            wrapMode: Text.Wrap
            font.pixelSize: 12
        }
    }
    footer: RowLayout {
        spacing: 6
        Item { Layout.fillWidth: true }
        GlowButton {
            id: cancel
            objectName: "cancelInputOrder"
            text: qsTr("取消")
            quiet: true
            Layout.bottomMargin: 10
            onClicked: review.close()
        }
        GlowButton {
            objectName: "confirmInputOrder"
            text: qsTr("应用顺序")
            primary: true
            enabled: review.canConfirm
            Layout.rightMargin: 12
            Layout.bottomMargin: 10
            onClicked: review.confirmOrder()
        }
    }
}
