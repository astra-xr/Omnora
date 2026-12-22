pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "WorkspaceInputOrder.js" as Order

// Review-only handoff. The caller owns the live session, and must still
// revalidate this token and the actual input metadata before applying it.
SurfaceDialog {
    id: review
    objectName: "inputBatchReview"
    property string revision: ""
    signal confirmed(string revision)
    signal editRequested(string revision)
    signal cancelled()

    property var proposal: ({})
    property bool invalidated: false
    property string pending: ""
    property bool editInstead: false
    readonly property bool restoring: proposal.kind === "restore"
    readonly property bool keeping: proposal.kind === "keep"
    readonly property int originalCount: proposal.originalCount || 0
    readonly property int includedCount: proposal.includedCount || 0
    readonly property int excludedCount: proposal.excludedCount || 0
    readonly property int addedCount: proposal.addedCount || 0
    readonly property bool stale: invalidated || !proposal.revision || proposal.revision !== revision
    readonly property bool validPlan: originalCount > 0 &&
        proposal.included?.length === Math.min(16, includedCount) &&
        proposal.excluded?.length === Math.min(16, excludedCount) &&
        (keeping ? excludedCount === 0 && addedCount === 0 :
         restoring ? excludedCount === 0 && includedCount === originalCount + addedCount :
         proposal.kind === "activate" && includedCount > 0 && excludedCount > 0 &&
             includedCount + excludedCount === originalCount)
    readonly property bool canConfirm: visible && !stale && validPlan && !pending

    title: keeping ? qsTr("留用当前队列") : restoring ? qsTr("恢复全量输入") : qsTr("核对临时输入批次")
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(748, Math.max(0, (parent?.width || 0) - 28))
    height: Math.min(534, Math.max(0, (parent?.height || 0) - 28))
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape
    spacing: 8

    function count(value) {
        return Number.isSafeInteger(value) && value >= 0 && value <= 2147483647 ? value : 0
    }

    function snapshot(rows) {
        return Array.from(rows || []).slice(0, 16).map(row => ({
            name: Order.safeDisplay(String(row?.name || qsTr("未命名输入"))),
            ordinal: count(row?.ordinal)
        }))
    }

    function show(model) {
        pending = ""
        editInstead = false
        invalidated = false
        proposal = {
            kind: model?.kind,
            manual: model?.kind === "activate" && model.manual === true,
            revision: String(model?.revision || ""),
            toolTitle: String(model?.toolTitle || ""),
            originalCount: count(model?.originalCount),
            includedCount: count(model?.includedCount),
            excludedCount: count(model?.excludedCount),
            addedCount: count(model?.addedCount),
            included: snapshot(model?.included),
            excluded: snapshot(model?.excluded),
            notice: String(model?.notice || "")
        }
        invalidated = proposal.revision !== revision
        open()
        cancel.forceActiveFocus()
    }

    function confirmReview(edit = false) {
        if (!canConfirm || (edit && !proposal.manual)) return false
        editInstead = edit
        pending = proposal.revision
        close()
        return true
    }

    onRevisionChanged: if (visible && proposal.revision !== revision) invalidated = true
    onClosed: {
        const acceptedToken = !stale && validPlan ? pending : ""
        const back = editInstead && proposal.manual
        editInstead = false
        pending = ""
        proposal = ({})
        invalidated = false
        if (acceptedToken && back) editRequested(acceptedToken)
        else if (acceptedToken) confirmed(acceptedToken)
        else cancelled()
    }

    contentItem: ColumnLayout {
        spacing: 8
        Label {
            Layout.fillWidth: true
            visible: !review.restoring && !review.keeping && !!review.proposal.toolTitle
            text: qsTr("用于：%1").arg(review.proposal.toolTitle || "")
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            color: Theme.ink
            font.weight: Font.DemiBold
        }
        Label {
            objectName: "inputBatchCounts"
            Layout.fillWidth: true
            text: review.keeping ?
                qsTr("当前队列 %1 项 · 原始选择快照 %2 项").arg(review.includedCount).arg(review.originalCount) :
                review.restoring ? qsTr("恢复后 %1 项 · 原始选择 %2 项 · 保留新增 %3 项")
                    .arg(review.includedCount).arg(review.originalCount).arg(review.addedCount) :
                qsTr("原始选择 %1 项 · 本批使用 %2 项 · 暂不使用 %3 项")
                    .arg(review.originalCount).arg(review.includedCount).arg(review.excludedCount)
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            color: Theme.ink
            font.pixelSize: 15
            font.weight: Font.DemiBold
        }
        Label {
            Layout.fillWidth: true
            text: review.keeping ?
                qsTr("留用当前队列将放弃暂存的原始选择，之后不能一键恢复这批原始选择。不会删除文件或提交任务。") :
                review.restoring ? qsTr("本批中移除的原始项会按原位置恢复，再追加仍在工作区的新增项。不会提交任务。") :
                qsTr("确认后只更改当前输入范围，不会提交任务或删除文件。可恢复全部原始输入。")
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            color: Theme.secondary
        }
        Label {
            objectName: "inputBatchNotice"
            Layout.fillWidth: true
            visible: !!text
            text: review.stale ? qsTr("当前输入或工具已变化。请关闭后重新查看，尚未更改输入范围。") :
                !review.validPlan ? qsTr("这份预览不能应用，请重新选择输入。") : review.proposal.notice || ""
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            color: review.stale || !review.validPlan ? Theme.warning : Theme.secondary
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 8
            ReviewList {
                listName: "inputBatchIncluded"
                heading: review.keeping ? qsTr("留用的当前输入") :
                    review.restoring ? qsTr("恢复后的输入") : qsTr("本批使用")
                amount: review.includedCount
                rows: review.proposal.included || []
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.preferredWidth: 1
            }
            ReviewList {
                listName: "inputBatchExcluded"
                heading: review.restoring ? qsTr("恢复后不含") : qsTr("暂不使用，原选择仍保留")
                amount: review.excludedCount
                rows: review.proposal.excluded || []
                visible: review.excludedCount > 0
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.preferredWidth: 1
            }
        }
    }

    footer: RowLayout {
        spacing: 6
        GlowButton {
            objectName: "editInputBatchSelection"
            Layout.leftMargin: 10; Layout.bottomMargin: 10
            text: qsTr("返回修改勾选"); quiet: true
            visible: review.proposal.manual === true
            enabled: visible && review.canConfirm
            onClicked: review.confirmReview(true)
        }
        Item { Layout.fillWidth: true }
        GlowButton {
            id: cancel
            objectName: "cancelInputBatch"
            text: qsTr("取消")
            quiet: true
            Layout.bottomMargin: 10
            onClicked: review.close()
        }
        GlowButton {
            objectName: "confirmInputBatch"
            text: review.keeping ?
                (review.includedCount ? qsTr("留用当前 %1 项").arg(review.includedCount) : qsTr("留用空队列")) :
                review.restoring ? qsTr("恢复 %1 项输入").arg(review.includedCount) :
                qsTr("仅使用这 %1 项").arg(review.includedCount)
            primary: true
            destructive: review.keeping && !review.includedCount
            enabled: review.canConfirm
            Accessible.description: qsTr("只更改输入范围，不运行任务")
            Layout.rightMargin: 12
            Layout.bottomMargin: 10
            onClicked: review.confirmReview()
        }
    }

    component ReviewList: Rectangle {
        id: group
        required property string listName
        required property string heading
        required property int amount
        required property var rows
        color: Theme.canvas
        radius: Theme.radius
        border.color: Theme.border

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 7
            spacing: 4
            Label {
                Layout.fillWidth: true
                text: group.heading + " · " + group.amount
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                color: Theme.ink
                font.weight: Font.DemiBold
            }
            ListView {
                id: names
                objectName: group.listName
                Layout.fillWidth: true
                Layout.fillHeight: true
                model: group.rows
                clip: true
                reuseItems: true
                focus: false
                Accessible.name: group.heading
                ScrollBar.vertical: ScrollBar {}
                delegate: Label {
                    required property var modelData
                    width: names.width - 9
                    height: 26
                    text: (modelData.ordinal ? modelData.ordinal + ". " : "") + modelData.name
                    textFormat: Text.PlainText
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideMiddle
                    color: Theme.secondary
                }
                Label {
                    visible: group.amount === 0
                    anchors.centerIn: parent
                    text: qsTr("没有输入")
                    color: Theme.muted
                }
            }
            Label {
                objectName: group.listName + "Overflow"
                Layout.fillWidth: true
                visible: group.amount > group.rows.length
                text: qsTr("仅预览前 %1 项，另有 %2 项").arg(group.rows.length).arg(group.amount - group.rows.length)
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                color: Theme.muted
                font.pixelSize: 11
            }
        }
    }
}
