pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "WorkspaceIntakeBatch.js" as Inputs

// A modal proposal owned by the still-open source library. Nothing here
// submits a task, changes a project, or writes out a snapshot.
SurfaceDialog {
    id: review
    objectName: "libraryInputReview"
    required property var controller
    required property var workspaceInputs
    required property string workspaceRevision
    required property bool temporaryBatch
    required property double sourceRevision
    required property bool sourceOpen
    required property var currentSource

    signal transferred(string mode, var paths)
    signal refreshRequested()
    property var proposal: null
    property string failure: ""
    readonly property bool stale: !proposal || !sourceOpen || proposal.sourceRevision !== sourceRevision ||
        proposal.workspaceRevision !== workspaceRevision || proposal.batch !== temporaryBatch ||
        !Inputs.equal(proposal.original, Array.from(workspaceInputs))
    readonly property bool actionable: visible && !stale && !failure

    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(646, Math.max(0, (parent?.width || 0) - 28))
    height: Math.min(414, Math.max(0, (parent?.height || 0) - 28))
    title: qsTr("把资料载入当前输入")
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape

    function snapshot(scope) {
        const value = controller.libraryInputReceipt(scope.id, scope.filter, scope.shown, scope.selection)
        if (!value || value.error) return {error: value?.error || qsTr("无法核对资料库")}
        const paths = Array.from(value.paths || [])
        const stamps = Array.from(value.inputStamps || [])
        const count = Object.keys(scope.selection).length
        if (!count || !value.catalogStamp || !Inputs.validPaths(paths) || !paths.length ||
                new Set(paths).size !== paths.length || paths.length > count ||
                stamps.length !== count || stamps.some(stamp => typeof stamp !== "string" || !stamp))
            return {error: qsTr("所选资料的身份记录不完整，请重新核对。")}
        return {paths, stamps, catalog: value.catalogStamp}
    }

    // Caller supplies copied plain values, never a live delegate or a list
    // index. The order is always the library's order, not checkbox-click order.
    function offer(scope) {
        if (!sourceOpen || proposal || visible) return qsTr("请先返回当前资料库。")
        const initial = snapshot(scope)
        if (initial.error) return initial.error
        const current = Array.from(workspaceInputs)
        if (!current.length && !temporaryBatch) {
            transferred("replace", initial.paths)
            return ""
        }
        const additions = Inputs.novelPaths(current, initial.paths)
        const newPaths = new Set(additions)
        failure = ""
        proposal = {scope, original: current, paths: initial.paths, stamps: initial.stamps,
            catalog: initial.catalog, sourceRevision, workspaceRevision, batch: temporaryBatch,
            additions, same: Inputs.equal(current, initial.paths),
            rows: initial.paths.map(path => ({path, added: newPaths.has(path)}))}
        open()
        return ""
    }

    function sameScope(pinned, live) {
        if (!live || pinned.id !== live.id || pinned.filter.source !== live.filter.source ||
                pinned.filter.tag !== live.filter.tag || !Inputs.equal(pinned.shown, live.shown)) return false
        const keys = Object.keys(pinned.selection)
        return keys.length === Object.keys(live.selection).length &&
            keys.every(id => pinned.selection[id] === live.selection[id])
    }

    function applyChoice(mode) {
        if (!actionable || (mode !== "append" && mode !== "replace")) return false
        const p = proposal
        // QML var arrays/maps can be edited in-place without emitting a change
        // signal. In addition to the UI epoch, compare current values at click.
        if (!Inputs.equal(p.original, Array.from(workspaceInputs)) ||
                !sameScope(p.scope, currentSource(p.scope.mode, p.scope.asset))) {
            failure = qsTr("当前输入或资料库选择已变化，请返回列表重新核对。")
            return false
        }
        const latest = snapshot(p.scope)
        if (latest.error || latest.catalog !== p.catalog || !Inputs.equal(latest.paths, p.paths) ||
                !Inputs.equal(latest.stamps, p.stamps)) {
            failure = latest.error || qsTr("资料库已重新保存，或所选文件的身份或属性已变化。当前输入未修改。")
            return false
        }
        // Retain every original row (including duplicates), and only remove a
        // batch return point when the replacement differs, including its order.
        const paths = mode === "append" ? p.original.concat(p.additions) : latest.paths
        proposal = null
        close()
        transferred(mode, paths)
        return true
    }
    onOpened: cancelButton.forceActiveFocus()
    onClosed: { proposal = null; failure = "" }

    contentItem: ColumnLayout {
        spacing: 6
        Label {
            objectName: "libraryInputSummary"
            Layout.fillWidth: true
            text: review.proposal ? qsTr("当前 %1 项 · %2 个引用 / %3 条路径 · 已有 %4 条")
                .arg(review.proposal.original.length).arg(review.proposal.stamps.length)
                .arg(review.proposal.paths.length).arg(review.proposal.paths.length - review.proposal.additions.length) : ""
            wrapMode: Text.Wrap; font.weight: Font.DemiBold; color: Theme.ink
        }
        Label {
            Layout.fillWidth: true
            text: review.proposal ? qsTr("追加后 %1 项，保留原顺序；替换后 %2 项，按库内顺序。不删除文件、不运行任务。")
                .arg(review.proposal.original.length + review.proposal.additions.length).arg(review.proposal.paths.length) : ""
            wrapMode: Text.Wrap; color: Theme.secondary
        }
        Label {
            Layout.fillWidth: true
            visible: !!review.proposal?.batch
            text: review.proposal?.same ? qsTr("临时批次：清单和顺序完全相同，追加或替换都保留“返回原队列”。") :
                qsTr("临时批次：追加仍可返回原队列；替换会结束批次，不再保留原队列。")
            wrapMode: Text.Wrap; color: Theme.warning
        }
        ListView {
            id: pathList
            objectName: "libraryInputPaths"
            Layout.fillWidth: true; Layout.fillHeight: true
            model: review.proposal?.rows || []
            clip: true; reuseItems: true
            activeFocusOnTab: true; keyNavigationEnabled: true
            Accessible.name: qsTr("按资料库顺序列出的有效路径")
            ScrollBar.vertical: ScrollBar {}
            delegate: Label {
                required property int index
                required property var modelData
                width: Math.max(0, pathList.width - 12)
                height: Math.max(26, implicitHeight + 4)
                text: qsTr("%1. [%2] %3").arg(index + 1).arg(modelData.added ? qsTr("新增") : qsTr("已有")).arg(modelData.path)
                Accessible.name: text
                textFormat: Text.PlainText; elide: Text.ElideMiddle; verticalAlignment: Text.AlignVCenter; color: Theme.ink
                HoverHandler { id: hover }
                ToolTip.visible: hover.hovered && truncated
                ToolTip.delay: 400
                ToolTip.text: modelData.path
            }
        }
        Label {
            objectName: "libraryInputWarning"
            Layout.fillWidth: true
            // A long path must not push the buttons off a small window.
            text: review.failure || (review.stale ? qsTr("当前输入、项目或资料库选择已变化，请取消后重新载入。") : "")
            visible: !!text; textFormat: Text.PlainText; wrapMode: Text.WrapAnywhere; maximumLineCount: 3
            elide: Text.ElideRight; color: Theme.warning
        }
    }
    footer: RowLayout {
        spacing: 6
        Item { Layout.fillWidth: true }
        GlowButton {
            id: cancelButton
            objectName: "cancelLibraryInputs"
            text: qsTr("取消"); quiet: true
            Layout.bottomMargin: 10
            onClicked: review.close()
        }
        GlowButton {
            objectName: "refreshLibraryInputs"
            text: qsTr("刷新列表")
            visible: !!review.failure
            Layout.bottomMargin: 10; Layout.rightMargin: 12
            onClicked: { review.close(); review.refreshRequested() }
        }
        GlowButton {
            objectName: "replaceWithLibraryInputs"
            text: qsTr("替换现有输入")
            Accessible.description: qsTr("只留下本次资料，按库内顺序排列。")
            enabled: review.actionable; visible: !review.failure
            Layout.bottomMargin: 10
            onClicked: review.applyChoice("replace")
        }
        GlowButton {
            objectName: "appendLibraryInputs"
            text: review.proposal?.additions.length ? qsTr("追加 %1 项").arg(review.proposal.additions.length) : qsTr("保留现有输入")
            Accessible.description: qsTr("保留原输入及顺序，只在末尾追加新路径。")
            enabled: review.actionable; visible: !review.failure; primary: true
            Layout.bottomMargin: 10; Layout.rightMargin: 12
            onClicked: review.applyChoice("append")
        }
    }
}
