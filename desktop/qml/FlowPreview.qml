pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "FlowPreviewReview.js" as Review

SurfaceDialog {
    id: pane
    required property var controller
    helpProvider: controller
    helpId: "page.flowPreview"
    signal submitted(string taskId)
    signal locate(string nodeId, string advice)
    property var editorRef: null
    property string stopId: ""
    property string snapshot: ""
    property string confirmingOutput: ""
    property string errorNode: ""
    readonly property var flagged: rows.filter(row => row.issues?.length)
    readonly property int blocked: flagged.filter(row => row.issues.some(issue => issue.blocking)).length
    readonly property bool hasRoute: !!summary && summary.routed + summary.uncertain > 0
    readonly property bool canRun: ready && !pending && !blocked && hasRoute && !!destination.trim()
    signal favoritesChanged()
    property url workflowUrl: ""
    property string previewedText: ""
    property bool remembered: false
    property var workflow: null
    property var files: []
    property var libraryScope: null
    property string workflowName: ""
    property string destination: ""
    property var rows: []
    property var summary: null
    property string notice: ""
    property bool pending: false
    property bool ready: false
    property int checkedInputs: -1
    property string nodeFilter: "all"
    property real reviewGeneration: 0
    property var reviewedSummary: null
    property string reviewNotice: ""
    readonly property var displayRows: Review.project(rows, workflow, controller?.tools)
    readonly property var shownRows: Review.filter(displayRows, filterQuery.text, nodeFilter)
    readonly property var stateCounts: Review.stateCounts(displayRows)
    readonly property string summaryText: buildAnonymousSummary()
    readonly property bool canReviewSummary: visible && !!snapshot && !!summaryText &&
        typeof controller?.copyText === "function"

    title: "运行前预演"
    // The editor already spends space on its header, canvas and footer. A
    // secondary dialog must use the window, not subtract that chrome again.
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(760, Math.max(0, (parent?.width || 0) - 32))
    height: Math.min(560, Math.max(0, (parent?.height || 0) - 32))
    readonly property bool compactReview: height < 500
    padding: compactReview ? 10 : 16
    spacing: compactReview ? 5 : 12
    modal: true
    focus: true
    onAboutToHide: {
        expireSummary()
        pending = false
        confirmingOutput = ""
        ready = false
    }
    onClosed: {
        snapshot = ""
        summary = null
        libraryScope = null
        workflow = null
        rows = []
        files = []
        previewedText = ""
        checkedInputs = -1
        resetNodeFilter()
    }
    onDestinationChanged: expireSummary()
    onStopIdChanged: expireSummary()
    onSnapshotChanged: expireSummary()
    onFilesChanged: expireSummary()
    onLibraryScopeChanged: expireSummary()
    onWorkflowChanged: expireSummary()
    onRowsChanged: expireSummary()
    onSummaryChanged: expireSummary()
    onReadyChanged: if (!ready) expireSummary()

    function resetNodeFilter() {
        nodeFilter = "all"
        filterQuery.clear()
    }

    function expireSummary() {
        reviewGeneration += 1
        reviewedSummary = null
        reviewNotice = ""
        if (anonymousSummary?.visible) anonymousSummary.close()
    }

    function buildAnonymousSummary() {
        return ready && !pending ? Review.anonymousText(summary, rows, checkedInputs) : ""
    }

    function beginAnonymousSummary() {
        if (!canReviewSummary || anonymousSummary.visible || !sameSelection()) return false
        const text = buildAnonymousSummary()
        if (!text) return false
        reviewedSummary = {generation: reviewGeneration, snapshot, text}
        reviewNotice = ""
        anonymousSummary.open()
        return true
    }

    function copyAnonymousSummary() {
        const reviewed = reviewedSummary
        if (!anonymousSummary.opened || !canReviewSummary || !reviewed ||
                reviewed.generation !== reviewGeneration || reviewed.snapshot !== snapshot ||
                !sameSelection() || reviewedSummary !== reviewed) return false
        const current = buildAnonymousSummary()
        if (!current || current !== reviewed.text) {
            expireSummary()
            notice = qsTr("预演统计已变化，请重新预演后再整理摘要。")
            return false
        }
        const error = controller.copyText(current)
        reviewNotice = error || qsTr("已复制核对过的匿名摘要。")
        return !error
    }

    function showPlan(target) {
        resetNodeFilter()
        stopId = target
        libraryScope = null
        workflowName = target ? "仅运行至 " + target + "（含其上游）" : "全部节点"
        open()
        scan()
    }

    function showLibraryPlan(scope, url, output) {
        resetNodeFilter()
        libraryScope = scope
        destination = output
        workflow = null
        rows = []
        summary = null
        ready = false
        pending = false
        workflowUrl = url
        remembered = !!scope.favoritePath
        previewedText = ""
        workflowName = controller.localPath(url).split(/[/\\]/).pop()
        open()
        scan()
    }

    function currentFile() {
        return libraryScope.favoritePath
                ? controller.libraryWorkflow(libraryScope.id, libraryScope.favoritePath)
                : controller.readLocalWorkflow(workflowUrl)
    }

    // Always compare against the file actually previewed, including on explicit
    // run. If it changed, a new scan and a fresh click are required.
    function stillPreviewed() {
        const result = currentFile()
        if (result.error || result.text !== previewedText)
            return invalidate(result.error || "工作流文件已变化，请重新预演后确认。")
        return true
    }

    function rememberWorkflow() {
        if (!libraryScope || !ready || !stillPreviewed()) return false
        const error = controller.rememberLibraryWorkflow(libraryScope.id, workflowUrl, previewedText)
        if (error) { notice = error; return false }
        remembered = true
        favoritesChanged()
        notice = "已收藏到本库，记录路径及内容指纹，不保存这次勾选。"
        return true
    }

    function resolveLibraryFiles(checkOnly) {
        const scope = libraryScope
        const resolved = controller.selectedLibraryInputs(scope.id, scope.filter, scope.shown, scope.selection)
        if (resolved.error || !resolved.paths.length)
            return invalidate(resolved.error || "资料库中没有可用的所选输入")
        const current = Array.from(resolved.paths, path => String(path))
        if (checkOnly)
            return JSON.stringify(current) === JSON.stringify(files) ||
                invalidate("资料库输入或顺序已变化，请重新预演。")
        files = current
        return true
    }

    function invalidate(message) {
        expireSummary()
        ready = false
        checkedInputs = -1
        snapshot = ""
        rows = []
        summary = null
        notice = message
        const prefix = /^([a-z][a-z0-9_-]{0,31})：/.exec(message)
        errorNode = prefix && editorRef && editorRef.nodes.some(node => node.id === prefix[1]) ? prefix[1] : ""
        return false
    }

    function scan() {
        if (pending) return
        expireSummary()
        snapshot = ""
        errorNode = ""
        checkedInputs = -1
        // A rescan replaces authority (rows, snapshot and reviewed report),
        // not the user's display filter. New sessions reset the filter.
        rows = []
        summary = null
        ready = false
        if (controller.inspecting) {
            notice = "当前还有其他检查正在运行，请稍后重新预演。"
            return
        }
        if (libraryScope) {
            workflow = null
            previewedText = ""
            const result = currentFile()
            if (result.error) { notice = result.error; return }
            try { workflow = JSON.parse(result.text) }
            catch (error) { notice = "无法解析工作流 JSON"; return }
            if (!resolveLibraryFiles(false)) return
            previewedText = result.text
        } else if (editorRef) {
            previewedText = JSON.stringify(editorRef.planFor(stopId))
            workflow = JSON.parse(previewedText)
            files = Array.from(editorRef.files, path => String(path))
            destination = editorRef.outputDirectory
        }
        if (!workflow) return
        pending = true
        notice = "正在检查工作流…"
        controller.previewGraph(workflow, files)
    }

    function sameSelection() {
        if (libraryScope) return stillPreviewed() && resolveLibraryFiles(true)
        if (!editorRef?.visible || JSON.stringify(editorRef.planFor(stopId)) !== previewedText ||
                JSON.stringify(Array.from(editorRef.files, path => String(path))) !== JSON.stringify(files) ||
                editorRef.outputDirectory !== destination)
            return invalidate("节点、输入或输出目录已变化，请重新预演。")
        return true
    }

    function run() {
        if (!visible || !canRun || controller.inspecting || !sameSelection()) return false
        // Only this explicit click arms a submission. A normal preview,
        // re-scan or a late response after closing must never enqueue work.
        confirmingOutput = destination
        pending = true
        ready = false
        notice = "正在复核输入与工作流，关闭可取消本次提交…"
        controller.previewGraph(workflow, files)
        return true
    }

    function receive(result, error) {
        if (!visible || !pending) return
        pending = false
        const output = confirmingOutput
        confirmingOutput = ""
        if (error) return invalidate(error)
        if (!result?.summary || !result.nodes || !/^[a-f0-9]{64}$/.test(result.snapshot || ""))
            return invalidate("预演结果不完整，请检查处理引擎后重新预演。")
        if (output) {
            if (result.snapshot !== snapshot || output !== destination)
                return invalidate("输入、流程或检查结果已变化，未提交。请重新预演后确认。")
            if (!sameSelection()) return
            const size = controller.jobs?.length || 0
            const failure = controller.submitReviewedGraph(workflow, files, output, result.snapshot)
            if (failure) return invalidate(failure)
            close()
            submitted(controller.jobs?.length > size ? (controller.jobs[controller.jobs.length - 1].taskId || "") : "")
            return
        }
        snapshot = result.snapshot
        rows = result.nodes
        summary = result.summary
        checkedInputs = Number.isSafeInteger(result.inputs) ? result.inputs : -1
        ready = true
        notice = !result.inputs ? "没有可读输入，请重新选择文件或有内容的文件夹。"
               : !hasRoute ? "没有输入进入处理工具，请检查筛选条件。"
               : blocked ? "有 " + blocked + " 个节点需要修正，修正后再预演。"
               : "每步最多展示 12 条路径。运行前复核全部输入信息，其中 " + result.hashed + " 份校验内容。"
    }

    function locateResult(row) {
        // The cursor is an index in the filtered view, not in the workflow.
        // Both mouse and keyboard locate by the actual node ID, and neither
        // can activate a task or access the editor from a library review.
        if (!row || !editorRef || !ready || pending || !sameSelection()) return
        const issues = row.issues || []
        const issue = issues.find(item => item.blocking) || issues[0]
        jump(row.id, issue ? issue.message + "。" + issue.action : qsTr("可在右侧修改节点参数。"))
    }

    function jump(nodeId, advice) {
        if (!editorRef || pending) return
        close()
        locate(nodeId, advice)
    }

    Connections {
        target: pane.controller
        function onFlowPreviewReady(result, error) { pane.receive(result, error) }
    }
    Connections {
        target: pane.editorRef
        ignoreUnknownSignals: true
        function onNodesChanged() { pane.expireSummary() }
        function onFilesChanged() { pane.expireSummary() }
        function onOutputDirectoryChanged() { pane.expireSummary() }
        function onVisibleChanged() { if (!pane.editorRef?.visible) pane.expireSummary() }
    }

    SurfaceDialog {
        id: anonymousSummary
        objectName: "workflowPreviewAnonymousSummary"
        title: qsTr("核对匿名预演摘要")
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(590, Math.max(0, (parent?.width || 0) - 38))
        height: Math.min(475, Math.max(0, (parent?.height || 0) - 38))
        modal: true
        focus: true
        closePolicy: Popup.CloseOnEscape
        onOpened: closeReview.forceActiveFocus()
        onClosed: {
            pane.reviewedSummary = null
            pane.reviewNotice = ""
        }
        contentItem: ColumnLayout {
            spacing: 7
            Label {
                Layout.fillWidth: true
                text: qsTr("只含计数；不含文件名、路径、名称、编号、参数或原始提示。")
                wrapMode: Text.Wrap
                textFormat: Text.PlainText
                color: Theme.secondary
            }
            ScrollView {
                id: reportScroll
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumHeight: 58
                contentWidth: availableWidth
                clip: true
                ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                Accessible.name: qsTr("阅读匿名摘要预览")
                background: Rectangle {
                    color: Theme.canvas
                    border.color: Theme.border
                    radius: Theme.radius
                }
                Label {
                    objectName: "workflowPreviewAnonymousText"
                    width: reportScroll.availableWidth
                    padding: 8
                    text: pane.reviewedSummary?.text || ""
                    textFormat: Text.PlainText
                    wrapMode: Text.Wrap
                    color: Theme.ink
                }
            }
            Label {
                objectName: "workflowPreviewCopyNotice"
                Layout.fillWidth: true
                visible: !!text
                text: pane.reviewNotice
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
            }
        }
        footer: RowLayout {
            spacing: 6
            Item { Layout.fillWidth: true }
            GlowButton {
                id: closeReview
                objectName: "closeWorkflowPreviewSummary"
                text: qsTr("关闭摘要")
                quiet: true
                Layout.bottomMargin: 9
                onClicked: anonymousSummary.close()
            }
            GlowButton {
                objectName: "copyWorkflowPreviewSummary"
                text: qsTr("复制摘要")
                primary: true
                enabled: pane.canReviewSummary && !!pane.reviewedSummary
                Layout.rightMargin: 11
                Layout.bottomMargin: 9
                Accessible.description: qsTr("仅将已核对的纯文本摘要写入剪贴板")
                onClicked: pane.copyAnonymousSummary()
            }
        }
    }

    contentItem: ColumnLayout {
        spacing: pane.compactReview ? 3 : 5
        Label {
            Layout.fillWidth: true
            visible: !!pane.workflowName
            text: pane.workflowName
            textFormat: Text.PlainText
            elide: Text.ElideMiddle
            font.bold: true
        }
        Label {
            Layout.fillWidth: true
            text: pane.notice
            wrapMode: Text.WrapAnywhere
            textFormat: Text.PlainText
        }
        Label {
            objectName: "workflowPreviewSummary"
            Layout.fillWidth: true
            visible: !!pane.summary
            text: pane.summary ? ("已检查 " + (pane.summary.routed + pane.summary.no_tool_route + pane.summary.uncertain)
                  + " 个文件 · " + pane.summary.routed + " 个已确定工具路径"
                  + " · " + pane.summary.no_tool_route + " 个未进入工具节点"
                  + " · " + pane.summary.uncertain + " 个路径待确认\n"
                  + "进入节点不代表执行成功；下游产物和审批以实际运行为准。") : ""
            wrapMode: Text.WrapAnywhere
            textFormat: Text.PlainText
        }
        GlowButton {
            objectName: "locateWorkflowError"
            visible: !!pane.errorNode
            text: "定位节点 " + pane.errorNode
            onClicked: pane.jump(pane.errorNode, pane.notice.slice(pane.errorNode.length + 1))
        }
        RowLayout {
            Layout.fillWidth: true
            visible: !!pane.summary
            Label { text: "输出目录" }
            TextField {
                Layout.fillWidth: true
                text: pane.destination
                readOnly: !pane.libraryScope || pane.pending
                placeholderText: "请回编辑器设置输出目录"
                onTextEdited: pane.destination = text
            }
        }
        RowLayout {
            Layout.fillWidth: true
            visible: pane.ready
            spacing: 6
            TextField {
                id: filterQuery
                objectName: "workflowPreviewSearch"
                Layout.fillWidth: true
                maximumLength: 128
                placeholderText: qsTr("筛选节点名称、标识或类型")
                Accessible.name: qsTr("筛选预演节点")
                Accessible.description: qsTr("只筛选显示，不改变运行范围")
                // A candidate-list arrow belongs to the input method.
                Keys.enabled: !inputMethodComposing
                Keys.onDownPressed: event => {
                    if (event.modifiers !== Qt.NoModifier || !previewList.count) {
                        event.accepted = false
                        return
                    }
                    previewList.currentIndex = 0
                    previewList.positionViewAtBeginning()
                    previewList.forceActiveFocus(Qt.TabFocusReason)
                }
            }
            GlowButton {
                objectName: "workflowPreviewClearFilter"
                text: qsTr("清除")
                compact: true
                quiet: true
                visible: !!filterQuery.text || pane.nodeFilter !== "all"
                onClicked: pane.resetNodeFilter()
            }
            GlowButton {
                objectName: "openWorkflowPreviewSummary"
                text: qsTr("匿名摘要")
                compact: true
                quiet: true
                enabled: pane.canReviewSummary
                onClicked: pane.beginAnonymousSummary()
            }
        }
        Flow {
            Layout.fillWidth: true
            Layout.preferredHeight: implicitHeight
            visible: pane.ready
            spacing: 4
            StateChip {
                objectName: "workflowPreviewFilterAll"
                category: "all"
                text: qsTr("全部 %1").arg(pane.stateCounts.all)
            }
            StateChip {
                objectName: "workflowPreviewFilterBlocked"
                category: "blocked"
                text: qsTr("需修正 %1").arg(pane.stateCounts.blocked)
            }
            StateChip {
                objectName: "workflowPreviewFilterWarning"
                category: "warning"
                text: qsTr("仅提示 %1").arg(pane.stateCounts.warning)
            }
            StateChip {
                objectName: "workflowPreviewFilterEmpty"
                category: "empty"
                text: qsTr("无输入或无匹配 %1").arg(pane.stateCounts.empty)
                Accessible.description: qsTr("没有输入的节点，或没有文件通过的筛选分支。")
            }
        }
        RowLayout {
            Layout.fillWidth: true
            visible: pane.ready
            spacing: 4
            Label {
                objectName: "workflowPreviewShownCount"
                Layout.fillWidth: true
                text: qsTr("显示 %1 / %2 个节点。筛选不改变运行范围。")
                    .arg(pane.shownRows.length).arg(pane.rows.length)
                    + (pane.editorRef && !pane.compactReview ? qsTr(" ↑↓ 浏览，Enter 定位节点。") : "")
                textFormat: Text.PlainText
                color: Theme.secondary
                wrapMode: Text.Wrap
            }
            GlowButton {
                objectName: "workflowPreviewRevealBlockers"
                text: qsTr("查看全部需修正")
                compact: true
                quiet: true
                visible: pane.stateCounts.blocked > pane.shownRows.filter(entry => entry.state?.blocked).length
                Accessible.description: qsTr("清除查询并只显示会阻止运行的节点，不会运行任务。")
                onClicked: {
                    filterQuery.clear()
                    pane.nodeFilter = "blocked"
                    filterQuery.forceActiveFocus(Qt.TabFocusReason)
                }
            }
        }
        Label {
            Layout.fillWidth: true
            visible: pane.ready && pane.shownRows.length === 0
            text: qsTr("没有符合条件的节点。可清除筛选或切回全部。")
            textFormat: Text.PlainText
            color: Theme.muted
            wrapMode: Text.Wrap
        }
        ListView {
            id: previewList
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 10
            objectName: "flowPreviewRows"
            model: pane.shownRows
            activeFocusOnTab: true
            enabled: pane.ready && count > 0
            Accessible.name: qsTr("预演节点及提示")
            Accessible.description: pane.editorRef ? qsTr("上下键选择，回车定位到编辑器，不会运行。") : qsTr("上下键浏览节点。")
            onModelChanged: {
                currentIndex = pane.shownRows.length ? 0 : -1
                positionViewAtBeginning()
            }
            highlightMoveDuration: 0
            highlightResizeDuration: 0
            highlight: Rectangle {
                visible: previewList.activeFocus
                color: "transparent"
                border.color: Theme.focusRim
                border.width: 1
                radius: Theme.radius
            }
            Keys.onPressed: event => {
                if ((event.modifiers & ~Qt.KeypadModifier) !== Qt.NoModifier ||
                        (event.key !== Qt.Key_Enter && event.key !== Qt.Key_Return)) return
                event.accepted = true
                pane.locateResult(pane.shownRows[currentIndex]?.row)
            }
            delegate: Column {
                id: row
                required property var modelData
                width: Math.max(0, previewList.width - 10)
                spacing: 3
                readonly property var result: modelData.row
                readonly property var issues: result.issues || []
                RowLayout {
                    width: parent.width
                    Label {
                        Layout.fillWidth: true
                        text: row.result.id + " · " + row.modelData.type +
                              (row.modelData.title ? " · " + row.modelData.title : "") +
                              " · 输入 " + row.result.incoming + (row.result.kind === "filter"
                              ? " · 进入分支 " + row.result.matched : " · 预计处理 " + row.result.matched)
                              + (row.result.pending ? " · " + row.result.pending + " 项为预估" : "")
                        textFormat: Text.PlainText
                        wrapMode: Text.WrapAnywhere
                        font.bold: true
                    }
                    GlowButton {
                        objectName: "locateWorkflowNode"
                        visible: !!pane.editorRef
                        enabled: !pane.pending
                        text: "定位节点"
                        compact: true
                        onClicked: pane.locateResult(row.result)
                    }
                }
                Repeater {
                    model: row.issues
                    delegate: Label {
                        required property var modelData
                        width: row.width
                        text: (modelData.blocking ? "需修正 · " : "提示 · ") + modelData.message + "。" + modelData.action
                        textFormat: Text.PlainText
                        wrapMode: Text.WrapAnywhere
                        color: modelData.blocking ? Theme.error : Theme.secondary
                    }
                }
                Label {
                    width: parent.width
                    text: (row.result.incoming_estimates > 0 ? "含预估产物，以下为来源路径\n" : "") +
                        (row.result.input_files || []).join("\n")
                    visible: !!text
                    wrapMode: Text.WrapAnywhere
                    color: Theme.secondary
                    textFormat: Text.PlainText
                }
                Label {
                    width: parent.width
                    visible: row.result.kind === "filter" && row.result.matched !== row.result.incoming
                    text: row.result.matched > 0 ? "进入分支的文件\n" + (row.result.files || []).join("\n") : "此分支没有匹配文件"
                    wrapMode: Text.WrapAnywhere
                    textFormat: Text.PlainText
                }
            }
            ScrollBar.vertical: ScrollBar {}
        }

    }
    component StateChip: GlowButton {
        required property string category
        compact: true
        quiet: true
        selected: pane.nodeFilter === category
        Accessible.checkable: true
        Accessible.checked: selected
        onClicked: pane.nodeFilter = category
    }

    footer: RowLayout {
        GlowButton {
            objectName: "rescanWorkflow"
            text: "重新预演"
            enabled: !pane.pending && !pane.controller.inspecting
            onClicked: pane.scan()
        }
        GlowButton {
            objectName: "rememberLibraryWorkflow"
            text: pane.remembered ? "已收藏到本库" : "收藏到本库"
            visible: !!pane.libraryScope
            enabled: pane.ready && !pane.remembered
            onClicked: pane.rememberWorkflow()
        }
        Item { Layout.fillWidth: true }
        GlowButton { text: "关闭"; onClicked: pane.close() }
        GlowButton {
            objectName: pane.editorRef ? "confirmEditorFlow" : "runLibraryWorkflow"
            text: pane.confirmingOutput ? "复核中…" : pane.stopId ? "运行至此节点" : "运行工作流"
            primary: true
            enabled: pane.canRun && !pane.controller.inspecting
            onClicked: pane.run()
        }
    }
}
