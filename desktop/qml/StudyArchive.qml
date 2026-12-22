pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts
import "ToolHelpData.js" as HelpData
import "StudyArchiveHistory.js" as History

// Only orchestrate the PDF branch. The scan tool owns OCR, provenance and retry;
// the library's existing intake dialog owns the second, distinct confirmation.
SurfaceDialog {
    id: pane
    required property var controller
    helpProvider: controller
    helpId: "page.studyArchive"
    required property var currentLibrary
    signal searchRequested(var batch)
    signal importRequested(string library, string task, var copies)
    property string libraryId: ""
    property string libraryName: ""
    property var files: []
    property string notice: ""
    property bool pending: false
    property bool reviewing: false
    property string previewKey: ""
    property string previewStamp: ""
    // Session-only per-library activity. Neither paths nor preflight approvals are persisted.
    property var recent: ({})
    property var lastViewed: ({})
    property var exclusions: ({})
    property string taskId: ""
    readonly property var references: visible && currentLibrary?.id === libraryId ?
        History.references(currentLibrary.members, fileKey) : null
    // A user-chosen report is a temporary pointer into local history. It
    // neither changes membership nor carries over to another library.
    property var ticket: null
    readonly property var batches: {
        if (!references) return []
        const jobs = controller.jobs
        const rows = History.batches(jobs, references, recent[libraryId] || [], fileKey)
        const manual = ticket?.library === libraryId ? History.resumed(jobs, references, ticket, fileKey) : null
        return manual ? [manual].concat(rows.filter(row => row.id !== manual.id)) : rows
    }
    readonly property var batch: batches.find(row => row.id === taskId) || null
    readonly property int jobIndex: batch?.index ?? -1
    readonly property var job: jobIndex >= 0 ? controller.jobs[jobIndex] : null
    readonly property bool running: !!job && ["等待", "运行中"].includes(job.state)
    readonly property var report: batch?.report || null
    readonly property var failures: Array.from(report?.scanFailures || [])
    readonly property var copies: batch?.copies || []
    readonly property var waiting: copies.filter(row => !joined(row.path))
    readonly property int remaining: waiting.length + failures.length
    readonly property bool mixed: !!batch?.joined && remaining > 0
    readonly property var shownRows: (mixed && onlyPending.checked ? waiting : copies).concat(failures)
    readonly property string revision: libraryId + ":" + taskId + ":" + (report?.scanReportSha256 || "")
    readonly property var unchecked: exclusions[revision] || []
    readonly property var retryPaths: failures.filter((row, i) => !unchecked.includes(i)).map(row => row.path)
    readonly property var options: ({language: ["chi_sim", "chi_sim+eng", "eng"][language.currentIndex],
        layout: layoutChoice.currentIndex === 0 ? "6" : "3", shadow: shadows.checked})
    readonly property string key: JSON.stringify([libraryId, files, destination.text.trim(), options])
    readonly property bool ready: !taskId && !pending && previewKey === key && !!previewStamp

    title: "学习资料归档"
    modal: true
    anchors.centerIn: Overlay.overlay
    width: Math.min(750, parent.width - 32)
    height: Math.min(535, parent.height - 32)
    onClosed: {
        picker.close()
        recordPicker.close()
        folder.close()
        pending = false
        lastViewed[libraryId] = taskId
        taskId = ""
        if (!reviewing) files = []
        reviewing = false
        previewKey = ""
        previewStamp = ""
        notice = ""
    }

    function show(id, name, output, paths) {
        if (libraryId !== id || paths.length) files = paths.slice()
        libraryId = id
        libraryName = name
        destination.text = output
        notice = ""
        open()
        // A deliberate member selection always starts a draft, not an old job.
        const previous = lastViewed[id]
        if (!paths.length && previous && batches.some(row => row.id === previous))
            selectBatch(previous)
    }

    function batchLabel(row) {
        const when = row.time ? Qt.formatDateTime(new Date(row.time), "MM-dd HH:mm") + " · " : ""
        const failed = row.report?.scanFailures?.length || 0
        const progress = row.report ? "已入库 " + row.joined + "/" + row.copies.length +
            (failed ? " · 失败 " + failed : "") : row.state
        return (row.resumed ? "手选 · " : "") + when + progress + " · " + row.id.slice(0, 8)
    }

    function selectBatch(id) {
        if (!visible || pending || taskId === id || (id && !batches.some(row => row.id === id))) return
        // Keep the unsubmitted list while looking at history, not permission to submit.
        previewKey = ""
        previewStamp = ""
        taskId = id
        onlyPending.checked = true
        notice = ""
        list.positionViewAtBeginning()
    }

    function handOff() {
        // Carry an unsubmitted list through intake/search inside this library
        // only. Explicit close, leaving the library or changing it discards it.
        reviewing = true
        close()
    }

    function leaveLibrary() {
        if (visible) close()
        ticket = null
        files = []
    }

    function resumeRecord(url, target) {
        if (!visible || pending || taskId || target !== libraryId || currentLibrary?.id !== target) return false
        const result = controller.checkStudyArchiveRecord(target, controller.localPath(url))
        if (result.error) { notice = result.error; return false }
        if (Object.keys(recent).some(id => id !== target && recent[id].includes(result.task))) {
            notice = "本次会话已在其他资料库处理该任务，请返回对应资料库。"
            return false
        }
        if (!History.resumed(controller.jobs, references, result, fileKey)) {
            notice = "批次历史和产物不匹配，请到任务结果核对。"
            return false
        }
        ticket = result
        selectBatch(result.task)
        // This is not consent to retry historical paths.
        rememberExclusions(failures.map((row, i) => i))
        notice = "已核验原记录，仅在当前资料库查看。未提交任务，也未添加副本。"
        return true
    }

    function recordCurrent() {
        if (!visible || !report || !batch || currentLibrary?.id !== libraryId) return false
        if (ticket?.task !== taskId) return true
        if (!batch.resumed) { notice = "任务已变化，请重新选择记录。"; return false }
        const check = controller.checkStudyArchiveRecord(libraryId, report.path)
        if (check.error || check.task !== taskId || check.digest !== ticket.digest) {
            notice = check.error || "记录已变化，请重新选择。"
            return false
        }
        return true
    }

    function searchCopies() {
        if (!batch?.joined || !recordCurrent()) return
        searchRequested({library: libraryId, task: taskId, selection: batch.selection})
    }

    function joined(path) {
        return !!batch && Object.values(batch.selection).some(value => fileKey(value) === fileKey(path))
    }

    function choose(paths) {
        if (!visible || pending || taskId) return
        previewKey = ""
        previewStamp = ""
        files = Array.from(paths, path => String(path))
        notice = ""
    }

    function fileKey(path) {
        return Qt.platform.os === "windows" ? path.replace(/\\/g, "/").toLowerCase() : path
    }

    function appendUrls(urls) {
        if (!visible || pending || taskId || !urls.length) return false
        previewKey = ""
        previewStamp = ""
        if (urls.length === 1 && /\.omnora-scan\.json$/i.test(controller.localPath(urls[0])))
            return resumeRecord(urls[0], libraryId)
        if (urls.length > 12) {
            notice = "一次最多选择 12 份 PDF，原列表未改变。"
            return false
        }
        const incoming = Array.from(urls, url => controller.localPath(url))
        if (incoming.some(path => !/\.pdf$/i.test(path) || /^[/\\]{2}/.test(path))) {
            notice = "仅支持本机 PDF。本次没有添加文件，原列表未改变。"
            return false
        }
        const known = new Set(files.map(fileKey))
        const next = files.slice()
        for (const path of incoming) {
            const key = fileKey(path)
            if (known.has(key)) continue
            known.add(key)
            next.push(path)
        }
        if (next.length > 12) {
            notice = "本批最多 12 份，原列表未改变。请少选几份或移除已有条目。"
            return false
        }
        const duplicates = files.length + incoming.length - next.length
        choose(next)
        if (duplicates) notice = "已跳过 " + duplicates + " 份重复文件。"
        return true
    }

    function removeFile(index) {
        if (index >= 0 && index < files.length) choose(files.filter((path, i) => i !== index))
    }

    function stamp() {
        const rows = []
        for (const path of files) {
            const info = controller.inputMetadata(path)
            if (!info.file || info.suffix !== "PDF") return ""
            rows.push([info.bytes, info.modifiedMs])
        }
        return JSON.stringify(rows)
    }

    function check() {
        previewKey = ""
        const target = destination.text.trim()
        if (!libraryId || !files.length || files.length > 12 || new Set(files.map(fileKey)).size !== files.length ||
            files.some(path => !/\.pdf$/i.test(path) || /^[/\\]{2}/.test(path))) {
            notice = "请选 1 至 12 份不重复的本机 PDF。其他类型可在工作流编辑器使用混合归档模板。"
            return false
        }
        const result = controller.jobPreflight(["pdf.scan_library"], files, target)
        if (result.error || !result.directoryKnown || !result.estimateKnown) {
            notice = result.error || "请检查本机输出位置及输入文件，避免网络位置、失效路径和链接。"
            return false
        }
        return true
    }

    function preview() {
        if (pending || taskId || controller.inspecting || !check()) return
        previewStamp = stamp()
        if (!previewStamp) { notice = "请重新选择可读的 PDF 文件。"; return }
        let scan
        try {
            scan = JSON.parse(controller.flowTemplate("study")).nodes.find(node =>
                node.kind === "tool" && node.tool === "pdf.scan_library")
        } catch (error) { scan = null }
        if (!scan) { notice = "未找到学习资料归档模板中的扫描步骤。"; return }
        previewKey = key
        pending = true
        notice = "正在预演，不会生成文件…"
        controller.previewGraph({version: 1, nodes: [Object.assign({}, scan,
            {from: ["input"], params: options})]}, files)
    }

    Connections {
        target: pane.controller
        function onFlowPreviewReady(result, error) {
            if (!pane.pending || !pane.visible) return
            pane.pending = false
            const node = result.nodes?.[0]
            const message = error || (node?.messages || []).join("；")
            if (message || pane.key !== pane.previewKey || result.summary?.routed !== pane.files.length ||
                node?.matched !== pane.files.length) {
                pane.previewKey = ""
                pane.notice = message || "输入或设置已变化，请重新预演。"
                return
            }
            pane.notice = ""
        }
    }

    function track(id) {
        const next = Object.assign({}, recent)
        next[libraryId] = History.remember(recent[libraryId] || [], id)
        recent = next
        selectBatch(id)
    }

    function submit() {
        if (!ready) return
        if (!check()) return
        if (stamp() !== previewStamp) { notice = "原件已变化，请重新预演。"; return }
        const id = controller.submit("pdf.scan_library", files, options, destination.text.trim())
        if (!id) { notice = controller.status || "任务未能提交。"; return }
        files = []
        track(id)
    }

    function selectRetry(path, checked) {
        const index = failures.findIndex(row => row.path === path)
        if (index < 0) return
        const excluded = unchecked.filter(item => item !== index)
        if (!checked) excluded.push(index)
        rememberExclusions(excluded)
    }

    function rememberExclusions(indices) {
        const saved = Object.assign({}, exclusions)
        saved[revision] = indices
        exclusions = saved
    }

    function retry() {
        if (!retryPaths.length || running || !destination.text.trim() || !recordCurrent()) return
        // Probe failed sources only after the user has selected them and
        // requested a retry. Never touch old paths merely to open a report.
        const inputs = batch.resumed ? [report.path].concat(retryPaths) : [report.path]
        const check = controller.jobPreflight(["pdf.scan_library"], inputs, destination.text.trim())
        if (check.error || !check.directoryKnown || (batch.resumed && !check.estimateKnown)) {
            notice = check.error || "请确认重试目录和所选原件仍在本机原位置，且不是链接。"
            return
        }
        // The existing controller rechecks report membership and its digest
        // before carrying forward any successful PDFs to a new batch.
        const before = controller.jobs.length
        notice = controller.submitScanRetry(jobIndex, report.path, retryPaths, destination.text.trim())
        if (notice) return
        const next = controller.jobs[before]
        if (controller.jobs.length !== before + 1 || next?.toolId !== "pdf.scan_library") {
            notice = "请到任务列表核对重试结果。"
            return
        }
        track(next.taskId)
    }

    function review() {
        if (!copies.length || copies.length !== report?.scanSucceeded) {
            notice = "任务产物记录不完整，请到任务结果核对。"
            return
        }
        if (!recordCurrent()) return
        const paths = (waiting.length ? waiting : copies).map(row => row.path)
        const id = taskId
        handOff()
        importRequested(libraryId, id, paths)
    }

    FileDialog {
        id: recordPicker
        property string targetLibrary: ""
        title: "选择本机任务目录中的原始扫描入库记录"
        fileMode: FileDialog.OpenFile
        nameFilters: ["扫描入库记录 (*.omnora-scan.json)"]
        onAccepted: pane.resumeRecord(selectedFile, targetLibrary)
    }
    FileDialog {
        id: picker
        title: "选择扫描 PDF"
        fileMode: FileDialog.OpenFiles
        nameFilters: ["PDF (*.pdf *.PDF)"]
        onAccepted: pane.appendUrls(selectedFiles)
    }
    FolderDialog {
        id: folder
        title: "选择副本输出目录"
        onAccepted: if (pane.visible) destination.text = pane.controller.localPath(selectedFolder)
    }

    contentItem: ColumnLayout {
        spacing: 10
        RowLayout {
            Layout.fillWidth: true
            Label {
                Layout.fillWidth: true
                Layout.minimumWidth: 70
                text: "目标资料库  ·  " + pane.libraryName
                textFormat: Text.PlainText
                elide: Text.ElideMiddle
                font.bold: true
            }
            ComboBox {
                objectName: "studyArchiveBatches"
                Layout.preferredWidth: Math.min(338, pane.availableWidth * 0.51)
                Layout.minimumWidth: 146
                visible: pane.batches.length > 0
                enabled: !pane.pending
                model: [pane.files.length ? "待处理 · " + pane.files.length + " 份" : "新一批 · 查看最近批次"]
                    .concat(pane.batches.map(pane.batchLabel))
                currentIndex: 1 + pane.batches.findIndex(row => row.id === pane.taskId)
                Accessible.name: "本库最近批次"
                onActivated: index => {
                    if (index >= 0 && index <= pane.batches.length)
                        pane.selectBatch(index ? pane.batches[index - 1].id : "")
                }
            }
            GlowButton {
                objectName: "resumeStudyRecord"
                visible: !pane.taskId
                enabled: !pane.pending
                compact: true
                text: "接续记录…"
                Accessible.name: "手动接续本机原始扫描入库记录，不会自动入库"
                onClicked: {
                    recordPicker.targetLibrary = pane.libraryId
                    recordPicker.open()
                }
            }
            GlowButton {
                objectName: "searchStudyCopies"
                visible: !!pane.batch?.joined
                text: "搜已入库 (" + (pane.batch?.joined || 0) + ")"
                primary: !!pane.batch?.joined && pane.batch.joined === pane.copies.length
                compact: true
                onClicked: pane.searchCopies()
            }
        }
        Label {
            Layout.fillWidth: true
            text: pane.batch?.resumed ? "手选记录 · 先核对目标库与当前原件。重试会读取所选路径下的现有 PDF，副本入库仍需单独确认。" :
                "确认后生成可搜索副本、索引和含原路径的记录，不修改原件。重开后未入库的批次可用「接续记录」找回。"
            wrapMode: Text.WordWrap
            color: Theme.secondary
        }
        RowLayout {
            visible: !pane.taskId
            enabled: !pane.pending
            GlowButton { text: pane.files.length ? "追加 PDF…" : "选择 PDF…"; onClicked: picker.open() }
            Label { text: pane.files.length + " / 12 份" }
            GlowButton {
                objectName: "clearStudyInputs"
                text: "清空"
                visible: pane.files.length > 0
                compact: true
                onClicked: pane.choose([])
            }
            Item { Layout.fillWidth: true }
            ComboBox {
                id: language
                readonly property string fieldHelp: HelpData.pageTip(pane.helpEntry, "language", "OCR 语言")
                hoverEnabled: !!fieldHelp
                Accessible.description: fieldHelp
                ToolHelpTip { target: language; description: language.fieldHelp }
                objectName: "studyArchiveLanguage"
                model: ["简体中文", "中英混排", "英文"]
                Accessible.name: "OCR 语言"
            }
            ComboBox {
                id: layoutChoice
                model: ["连续正文", "自动分区"]
                Accessible.name: "文字版面"
            }
            CheckBox { id: shadows; text: "去阴影" }
        }
        RowLayout {
            visible: !pane.taskId || pane.failures.length > 0
            enabled: !pane.pending
            Label { text: pane.taskId ? "重试输出" : "副本输出" }
            TextField { id: destination; objectName: "studyArchiveOutput"; Layout.fillWidth: true }
            GlowButton { text: "选择目录…"; onClicked: folder.open() }
        }
        TaskFeedbackReceipt {
            id: scanFeedback
            Layout.fillWidth: true
            controller: pane.controller; row: pane.job; taskId: pane.taskId
            onRetryNotice: message => pane.notice = message
        }
        RowLayout {
            visible: !!pane.taskId
            Layout.fillWidth: true
            Label {
                Layout.fillWidth: true
                textFormat: Text.PlainText
                wrapMode: Text.WrapAnywhere
                visible: !scanFeedback.visible
                text: !pane.job ? "当前批次已失效或已不在本库，请选择其他批次。" : pane.report ?
                    "已入库 " + (pane.batch?.joined || 0) + " · 待核对 " + pane.waiting.length + " · 失败 " + pane.failures.length +
                    (pane.failures.length ? "。仅重试勾选的原件，保留成功副本并生成新批次。" : "") :
                    pane.job.state === "完成" ? "任务产物记录不完整，请到任务结果核对。" :
                    pane.job.state + " · " + (pane.job.message || "可关闭此窗口，稍后从本库继续。")
            }
            CheckBox {
                id: onlyPending
                objectName: "onlyPendingStudyRows"
                visible: pane.mixed
                checked: true
                text: "只看待办 (" + pane.remaining + ")"
                onCheckedChanged: if (list) list.positionViewAtBeginning()
            }
        }
        ProgressBar {
            visible: pane.pending || pane.running
            Layout.fillWidth: true
            indeterminate: visible && (pane.pending || !(pane.job?.progress > 0))
            value: pane.job?.progress || 0
        }
        DropArea {
            id: dropArea
            objectName: "studyArchiveDrop"
            Layout.fillWidth: true
            Layout.fillHeight: true
            onEntered: event => {
                event.accepted = !pane.taskId && !pane.pending && event.hasUrls &&
                                 !!(event.supportedActions & Qt.CopyAction)
            }
            onDropped: event => {
                if (event.hasUrls && pane.appendUrls(event.urls)) event.accept(Qt.CopyAction)
                else event.accepted = false
            }
            Label {
                anchors.centerIn: parent
                visible: !pane.taskId && !pane.files.length
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.Wrap
                text: dropArea.containsDrag ? "松开添加 PDF 或接续原记录" : "拖入本机 PDF，可分次追加；也可单独拖入一份扫描入库记录"
                color: dropArea.containsDrag ? Theme.emphasis : Theme.secondary
            }
            ListView {
                id: list
                anchors.fill: parent
                clip: true
                spacing: 8
                model: pane.taskId ? pane.shownRows : pane.files
                ScrollBar.vertical: ScrollBar {}
                delegate: RowLayout {
                    id: entry
                    required property var modelData
                    required property int index
                    readonly property bool failed: modelData.reason !== undefined
                    width: list.width - 14
                    CheckBox {
                        visible: entry.failed
                        checked: entry.failed && pane.retryPaths.includes(entry.modelData.path)
                        Accessible.name: "重试 " + (entry.modelData.path || "")
                        onToggled: pane.selectRetry(entry.modelData.path, checked)
                    }
                    Label {
                        Layout.fillWidth: true
                        textFormat: Text.PlainText
                        wrapMode: Text.WrapAnywhere
                        text: typeof entry.modelData === "string" ? entry.modelData :
                            entry.failed ? entry.modelData.path + "\n" + entry.modelData.reason :
                            (pane.joined(entry.modelData.path) ? "已入库 · " : "待核对 · ") + entry.modelData.path
                        color: entry.failed ? Theme.warning : Theme.ink
                    }
                    GlowButton {
                        visible: !pane.taskId
                        enabled: !pane.pending
                        text: "移除"
                        compact: true
                        Accessible.name: "移除第 " + (entry.index + 1) + " 份 PDF"
                        onClicked: pane.removeFile(entry.index)
                    }
                }
            }
        }
        Label {
            visible: !!text
            Layout.fillWidth: true
            text: pane.ready ? "预演通过 · " + pane.files.length + " 份 PDF。尚未运行，文字识别以实际结果为准。" : pane.notice
            textFormat: Text.PlainText
            wrapMode: Text.WrapAnywhere
            maximumLineCount: 3
            elide: Text.ElideRight
        }
    }
    footer: RowLayout {
        GlowButton {
            objectName: "newStudyBatch"
            text: pane.files.length ? "回到待处理" : "新一批"
            visible: !!pane.taskId
            onClicked: pane.selectBatch("")
        }
        GlowButton {
            objectName: "toggleStudyRetries"
            visible: pane.failures.length > 1
            text: pane.retryPaths.length === pane.failures.length ? "取消全选" : "全选失败项"
            compact: true
            onClicked: pane.rememberExclusions(pane.retryPaths.length === pane.failures.length ?
                pane.failures.map((row, i) => i) : [])
        }
        Item { Layout.fillWidth: true }
        GlowButton { text: pane.running ? "后台继续" : "关闭"; onClicked: pane.close() }
        GlowButton {
            objectName: "previewStudyArchive"
            text: "预演"
            visible: !pane.taskId
            enabled: pane.files.length > 0 && !pane.pending && !pane.controller.inspecting
            onClicked: pane.preview()
        }
        GlowButton {
            objectName: "confirmStudyArchive"
            text: "确认生成副本"
            visible: !pane.taskId
            enabled: pane.ready
            primary: true
            onClicked: pane.submit()
        }
        GlowButton {
            objectName: "retryStudyArchive"
            text: "确认重试所选 (" + pane.retryPaths.length + ")"
            visible: pane.failures.length > 0
            enabled: pane.retryPaths.length > 0 && !!destination.text.trim()
            onClicked: pane.retry()
        }
        GlowButton {
            objectName: "reviewStudyArchive"
            text: !pane.batch?.joined ? "预演副本入库" :
                pane.batch.joined === pane.copies.length ? "复核副本" : "继续核对入库"
            visible: pane.copies.length > 0
            primary: (pane.batch?.joined || 0) < pane.copies.length
            onClicked: pane.review()
        }
    }
}
