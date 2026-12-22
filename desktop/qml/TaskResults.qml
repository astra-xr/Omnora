import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

SurfaceDialog {
    id: dialog
    helpProvider: dialog.controller
    helpId: "page.results"
    required property var controller
    property int jobIndex: -1
    property string taskId: ""
    property string directory: ""
    property var items: []
    property var selected: []
    property alias query: search.text
    property alias stateFilter: state.currentIndex
    property bool onlyOversize: false
    property bool documentPreviewAvailable: true
    property var pendingDocuments: null
    property var suspendedDocuments: null
    property var nextScroll: null
    property int resultRevision: 0
    readonly property bool filtered: !!query.trim() || stateFilter !== 0 || onlyOversize
    readonly property var selectedSet: new Set(selected)
    readonly property var selectedFileRows: items.filter(item =>
        item.canReuse && !item.folder && selectedSet.has(item.path))
    readonly property var selectedFiles: selectedFileRows.map(item => item.path)
    readonly property int issueCount: items.filter(item => !item.canReuse).length
    readonly property var oversizeFiles: controller.jobs[jobIndex]?.toolId === "image.compress"
        ? items.filter(item => item.canReuse && !!item.imageTargetRetry).map(item => item.path)
        : []
    readonly property var displayedItems: {
        if (!filtered) return items
        const terms = query.trim().toLowerCase().split(/\s+/).filter(Boolean)
        return items.filter(item => {
            if (onlyOversize && (!item.canReuse || !item.imageTargetRetry)) return false
            if (stateFilter === 1 && !item.canReuse) return false
            if (stateFilter === 2 && item.canReuse) return false
            if (stateFilter === 3 && !selectedSet.has(item.path)) return false
            const name = String(item.relativeName || item.name).toLowerCase()
            return terms.every(term => name.includes(term))
        })
    }
    readonly property var matches: displayedItems.filter(item => item.canReuse).map(item => item.path)
    readonly property var matchedSelection: matches.filter(path => selectedSet.has(path))
    // A result outside the filter is recoverable by showing the selection. A
    // changed row is already visible; a removed record has no checkbox at all.
    readonly property var recordedPaths: new Set(items.map(item => item.path))
    readonly property var displayedPaths: filtered
        ? new Set(displayedItems.map(item => item.path)) : recordedPaths
    readonly property var missingSelection: selected.filter(path => !recordedPaths.has(path))
    readonly property int hiddenCount: filtered
        ? selected.filter(path => recordedPaths.has(path) && !displayedPaths.has(path)).length : 0
    readonly property int visibleIssueCount: displayedItems.filter(item =>
        !item.canReuse && selectedSet.has(item.path)).length
    readonly property string selectionIssue: {
        const notes = []
        if (hiddenCount) notes.push(qsTr("筛选外还有 %1 项已勾选，可查看所选。").arg(hiddenCount))
        if (visibleIssueCount) notes.push(qsTr("所选中有 %1 项已变化或不可用，可逐项取消勾选。").arg(visibleIssueCount))
        if (missingSelection.length) notes.push(qsTr("有 %1 项已不在结果清单，可取消缺失勾选。").arg(missingSelection.length))
        return notes.join(" ")
    }
    readonly property var scanPdfs: items.some(item => item.scanIndex) ?
        displayedItems.filter(item => item.canReuse && item.pdf).map(item => item.path) : []
    readonly property var selectedOversize: oversizeFiles.filter(path => selectedSet.has(path))
    readonly property bool ready: selected.length > 0 && hiddenCount === 0 && visibleIssueCount === 0 &&
        !missingSelection.length && matchedSelection.length === selected.length && selectedSet.size === selected.length
    readonly property bool forLibrary: ready && !!taskId && selectedFiles.length === selected.length && selected.length <= 200
    readonly property bool documentSourceReady: {
        const job = controller.jobs[jobIndex]
        return !!taskId && !!directory && job?.taskId === taskId &&
            job.directory === directory && (job.state === "完成" ||
                (job.state === "部分成功" && Number(job.batch?.succeeded) > 0 && Number(job.batch?.failed) > 0))
    }
    readonly property string documentReadIssue: {
        if (!documentPreviewAvailable) return qsTr("请先返回或关闭已有的阅读会话。")
        if (!selected.length) return qsTr("勾选 1–32 个文档文件后，可以在万象中一起阅读。")
        if (selectionIssue) return selectionIssue
        if (selected.length > 32) return qsTr("一次最多阅读 32 份文档，请减少勾选。")
        if (!documentSourceReady) return qsTr("只可阅读已成功写入且可核实的任务结果。")
        if (selectedSet.size !== selected.length || selectedFileRows.length !== selected.length ||
                !selectedFileRows.every(item => dialog.isReadingDocument(item)))
            return qsTr("所选含文件夹、不可用文件或不支持的格式。请只勾选可阅读的文档，不会自动跳过。")
        if (!selectedFileRows.every(item => dialog.hasReadingSnapshot(item)))
            return qsTr("有结果缺少文件大小或修改时间记录，请用原打开方式。")
        return ""
    }
    readonly property bool canReadSelection: !documentReadIssue
    property string notice: ""
    property var retryItem: null
    property var retryPaths: []
    signal resultFilesChosen(var paths)
    signal documentsRequested(var paths, string taskId, string directory)
    signal pairedDocumentsRequested(var paths, string oldId, string newId, string relative)
    signal libraryRequested(string taskId, var paths)
    signal scanSearchRequested(string path)
    signal privacyReportRequested(int job, string path)
    signal scanQualityPageRequested(string path, int page)
    property var scanQualityRows: []
    property string scanQualityReport: ""
    required property string outputPath

    title: "任务结果"
    anchors.centerIn: Overlay.overlay
    width: Math.min(parent.width - 32, 850)
    height: Math.min(parent.height - 32, 580)
    modal: true

    onClosed: finishDocumentRequest()
    onOpened: {
        const scroll = nextScroll
        if (!scroll) return
        nextScroll = null
        const revision = resultRevision
        Qt.callLater(() => {
            if (dialog.opened && dialog.resultRevision === revision) dialog.restoreReviewScroll(scroll)
        })
    }

    function resetFilters() {
        search.clear()
        stateFilter = 0
        onlyOversize = false
    }

    function showJob(index, folder) {
        resultRevision++
        pendingDocuments = null
        suspendedDocuments = null
        nextScroll = null
        jobIndex = index
        taskId = controller.jobs[index]?.taskId || ""
        directory = folder
        selected = []
        resetFilters()
        items = Array.from(controller.resultItems(index))
        resultRows.positionViewAtBeginning()
        notice = ""
        open()
    }

    function choose(path, checked) {
        if (checked && (selectedSet.has(path) || !matches.includes(path))) return
        selected = checked ? selected.concat([path]) : selected.filter(item => item !== path)
    }

    function toggleMatches() {
        const next = new Set(selected)
        const remove = matchedSelection.length === matches.length
        for (const path of matches) {
            if (remove) next.delete(path)
            else next.add(path)
        }
        selected = Array.from(next)
    }

    function selectScanPdfs() {
        selected = scanPdfs.slice()
    }

    function sameJob() {
        const job = controller.jobs[jobIndex]
        if (job && (job.taskId || "") === taskId && job.directory === directory) return true
        notice = "来源任务已变化，请关闭窗口后重新打开结果。"
        return false
    }

    function recheck() {
        if (!sameJob()) return
        const before = selected.length
        items = Array.from(controller.resultItems(jobIndex))
        if (!oversizeFiles.length) onlyOversize = false
        const reusable = new Set(items.filter(item => item.canReuse).map(item => item.path))
        selected = selected.filter(path => reusable.has(path))
        notice = before > selected.length
            ? "所选中有 " + (before - selected.length) + " 项不可用或已变化，未继续。已保留 " + selected.length + " 项，请核对后再操作。"
            : "已重新检查，" + issueCount + " 项需检查。"
    }

    // A previous snapshot is not permission to silently drop a missing file.
    // Re-check on every handoff, including the trip to the library preview.
    function checkedSelection() {
        if (!ready || !sameJob()) return []
        const paths = Array.from(controller.useResults(jobIndex, selected))
        if (paths.length === selected.length && new Set(paths).size === selected.length &&
                paths.every(path => selectedSet.has(path))) return paths
        const count = selected.length
        recheck()
        if (count === selected.length) notice = "未能核实整批结果，请检查后重试。"
        return []
    }

    function retryOversize() {
        if (!ready || !sameJob() || !selectedOversize.length || selectedOversize.length > 256 || !outputPath)
            return false
        notice = controller.submitImageTargetRetry(jobIndex, selectedOversize, outputPath)
        if (notice)
            return false
        close()
        return true
    }

    function openLibrary() {
        if (!forLibrary) return false
        const paths = checkedSelection()
        if (!paths.length) return false
        close()
        libraryRequested(taskId, paths)
        return true
    }

    function useSelected() {
        const paths = checkedSelection()
        if (!paths.length) return false
        // Keep this surface, its selection, filters and scroll behind the choice.
        // The receiver closes it only when the whole handoff is committed.
        resultFilesChosen(paths)
        return true
    }

    function isReadingDocument(item) {
        return !!item && !item.folder && typeof item.name === "string" &&
            controller.isDocumentFormat(item.name)
    }

    function hasReadingSnapshot(item) {
        return Number.isSafeInteger(item.bytes) && item.bytes >= 0 && Number.isSafeInteger(item.modifiedMs)
    }

    function readItem(path) {
        const item = displayedItems.find(row => row.path === path)
        if (!item?.canReuse || !isReadingDocument(item)) {
            notice = qsTr("这项结果不能在万象中阅读，请重新检查或使用原打开方式。")
            return false
        }
        if (!hasReadingSnapshot(item)) {
            notice = qsTr("此结果缺少文件大小或修改时间记录，请用原打开方式。")
            return false
        }
        return requestDocuments([path])
    }

    function readSelected() {
        if (!canReadSelection) {
            notice = documentReadIssue === selectionIssue ? "" : documentReadIssue
            return false
        }
        return requestDocuments(selectedFiles)
    }

    function requestDocuments(paths) {
        if (!opened || pendingDocuments) return false
        if (!documentPreviewAvailable) {
            notice = qsTr("请先返回或关闭已有的阅读会话。")
            return false
        }
        if (!sameJob()) return false
        if (!documentSourceReady) {
            notice = qsTr("只可阅读已成功写入且可核实的任务结果。")
            return false
        }
        pendingDocuments = {
            paths: paths.slice(), index: jobIndex, taskId, directory, revision: resultRevision,
            scroll: captureReviewScroll()
        }
        close()
        return true
    }

    function exactDocumentOrigin(origin) {
        return documentSourceReady && !!origin && origin.revision === resultRevision && origin.index === jobIndex &&
            origin.taskId === taskId && origin.directory === directory
    }

    function captureReviewScroll() {
        resultRows.cancelFlick()
        // ListView's origin may shift when delegates are recreated; keep the actual top row.
        const y = resultRows.contentY
        let index = -1
        for (let delta = 1; index < 0 && delta <= resultRows.spacing + 1; ++delta)
            index = resultRows.indexAt(4, y + delta)
        const row = resultRows.itemAtIndex(index)
        return {path: displayedItems[index]?.path || "", index,
                into: row ? y - row.y : 0, offset: Math.max(0, y - resultRows.originY)}
    }

    function restoreReviewScroll(scroll) {
        resultRows.forceLayout()
        let index = scroll.path ? displayedItems.findIndex(item => item.path === scroll.path) : -1
        if (index < 0 && scroll.index >= 0) index = Math.min(scroll.index, resultRows.count - 1)
        if (index >= 0) {
            resultRows.positionViewAtIndex(index, ListView.Beginning)
            if (scroll.into) {
                resultRows.contentY += scroll.into
                resultRows.returnToBounds()
            }
        } else {
            resultRows.contentY = resultRows.originY +
                Math.min(scroll.offset, Math.max(0, resultRows.contentHeight - resultRows.height))
        }
    }

    function reopenAfterDocumentRequest(scroll) {
        nextScroll = scroll
        open()
    }

    function finishDocumentRequest() {
        const request = pendingDocuments
        pendingDocuments = null
        if (!request || !exactDocumentOrigin(request)) return
        if (!documentPreviewAvailable) {
            notice = qsTr("请先返回或关闭已有的阅读会话。")
            reopenAfterDocumentRequest(request.scroll)
            return
        }
        const paths = Array.from(controller.readableTaskDocuments(request.index, request.taskId, request.paths) || [])
        if (!exactDocumentOrigin(request)) return
        if (paths.length !== request.paths.length || paths.some((path, i) => path !== request.paths[i])) {
            notice = qsTr("未打开任何文档：有结果已变化或无法核实。已保留勾选，请重新检查。")
            reopenAfterDocumentRequest(request.scroll)
            return
        }
        suspendedDocuments = {
            index: request.index, taskId: request.taskId, directory: request.directory,
            revision: request.revision, scroll: request.scroll
        }
        documentsRequested(paths, request.taskId, request.directory)
    }

    function resumeDocuments(sourceTaskId, sourceDirectory) {
        const origin = suspendedDocuments
        if (!origin || sourceTaskId !== origin.taskId || sourceDirectory !== origin.directory || opened) return false
        suspendedDocuments = null
        if (!exactDocumentOrigin(origin)) return false
        items = Array.from(controller.resultItems(jobIndex))
        // Keep every selection. The live warning distinguishes how to recover
        // and disappears as soon as the user resolves the issue.
        notice = ""
        reopenAfterDocumentRequest(origin.scroll)
        return true
    }

    function releaseDocuments(sourceTaskId, sourceDirectory) {
        if (!suspendedDocuments || suspendedDocuments.taskId !== sourceTaskId ||
                suspendedDocuments.directory !== sourceDirectory) return false
        suspendedDocuments = null
        return true
    }

    function openItem(path) {
        if (!sameJob()) return
        notice = controller.openResult(jobIndex, path) ? "" : "无法打开此文件，请查看输出目录"
    }

    function searchScan(path) {
        if (!sameJob()) return
        if (!controller.useResults(jobIndex, [path]).length) {
            notice = "索引已变化或不可用，请重新检查。"
            return
        }
        close()
        scanSearchRequested(path)
    }

    function openPrivacyReport(path) {
        if (!sameJob()) return
        close()
        privacyReportRequested(jobIndex, path)
    }

    function reviewScanQuality(path) {
        if (!sameJob()) return false
        const report = controller.scanQualityPages(jobIndex, path)
        if (!report.path) {
            notice = "无法定位源页，请确认源 PDF 和报告未移动或改写。"
            return false
        }
        scanQualityReport = path
        scanQualityRows = report.pages
        scanQualityPicker.currentIndex = 0
        scanQualityDialog.open()
        return true
    }

    function jumpToScanQualityPage() {
        if (!sameJob()) return false
        const report = controller.scanQualityPages(jobIndex, scanQualityReport)
        const current = scanQualityRows[scanQualityPicker.currentIndex]
        if (!report.path || !current || !report.pages.some(entry => entry.page === current.page)) {
            scanQualityDialog.close()
            notice = "源 PDF 或报告已变化，请重新检查。"
            return false
        }
        scanQualityDialog.close()
        close()
        scanQualityPageRequested(report.path, current.page - 1)
        return true
    }

    function reviewRetry(item) {
        retryItem = item
        retryPaths = [item.scanFailures[0].path]
        scanRetry.open()
    }

    function submitRetry() {
        if (!retryItem || !sameJob())
            return
        notice = controller.submitScanRetry(jobIndex, retryItem.path, retryPaths, outputPath)
        scanRetry.close()
        if (!notice.length)
            close()
    }

    function sizeLabel(bytes) {
        if (!Number.isFinite(bytes) || bytes < 0) return "大小未知"
        if (bytes < 1024)
            return bytes + " B"
        if (bytes < 1048576)
            return (bytes / 1024).toFixed(1) + " KiB"
        return (bytes / 1048576).toFixed(2) + " MiB"
    }

    contentItem: ColumnLayout {
        TaskFeedbackReceipt {
            objectName: "resultsErrorFeedback"
            Layout.fillWidth: true
            controller: dialog.controller; taskId: dialog.taskId
            onRetryNotice: message => dialog.notice = message
        }

        spacing: 8
        RowLayout {
            Layout.fillWidth: true
            Label {
                Layout.fillWidth: true
                text: dialog.items.length ? dialog.displayedItems.length + " / " + dialog.items.length + " 项"
                    + " · 已选 " + dialog.selected.length + (dialog.issueCount ? " · 需检查 " + dialog.issueCount : "")
                    : "这条记录仅保留了输出目录"
                font.bold: true
                wrapMode: Text.Wrap
            }
            GlowButton {
                objectName: "refreshTaskResults"
                compact: true
                text: "重新检查"
                visible: dialog.items.length > 0 || dialog.selected.length > 0
                onClicked: dialog.recheck()
            }
            GlowButton {
                objectName: "selectScanPdfs"
                text: dialog.filtered ? "仅选匹配 PDF" : "仅选扫描 PDF"
                compact: true
                visible: dialog.scanPdfs.length > 0
                onClicked: dialog.selectScanPdfs()
            }
            GlowButton {
                text: "清空选择"
                compact: true
                enabled: dialog.selected.length > 0
                onClicked: dialog.selected = []
            }
        }
        RowLayout {
            Layout.fillWidth: true
            visible: dialog.items.length > 0
            TextField {
                id: search
                objectName: "taskResultsSearch"
                Layout.fillWidth: true
                Layout.minimumWidth: 90
                maximumLength: 200
                selectByMouse: true
                placeholderText: "文件名、扩展名或相对子目录"
                Accessible.name: "搜索输出，空格分隔的词需同时匹配"
                Keys.onEscapePressed: dialog.resetFilters()
            }
            ComboBox {
                id: state
                objectName: "taskResultsState"
                Layout.preferredWidth: 108
                model: ["全部结果", "可复用", "需检查", "已选择"]
                Accessible.name: "筛选任务结果"
            }
            GlowButton {
                objectName: "toggleResultMatches"
                compact: true
                text: (dialog.matches.length && dialog.matchedSelection.length === dialog.matches.length ?
                    "取消匹配" : "勾选匹配") + " (" + dialog.matches.length + ")"
                enabled: dialog.matches.length > 0
                onClicked: dialog.toggleMatches()
            }
            GlowButton {
                objectName: "resetTaskResultFilters"
                compact: true
                text: "重置筛选"
                enabled: dialog.filtered
                onClicked: dialog.resetFilters()
            }
        }
        RowLayout {
            Layout.fillWidth: true
            visible: !!dialog.selectionIssue
            Label {
                objectName: "resultSelectionWarning"
                Layout.fillWidth: true
                text: dialog.selectionIssue
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                color: Theme.warning
            }
            GlowButton {
                objectName: "reviewAllResultSelections"
                visible: dialog.hiddenCount > 0
                compact: true
                text: "查看所选"
                onClicked: { dialog.resetFilters(); dialog.stateFilter = 3 }
            }
            GlowButton {
                objectName: "keepMatchingResults"
                visible: dialog.hiddenCount > 0 && !dialog.missingSelection.length && !dialog.visibleIssueCount
                compact: true
                text: qsTr("仅留可用匹配")
                onClicked: dialog.selected = dialog.matchedSelection.slice()
            }
            GlowButton {
                objectName: "dropUnlistedResultSelections"
                visible: dialog.missingSelection.length > 0
                compact: true
                text: qsTr("取消缺失勾选")
                Accessible.description: qsTr("只取消已移出结果清单的勾选，不删除文件。")
                onClicked: dialog.selected = dialog.selected.filter(path => dialog.recordedPaths.has(path))
            }
        }
        RowLayout {
            Layout.fillWidth: true
            visible: dialog.oversizeFiles.length > 0
            Label {
                Layout.fillWidth: true
                text: "超出目标 " + dialog.oversizeFiles.length + " 项。重试会允许缩小尺寸并生成新副本。"
                wrapMode: Text.WordWrap
            }
            GlowButton {
                text: dialog.onlyOversize ? "显示全部" : "只看超标"
                compact: true
                onClicked: dialog.onlyOversize = !dialog.onlyOversize
            }
            GlowButton {
                text: "仅选匹配超标项"
                compact: true
                objectName: "selectOversizeImageResults"
                enabled: dialog.displayedItems.some(item => item.canReuse && !!item.imageTargetRetry)
                onClicked: {
                    dialog.onlyOversize = true
                    const paths = dialog.matches.slice()
                    dialog.selected = paths.slice(0, 256)
                    dialog.notice = paths.length > 256
                        ? "一次最多重试 256 项，已勾选前 256 项。" : ""
                }
            }
            GlowButton {
                text: "重试所选超标 (" + dialog.selectedOversize.length + ")"
                compact: true
                objectName: "retryOversizeImageResults"
                enabled: dialog.ready && dialog.selectedOversize.length > 0 && dialog.selectedOversize.length <= 256 && !!dialog.outputPath
                onClicked: dialog.retryOversize()
            }
        }
        ListView {
            id: resultRows
            objectName: "taskResultRows"
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 4
            model: dialog.displayedItems
            Label {
                anchors.centerIn: parent
                text: "没有匹配的结果，可重置筛选"
                color: Theme.muted
                visible: dialog.items.length > 0 && !dialog.displayedItems.length
            }
            delegate: RowLayout {
                id: entry
                required property var modelData
                width: ListView.view.width - 8
                CheckBox {
                    objectName: "selectTaskResult"
                    enabled: entry.modelData.canReuse || dialog.selectedSet.has(entry.modelData.path)
                    checked: dialog.selectedSet.has(entry.modelData.path)
                    onToggled: dialog.choose(entry.modelData.path, checked)
                    Accessible.name: "选择 " + (entry.modelData.relativeName || entry.modelData.name)
                    Accessible.description: !entry.modelData.canReuse && checked
                        ? qsTr("此结果已不可用，只能取消勾选。") : ""
                }
                ItemDelegate {
                    Layout.fillWidth: true
                    Layout.preferredHeight: caption.implicitHeight + 16
                    enabled: entry.modelData.canOpen
                    onDoubleClicked: dialog.openItem(entry.modelData.path)
                    contentItem: Column {
                        id: caption
                        spacing: 3
                        Label {
                            width: parent.width
                            text: entry.modelData.relativeName || entry.modelData.name
                            textFormat: Text.PlainText
                            elide: Text.ElideMiddle
                        }
                        Label {
                            width: parent.width
                            elide: Text.ElideRight
                            font.pixelSize: 12
                            color: entry.modelData.canReuse ? Theme.muted : Theme.warning
                            text: {
                                const item = entry.modelData
                                if (item.typeChanged) return "文件与文件夹类型已变化，不可复用"
                                if (!item.available) return "已移走、无法读取或不在安全的输出位置"
                                if (item.sizeChanged || item.timeChanged)
                                    return (item.sizeChanged ? "文件大小已变化" : "修改时间已变化") + "，如需使用请重新添加文件"
                                if (item.folder)
                                    return "文件夹"
                                let info = dialog.sizeLabel(item.bytes)
                                if (item.scanSucceeded !== undefined)
                                    info = "已入库 " + item.scanSucceeded + " 份 · " + item.scanFailures.length + " 份待重试"
                                if (item.imagePrivacy)
                                    info = "成功 " + item.imagePrivacy.success + " · 部分成功 " + item.imagePrivacy.partial +
                                           " · 失败 " + item.imagePrivacy.failed + " · 跳过 " + item.imagePrivacy.skipped
                                if (item.imagePrivacyPartial)
                                    info += " · 部分成功，请查看残留"
                                if (item.original_bytes !== undefined)
                                    info = dialog.sizeLabel(item.original_bytes) + " → " + info
                                if (item.target_bytes > 0)
                                    info += " · 目标 " + dialog.sizeLabel(item.target_bytes) +
                                             (item.bytes <= item.target_bytes ? " · 已达标" : " · 超出目标")
                                return info
                            }
                        }
                    }
                }
                GlowButton {
                    visible: !!entry.modelData.scanIndex
                    text: "搜索这批资料"
                    enabled: entry.modelData.canReuse && !dialog.controller.inspecting
                    onClicked: dialog.searchScan(entry.modelData.path)
                }
                GlowButton {
                    visible: (entry.modelData.scanFailures || []).length > 0
                    text: "重试失败项"
                    enabled: entry.modelData.available
                    onClicked: dialog.reviewRetry(entry.modelData)
                }
                GlowButton {
                    text: "打开"
                    visible: !entry.modelData.scanIndex && !entry.modelData.imagePrivacy
                    enabled: entry.modelData.canOpen
                    onClicked: dialog.openItem(entry.modelData.path)
                }
                GlowButton {
                    objectName: "taskResultReadDocument"
                    text: qsTr("在万象中阅读")
                    compact: true
                    visible: dialog.isReadingDocument(entry.modelData)
                    enabled: entry.modelData.canReuse && dialog.documentPreviewAvailable &&
                        dialog.documentSourceReady && dialog.hasReadingSnapshot(entry.modelData)
                    Accessible.name: qsTr("在万象中阅读 %1").arg(entry.modelData.name)
                    Accessible.description: enabled ? qsTr("在文档查看器中只读打开这一个结果。") :
                        !dialog.documentPreviewAvailable ? qsTr("请先返回或关闭已有的阅读会话。") :
                        !dialog.hasReadingSnapshot(entry.modelData)
                            ? qsTr("此结果缺少文件大小或修改时间记录，请用原打开方式。")
                            : qsTr("只可阅读已成功写入且可核实的任务结果。")
                    ToolTip.visible: hovered
                    ToolTip.text: Accessible.description
                    onClicked: dialog.readItem(entry.modelData.path)
                }
                GlowButton {
                    text: "复核源页"
                    visible: !!entry.modelData.scanQualitySource
                    enabled: entry.modelData.available && !dialog.controller.inspecting
                    onClicked: dialog.reviewScanQuality(entry.modelData.path)
                }
                GlowButton {
                    text: "查看验证报告"
                    visible: !!entry.modelData.imagePrivacy
                    enabled: entry.modelData.available && !dialog.controller.inspecting
                    onClicked: dialog.openPrivacyReport(entry.modelData.path)
                }
            }
            ScrollBar.vertical: ScrollBar {}
        }
        Label {
            Layout.fillWidth: true
            text: dialog.notice || (dialog.ready && !!dialog.taskId && !dialog.forLibrary
                ? "加入资料库时，请选 1–200 个文件，不含文件夹。" :
                dialog.selected.length && !dialog.selectionIssue ? dialog.documentReadIssue : "")
            visible: !!text
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
        }
        Flow {
            objectName: "taskResultActions"
            Layout.fillWidth: true
            spacing: 6
            GlowButton { text: "打开输出目录"; onClicked: dialog.controller.openFolder(dialog.directory) }
            GlowButton {
                objectName: "openTaskComparison"
                text: "对比两批结果"
                enabled: !!dialog.taskId && comparison.eligible.length > 1
                onClicked: comparison.showComparison(dialog.taskId)
            }
            GlowButton {
                objectName: "taskResultsReadSelected"
                text: qsTr("阅读所选") + (dialog.selected.length ? " (" + dialog.selected.length + ")" : "")
                enabled: dialog.canReadSelection
                Accessible.name: text
                Accessible.description: dialog.documentReadIssue || qsTr("按任务输出顺序在万象中阅读所有勾选的文档。")
                ToolTip.visible: hovered
                ToolTip.text: Accessible.description
                onClicked: dialog.readSelected()
            }
            GlowButton { text: "关闭"; onClicked: dialog.close() }
            GlowButton {
                text: "加入资料库" + (dialog.selectedFiles.length ? " (" + dialog.selectedFiles.length + ")" : "")
                objectName: "openLibraryForTaskResults"
                enabled: dialog.forLibrary
                ToolTip.visible: hovered
                ToolTip.text: "仅限 1–200 个文件，不能包含文件夹"
                onClicked: dialog.openLibrary()
            }
            GlowButton {
                objectName: "reuseTaskResults"
                text: "用作当前输入" + (dialog.selected.length ? " (" + dialog.selected.length + ")" : "")
                highlighted: true
                enabled: dialog.ready
                onClicked: dialog.useSelected()
            }
        }
    }

    function resumePairedDocuments(oldId, newId, relative, failedToOpen = false) {
        const resumed = visible && sameJob() && comparison.resumeDocuments(oldId, newId, relative)
        if (resumed && failedToOpen)
            comparison.pairNotice = qsTr("请先结束当前查看器会话，再阅读这对文档。")
        return resumed
    }

    function releasePairedDocuments(oldId, newId, relative) {
        return comparison.releaseDocuments(oldId, newId, relative)
    }

    TaskComparison {
        id: comparison
        controller: dialog.controller
        documentPreviewAvailable: dialog.visible && dialog.documentPreviewAvailable
        onDocumentsRequested: (paths, oldId, newId, relative) => {
            if (dialog.visible && dialog.sameJob())
                dialog.pairedDocumentsRequested(paths, oldId, newId, relative)
            else
                comparison.releaseDocuments(oldId, newId, relative)
        }
    }

    Dialog {
        id: scanQualityDialog
        title: "扫描质量 · 复核源页"
        anchors.centerIn: Overlay.overlay
        width: Math.min(parent.width - 32, 560)
        modal: true
        contentItem: ColumnLayout {
            Label { Layout.fillWidth: true; wrapMode: Text.Wrap; text: "以下是初筛提示，不是自动修复结论。选择页码后可在原件中核对。" }
            ComboBox {
                id: scanQualityPicker
                Layout.fillWidth: true
                objectName: "scanQualityPagePicker"
                model: dialog.scanQualityRows
                textRole: "label"
            }
        }
        footer: RowLayout {
            Item { Layout.fillWidth: true }
            GlowButton { text: "取消"; onClicked: scanQualityDialog.close() }
            GlowButton { text: "跳到源页"; onClicked: dialog.jumpToScanQualityPage() }
        }
    }

    Dialog {
        id: scanRetry
        title: "选择要重试的扫描件"
        anchors.centerIn: Overlay.overlay
        modal: true
        width: Math.min(parent.width - 40, 660)
        height: Math.min(parent.height - 40, 440)
        contentItem: ListView {
            clip: true
            spacing: 6
            model: dialog.retryItem ? dialog.retryItem.scanFailures : []
            delegate: RowLayout {
                id: failedFile
                required property var modelData
                width: ListView.view.width - 8
                CheckBox {
                    checked: dialog.retryPaths.includes(failedFile.modelData.path)
                    onToggled: dialog.retryPaths = checked ? dialog.retryPaths.concat([failedFile.modelData.path])
                        : dialog.retryPaths.filter(path => path !== failedFile.modelData.path)
                }
                Label {
                    Layout.fillWidth: true
                    text: failedFile.modelData.path + "\n" + failedFile.modelData.reason
                    textFormat: Text.PlainText
                    wrapMode: Text.WrapAnywhere
                }
            }
            ScrollBar.vertical: ScrollBar {}
        }
        footer: RowLayout {
            Item { Layout.fillWidth: true }
            GlowButton { text: "取消"; onClicked: scanRetry.close() }
            GlowButton {
                text: "重试所选 (" + dialog.retryPaths.length + ")"
                enabled: dialog.retryPaths.length > 0
                highlighted: true
                onClicked: dialog.submitRetry()
            }
        }
    }
}
