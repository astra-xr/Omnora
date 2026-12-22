pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "FolderContentsPlan.js" as Plan

// One explicit queue action. Browsing never sends paths to processing, recent
// files, settings or the task history. Only an unchanged, reconfirmed list is emitted.
SurfaceDialog {
    id: review
    objectName: "folderContentsReview"
    required property var service
    required property var inputs
    required property string revision
    property bool temporaryBatch: false
    // One session-only inverse operation. A different queue, page, tool or
    // project discards it even if an identical-looking list reappears.
    property string undoContext: revision
    property var undoRecord: null
    readonly property bool canUndo: !!undoRecord && undoRecord.context === undoContext &&
        Plan.equal(undoRecord.after, Array.from(inputs))
    signal restorationRequested(var paths, string context)
    onUndoContextChanged: undoRecord = null
    function rememberUndo(before, after) {
        if (!before.length || before.length > Plan.limit || after.length > Plan.limit ||
                !Plan.equal(after, Array.from(inputs))) return
        undoRecord = {before: before.slice(), after: after.slice(), context: undoContext}
    }
    function undoSelection() {
        if (!canUndo || visible) return false
        const record = undoRecord
        undoRecord = null
        restorationRequested(record.before.slice(), record.context)
        return true
    }
    signal replacementRequested(var paths, string revision, int added)
    property double serial: 0
    property string pendingId: ""
    property string phase: ""
    property string message: ""
    property string snapshotRevision: ""
    property var original: []
    property int at: -1
    property bool recursive: false
    property bool manualPick: false
    property var plan: null
    property var selected: []
    readonly property var projection: Plan.shown(plan, search.text, Qt.platform.os === "windows")
    readonly property int chosen: selected.reduce((count, yes) => count + (yes ? 1 : 0), 0)
    readonly property int projectedTotal: original.length - 1 + chosen
    readonly property bool canSelect: phase === "ready" && !!plan && !pendingId
    readonly property bool canConfirm: canSelect && chosen > 0 && projectedTotal <= Plan.limit && live()
    title: qsTr("从文件夹选入文件")
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.max(0, Math.min(720, (parent?.width || 0) - 20))
    height: Math.max(0, Math.min(560, (parent?.height || 0) - 20))
    padding: width < 530 ? 9 : 14
    spacing: 5
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape

    function live() {
        return at >= 0 && at < original.length && revision === snapshotRevision &&
            Plan.equal(original, Array.from(inputs))
    }
    function invalidate() {
        if (at < 0) return
        pendingId = ""
        phase = "stale"
        service?.cancel()
        message = qsTr("输入队列、工具或项目已变化。未修改任何输入；请关闭后从当前队列重新打开。")
    }
    onRevisionChanged: if (at >= 0 && snapshotRevision !== revision) invalidate()
    function openForSession() {
        open()
        // Set only the initial focus. The controls can already be operated
        // while the enter transition runs; onOpened would steal their focus.
        search.forceActiveFocus(Qt.TabFocusReason)
    }
    function show(index) {
        if (visible || !service || !Number.isInteger(index) || index < 0 || index >= inputs.length)
            return false
        if (inputs.length > Plan.limit) {
            openForSession()
            phase = "blocked"
            message = qsTr("队列已有 %1 项。请先缩小到 %2 项以内，再选文件夹里的文件。").arg(inputs.length).arg(Plan.limit)
            return true
        }
        original = Array.from(inputs)
        snapshotRevision = revision
        at = index
        recursive = false
        manualPick = false
        search.clear()
        plan = null
        selected = []
        openForSession()
        request("initial")
        return true
    }
    function request(kind) {
        if (!live()) { invalidate(); return }
        // Some I/O errors can be reported immediately; arm the state first.
        phase = kind
        const id = "folder-queue:" + (++serial)
        pendingId = id
        message = kind === "confirming" ? qsTr("正在重新核对文件夹内容…") : qsTr("正在读取文件名…")
        service.scan(original[at], recursive, id)
    }
    function finish(id, result) {
        if (!pendingId || id !== pendingId || at < 0) return
        pendingId = ""
        if (!live()) { invalidate(); return }
        const operation = phase
        const next = Plan.prepare(original, at, result, Qt.platform.os === "windows")
        if (!next) {
            phase = "error"
            message = (result?.error || qsTr("无法取得完整文件清单。")) +
                    qsTr(" 本次未替换，原文件夹仍在队列。")
            return
        }
        if (operation === "confirming") {
            if (!Plan.same(plan, next)) {
                phase = "changed"
                message = qsTr("文件夹清单已变化，未替换。请点「重新核对」，检查增减的项目后再确认。")
                return
            }
            const paths = Plan.replacement(original, at, next, selected)
            if (!paths) { phase = "error"; message = qsTr("所选范围无效，请重新核对。"); return }
            const token = snapshotRevision, count = chosen
            at = -1
            close()
            replacementRequested(paths, token, count)
            return
        }
        const prior = plan
        selected = Plan.choose(next, prior, selected, operation === "initial" || (operation === "scope" && !manualPick) || !prior)
        plan = next
        phase = "ready"
        message = ""
        if (operation === "refresh" && prior && !Plan.same(prior, next)) {
            manualPick = true
            message = qsTr("清单已刷新。已保留仍在的勾选，新出现的文件未勾选。")
        } else if (operation === "scope" && manualPick) {
            message = qsTr("已保留新范围内原有的勾选，新纳入的文件未勾选。")
        }
    }
    function pick(indices, value) {
        if (canSelect) {
            manualPick = true
            selected = Plan.adjust(plan, selected, indices, value)
        }
    }
    function toggle(i) {
        if (canSelect && plan.rows[i] && !plan.rows[i].duplicate) pick([i], !selected[i])
    }
    function setScope(value) {
        if (phase === "stale" || at < 0 || recursive === value) return
        recursive = value
        // Keep the old selection until the new scan returns, including
        // when the scope is changed several times before I/O completes.
        request("scope")
    }
    function releaseSession() {
        const wasPending = !!pendingId
        pendingId = ""
        at = -1
        if (wasPending) service?.cancel()
        original = []
        plan = null
        selected = []
        phase = ""
        message = ""
        snapshotRevision = ""
        search.clear()
    }
    onAboutToHide: releaseSession()
    Component.onDestruction: if (pendingId) service?.cancel()
    Connections {
        target: review.service
        function onFinished(requestId, result) { review.finish(requestId, result) }
    }
    contentItem: ColumnLayout {
        spacing: 4
        Label {
            Layout.fillWidth: true; Layout.minimumWidth: 0
            text: review.at >= 0 ? Plan.safeLabel(review.original[review.at] || "") : ""
            textFormat: Text.PlainText; elide: Text.ElideMiddle; color: Theme.ink
            id: sourceLabel
            PlainPathTip { visible: hoverFolder.hovered && sourceLabel.truncated; text: sourceLabel.text }
            HoverHandler { id: hoverFolder }
            Accessible.name: qsTr("所选文件夹：%1").arg(text)
        }
        Label {
            Layout.fillWidth: true; Layout.minimumWidth: 0
            text: review.temporaryBatch
                ? qsTr("只替换本批这一项。返回原队列时会恢复原文件夹，并追加本批仍保留的新文件。")
                : qsTr("只把本行文件夹换成勾选的文件，其他输入顺序不变。不会移动原件或运行工具。")
            textFormat: Text.PlainText; wrapMode: Text.Wrap; color: Theme.secondary; font.pixelSize: 12
        }
        RowLayout {
            Layout.fillWidth: true; spacing: 5
            CheckBox {
                objectName: "folderContentsRecursive"
                text: qsTr("含子文件夹")
                checked: review.recursive
                enabled: review.at >= 0 && review.phase !== "stale" && review.phase !== "confirming"
                onClicked: review.setScope(checked)
                Accessible.description: qsTr("未手动选择时默认勾选可用项。手动选择后切换范围仅保留原勾选，不会替你加选新文件。")
                ToolTip.visible: hovered; ToolTip.text: Accessible.description
            }
            Item { Layout.fillWidth: true }
            GlowButton {
                objectName: "folderContentsRefresh"
                text: qsTr("重新核对"); compact: true
                enabled: review.at >= 0 && !review.pendingId && review.phase !== "stale"
                onClicked: review.request("refresh")
            }
        }
        TextField {
            id: search
            objectName: "folderContentsSearch"
            Layout.fillWidth: true; Layout.minimumWidth: 0
            placeholderText: qsTr("筛选相对路径或扩展名，不改变勾选")
            Accessible.name: qsTr("筛选文件夹内容")
            selectByMouse: true
            onAccepted: if (!inputMethodComposing && rows.count) rows.place(0)
        }
        RowLayout {
            Layout.fillWidth: true; spacing: 6
            GlowButton {
                objectName: "folderContentsAllShown"
                text: qsTr("选中显示项"); quiet: true; compact: true
                enabled: review.canSelect && review.projection.length > 0
                onClicked: review.pick(review.projection, true)
            }
            GlowButton {
                objectName: "folderContentsNoneShown"
                text: qsTr("取消显示项"); quiet: true; compact: true
                enabled: review.canSelect && review.projection.length > 0
                onClicked: review.pick(review.projection, false)
            }
            Item { Layout.fillWidth: true }
        }
        Label {
            objectName: "folderContentsCounts"
            Layout.fillWidth: true; Layout.minimumWidth: 0
            text: qsTr("显示 %1 / %2 · 已勾 %3 · 已在队列 %4").arg(review.projection.length)
                .arg(review.plan?.rows.length || 0).arg(review.chosen).arg(review.plan?.existing || 0)
            textFormat: Text.PlainText; color: Theme.ink; wrapMode: Text.Wrap
        }
        ListView {
            id: rows
            objectName: "folderContentsList"
            Layout.fillWidth: true; Layout.minimumHeight: 0; Layout.fillHeight: true
            model: review.projection
            clip: true; reuseItems: true
            activeFocusOnTab: count > 0
            keyNavigationEnabled: false
            ScrollBar.vertical: ScrollBar {}
            Accessible.name: qsTr("可选文件，相对路径")
            Accessible.description: qsTr("上下键浏览，空格或回车勾选；已在队列的文件不可重复加入")
            function place(i) {
                if (i < 0 || i >= count) return
                currentIndex = i; positionViewAtIndex(i, ListView.Contain); forceActiveFocus(Qt.TabFocusReason)
            }
            Keys.onPressed: event => {
                if (!count || (event.modifiers & ~Qt.KeypadModifier) !== Qt.NoModifier) return
                switch (event.key) {
                case Qt.Key_Down: place(Math.min(count - 1, currentIndex + 1)); break
                case Qt.Key_Up: place(Math.max(0, currentIndex - 1)); break
                case Qt.Key_Home: place(0); break
                case Qt.Key_End: place(count - 1); break
                case Qt.Key_Space: case Qt.Key_Return: case Qt.Key_Enter:
                    if (currentIndex >= 0) review.toggle(model[currentIndex])
                    break
                default: return
                }
                event.accepted = true
            }
            highlightMoveDuration: 0
            highlight: Rectangle {
                visible: rows.activeFocus; radius: Theme.radius; color: Theme.selection; border.color: Theme.focusRim
            }
            delegate: CheckDelegate {
                id: row
                objectName: "folderContentsRow"
                required property int index
                required property int modelData
                readonly property int fileIndex: modelData
                readonly property var info: review.plan?.rows[fileIndex]
                readonly property string relativePath: info?.relative || ""
                width: Math.max(0, rows.width - 10)
                height: 36
                leftPadding: 5
                checked: !!review.selected[fileIndex]
                enabled: review.canSelect && !!info && !info.duplicate
                focusPolicy: Qt.ClickFocus
                highlighted: rows.activeFocus && rows.currentIndex === index
                // Set the value from the model after input. Never use an auto-
                // checked delegate as the list of files to submit.
                nextCheckState: function() { return row.checked ? Qt.Checked : Qt.Unchecked }
                onClicked: {
                    rows.currentIndex = index
                    review.toggle(fileIndex)
                    rows.forceActiveFocus(Qt.MouseFocusReason)
                }
                text: (info?.duplicate ? qsTr("已在队列 · ") : "") + (info?.name || "")
                contentItem: Label {
                    text: row.text; textFormat: Text.PlainText; elide: Text.ElideMiddle
                    verticalAlignment: Text.AlignVCenter
                    rightPadding: row.indicator.width + 10
                    color: row.info?.duplicate ? Theme.muted : Theme.ink
                }
                Accessible.name: row.text
                PlainPathTip { visible: row.hovered; text: row.text }
            }
            Label {
                anchors.centerIn: parent; width: parent.width; horizontalAlignment: Text.AlignHCenter
                visible: review.canSelect && rows.count === 0
                text: review.plan?.files.length ? qsTr("没有匹配项，试试清除筛选。") : qsTr("这个范围内没有可导入的普通文件。")
                wrapMode: Text.Wrap; color: Theme.muted
            }
        }
        Label {
            Layout.fillWidth: true; Layout.minimumWidth: 0; visible: !!review.plan
            text: qsTr("略过：子目录 %1 · 隐藏 %2 · 链接 %3 · 其他 %4")
                .arg(review.plan?.counts[2] || 0).arg(review.plan?.counts[0] || 0)
                .arg(review.plan?.counts[1] || 0).arg(review.plan?.counts[3] || 0)
            wrapMode: Text.Wrap; color: Theme.secondary; font.pixelSize: 12
        }
        Label {
            objectName: "folderContentsNotice"
            Layout.fillWidth: true; Layout.minimumWidth: 0; visible: !!text
            text: review.message || (review.projectedTotal > Plan.limit
                ? qsTr("替换后超过 %1 项，请减少勾选。").arg(Plan.limit) : "")
            textFormat: Text.PlainText; wrapMode: Text.Wrap
            color: ["error", "changed", "stale", "blocked"].includes(review.phase) || review.projectedTotal > Plan.limit
                ? Theme.warning : Theme.secondary
        }
    }
    footer: RowLayout {
        Item { Layout.fillWidth: true }
        GlowButton {
            id: cancel; objectName: "folderContentsCancel"
            Layout.bottomMargin: 8; text: qsTr("取消"); quiet: true
            onClicked: review.close()
        }
        GlowButton {
            objectName: "folderContentsConfirm"
            Layout.rightMargin: 10; Layout.bottomMargin: 8
            text: qsTr("替换为所选文件"); primary: true
            enabled: review.canConfirm
            onClicked: if (review.canConfirm) review.request("confirming")
        }
    }
    component PlainPathTip: ToolTip {
        id: tip
        delay: 450; timeout: 6000
        width: Math.max(60, Math.min(390, review.width - 24))
        contentItem: Label {
            text: tip.text; textFormat: Text.PlainText; wrapMode: Text.WrapAnywhere
        }
    }
}
