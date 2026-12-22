pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "WorkspaceInputFilter.js" as Search
import "WorkspaceIntakeBatch.js" as Batch
import "WorkspaceInputOrder.js" as Order

// A short-lived, presentation-only draft over a frozen queue. Never start
// work here: the existing batch review owns confirmation, apply and restore.
SurfaceDialog {
    id: picker
    objectName: "manualInputPicker"
    required property var queue
    required property string revision
    required property bool available
    signal reviewed(var indices, string stamp, var view)

    property var session: null
    property var flags: []
    property bool expired: false
    property bool next: false
    readonly property bool fresh: !!session && !expired && available && session.stamp === revision
    readonly property var chosen: {
        const out = []
        for (let i = 0; i < flags.length; ++i) if (flags[i]) out.push(i)
        return out
    }
    readonly property var matches: session ? Search.filter(session.index, query.text, "all", "").matches : []
    readonly property var shown: selectedOnly.checked ? matches.filter(row => !!flags[row.source]) : matches
    readonly property int shownPicked: shown.reduce((n, row) => n + (flags[row.source] ? 1 : 0), 0)
    readonly property bool canReview: fresh && Batch.canActivate(session.paths.length, chosen.length)

    title: qsTr("勾选临时批次")
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(646, Math.max(0, (parent?.width || 0) - 24))
    height: Math.min(512, Math.max(0, (parent?.height || 0) - 24))
    modal: true; focus: true; closePolicy: Popup.CloseOnEscape
    spacing: 5

    function offer(index, resume) {
        if (visible || session || !available || !index || !Batch.canActivate(queue.length, 1) ||
            index.allRows.length !== queue.length) return false
        const paths = Array.from(queue)
        if (!Batch.validPaths(paths)) return false
        const serial = index.allRows[0]?.snapshot
        if (!Number.isSafeInteger(serial) || !index.allRows.every((r,i) => r.source === i && r.snapshot === serial))
            return false
        const initial = new Array(paths.length).fill(false)
        if (resume) {
            if (resume.stamp !== revision || !Batch.equal(resume.original, paths) ||
                !Batch.validIndices(resume.indices, paths.length)) return false
            for (const i of resume.indices) initial[i] = true
        }
        next = false; expired = false
        query.text = resume?.view?.query || ""
        selectedOnly.checked = resume?.view?.selectedOnly === true
        flags = initial
        // Reuse the queue index for ordinary names. For unusual names,
        // search/disambiguate the safe displayed labels, never the raw paths.
        if (index.allRows.some(row => Order.safeDisplay(row.name) !== row.name))
            index = Search.prepare(index.allRows.map(row => Object.assign({}, row, {name: Order.safeDisplay(row.name)})))
        session = {paths, index, stamp: revision}
        open()
        // A user may already navigate to a row during the entrance animation.
        query.forceActiveFocus(Qt.TabFocusReason)
        return true
    }
    function setRows(rows, state) {
        if (!fresh || !rows.length) return
        const updated = flags.slice()
        for (const row of rows) {
            if (!Number.isSafeInteger(row?.source) || row.source < 0 || row.source >= updated.length ||
                session.index.allRows[row.source].snapshot !== row.snapshot) return
            updated[row.source] = state
        }
        flags = updated
    }
    function toggleAt(i) {
        if (i < 0 || i >= shown.length) return
        const row = shown[i]
        setRows([row], !flags[row.source])
    }
    function proceed() {
        if (!canReview || next) return
        if (!Batch.equal(session.paths, Array.from(queue))) { expired = true; return }
        next = true
        close()
    }
    onRevisionChanged: if (session && session.stamp !== revision) expired = true
    onAvailableChanged: if (session && !available) expired = true
    onClosed: {
        const send = next && canReview && Batch.equal(session.paths, Array.from(queue))
        const indices = send ? chosen.slice() : []
        const stamp = session?.stamp || ""
        const view = {query: query.text, selectedOnly: selectedOnly.checked}
        session = null; flags = []; next = false; expired = false
        query.clear(); selectedOnly.checked = false
        if (send) reviewed(indices, stamp, view)
    }
    contentItem: ColumnLayout {
        spacing: 4
        Label {
            Layout.fillWidth: true
            text: qsTr("跨筛选勾选，按原队列顺序成批。点“下一步”先核对，不会执行工具。")
            wrapMode: Text.Wrap; color: Theme.secondary; font.pixelSize: 12
        }
        RowLayout {
            Layout.fillWidth: true; spacing: 4
            TextField {
                id: query; objectName: "manualInputSearch"
                Layout.fillWidth: true; Layout.minimumWidth: 32
                placeholderText: qsTr("查找文件名"); maximumLength: 255; selectByMouse: true
                Accessible.name: qsTr("按文件名筛选，不改变勾选")
                onAccepted: if (!inputMethodComposing && list.count) list.place(0)
            }
            CheckBox {
                id: selectedOnly; objectName: "manualInputSelectedOnly"
                text: qsTr("仅看已勾")
                Accessible.description: qsTr("只改变显示；仍与当前文件名筛选同时生效")
            }
        }
        RowLayout {
            Layout.fillWidth: true; spacing: 5
            GlowButton {
                objectName: "manualInputPickShown"
                text: qsTr("勾选显示项"); compact: true; quiet: true
                enabled: picker.fresh && picker.shown.length > picker.shownPicked
                onClicked: picker.setRows(picker.shown, true)
            }
            GlowButton {
                objectName: "manualInputUnpickShown"
                text: qsTr("取消显示项"); compact: true; quiet: true
                enabled: picker.fresh && picker.shownPicked > 0
                onClicked: picker.setRows(picker.shown, false)
            }
            Item { Layout.fillWidth: true }
        }
        Label {
            objectName: "manualInputCounts"
            Layout.fillWidth: true
            text: qsTr("显示 %1 / %2 · 已勾 %3 · 筛选外已勾 %4")
                .arg(picker.shown.length).arg(picker.session?.paths.length || 0)
                .arg(picker.chosen.length).arg(picker.chosen.length - picker.shownPicked)
            wrapMode: Text.Wrap; color: Theme.ink
        }
        ListView {
            id: list; objectName: "manualInputList"
            Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumHeight: 0
            clip: true; reuseItems: true; model: picker.shown
            activeFocusOnTab: count > 0; keyNavigationEnabled: false
            highlightMoveDuration: 0
            ScrollBar.vertical: ScrollBar {}
            Accessible.name: qsTr("待勾选的原队列")
            Accessible.description: qsTr("方向键浏览，空格或回车勾选；Home 和 End 到首尾。")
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
                    picker.toggleAt(currentIndex); break
                default: return
                }
                event.accepted = true
            }
            delegate: CheckDelegate {
                id: row; objectName: "manualInputRow"
                required property var modelData
                required property int index
                readonly property int sourceIndex: modelData.source
                readonly property bool ambiguous: !!picker.session && Search.duplicated(picker.session.index, sourceIndex)
                readonly property string detail: ambiguous ? Order.safeDisplay(picker.session.paths[sourceIndex] || "") : ""
                width: Math.max(0, list.width - 12)
                height: ambiguous ? 46 : 34
                leftPadding: 5
                checked: !!picker.flags[sourceIndex]
                enabled: picker.fresh
                focusPolicy: Qt.ClickFocus
                highlighted: list.activeFocus && list.currentIndex === index
                nextCheckState: function() { return row.checked ? Qt.Checked : Qt.Unchecked }
                text: qsTr("%1. %2").arg(sourceIndex + 1).arg(modelData.name)
                Accessible.name: text
                Accessible.description: detail
                contentItem: Column {
                    rightPadding: row.indicator.width + 8
                    Label {
                        width: parent.width - parent.rightPadding; text: row.text
                        textFormat: Text.PlainText; elide: Text.ElideMiddle
                        color: Theme.ink; verticalAlignment: Text.AlignVCenter
                        height: row.ambiguous ? 22 : parent.height
                    }
                    Label {
                        id: pathLabel
                        width: parent.width - parent.rightPadding; text: row.detail
                        visible: row.ambiguous; textFormat: Text.PlainText
                        elide: Text.ElideMiddle; color: Theme.secondary; font.pixelSize: 11
                    }
                }
                ToolTip {
                    id: tip
                    // Full local path is exposed only for an ambiguous name, on deliberate focus or hover.
                    visible: row.ambiguous && pathLabel.truncated &&
                             (row.hovered || (list.activeFocus && list.currentIndex === row.index))
                    delay: 400; timeout: 7000
                    width: Math.max(70, Math.min(400, picker.width - 30))
                    contentItem: Label { text: row.detail; textFormat: Text.PlainText; wrapMode: Text.WrapAnywhere }
                }
                onClicked: {
                    // A recycled delegate may disappear when unchecking in selected-only mode.
                    const pos = index
                    if (picker.shown[pos]?.source !== sourceIndex) return
                    list.currentIndex = pos
                    picker.toggleAt(pos)
                    list.forceActiveFocus(Qt.MouseFocusReason)
                }
            }
            Label {
                anchors.centerIn: parent; width: parent.width
                visible: list.count === 0
                text: qsTr("没有匹配项，试试清除搜索或关闭“仅看已勾”。")
                horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap; color: Theme.muted
            }
        }
        Label {
            objectName: "manualInputNotice"
            Layout.fillWidth: true
            visible: picker.expired || !picker.chosen.length || picker.chosen.length === picker.session?.paths.length
            text: picker.expired ? qsTr("输入、工具或项目已变化，本次勾选未应用。请取消后重新打开。") :
                  picker.chosen.length ? qsTr("已勾全部输入，不需要建立临时批次。") : qsTr("至少勾选一项，未勾选的原输入会保留供恢复。")
            wrapMode: Text.Wrap; font.pixelSize: 12; color: picker.expired ? Theme.warning : Theme.secondary
        }
    }
    footer: RowLayout {
        Item { Layout.fillWidth: true }
        GlowButton {
            id: cancel; objectName: "manualInputCancel"
            Layout.bottomMargin: 8; text: qsTr("取消"); quiet: true
            onClicked: picker.close()
        }
        GlowButton {
            objectName: "manualInputReview"
            Layout.rightMargin: 10; Layout.bottomMargin: 8
            text: qsTr("下一步：核对"); primary: true; enabled: picker.canReview
            onClicked: picker.proceed()
        }
    }
}
