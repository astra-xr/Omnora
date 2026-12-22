import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

SurfaceDialog {
    id: pane
    required property var controller
    helpProvider: controller
    helpId: toolId
    helpTool: controller.tools?.find(spec => spec.id === helpId) || null
    signal taskSubmitted(string taskId)
    signal indexedPdfRequested(string path, int page)
    property string toolId: ""
    property var paths: []
    property var options: ({})
    property string outputDirectory: ""
    property var rows: []
    property var chosen: []
    property var areas: []
    property var pictures: []
    property var cells: []
    property string textResult: ""
    property string imageUrl: ""
    property string note: ""
    property string fingerprint: ""
    property var selection: [0, 0, 1, 1]
    property int page: 1
    property int pageCount: 1
    property bool ready: false
    property string frameUrl: ""
    property var encoders: []
    property var audioTracks: []
    property var peaks: []
    property real mediaDuration: 0
    property bool audioOriginSelection: false
    property var cues: []
    property var chapters: []
    property string documentDraft: ""
    property string documentHtml: ""
    property string speechId: ""
    property string auxiliaryId: ""
    property string speechCaption: ""
    property bool speechRunning: false
    property var duplicateGroups: []
    property var duplicateSelection: ({})
    property var duplicateHistory: []
    property int fileCount: 0
    property var assetInfo: null
    property var suggestions: []
    property string archiveFilter: ""
    readonly property bool isAssist: toolId === "privacy.assist"
    readonly property bool isRedaction: toolId === "pdf.redact" || isAssist
    readonly property bool isPdf: ["pdf.redact", "pdf.table_xlsx"].includes(toolId) ||
                                  (isAssist && paths.length && paths[0].toLowerCase().endsWith(".pdf"))
    readonly property bool isRegion: isPdf || isAssist || ["image.id_photo", "image.region_ocr"].includes(toolId)
    readonly property bool isTimeline: toolId === "video.timeline"
    readonly property bool isArchive: toolId === "file.archive"
    readonly property bool isSilence: toolId === "audio.silence"
    readonly property bool isScan: toolId === "pdf.clean_scan"
    readonly property bool isIndex: toolId === "file.index_search"
    readonly property bool isOrganize: toolId === "file.organize"
    readonly property bool isComparison: toolId === "file.compare_versions"
    readonly property bool isAudioTimeline: toolId === "audio.timeline"
    readonly property bool isCaption: toolId === "subtitle.edit"
    readonly property bool isMarkdown: toolId === "doc.markdown"
    readonly property bool isEpub: toolId === "doc.epub"
    readonly property bool documentMode: isCaption || isMarkdown || isEpub
    readonly property bool isDedupe: toolId === "file.dedupe_collection"
    readonly property bool isAsset: toolId === "file.inspect_asset"
    readonly property var shownRows: isArchive && archiveFilter.trim()
        ? rows.filter(row => row.name.toLowerCase().includes(archiveFilter.trim().toLowerCase())) : rows

    objectName: "studioPreview"
    anchors.centerIn: Overlay.overlay
    width: Math.min(parent.width - 32, 1060)
    height: Math.min(parent.height - 32, 680)
    modal: true
    closePolicy: controller.inspecting ? Popup.NoAutoClose : Popup.CloseOnEscape
    onClosed: controller.clearStudioPreview()

    function show(spec, inputs, parameters, output, selectAudioOrigin) {
        auxiliaryId = ""
        toolId = spec.id
        title = spec.label
        paths = inputs.slice()
        options = Object.assign({}, parameters)
        audioOriginSelection = !!selectAudioOrigin
        outputDirectory = output
        rows = []
        chosen = []
        areas = []
        pictures = []
        cells = []
        frameUrl = ""
        encoders = []
        audioTracks = []
        peaks = []
        mediaDuration = 0
        cues = []
        chapters = []
        documentDraft = ""
        documentHtml = ""
        speechId = ""
        speechCaption = ""
        speechRunning = false
        duplicateGroups = []
        duplicateSelection = {}
        duplicateHistory = []
        fileCount = 0
        assetInfo = null
        suggestions = []
        archiveFilter = ""
        textResult = ""
        imageUrl = ""
        note = ""
        fingerprint = ""
        selection = [0, 0, 1, 1]
        page = toolId === "pdf.table_xlsx" ? Number(options.page) : 1
        pageCount = Math.max(1, page)
        ready = false
        open()
        if (isIndex && options.scope === "content" && !String(options.query || "").trim())
            Qt.callLater(() => indexQuery.forceActiveFocus())
        else
            request("initial")
    }

    function request(purpose, extra) {
        const params = Object.assign({}, options)
        if (isRegion && !isRedaction)
            params.region = selection.join(",")
        if (toolId === "pdf.table_xlsx")
            params.page = page
        if (isMarkdown && purpose !== "initial")
            params.draft = documentDraft
        note = ""
        controller.previewStudio(toolId, paths, params,
                                 Object.assign({purpose: purpose, page: page}, extra || {}))
    }

    function searchIndex() {
        if (controller.inspecting || (options.scope === "content" && !String(options.query || "").trim()))
            return
        rows = []
        ready = false
        request("search")
    }

    function openIndexedPage(row) {
        if (controller.inspecting || !row.openPath || row.suffix !== "pdf")
            return
        close()
        indexedPdfRequested(row.openPath, Math.max(0, (row.page || 1) - 1))
    }

    function selectDuplicate(key, path) {
        duplicateHistory = duplicateHistory.slice(-99).concat([duplicateSelection])
        const next = Object.assign({}, duplicateSelection)
        next[key] = path
        duplicateSelection = next
    }

    function undoDuplicate() {
        if (duplicateHistory.length) {
            duplicateSelection = duplicateHistory[duplicateHistory.length - 1]
            duplicateHistory = duplicateHistory.slice(0, -1)
        }
    }

    function chooseArchiveMatches(value) {
        const next = chosen.slice()
        shownRows.forEach(row => { if (!row.directory) next[row.archiveIndex] = value })
        chosen = next
    }

    function setOption(key, value) {
        const next = Object.assign({}, options)
        next[key] = value
        options = next
    }

    function startSpeech(download) {
        const id = controller.submit("audio.transcribe", paths, {language: "auto", track: options.track || 0,
                          download_model: download ? "true" : "false"}, outputDirectory)
        if (id) {
            speechId = id
            auxiliaryId = id
            speechCaption = ""
            speechRunning = true
            note = "已提交本地转写"
        } else note = controller.status || qsTr("转写未加入队列，请检查输入、语言和输出目录。")
    }

    function openSpeechCaption() {
        if (!speechCaption)
            return
        show({id: "subtitle.edit", label: "字幕时间轴编辑"}, [speechCaption], {format: "srt"}, outputDirectory)
    }

    function setSelected(index, checked) {
        const copy = chosen.slice()
        copy[index] = checked
        chosen = copy
    }

    function updateCut(index, start, end) {
        rows[index].start = start
        rows[index].end = end
        pictures = []
    }

    function isValidCut(row) {
        return Number(row.start) >= 0 && Number(row.end) <= Number(row.duration) && row.end - row.start >= .04 - 1e-8
    }

    function moveCut(index, direction) {
        const copy = rows.slice()
        const other = index + direction
        const item = copy.splice(index, 1)[0]
        copy.splice(other, 0, item)
        rows = copy
    }

    function saveResult() {
        if (isCaption && !documentStudio.commitDraft())
            return
        const params = Object.assign({}, options)
        if (toolId === "image.id_photo" || toolId === "image.region_ocr" || toolId === "pdf.table_xlsx")
            params.region = selection.join(",")
        if (toolId === "pdf.table_xlsx")
            params.page = page
        if (isRedaction)
            params.regions = JSON.stringify(areas)
        if (isAssist)
            params.fingerprint = fingerprint
        if (isDedupe) {
            params.selection = JSON.stringify(duplicateSelection)
            params.fingerprint = fingerprint
        }
        if (isScan)
            params.remove = rows.filter((row, i) => !chosen[i]).map(row => row.page).join(",")
        if (isOrganize)
            params.plan = fingerprint
        if (isTimeline)
            params.clips = JSON.stringify(rows.map(row => ({source: row.source, start: row.start, end: row.end})))
        if (isCaption)
            params.cues = JSON.stringify(cues)
        if (isMarkdown)
            params.draft = documentDraft
        if (isSilence)
            params.selected = JSON.stringify(chosen.map((selected, i) => selected ? i : -1).filter(i => i >= 0))
        if (isArchive && options.operation === "提取")
            params.selected = JSON.stringify(rows.filter((row, i) => chosen[i] && !row.directory).map(row => row.name))
        if (isArchive)
            params.fingerprint = fingerprint
        if (toolId === "folder.batch")
            params.fingerprint = fingerprint
        const submitted = controller.submit(toolId, paths, params, outputDirectory)
        if (!submitted) {
            note = controller.status || "未能提交任务，请检查输入和输出目录"
            return
        }
        taskSubmitted(submitted)
        close()
    }

    Connections {
        target: pane.controller
        function onJobsChanged() {
            if (!pane.visible || !pane.speechRunning)
                return
            const job = pane.controller.jobs.find(item => item.taskId === pane.speechId)
            if (!job)
                return
            if (job.state === "完成") {
                const srt = (job.outputs || []).find(item => item.path.toLowerCase().endsWith(".srt"))
                pane.speechCaption = srt ? srt.path : ""
                pane.speechRunning = false
                pane.note = srt ? "转写完成，可以打开字幕编辑" : "转写任务未生成字幕"
            } else if (["失败", "已取消", "已中断"].includes(job.state)) {
                pane.speechRunning = false
                pane.note = "" // The persistent receipt below displays the canonical reason.
            }
        }
        function onStudioPreviewReady(result, error) {
            if (!pane.visible) return
            pane.note = error || ""
            if (error) return
            if (result.image) {
                pane.imageUrl = result.image
                pane.selection = [0, 0, 1, 1]
            }
            if (result.pages) {
                pane.pageCount = result.pages
                pane.page = result.page
            }
            if (result.rows !== undefined) {
                if (result.replacePage) {
                    const updated = pane.rows.slice()
                    const index = updated.findIndex(row => row.page === result.replacePage)
                    if (index >= 0)
                        updated[index] = Object.assign({archiveIndex: index}, result.rows[0])
                    pane.rows = updated
                } else {
                    pane.rows = Array.from(result.rows, (row, index) => Object.assign({archiveIndex: index}, row))
                    pane.chosen = pane.rows.map(row => pane.isScan ? !row.blank : !row.directory)
                    if (pane.isScan && !pane.chosen.some(Boolean))
                        pane.chosen = pane.rows.map(() => true)
                }
                if ((pane.isIndex || pane.isComparison) && result.limited)
                    pane.note = "只显示前 " + pane.rows.length + " 条结果"
                if (pane.isIndex && !pane.rows.length)
                    pane.note = "没有找到匹配"
                if (pane.isSilence && result.total > pane.rows.length)
                    pane.note = "检测到 " + result.total + " 段，界面可选前 " + pane.rows.length + " 段"
            }
            if (result.pictures) pane.pictures = Array.from(result.pictures)
            if (result.frame) pane.frameUrl = result.frame
            if (result.encoders) {
                pane.encoders = result.encoders
                pane.note = "实测可用编码器 " + result.encoders.join("、")
            }
            if (result.audioTracks) {
                pane.audioTracks = result.audioTracks
                pane.mediaDuration = result.duration
                pane.peaks = result.peaks
                if (pane.audioOriginSelection) {
                    const start = Math.min(pane.options.start, Math.max(0, result.duration - 0.02))
                    const end = Math.min(result.duration, Math.max(start + 0.02, pane.options.end))
                    pane.options = Object.assign({}, pane.options, {start: start, end: end})
                }
            }
            if (result.cues) pane.cues = result.cues
            if (result.chapters) pane.chapters = result.chapters
            if (result.markdown !== undefined) {
                if (!pane.ready) pane.documentDraft = result.markdown
                pane.documentHtml = result.html
            }
            if (result.cells) pane.cells = Array.from(result.cells)
            if (result.text !== undefined) pane.textResult = result.text
            if (result.groups !== undefined) {
                pane.duplicateGroups = result.groups
                pane.fileCount = result.fileCount
            }
            if (result.asset) pane.assetInfo = result.asset
            if (result.suggestions !== undefined) pane.suggestions = result.suggestions
            if (result.fingerprint) {
                if (pane.isAssist && pane.fingerprint && pane.fingerprint !== result.fingerprint) {
                    pane.areas = []
                    pane.note = "源文件变化，已清空之前确认的选区"
                }
                pane.fingerprint = result.fingerprint
            }
            if (result.sample) pane.controller.playStudioSample(result.sample)
            if (result.photoSize) pane.note = result.photoSize.join(" × ") + " 像素 · " +
                                             (result.jpegBytes / 1024).toFixed(1) + " KiB"
            pane.ready = true
        }
    }

    contentItem: ColumnLayout {
        spacing: 8
        RowLayout {
            Layout.fillWidth: true
            visible: pane.isIndex
            TextField {
                id: indexQuery
                objectName: "indexQuery"
                Layout.fillWidth: true
                text: pane.isIndex ? String(pane.options.query || "") : ""
                placeholderText: pane.options.scope === "content" ? "输入要搜索的正文" : "输入文件名关键词"
                enabled: !pane.controller.inspecting
                onTextEdited: {
                    pane.setOption("query", text)
                    pane.ready = false
                    pane.rows = []
                    pane.note = ""
                }
                onAccepted: pane.searchIndex()
            }
            GlowButton {
                text: "搜索"
                enabled: !pane.controller.inspecting && (pane.options.scope !== "content" || !!indexQuery.text.trim())
                onClicked: pane.searchIndex()
            }
        }
        CollectionStudio {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: pane.isDedupe || pane.isAsset
            studio: pane
        }
        RowLayout {
            visible: pane.isArchive
            TextField {
                Layout.fillWidth: true
                placeholderText: "筛选归档成员"
                text: pane.archiveFilter
                onTextEdited: pane.archiveFilter = text
            }
            GlowButton { text: "选中匹配"; compact: true; visible: pane.options.operation === "提取"; onClicked: pane.chooseArchiveMatches(true) }
            GlowButton { text: "取消匹配"; compact: true; visible: pane.options.operation === "提取"; onClicked: pane.chooseArchiveMatches(false) }
        }
        MediaStudio {
            Layout.fillWidth: true
            Layout.fillHeight: pane.isAudioTimeline
            visible: pane.isTimeline || pane.isAudioTimeline
            studio: pane
        }
        DocumentStudio {
            id: documentStudio
            Layout.fillWidth: true
            Layout.fillHeight: pane.documentMode
            visible: pane.documentMode
            studio: pane
        }
        RowLayout {
            visible: pane.isRegion
            Layout.fillWidth: true
            Label {
                Layout.fillWidth: true
                text: pane.isAssist ? "拖动框选，或检测后逐项确认候选" : pane.toolId === "pdf.redact" ?
                    "在页面框选后点「添加遮盖」。导出 PDF 会移除原文字层和附件。" :
                    "用鼠标在预览图上拖动选择范围"
                wrapMode: Text.Wrap
            }
            SpinBox {
                visible: pane.isPdf
                from: 1
                to: pane.pageCount
                value: pane.page
                editable: true
                enabled: !pane.controller.inspecting
                onValueModified: {
                    pane.page = value
                    pane.cells = []
                    pane.request("initial")
                }
            }
            GlowButton {
                visible: pane.isRedaction
                text: "添加遮盖"
                enabled: pane.ready && !pane.controller.inspecting && pane.areas.length < 128 &&
                         pane.selection[2] < 0.999 && pane.selection[3] < 0.999
                onClicked: pane.areas = pane.areas.concat([{page: pane.page, region: pane.selection.slice()}])
            }
            GlowButton {
                visible: pane.isRedaction && pane.areas.length > 0
                text: "撤回上一处"
                onClicked: pane.areas = pane.areas.slice(0, -1)
            }
            GlowButton {
                visible: !pane.isRedaction || pane.isAssist
                text: pane.isAssist ? "检测候选" : pane.toolId === "image.region_ocr" ? "识别选区" : "生成预览"
                enabled: pane.ready && !pane.controller.inspecting
                onClicked: pane.request("evaluate")
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: pane.isRegion
            visible: pane.isRegion
            ListView {
                Layout.preferredWidth: 145
                Layout.fillHeight: true
                visible: pane.isAssist && pane.suggestions.length > 0
                clip: true
                model: pane.suggestions
                delegate: GlowButton {
                    required property var modelData
                    required property int index
                    width: ListView.view.width
                    text: (index + 1) + " · " + modelData.kind
                    enabled: pane.areas.length < 128 && !pane.areas.some(area =>
                        area.page === pane.page && JSON.stringify(area.region) === JSON.stringify(modelData.region))
                    onClicked: pane.areas = pane.areas.concat([{page: pane.page, region: modelData.region}])
                }
            }
            Image {
                id: preview
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.preferredWidth: 530
                source: pane.imageUrl
                fillMode: Image.PreserveAspectFit
                smooth: true
                Item {
                    id: paper
                    width: preview.paintedWidth
                    height: preview.paintedHeight
                    anchors.centerIn: parent
                    visible: preview.status === Image.Ready
                    Repeater {
                        model: pane.isAssist ? pane.suggestions : []
                        delegate: Rectangle {
                            required property var modelData
                            x: paper.width * modelData.region[0]
                            y: paper.height * modelData.region[1]
                            width: paper.width * modelData.region[2]
                            height: paper.height * modelData.region[3]
                            color: "transparent"
                            border.color: "#f0be33"
                            border.width: 2
                        }
                    }
                    Repeater {
                        model: pane.areas.filter(area => area.page === pane.page)
                        delegate: Rectangle {
                            required property var modelData
                            x: paper.width * modelData.region[0]
                            y: paper.height * modelData.region[1]
                            width: paper.width * modelData.region[2]
                            height: paper.height * modelData.region[3]
                            color: "black"
                        }
                    }
                    Rectangle {
                        x: paper.width * pane.selection[0]
                        y: paper.height * pane.selection[1]
                        width: paper.width * pane.selection[2]
                        height: paper.height * pane.selection[3]
                        visible: pane.selection[2] !== 1 || pane.selection[3] !== 1
                        color: "#3339b49d"
                        border.color: "#43bfae"
                        border.width: 2
                    }
                    MouseArea {
                        anchors.fill: parent
                        cursorShape: Qt.CrossCursor
                        enabled: !pane.controller.inspecting
                        property point origin
                        onPressed: mouse => origin = Qt.point(mouse.x / width, mouse.y / height)
                        onPositionChanged: mouse => {
                            if (!pressed) return
                            const x = Math.max(0, Math.min(1, mouse.x / width))
                            const y = Math.max(0, Math.min(1, mouse.y / height))
                            pane.selection = [Math.min(x, origin.x), Math.min(y, origin.y),
                                              Math.abs(x-origin.x), Math.abs(y-origin.y)]
                            pane.cells = []
                            pane.pictures = []
                            pane.textResult = ""
                        }
                        onReleased: {
                            if (pane.selection[2] < 0.005 || pane.selection[3] < 0.005)
                                pane.selection = [0, 0, 1, 1]
                        }
                    }
                }
            }
            ScrollView {
                visible: pane.pictures.length > 0 || pane.cells.length > 0 || pane.textResult !== ""
                Layout.fillHeight: true
                Layout.preferredWidth: 360
                contentWidth: availableWidth
                ColumnLayout {
                    width: parent.width
                    Repeater {
                        model: pane.pictures
                        delegate: Image {
                            required property var modelData
                            Layout.fillWidth: true
                            Layout.preferredHeight: 165
                            fillMode: Image.PreserveAspectFit
                            source: modelData
                        }
                    }
                    TextArea {
                        visible: pane.textResult !== ""
                        Layout.fillWidth: true
                        readOnly: true
                        selectByMouse: true
                        wrapMode: TextEdit.Wrap
                        text: pane.textResult
                    }
                    GlowButton {
                        visible: pane.textResult !== ""
                        text: "复制识别结果"
                        onClicked: pane.note = pane.controller.copyText(pane.textResult) || "文字已复制"
                    }
                    Label {
                        visible: pane.cells.length > 0
                        text: pane.cells.length + " 行 · " + (pane.cells[0] || []).length + " 列"
                    }
                    Repeater {
                        model: pane.cells.slice(0, 250)
                        delegate: Label {
                            required property var modelData
                            text: Array.from(modelData).join("  │  ")
                            textFormat: Text.PlainText
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                    }
                    Label { visible: pane.cells.length > 250; text: "此处预览前 250 行，导出包含全部行" }
                }
            }
        }

        ListView {
            id: results
            visible: !pane.isRegion && !pane.documentMode && !pane.isAudioTimeline && !pane.isDedupe && !pane.isAsset
            Layout.fillWidth: true
            Layout.fillHeight: !pane.isRegion
            clip: true
            spacing: 5
            model: pane.shownRows
            delegate: RowLayout {
                required property var modelData
                required property int index
                width: results.width - 12
                spacing: 10
                CheckBox {
                    visible: (pane.isArchive && pane.options.operation === "提取" && !modelData.directory) ||
                             pane.isScan || (pane.isSilence && pane.options.mode !== "检测报告")
                    checked: !!pane.chosen[modelData.archiveIndex]
                    onToggled: pane.setSelected(modelData.archiveIndex, checked)
                }
                ColumnLayout {
                    visible: pane.isScan
                    RowLayout {
                        Repeater {
                            model: [modelData.original || "", modelData.thumbnail || ""]
                            delegate: Image {
                                required property var modelData
                                Layout.preferredWidth: 114
                                Layout.preferredHeight: 126
                                fillMode: Image.PreserveAspectFit
                                source: modelData
                            }
                        }
                    }
                    GlowButton {
                        compact: true
                        text: "旋转本页 90°"
                        enabled: pane.isScan && !pane.controller.inspecting
                        onClicked: {
                            const turns = JSON.parse(pane.options.rotations || "{}")
                            turns[modelData.page] = ((turns[modelData.page] || 0) + 90) % 360
                            pane.setOption("rotations", JSON.stringify(turns))
                            pane.request("scan_page", {page: modelData.page})
                        }
                    }
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    Label {
                        Layout.fillWidth: true
                        text: pane.isSilence ? Number(modelData.start).toFixed(2) + "–" + Number(modelData.end).toFixed(2) + " 秒" :
                              (modelData.name || "") + (modelData.blank ? " · 疑似空白页" : "") +
                              (modelData.angle ? " · 纠偏 " + modelData.angle + "°" : "")
                        textFormat: Text.PlainText
                        elide: Text.ElideMiddle
                    }
                    Label {
                        Layout.fillWidth: true
                        visible: pane.isIndex || pane.isOrganize
                        text: pane.isIndex ? ((modelData.page ? "第 " + modelData.page + " 页 · " : "") +
                              (modelData.excerpt || modelData.path || "")) :
                              (modelData.source || "") + " → " + (modelData.target || "") +
                              (modelData.error ? " · " + modelData.error : "")
                        textFormat: Text.PlainText
                        wrapMode: Text.Wrap
                    }
                    RowLayout {
                        visible: pane.isComparison
                        Layout.fillWidth: true
                        Label { text: modelData.status || ""; textFormat: Text.PlainText }
                        Label {
                            Layout.fillWidth: true; Layout.preferredWidth: 1
                            text: modelData.before || "—"; wrapMode: Text.Wrap; textFormat: Text.PlainText
                        }
                        Label {
                            Layout.fillWidth: true; Layout.preferredWidth: 1
                            text: modelData.after || "—"; wrapMode: Text.Wrap; textFormat: Text.PlainText
                        }
                    }
                    GlowButton {
                        visible: pane.isIndex && modelData.suffix === "pdf" && !!modelData.openPath
                        text: modelData.page ? "打开这一页" : "打开 PDF"
                        compact: true
                        enabled: !pane.controller.inspecting
                        onClicked: pane.openIndexedPage(modelData)
                    }
                    RangeSlider {
                        id: timelineRange
                        visible: pane.isTimeline
                        Layout.fillWidth: true
                        from: 0
                        to: modelData.duration || 1
                        first.value: modelData.start || 0
                        second.value: modelData.end || 1
                        stepSize: .001
                        first.onMoved: pane.updateCut(index, first.value, second.value)
                        second.onMoved: pane.updateCut(index, first.value, second.value)
                    }
                    Label {
                        visible: pane.isTimeline
                        text: timelineRange.first.value.toFixed(3) + "–" + timelineRange.second.value.toFixed(3) + " 秒"
                    }
                    RowLayout {
                        visible: pane.isTimeline
                        Label { text: "起点秒" }
                        SpinBox {
                            from: 0; to: Math.floor(timelineRange.second.value * 1000)
                            value: Math.round(timelineRange.first.value * 1000)
                            editable: true
                            textFromValue: value => (value / 1000).toFixed(3)
                            valueFromText: text => Math.round(Number(text) * 1000)
                            onValueModified: {
                                timelineRange.first.value = value / 1000
                                pane.updateCut(index, timelineRange.first.value, timelineRange.second.value)
                            }
                        }
                        Label { text: "终点秒" }
                        SpinBox {
                            from: Math.ceil(timelineRange.first.value * 1000); to: Math.round((modelData.duration || 1) * 1000)
                            value: Math.round(timelineRange.second.value * 1000)
                            editable: true
                            textFromValue: value => (value / 1000).toFixed(3)
                            valueFromText: text => Math.round(Number(text) * 1000)
                            onValueModified: {
                                timelineRange.second.value = value / 1000
                                pane.updateCut(index, timelineRange.first.value, timelineRange.second.value)
                            }
                        }
                    }
                }
                GlowButton {
                    visible: pane.isTimeline
                    compact: true
                    enabled: index > 0
                    text: "上移"
                    onClicked: pane.moveCut(index, -1)
                }
                GlowButton {
                    visible: pane.isTimeline
                    compact: true
                    enabled: index + 1 < pane.rows.length
                    text: "下移"
                    onClicked: pane.moveCut(index, 1)
                }
                GlowButton {
                    visible: pane.isTimeline || pane.isSilence
                    enabled: !pane.controller.inspecting && (!pane.isTimeline || pane.isValidCut(modelData))
                    text: pane.isSilence ? "试听" : "预览切点"
                    onClicked: pane.isSilence ? pane.request("listen", {index: index}) :
                               pane.request("shot", {index: modelData.source, start: modelData.start, end: modelData.end})
                }
                Label {
                    visible: modelData.bytes !== undefined
                    text: modelData.directory ? "文件夹" : (Number(modelData.bytes) / 1024).toFixed(1) + " KiB"
                }
            }
            ScrollBar.vertical: ScrollBar {}
        }
        RowLayout {
            visible: pane.isTimeline && pane.pictures.length > 0
            Repeater {
                model: pane.isTimeline ? pane.pictures : []
                delegate: ColumnLayout {
                    required property var modelData
                    required property int index
                    Label { text: index === 0 ? "起点附近" : "结束点附近" }
                    Image { Layout.preferredWidth: 260; Layout.preferredHeight: 145; fillMode: Image.PreserveAspectFit; source: modelData }
                }
            }
        }
        TaskFeedbackReceipt {
            Layout.fillWidth: true
            controller: pane.controller; taskId: pane.auxiliaryId
            onRetryNotice: message => pane.note = message
        }
        Label {
            Layout.fillWidth: true
            text: pane.controller.inspecting ? "正在生成预览…" :
                  pane.note || (pane.toolId === "pdf.redact" ? "已添加 " + pane.areas.length + " 处遮盖" : "")
            wrapMode: Text.Wrap
            visible: text !== ""
        }
    }

    footer: RowLayout {
        Item { Layout.fillWidth: true }
        GlowButton {
            text: "关闭"
            enabled: !pane.controller.inspecting
            Layout.margins: 8
            onClicked: pane.close()
        }
        GlowButton {
            text: pane.toolId === "folder.batch" ? "开始批处理" : "保存结果"
            primary: true
            enabled: pane.ready && !pane.controller.inspecting &&
                     (!pane.isMarkdown || pane.documentDraft.trim().length > 0) &&
                     (!pane.isCaption || pane.cues.length > 0) &&
                     (!pane.isRedaction || pane.areas.length > 0) &&
                     (pane.toolId !== "pdf.table_xlsx" || pane.cells.length > 0) &&
                     (!pane.isScan || pane.chosen.some(Boolean)) &&
                     (!pane.isOrganize || (pane.rows.length > 0 && !pane.rows.some(row => !!row.error))) &&
                     (!pane.isArchive || pane.options.operation !== "提取" || pane.chosen.some(Boolean))
            Layout.margins: 8
            onClicked: pane.saveResult()
        }
    }
}
