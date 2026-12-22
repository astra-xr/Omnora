pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "WorkspaceInputFilter.js" as InputFilter

SurfaceDialog {
    id: dialog
    required property var controller
    helpProvider: controller
    helpId: "file.rename"
    helpTool: controller.tools?.find(spec => spec.id === helpId) || null
    signal taskSubmitted(string taskId)
    property var rows: []
    property var inputs: []
    property var options: ({})
    property string destination: ""
    property string planId: ""
    property string presetIdentity: ""
    property string notice: ""
    property bool loading: false
    property string previewProject: ""
    readonly property string liveProject: controller?.activeProject || ""
    readonly property int issueCount: rows.reduce((count, row) => count + (row.error ? 1 : 0), 0)
    // Index once per worker result, not once per key stroke. The path already
    // contains the original basename. Normalize for display matching only;
    // receipts and manual-name keys always use the exact native spelling.
    readonly property var searchIndex: rows.map(row => ({
        source: InputFilter.folded(row.source), name: InputFilter.folded(row.name)
    }))
    readonly property var shownRows: {
        const term = InputFilter.folded(search.text.trim())
        if (!term && !issuesOnly.checked) return rows
        const result = []
        for (let i = 0; i < rows.length; ++i) {
            if ((!issuesOnly.checked || rows[i].error) &&
                    (!term || searchIndex[i].source.includes(term) || searchIndex[i].name.includes(term)))
                result.push(rows[i])
        }
        return result
    }
    readonly property bool applicable: visible && previewProject === liveProject && !controller.inspecting &&
        !loading && !manualEditor.visible && notice === "" && planId !== "" && rows.length > 0 && issueCount === 0
    // No delegate/index is authority for a recheck. Remember the original
    // path; use the nearest visible row only if an edit removes that match.
    property var returnPoint: null
    property string lastSource: ""
    title: qsTr("批量重命名预览")
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(880, Math.max(0, (parent?.width || 0) - 32))
    height: Math.min(570, Math.max(0, (parent?.height || 0) - 32))
    padding: height < 500 ? 10 : 16
    spacing: height < 500 ? 5 : 12
    modal: true
    focus: true
    onOpened: if (!manualEditor.visible) search.forceActiveFocus(Qt.TabFocusReason)
    onLiveProjectChanged: if (visible && liveProject !== previewProject) close()
    // Invalidate synchronously, even while the worker is still answering. Its
    // single-flight runner refuses a new preview while that one is in flight.
    onAboutToHide: {
        restoreFocus.stop()
        returnPoint = null
        lastSource = ""
        loading = false
        manualEditor.close()
        manualEditor.sourcePath = ""
        manualField.clear()
        rows = []
        inputs = []
        options = ({})
        destination = ""
        presetIdentity = ""
        planId = ""
        notice = ""
        search.clear()
        issuesOnly.checked = false
    }

    function showPreview(paths, params, output, identity) {
        if (visible || loading || controller.inspecting) return
        inputs = paths.slice()
        options = Object.assign({}, params)
        // A manual name is only valid against this preview's input and order.
        delete options.expected_plan
        delete options.manual_names
        destination = output
        presetIdentity = identity || ""
        previewProject = liveProject
        open()
        startScan()
    }

    function startScan() {
        if (!visible || loading || controller.inspecting || previewProject !== liveProject || !inputs.length)
            return false
        planId = ""
        notice = ""
        loading = true
        controller.previewRename(inputs, options)
        return true
    }

    function refreshBatch() {
        if (!visible || manualEditor.visible || loading || controller.inspecting || !inputs.length) return false
        const index = rowsView.currentIndex
        returnPoint = {path: shownRows[index]?.source || lastSource, index, focusList: true}
        if (returnPoint.path) lastSource = returnPoint.path
        return startScan()
    }

    function editRow(row) {
        if (!visible || manualEditor.visible || loading || controller.inspecting || !row?.source) return
        const index = shownRows.findIndex(current => current.source === row.source)
        if (index < 0 || previewProject !== liveProject) return
        const current = shownRows[index]
        rowsView.place(index, false)
        returnPoint = {path: current.source, index, focusList: true}
        lastSource = current.source
        manualEditor.sourcePath = current.source
        manualField.text = current.custom ? options.manual_names[current.source] : current.name || current.old
        manualEditor.open()
    }

    function recheckName(path, name) {
        if (!visible || !manualEditor.visible || path !== manualEditor.sourcePath || loading || controller.inspecting ||
                previewProject !== liveProject || !rows.some(row => row.source === path)) return false
        const names = Object.assign({}, options.manual_names || {})
        if (name.trim()) names[path] = name
        else delete names[path]
        options = Object.assign({}, options, {manual_names: names})
        return startScan()
    }

    function clearFilters() {
        const index = rowsView.currentIndex
        const path = shownRows[index]?.source || lastSource
        search.clear()
        issuesOnly.checked = false
        returnPoint = path ? {path, index, focusList: false} : null
        search.forceActiveFocus(Qt.TabFocusReason)
        restoreFocus.restart()
    }

    function restoreSelection(finish) {
        if (!visible || !returnPoint || manualEditor.visible || loading) return
        const point = returnPoint
        const index = shownRows.findIndex(row => row.source === point.path)
        const fallback = Math.min(Math.max(0, point.index), shownRows.length - 1)
        rowsView.forceLayout()
        const placed = rowsView.place(index < 0 ? fallback : index, finish && point.focusList)
        if (!finish) {
            // Restore the index immediately; restore focus after the popup
            // transition and model replacement have both finished.
            restoreFocus.restart()
            return
        }
        returnPoint = null
        if (!placed && point.focusList) search.forceActiveFocus(Qt.TabFocusReason)
    }

    Timer { id: restoreFocus; interval: 0; onTriggered: dialog.restoreSelection(true) }

    function submitPreview() {
        if (!applicable)
            return
        const confirmed = Object.assign({}, options, {expected_plan: planId})
        let taskId = ""
        if (presetIdentity) {
            if (!controller.submitPreset(presetIdentity, "file.rename", [], inputs, confirmed, destination)) {
                notice = controller.status || "未能启动重命名预设"
                return
            }
            taskId = controller.jobs[controller.jobs.length - 1]?.taskId || ""
        } else {
            taskId = controller.submit("file.rename", inputs, confirmed, destination)
        }
        if (!taskId) {
            notice = controller.status || "未能提交重命名任务"
            return
        }
        taskSubmitted(taskId)
        close()
    }

    Connections {
        target: dialog.controller
        function onRenamePreviewReady(rows, plan, error) {
            if (!dialog.visible || !dialog.loading || dialog.previewProject !== dialog.liveProject) return
            dialog.rows = error ? [] : Array.from(rows)
            dialog.planId = error ? "" : plan
            dialog.notice = error
            dialog.loading = false
            dialog.restoreSelection(false)
        }
    }

    SurfaceDialog {
        id: manualEditor
        objectName: "editRenameRow"
        property string sourcePath: ""
        title: qsTr("修改输出文件名")
        modal: true; focus: true
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(520, Math.max(0, (parent?.width || 0) - 32))
        onOpened: { manualField.forceActiveFocus(); manualField.selectAll() }
        onClosed: {
            sourcePath = ""
            manualField.clear()
            dialog.restoreSelection(false)
        }

        function apply(name) {
            if (dialog.recheckName(sourcePath, name)) close()
        }

        contentItem: ColumnLayout {
            Label { text: qsTr("原文件完整路径（可选中复制）"); color: Theme.secondary }
            TextField {
                objectName: "renameSourcePath"
                Layout.fillWidth: true
                Accessible.name: qsTr("原文件完整路径")
                text: manualEditor.sourcePath; readOnly: true; selectByMouse: true
            }
            Label {
                Layout.fillWidth: true
                text: qsTr("输入完整文件名（含扩展名）。仅复制，不转换格式；留空恢复批量规则。")
                wrapMode: Text.Wrap
            }
            TextField {
                id: manualField
                objectName: "renameRowName"
                Accessible.name: qsTr("自定义输出文件名")
                Layout.fillWidth: true
                maximumLength: 255
                // An unconsumed Return during a preedit must not trigger a
                // scan. Native input methods still receive their keys first.
                Keys.onPressed: event => {
                    if (inputMethodComposing && (event.key === Qt.Key_Return || event.key === Qt.Key_Enter))
                        event.accepted = true
                }
                onAccepted: if (!inputMethodComposing) manualEditor.apply(text)
            }
            RowLayout {
                Layout.fillWidth: true
                GlowButton { objectName: "renameRestoreRule"; text: qsTr("恢复规则"); onClicked: manualEditor.apply("") }
                Item { Layout.fillWidth: true }
                GlowButton { objectName: "renameCancelEdit"; text: qsTr("取消"); onClicked: manualEditor.close() }
                GlowButton {
                    objectName: "recheckRenameRow"
                    text: qsTr("重新检查"); primary: true
                    onClicked: manualEditor.apply(manualField.text)
                }
            }
        }
    }

    contentItem: ColumnLayout {
        spacing: dialog.height < 500 ? 4 : 7
        RowLayout {
            Layout.fillWidth: true
            TextField {
                id: search
                objectName: "renameSearch"
                Layout.fillWidth: true; Layout.minimumWidth: 0
                placeholderText: qsTr("搜索原名、新名或原路径")
                Accessible.name: placeholderText
                onTextEdited: dialog.returnPoint = null
                Keys.enabled: !inputMethodComposing
                Keys.onDownPressed: event => {
                    if (event.modifiers !== Qt.NoModifier || !rowsView.place(0, true)) event.accepted = false
                }
            }
            CheckBox {
                id: issuesOnly
                objectName: "renameIssuesOnly"
                text: qsTr("只看需处理")
                onToggled: dialog.returnPoint = null
            }
            GlowButton {
                objectName: "renameClearFilters"
                visible: !!search.text || issuesOnly.checked
                text: qsTr("清除筛选"); compact: true
                onClicked: dialog.clearFilters()
            }
        }
        RowLayout {
            Layout.fillWidth: true
            Label {
                objectName: "renameMatchSummary"
                Layout.fillWidth: true; Layout.minimumWidth: 0
                text: dialog.loading ? qsTr("正在核对整批文件…") : dialog.notice ||
                    qsTr("显示 %1 / %2 项 · 整批 %3 项需处理").arg(dialog.shownRows.length)
                        .arg(dialog.rows.length).arg(dialog.issueCount)
                font.weight: Font.DemiBold; textFormat: Text.PlainText
                wrapMode: Text.WrapAnywhere; maximumLineCount: 3; elide: Text.ElideRight
            }
            GlowButton {
                objectName: "renameRevealIssues"
                visible: !dialog.loading && dialog.issueCount > 0 && !!search.text.trim() &&
                    dialog.shownRows.reduce((n, row) => n + (row.error ? 1 : 0), 0) < dialog.issueCount
                text: qsTr("查看全部需处理"); compact: true
                onClicked: {
                    dialog.returnPoint = null
                    search.clear()
                    issuesOnly.checked = true
                    rowsView.place(0, true)
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            Label { Layout.fillWidth: true; Layout.preferredWidth: 1; text: qsTr("原文件名 / 所在目录"); font.bold: true }
            Label { Layout.fillWidth: true; Layout.preferredWidth: 1; text: qsTr("输出文件名"); font.bold: true }
            Item { Layout.preferredWidth: 66 }
        }
        Item {
            Layout.fillWidth: true; Layout.fillHeight: true
            RenameReviewList {
                id: rowsView
                anchors.fill: parent
                model: dialog.shownRows
                canEdit: !dialog.loading && !dialog.controller.inspecting
                onEditRequested: row => dialog.editRow(row)
            }
            Label {
                objectName: "renameEmptyState"
                anchors.centerIn: parent
                width: Math.max(0, parent.width - 10)
                visible: !dialog.loading && !dialog.notice && dialog.rows.length > 0 && !dialog.shownRows.length
                text: issuesOnly.checked && !dialog.issueCount ? qsTr("全批已没有需处理项。清除筛选可查看全部文件。") :
                    qsTr("没有符合当前筛选的文件。请更换关键词或清除筛选。")
                wrapMode: Text.Wrap; horizontalAlignment: Text.AlignHCenter; color: Theme.secondary
            }
        }
        Label {
            Layout.fillWidth: true
            text: qsTr("筛选只影响显示。确认后复制整批文件，原件不变。")
            textFormat: Text.PlainText; wrapMode: Text.Wrap; color: Theme.secondary
        }
        RowLayout {
            Layout.fillWidth: true
            GlowButton {
                objectName: "renameRefresh"
                text: qsTr("刷新整批")
                enabled: !dialog.loading && !dialog.controller.inspecting && !manualEditor.visible && !!dialog.inputs.length
                onClicked: dialog.refreshBatch()
            }
            Item { Layout.fillWidth: true }
            GlowButton { objectName: "renameBack"; text: qsTr("返回修改"); onClicked: dialog.close() }
            GlowButton {
                objectName: "renameSubmit"; text: qsTr("复制并重命名")
                highlighted: true; enabled: dialog.applicable
                Accessible.description: qsTr("复制整批 %1 项，不是仅复制筛选结果。").arg(dialog.rows.length)
                onClicked: dialog.submitPreview()
            }
        }
    }
}
