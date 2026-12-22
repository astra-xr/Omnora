pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts
import "ViewerTools.js" as Tools
import "ViewerSession.js" as Session
import "ViewerHistory.js" as History
import "ViewerMarks.js" as Marks
import "ViewerCollection.js" as Collection
import "ViewerCompare.js" as Compare
import "ToolHelpData.js" as HelpData

SurfaceDialog {
    id: viewer
    objectName: "documentViewer"
    required property var controller
    helpProvider: controller
    helpId: "page.viewer"
    required property var service
    signal pdfRequested(string path)
    signal surfaceFinished(string route)
    property string surfaceRoute: ""
    readonly property bool canOpenFromSurface: !visible && !suspended

    property var preview: ({})
    property var files: []
    readonly property var choices: files.map(file => file.path)
    property int currentFile: -1
    property var lastClosed: null
    property bool suspended: false
    property int generation: 0
    property var trail: History.empty()
    readonly property bool canNavigate: visible && ready && !waiting && !picker.visible &&
        !marksDialog.visible && !collectionHost.item?.visible && !textCompareVisible
    readonly property bool canGoBack: canNavigate && trail.back.length > 0
    readonly property bool canGoForward: canNavigate && trail.forward.length > 0
    // A parsed preview never changes in place. Avoid serialising an entire
    // spreadsheet for every press of "下一处".
    property string previewIdentity: ""
    onPreviewChanged: previewIdentity = ""
    property var marks: []
    property int nextMarkId: 1
    readonly property var markRows: Marks.display(marks, files)
    readonly property bool canMark: ready && !waiting && currentFile >= 0 &&
        (isTable ? !!table.coordinate : !stream || !!stream.revision)
    property string sessionNotice: ""
    property string viewNotice: ""
    readonly property bool windowsPaths: Qt.platform.os === "windows"
    readonly property bool collectionAvailable: typeof service?.searchCollection === "function" &&
        typeof service?.cancelCollectionSearch === "function"
    property real textCompareSerial: 0
    readonly property var textCompareTabs: Compare.candidates(service, files, windowsPaths)
    readonly property bool textCompareVisible: !!compareHost.item?.visible
    readonly property bool canReopen: lastClosed !== null &&
        (files.length < Session.capacity || files.some(file => file.key === lastClosed.file.key))
    readonly property bool pdfCard: preview.kind === "pdf"
    property string errorText: ""
    property string requested: ""
    property string pendingPdf: ""
    property var pending: null
    readonly property bool waiting: pending !== null
    property int part: 0
    property int textSize: 16
    property bool outlineOpen: false
    property int outlineOffset: -1
    property bool structureMode: true
    property bool wholeSearch: true
    property var matches: []
    property int resultIndex: -1
    property bool searched: false
    property bool excessHits: false
    property string encoding: "auto"
    property int streamMatch: -1
    property real streamByteMatch: -1
    property string streamStatus: ""
    readonly property var sections: preview.sections || []
    readonly property var outlineEntries: Tools.outline(sections)
    readonly property var stream: preview.stream || null
    readonly property bool canScan: stream?.mode === "text" && stream.canSearch !== false
    readonly property bool canOverride: !!stream || !!preview.canStream
    readonly property bool ready: sections.length > 0
    readonly property var section: ready ? sections[part] : null
    readonly property bool isTable: preview.kind === "table"
    readonly property bool canStructure: !isTable && !!section?.blocks?.length
    readonly property bool structured: canStructure && structureMode
    readonly property var reader: isTable ? table : body
    readonly property bool canSearch: ready && !waiting && query.text.length > 0
    readonly property var extensions: service?.extensions || []
    readonly property var formatGroups: service?.formatGroups || []
    readonly property var query: search.query

    title: "万能文档查看器"
    anchors.centerIn: Overlay.overlay
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape
    width: Math.min(parent.width - 28, 1180)
    height: Math.min(parent.height - 28, 890)
    spacing: 8

    function resetSearch() {
        matches = []
        resultIndex = -1
        searched = false
        excessHits = false
        streamMatch = streamByteMatch = -1
        streamStatus = ""
        body.clearHit()
    }

    function resetSection() {
        body.reset()
        table.reset()
        semantic.reset()
        outlineOffset = -1
    }

    onPartChanged: {
        resetSection()
        if (!wholeSearch || stream) resetSearch()
    }
    onWholeSearchChanged: resetSearch()

    function cancelRead() {
        ++generation
        pending = null
        service.clear()
        errorText = ""
    }

    function clearPreview() {
        cancelRead()
        search.closeChoices()
        sessionBar.closePicker()
        viewNotice = ""
        preview = ({})
        part = 0
        query.clear()
        resetSearch()
        resetSection()
        requested = ""
        encoding = "auto"
        outlineOpen = false
        wholeSearch = true
        structureMode = true
        textSize = 16
    }

    function newSession() {
        collectionHost.item?.resetSession()
        collectionHost.active = false
        compareHost.item?.resetSession()
        compareHost.active = false
        suspended = false
        pendingPdf = ""
        currentFile = -1
        files = []
        lastClosed = null
        trail = History.empty()
        marks = []
        marksDialog.close()
        sessionNotice = ""
        clearPreview()
    }

    function openFromSurface(paths, route) {
        if (!route || !canOpenFromSurface) return false
        const list = Array.from(paths || [])
        const accepted = Session.add([], list, windowsPaths)
        if (!accepted.added || accepted.added !== list.length || accepted.capped || accepted.invalid)
            return false
        newSession()
        surfaceRoute = route
        files = accepted.files
        open()
        activate(0)
        return true
    }

    function show(paths) {
        if (!suspended) {
            surfaceRoute = ""
            newSession()
            open()
            addFiles(paths || [])
            return
        }
        suspended = false
        open()
        // Returning from the PDF reader resumes exactly this collection.
        // Do not resurrect a tab from the unchanged main-workspace inputs.
        if (currentFile >= 0) activate(currentFile)
    }

    function addFiles(paths) {
        const hadFiles = files.length > 0
        const result = Session.add(files, paths || [], windowsPaths)
        if (result.added) files = result.files
        sessionNotice = result.capped ? "每次查看会话最多 32 个文件。其余文件未添加。" :
            result.invalid ? "已跳过不是本机路径的条目。" : ""
        if (!hadFiles && files.length === 1 && currentFile < 0) activate(0)
        return result.added > 0
    }

    function receive(urls) {
        const paths = Tools.localFiles(controller, urls)
        if (!paths.length || paths.some(path => !Session.key(path, windowsPaths))) {
            errorText = "只接受本机文件，请移除网络位置或网页链接后重试。"
            return false
        }
        errorText = ""
        addFiles(paths)
        return true
    }

    function viewIdentity(doc) {
        // Compare the view we would restore, not a purported whole-file hash.
        // Source readers always re-open the underlying file before this check.
        return Qt.md5(JSON.stringify([doc.kind, doc.layout, doc.encoding, doc.stream?.revision,
                                       doc.stream?.offset, doc.sections]))
    }

    function matchesVisit(doc, visit) {
        if (!visit || !doc.sections?.[visit.part] || viewIdentity(doc) !== visit.identity) return false
        if (!(visit.streamByteMatch >= 0)) return true
        // The same displayed page can contain several identical literals.
        // Verify both coordinate systems after replaying the original byte cursor.
        const stream = doc.stream
        return stream?.mode === "text" && stream.hitOffset === visit.streamByteMatch &&
            stream.hit === visit.streamMatch && !!visit.query &&
            Tools.normalizedText(doc.sections[visit.part].text)
                .slice(stream.hit, stream.hit + visit.query.length) === visit.query
    }

    function markPosition() {
        const kind = isTable ? "table" : structured ? "semantic" :
                     stream?.mode === "hex" ? "hex" : stream ? "text-stream" : "text"
        const location = kind === "table" ? table.savePosition() :
                         kind === "semantic" ? semantic.savePosition() : body.savePosition()
        return {location, where: Marks.describe(part, kind, location, stream?.offset, table.coordinate)}
    }

    function addMark(label = "") {
        if (!visible || !canMark || marks.length >= Marks.limit) return 0
        const file = files[currentFile]
        if (!file || file.key !== Session.key(requested, windowsPaths)) return 0
        const point = markPosition()
        const id = nextMarkId++
        const entry = {
            id, fileKey: file.key,
            basename: Marks.label(Session.basename(file.path, windowsPaths), "文档"),
            where: point.where, title: Marks.label(label, point.where),
            identity: viewIdentity(preview), params: Session.viewParams(preview, encoding),
            part, encoding, textSize, structureMode, location: point.location, stale: false
        }
        marks = [entry, ...marks]
        return id
    }

    function renameMark(id, label) {
        if (waiting) return false
        const mark = marks.find(mark => mark.id === id)
        if (!mark) return false
        marks = marks.map(row => row.id === id ? Object.assign({}, row, {title: Marks.label(label, row.where)}) : row)
        return true
    }

    function deleteMark(id) {
        if (waiting) return false
        const next = marks.filter(mark => mark.id !== id)
        if (next.length === marks.length) return false
        marks = next
        return true
    }

    function setMarkStale(id, stale) {
        if (id) marks = marks.map(mark => mark.id === id ? Object.assign({}, mark, {stale}) : mark)
    }

    function goToMark(id) {
        if (!visible || waiting || picker.visible) return false
        const mark = marks.find(mark => mark.id === id)
        if (!mark) return false
        const target = files.findIndex(file => file.key === mark.fileKey)
        // No mark can open a file outside the current collection. Restore a
        // closed tab through the existing session controls before jumping.
        if (target < 0) return false
        const file = files[target]
        const from = remember()
        clearPreview()
        currentFile = target
        marksDialog.close()
        begin(file.path, {
            markId: id, identity: mark.identity, params: mark.params,
            part: mark.part, textSize: mark.textSize, structureMode: mark.structureMode,
            encoding: mark.encoding, location: mark.location,
            outlineOffset: -1, outlineOpen: file.state?.outlineOpen || false,
            wholeSearch: true, query: ""
        }, "", from)
        return true
    }

    function openMarks() {
        if (textCompareVisible) return
        search.closeChoices()
        sessionBar.closePicker()
        marksDialog.open()
    }

    function openCollectionSearch() {
        if (!visible || !files.length || !collectionAvailable || picker.visible || marksDialog.visible || textCompareVisible) return false
        search.closeChoices()
        sessionBar.closePicker()
        collectionHost.active = true
        return !!collectionHost.item?.show()
    }

    function nextTextCompareRequest() {
        textCompareSerial = textCompareSerial >= 4294967295 ? 1 : textCompareSerial + 1
        return textCompareSerial
    }

    function openTextComparison() {
        if (!visible || waiting || textCompareTabs.length < 2 || picker.visible || marksDialog.visible ||
                collectionHost.item?.visible || textCompareVisible) return false
        search.closeChoices()
        sessionBar.closePicker()
        compareHost.active = true
        return !!compareHost.item?.show()
    }

    function goToCollectionHit(key, hit, needle) {
        if (!visible || waiting || picker.visible || !hit || !needle) return false
        // Only a currently open tab can become a target. Never open a
        // filename/path returned by the search worker.
        const file = files.find(row => row.key === key)
        if (!file || Session.key(file.path, windowsPaths) !== key) return false
        errorText = ""
        viewNotice = ""
        pending = {type: "collection", path: file.path, key, hit, needle,
                   scope: collectionHost.item?.scopeKey || ""}
        service.openView(file.path, Collection.jumpOptions(hit, needle))
        return true
    }

    function finishCollectionJump(operation, document, error) {
        const target = files.findIndex(file => file.key === operation.key && file.path === operation.path)
        const hit = operation.hit
        if (error || target < 0 || operation.scope !== collectionHost.item?.scopeKey ||
                !Collection.matchesFreshView(document, hit, operation.needle)) {
            collectionHost.item?.clearReport(qsTr("旧结果已失效，请重新查找。"))
            errorText = qsTr("命中位置无法核对，未切换文档。请重新查找。")
            return
        }
        const priorSize = files[target].state?.textSize
        const from = remember()
        clearPreview()
        requested = operation.path
        currentFile = target
        preview = document
        textSize = priorSize || 16
        part = hit.part
        if (hit.kind !== "table") structureMode = false
        query.text = operation.needle
        if (hit.kind === "stream") {
            streamMatch = hit.start
            streamByteMatch = hit.byteOffset
            streamStatus = qsTr("已定位")
        } else {
            // The handoff already selected a verified hit. Continue from that
            // occurrence (or cell), rather than showing the first result twice.
            const result = previewSearch()
            const index = result.hits.findIndex(row => row.part === hit.part &&
                (hit.kind === "table" ? row.row === hit.row && row.column === hit.column :
                                        row.offset === hit.start))
            if (index >= 0) setPreviewCursor(result, index)
        }
        viewNotice = qsTr("已重新读取文档并核对匹配位置。")
        const serial = generation
        Qt.callLater(() => {
            if (!visible || waiting || serial !== generation || requested !== operation.path ||
                    part !== hit.part || query.text !== operation.needle) return
            if (hit.kind === "table") table.choose(hit.row, hit.column)
            else if (!structured) body.selectHit(hit.start, operation.needle.length)
            recordJump(from)
        })
    }

    function captureVisit() {
        const file = files[currentFile]
        if (!ready || !file || file.path !== requested || (stream && !stream.revision)) return null
        if (!previewIdentity) previewIdentity = viewIdentity(preview)
        return {key: file.key, identity: previewIdentity, params: Session.viewParams(preview, encoding),
                part, textSize, outlineOpen, outlineOffset, structureMode, wholeSearch, encoding,
                query: query.text, searched, resultIndex, streamMatch, streamByteMatch,
                location: isTable ? table.savePosition() :
                          structured ? semantic.savePosition() : body.savePosition(true)}
    }

    function remember() {
        const state = captureVisit()
        if (!state) return null
        const copy = files.slice()
        copy[currentFile] = Object.assign({}, copy[currentFile], {state})
        files = copy
        return state
    }

    function recordJump(from, restoredLocation = null) {
        if (!from && !restoredLocation) return
        const destination = captureVisit()
        if (!destination) return
        // Qt applies a saved scroll position after layout. Compare the
        // verified destination, not the transient top of the document.
        if (restoredLocation) destination.location = restoredLocation
        trail = from ? History.record(trail, from, destination) : History.resume(trail, destination)
    }

    function navigateHistory(direction) {
        if (!canNavigate) return false
        const visit = History.top(trail, direction)
        const file = visit && files.find(row => row.key === visit.key)
        if (!file || Session.key(file.path, windowsPaths) !== visit.key) return false
        // Resolve a still-open tab, never a path supplied by a worker or a
        // closed entry. Keep the current pane intact while checking the target.
        errorText = ""
        pending = {type: "history", direction, path: file.path, visit}
        const params = History.readOptions(visit)
        if (params) service.openView(file.path, params)
        else service.open(file.path)
        return true
    }

    function finishHistory(operation, document, error) {
        const {visit, direction, path} = operation
        const target = files.findIndex(row => row.key === visit.key && row.path === path)
        if (target < 0 || visit !== History.top(trail, direction)) return
        if (error || !matchesVisit(document, visit)) {
            trail = History.move(trail, direction, null)
            errorText = qsTr("原位置已变化或无法核对，已移除这条跳转记录。仍停留在当前文档。")
            return
        }
        trail = History.move(trail, direction, remember())
        clearPreview()
        currentFile = target
        requested = path
        preview = document
        previewIdentity = visit.identity
        restoreVisit(visit)
    }

    function begin(path, visit, note, from = null) {
        if (!visible || !path) return
        requested = path
        errorText = ""
        pending = {type: "new", path, visit, note, from}
        // A cross-boundary hit may extend beyond a normal raw page. Rebuild
        // that slice, not merely its first block, before comparing the view.
        const params = visit ? History.readOptions(visit) : null
        if (params) service.openView(path, params)
        else service.open(path)
    }

    function activate(index, force = false) {
        if (!visible || index < 0 || index >= files.length) return
        if (!force && index === currentFile && requested && (ready || pdfCard || waiting)) return
        const from = remember() || pending?.from
        clearPreview()
        currentFile = index
        const file = files[index]
        begin(file.path, file.state || null, "", from?.key !== file.key ? from : null)
    }

    function load(path) {
        const id = typeof path === "string" ? Session.key(path, windowsPaths) : ""
        if (!visible || !id) return
        if (!files.some(file => file.key === id)) {
            // Do not auto-activate through addFiles as load may be replacing
            // a read already in progress.
            const result = Session.add(files, [path], windowsPaths)
            if (!result.added) {
                sessionNotice = "每次查看会话最多 32 个文件。请先关闭一项。"
                return
            }
            files = result.files
        }
        activate(files.findIndex(file => file.key === id), true)
    }

    function stepFile(delta) {
        const index = Session.nextIndex(currentFile, files.length, delta)
        if (index >= 0) activate(index)
    }

    function closeCurrent() {
        if (currentFile < 0 || currentFile >= files.length) return
        remember()
        const at = currentFile
        const next = files.slice()
        lastClosed = {file: next.splice(at, 1)[0], index: at}
        trail = History.forget(trail, lastClosed.file.key)
        clearPreview()
        currentFile = -1
        files = next
        sessionNotice = ""
        if (next.length) activate(Math.min(at, next.length - 1))
    }

    function reopenClosed() {
        if (!canReopen) return
        const closed = lastClosed, next = files.slice()
        let index = next.findIndex(file => file.key === closed.file.key)
        if (index < 0) {
            index = Math.min(closed.index, next.length)
            next.splice(index, 0, closed.file)
            // The old active index shifts when insertion precedes it.
            if (currentFile >= index) ++currentFile
            files = next
        }
        lastClosed = null
        sessionNotice = ""
        activate(index)
    }

    function launchPdf() {
        if (!visible || waiting || !pdfCard) return false
        if (controller.inspecting) {
            errorText = "另一项检查正在运行，请稍后打开 PDF 阅读器。"
            return false
        }
        pendingPdf = preview.path
        close()
        return true
    }

    function restoreVisit(visit) {
        encoding = visit.encoding
        textSize = visit.textSize
        structureMode = visit.structureMode
        wholeSearch = visit.wholeSearch
        query.text = visit.query
        outlineOpen = visit.outlineOpen
        part = Math.max(0, Math.min(sections.length - 1, visit.part))
        outlineOffset = visit.outlineOffset
        if (visit.query && visit.streamByteMatch >= 0) {
            streamMatch = visit.streamMatch
            streamByteMatch = visit.streamByteMatch
            streamStatus = qsTr("已定位")
        } else if (visit.query && visit.searched) {
            // Rebuild only a previously executed search from the verified
            // preview. An unsubmitted query stays unsubmitted. Never cache hits
            // or bodies on inactive tabs, in history, or across viewer sessions.
            const result = previewSearch()
            if (!result.hits.length || result.hits[visit.resultIndex])
                setPreviewCursor(result, visit.resultIndex)
        }
        const serial = generation, path = requested
        Qt.callLater(() => {
            if (!visible || waiting || serial !== generation || path !== requested || part !== visit.part) return
            if (isTable) table.restorePosition(visit.location)
            else if (structured) semantic.restorePosition(visit.location)
            else body.restorePosition(visit.location)
        })
    }

    function requestView(type, mode, offset, codec, needle, direction) {
        if (!visible || waiting || !requested || !ready) return
        const params = {mode, offset, encoding: codec, query: needle, direction,
                        revision: type === "format" && mode === "auto" ? "" : stream?.revision || ""}
        errorText = ""
        pending = {type, params, path: requested}
        service.openView(requested, params)
    }

    function seek(offset) {
        if (!stream || offset < 0) return
        requestView("seek", stream.mode, offset, encoding, "", 1)
    }

    function changeView(mode, codec) {
        if (!canOverride && !preview.encodingOptions?.includes(codec)) return
        requestView("format", mode, 0, codec, "", 1)
    }

    function previewSearch() {
        return Tools.searchDocument(sections, preview.kind, part, wholeSearch && !stream, query.text)
    }

    function setPreviewCursor(result, index) {
        matches = result.hits
        excessHits = result.extra
        searched = true
        resultIndex = matches.length ? index : -1
    }

    function find(step) {
        if (!canSearch) return
        if (canScan && wholeSearch) {
            const byteCursor = streamByteMatch >= 0 ? streamByteMatch + (step > 0 ? 1 : 0) :
                               step > 0 ? 0 : stream.total
            requestView("find", "text", byteCursor, encoding, query.text, step)
            return
        }
        const from = captureVisit()
        if (!searched) {
            const result = previewSearch()
            setPreviewCursor(result, step < 0 ? result.hits.length - 1 : 0)
        } else if (matches.length) {
            resultIndex = (resultIndex + step + matches.length) % matches.length
        }
        if (matches[resultIndex]) {
            ++generation
            showMatch()
            recordJump(from)
        }
    }

    function showMatch() {
        if (streamMatch >= 0) {
            body.selectHit(streamMatch, query.text.length)
            return
        }
        const hit = matches[resultIndex]
        if (!hit) return
        part = hit.part
        outlineOffset = -1
        if (isTable) table.choose(hit.row, hit.column)
        else {
            // The continuous text pane maps exactly to search offsets and
            // enables selecting across blocks without interpreting markup.
            structureMode = false
            body.selectHit(hit.offset, query.text.length)
        }
    }

    function selectEntry(index, offset) {
        if (!canNavigate || !sections[index]) return
        const from = captureVisit()
        ++generation
        part = index
        resetSection()
        if (offset >= 0 && !isTable && !semantic.jump(offset)) body.selectHit(offset, 0)
        outlineOffset = offset
        recordJump(from)
    }

    function zoom(delta) {
        textSize = delta === 0 ? 16 : Math.max(12, Math.min(textSize + delta, 32))
        if (!isTable && !structured) {
            const hit = part === matches[resultIndex]?.part ? matches[resultIndex].offset : streamMatch
            const position = outlineOffset >= 0 ? outlineOffset : hit
            if (position >= 0) Qt.callLater(body.scrollTo, position - body.offset)
        }
    }

    Connections {
        target: viewer.service
        function onReady(document, error, requestPath) {
            if (!viewer.visible || !viewer.pending) return
            const operation = viewer.pending
            const reported = requestPath || document.path
            if (reported && Session.key(reported, viewer.windowsPaths) !==
                    Session.key(operation.path, viewer.windowsPaths)) return
            viewer.pending = null
            if (operation.type === "history") {
                viewer.finishHistory(operation, document, error)
                return
            }
            if (operation.type === "collection") {
                viewer.finishCollectionJump(operation, document, error)
                return
            }
            const visit = operation.visit
            if (error) {
                if (visit?.markId) viewer.setMarkStale(visit.markId, true)
                if (visit?.params) {
                    viewer.begin(operation.path, null, visit.markId ?
                        "标记位置无法核对，已重新读取当前文件。" : "旧位置无法恢复，已重新读取当前文件。", operation.from)
                    return
                }
                viewer.errorText = error
                return
            }
            if (document.kind === "pdf") {
                if (visit?.markId) viewer.setMarkStale(visit.markId, true)
                viewer.preview = document
                return
            }
            if (operation.type === "find" && !(document.stream?.hit >= 0)) {
                viewer.streamStatus = "文件内未找到"
                return
            }
            if (!document.sections?.length) {
                viewer.errorText = "没有可预览的内容，请检查文档格式。"
                return
            }
            const exact = viewer.matchesVisit(document, visit)
            if (visit?.markId) viewer.setMarkStale(visit.markId, !exact)
            if (visit?.params && !exact) {
                viewer.begin(operation.path, null, visit.markId ?
                    "标记位置无法可靠对应，已重新读取当前文件。" : "旧位置无法可靠对应，已重新读取当前文件。", operation.from)
                return
            }
            const from = operation.type === "find" || operation.type === "seek" ?
                viewer.captureVisit() : operation.from
            viewer.preview = document
            if (exact) viewer.previewIdentity = visit.identity
            viewer.part = 0
            viewer.resetSearch()
            viewer.resetSection()
            if (operation.type === "format") {
                viewer.encoding = operation.params.encoding
                viewer.structureMode = !document.stream
            }
            if (operation.type === "new") {
                viewer.outlineOpen = viewer.outlineEntries.length > 2 && viewer.width >= 860
                if (exact) viewer.restoreVisit(visit)
                else if (visit) viewer.viewNotice = visit.markId ?
                    "预览内容有变化，未跳到旧标记。可在新位置重新添加。" : "预览内容有变化，未恢复旧位置。"
                if (operation.note) viewer.viewNotice = operation.note
            }
            if (operation.type === "find") {
                viewer.streamMatch = document.stream.hit
                viewer.streamByteMatch = document.stream.hitOffset
                viewer.streamStatus = "已定位"
                viewer.showMatch()
            }
            viewer.recordJump(from, exact ? visit.location : null)
        }
    }

    onClosed: {
        if (picker.visible) picker.close()
        collectionHost.item?.resetSession()
        compareHost.item?.resetSession()
        if (pendingPdf) {
            const pdf = pendingPdf
            pendingPdf = ""
            suspended = true
            clearPreview()
            pdfRequested(pdf)
        } else {
            const route = surfaceRoute
            surfaceRoute = ""
            newSession()
            if (route) surfaceFinished(route)
        }
    }

    Loader {
        id: collectionHost
        active: false
        sourceComponent: ViewerCollectionSearch {
            controller: viewer.controller
            service: viewer.service
            files: viewer.files
            windowsPaths: viewer.windowsPaths
            canJump: viewer.visible && !viewer.waiting && !picker.visible
            onHitChosen: (key, hit, needle) => viewer.goToCollectionHit(key, hit, needle)
        }
    }

    Loader {
        id: compareHost
        active: false
        sourceComponent: ViewerTextCompare {
            service: viewer.service
            files: viewer.files
            windowsPaths: viewer.windowsPaths
            nextRequestId: () => viewer.nextTextCompareRequest()
            onClosed: if (viewer.visible && compareButton.enabled) compareButton.forceActiveFocus()
        }
    }

    ViewerMarks {
        id: marksDialog
        rows: viewer.markRows
        canAdd: viewer.canMark
        waiting: viewer.waiting
        pdfCard: viewer.pdfCard
        where: visible && viewer.canMark ? viewer.markPosition().where : ""
        onAdded: label => viewer.addMark(label)
        onJumped: id => viewer.goToMark(id)
        onRenamed: (id, label) => viewer.renameMark(id, label)
        onRemoved: id => viewer.deleteMark(id)
    }

    FileDialog {
        id: picker
        title: "向当前会话添加文档"
        fileMode: FileDialog.OpenFiles
        nameFilters: Tools.nameFilters(viewer.service.formatFilters, viewer.extensions, viewer.formatGroups)
        onAccepted: viewer.receive(selectedFiles)
    }

    Shortcut {
        sequence: "Alt+Left"
        enabled: viewer.canGoBack && viewer.activeFocus
        onActivated: viewer.navigateHistory(-1)
    }
    Shortcut {
        sequence: "Alt+Right"
        enabled: viewer.canGoForward && viewer.activeFocus
        onActivated: viewer.navigateHistory(1)
    }
    Shortcut {
        sequence: "Ctrl+F"
        enabled: viewer.visible && viewer.ready && !viewer.waiting && !picker.visible && !marksDialog.visible && !collectionHost.item?.visible && !viewer.textCompareVisible
        onActivated: { query.forceActiveFocus(); query.selectAll() }
    }
    Shortcut {
        sequence: "Ctrl+O"
        enabled: viewer.visible && !picker.visible && !marksDialog.visible && !collectionHost.item?.visible && !viewer.textCompareVisible
        onActivated: picker.open()
    }
    Shortcut {
        sequence: "Ctrl+Tab"
        enabled: viewer.visible && !picker.visible && !marksDialog.visible && !collectionHost.item?.visible && !viewer.textCompareVisible && viewer.files.length > 1
        onActivated: viewer.stepFile(1)
    }
    Shortcut {
        sequence: "Ctrl+Shift+Tab"
        enabled: viewer.visible && !picker.visible && !marksDialog.visible && !collectionHost.item?.visible && !viewer.textCompareVisible && viewer.files.length > 1
        onActivated: viewer.stepFile(-1)
    }
    Shortcut {
        sequence: "Ctrl+W"
        enabled: viewer.visible && !picker.visible && !marksDialog.visible && !collectionHost.item?.visible && !viewer.textCompareVisible && viewer.currentFile >= 0
        onActivated: viewer.closeCurrent()
    }
    Shortcut {
        sequence: "Ctrl+Shift+T"
        enabled: viewer.visible && !picker.visible && !marksDialog.visible && !collectionHost.item?.visible && !viewer.textCompareVisible && viewer.canReopen
        onActivated: viewer.reopenClosed()
    }
    Shortcut { sequences: ["Ctrl++", "Ctrl+="]; enabled: viewer.visible && viewer.ready && !marksDialog.visible && !collectionHost.item?.visible && !viewer.textCompareVisible; onActivated: viewer.zoom(2) }
    Shortcut { sequence: "Ctrl+-"; enabled: viewer.visible && viewer.ready && !marksDialog.visible && !collectionHost.item?.visible && !viewer.textCompareVisible; onActivated: viewer.zoom(-2) }
    Shortcut { sequence: "Ctrl+0"; enabled: viewer.visible && viewer.ready && !marksDialog.visible && !collectionHost.item?.visible && !viewer.textCompareVisible; onActivated: viewer.zoom(0) }

    header: ColumnLayout {
        spacing: 0
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            LineIcon { name: "file"; tint: Theme.emphasis; Layout.leftMargin: 16 }
            Label {
                text: viewer.title
                color: Theme.ink
                font.pixelSize: 17; font.weight: Font.DemiBold
            }
            Label {
                Layout.fillWidth: true
                color: Theme.secondary
                textFormat: Text.PlainText
                text: viewer.preview.name || Session.basename(viewer.requested, viewer.windowsPaths)
                Layout.minimumWidth: 0
                elide: Text.ElideMiddle
            }
            ToolHelpButton {
                provider: viewer.helpProvider
                guideId: viewer.helpId
                guideEntry: viewer.helpEntry
                toolTitle: viewer.title
                text: qsTr("说明")
            }
            GlowButton {
                objectName: "viewerCollectionSearchButton"
                text: qsTr("查找已打开文档")
                glyph: "search"
                compact: true
                quiet: true
                visible: viewer.collectionAvailable && viewer.files.length > 0
                Accessible.description: qsTr("查找当前查看会话，不扫描其他文件")
                onClicked: viewer.openCollectionSearch()
            }
            GlowButton {
                id: compareButton
                objectName: "viewerTextCompareButton"
                text: qsTr("对比文本")
                compact: true
                quiet: true
                visible: Compare.available(viewer.service) && viewer.files.length >= 2
                enabled: viewer.textCompareTabs.length >= 2 && !viewer.waiting
                Accessible.description: enabled ? qsTr("在当前标签中分别选择旧版和新版文本") :
                    qsTr("打开至少两个受支持的文本才能对比；不支持 PDF 或办公文档")
                onClicked: viewer.openTextComparison()
            }
            GlowButton {
                objectName: "viewerMarksButton"
                text: viewer.marks.length ? "标记 " + viewer.marks.length : "标记"
                compact: true
                visible: viewer.ready || viewer.pdfCard || viewer.marks.length > 0
                Accessible.name: "查看和添加会话标记"
                onClicked: viewer.openMarks()
            }
            GlowButton {
                objectName: "viewerOpen"
                text: "添加文件"
                compact: true
                onClicked: picker.open()
            }
            GlowButton {
                objectName: "viewerClose"
                glyph: "close"; compact: true; quiet: true
                Accessible.name: viewer.surfaceRoute.startsWith("result:") ?
                    qsTr("关闭查看器并返回任务结果") : viewer.surfaceRoute.startsWith("pair:") ?
                    qsTr("关闭查看器并返回两批结果对照") : qsTr("关闭查看器")
                ToolTip.visible: hovered
                ToolTip.text: Accessible.name
                Layout.margins: 12
                onClicked: viewer.close()
            }
        }
        Label {
            objectName: "workbenchHelpSummary"
            Layout.fillWidth: true
            Layout.leftMargin: 16
            Layout.rightMargin: 16
            Layout.bottomMargin: 5
            visible: !!text
            text: viewer.helpSummary
            textFormat: Text.PlainText
            color: Theme.secondary
            elide: Text.ElideRight
        }
    }

    contentItem: Item {
        ColumnLayout {
            anchors.fill: parent
            spacing: 8
            ViewerSession {
                id: sessionBar
                Layout.fillWidth: true
                visible: viewer.files.length > 0 || viewer.canReopen
                files: viewer.files
                windowsPaths: viewer.windowsPaths
                current: viewer.currentFile
                canReopen: viewer.canReopen
                onChosen: index => viewer.activate(index)
                onCloseCurrent: viewer.closeCurrent()
                onReset: viewer.newSession()
                onReopen: viewer.reopenClosed()
                onStep: direction => viewer.stepFile(direction)
            }
            Label {
                Layout.fillWidth: true
                visible: !!text
                text: viewer.errorText || [viewer.sessionNotice, viewer.viewNotice, viewer.preview.notice]
                      .filter(Boolean).join(" · ")
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                color: viewer.errorText ? Theme.error : Theme.secondary
            }
            ViewerSearchBar {
                id: search
                visible: viewer.ready
                Layout.fillWidth: true
                sections: viewer.sections
                part: viewer.part
                outlineCount: viewer.outlineEntries.length
                outlineOpen: viewer.outlineOpen
                waiting: viewer.waiting
                compact: viewer.width < 780
                canScan: viewer.canScan
                scopeHelp: HelpData.pageTip(viewer.helpEntry, "searchScope", "查找范围")
                wholeSearch: viewer.wholeSearch
                canSearch: viewer.canSearch
                status: viewer.waiting ? "读取中…" : viewer.streamStatus ? viewer.streamStatus :
                    !viewer.searched ? "" : !viewer.matches.length ? "未找到" :
                    (viewer.resultIndex + 1) + "/" + viewer.matches.length + (viewer.excessHits ? "+" : "")
                found: viewer.matches.length > 0 || viewer.streamMatch >= 0
                hitTitle: viewer.matches[viewer.resultIndex] ?
                    viewer.sections[viewer.matches[viewer.resultIndex].part]?.title || "" : ""
                onOutlineToggled: open => viewer.outlineOpen = open
                onSectionChosen: index => { if (index !== viewer.part) viewer.selectEntry(index, -1) }
                onScopeChosen: whole => viewer.wholeSearch = whole
                onQueryUpdated: viewer.resetSearch()
                onSearchRequested: direction => viewer.find(direction)
            }
            RowLayout {
                visible: viewer.ready
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: 8
                ViewerOutline {
                    visible: viewer.outlineOpen && viewer.outlineEntries.length > 1
                    Layout.preferredWidth: viewer.width < 780 ? 152 : 216
                    Layout.fillHeight: true
                    entries: viewer.outlineEntries
                    activePart: viewer.part
                    activeHeading: viewer.outlineOffset
                    enabled: !viewer.waiting
                    onChosen: (part, offset) => viewer.selectEntry(part, offset)
                }
                ViewerSemantic {
                    id: semantic
                    visible: viewer.ready && viewer.structured
                    section: visible ? viewer.section : null
                    textSize: viewer.textSize
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                }
                ViewerText {
                    id: body
                    visible: viewer.ready && !viewer.isTable && !viewer.structured
                    section: !viewer.isTable ? viewer.section : null
                    textSize: viewer.textSize
                    monospace: ["source", "hex"].includes(viewer.preview.layout) || viewer.stream?.mode === "hex"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                }
                ViewerTable {
                    id: table
                    visible: viewer.ready && viewer.isTable
                    section: visible ? viewer.section : null
                    textSize: viewer.textSize
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                }
            }
            Rectangle {
                visible: viewer.pdfCard
                Layout.fillWidth: true
                Layout.fillHeight: true
                color: Theme.canvas
                border.color: Theme.border
                radius: Theme.radius
                ColumnLayout {
                    anchors.centerIn: parent
                    width: Math.max(0, parent.width - 32)
                    spacing: 10
                    Label {
                        Layout.fillWidth: true
                        text: viewer.preview.name || "PDF 文档"
                        horizontalAlignment: Text.AlignHCenter
                        textFormat: Text.PlainText
                        elide: Text.ElideMiddle
                        color: Theme.ink
                        font.weight: Font.DemiBold
                    }
                    Label {
                        Layout.fillWidth: true
                        horizontalAlignment: Text.AlignHCenter
                        text: "在 PDF 阅读器中查看原页、查找和批注。本次文件列表会保留。"
                        color: Theme.secondary
                        wrapMode: Text.Wrap
                    }
                    GlowButton {
                        objectName: "viewerLaunchPdf"
                        text: "在 PDF 阅读器中打开"
                        primary: true
                        Layout.alignment: Qt.AlignHCenter
                        enabled: !viewer.waiting
                        onClicked: viewer.launchPdf()
                    }
                }
            }
            ViewerEmptyState {
                visible: !viewer.ready && !viewer.pdfCard
                Layout.fillWidth: true
                Layout.fillHeight: true
                waiting: viewer.waiting
                choices: viewer.choices
                windowsPaths: viewer.windowsPaths
                summary: viewer.formatGroups.length ?
                    viewer.formatGroups.map(group => group.label).join(" · ") : viewer.extensions.join("  ")
                onChosen: path => viewer.load(path)
                onCancelled: {
                    viewer.clearPreview()
                    viewer.currentFile = -1
                }
            }
            ViewerReadOptions {
                visible: viewer.ready && (viewer.waiting || viewer.canOverride || encodings.length > 1 || !!stream)
                Layout.fillWidth: true
                stream: viewer.stream
                encodings: viewer.preview.encodingOptions || []
                encoding: viewer.encoding
                encodingLabel: viewer.preview.encodingLabel || ""
                encodingHelp: HelpData.pageTip(viewer.helpEntry, "encoding", "文字编码")
                waiting: viewer.waiting
                canOverride: viewer.canOverride
                onOffsetChosen: offset => viewer.seek(offset)
                onVariantChosen: (mode, codec) => viewer.changeView(mode, codec)
                onCancelled: viewer.cancelRead()
            }
            RowLayout {
                Layout.fillWidth: true
                GlowButton {
                    objectName: "viewerHistoryBack"
                    visible: viewer.ready
                    enabled: viewer.canGoBack
                    compact: true; quiet: true
                    glyph: "back"
                    text: viewer.width >= 620 ? qsTr("返回") : ""
                    Accessible.name: qsTr("返回上一处阅读位置（Alt+←）")
                    ToolTip.visible: hovered
                    ToolTip.text: Accessible.name
                    onClicked: viewer.navigateHistory(-1)
                }
                GlowButton {
                    objectName: "viewerHistoryForward"
                    visible: viewer.ready
                    enabled: viewer.canGoForward
                    compact: true; quiet: true
                    glyph: "chevron"
                    text: viewer.width >= 620 ? qsTr("前进") : ""
                    Accessible.name: qsTr("前进到下一处阅读位置（Alt+→）")
                    ToolTip.visible: hovered
                    ToolTip.text: Accessible.name
                    onClicked: viewer.navigateHistory(1)
                }
                Label {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    text: !viewer.ready ? "本机只读 · PDF 在阅读器中打开" : "本机只读 · " +
                          (viewer.isTable ? table.rows.length + " 行 × " + table.columns + " 列 · 按单元格查找" :
                           viewer.stream?.mode === "hex" ? "按当前段显示内容查找" :
                           viewer.stream && !viewer.canScan ? "文件较大，仅在当前段查找" :
                           viewer.preview.limited ? "仅搜索已载入内容" : "按原文查找") + " · 区分大小写"
                    color: Theme.muted
                    elide: Text.ElideRight
                }
                GlowButton {
                    objectName: "viewerLayoutToggle"
                    visible: viewer.canStructure
                    text: viewer.structured ? "文字视图" : "结构视图"
                    compact: true
                    Accessible.name: text
                    onClicked: {
                        viewer.structureMode = !viewer.structureMode
                        const hit = viewer.matches[viewer.resultIndex]
                        const location = viewer.outlineOffset >= 0 ? viewer.outlineOffset :
                            hit?.part === viewer.part ? hit.offset ?? -1 : -1
                        if (location >= 0) {
                            if (viewer.structured) semantic.jump(location)
                            else body.selectHit(location, viewer.outlineOffset >= 0 ? 0 : query.text.length)
                        }
                    }
                }
                GlowButton {
                    objectName: "viewerSmaller"; compact: true; quiet: true
                    text: "A−"; Accessible.name: "减小字号"; visible: viewer.ready
                    enabled: viewer.textSize > 12; onClicked: viewer.zoom(-2)
                }
                GlowButton {
                    objectName: "viewerZoomReset"; compact: true; quiet: true; visible: viewer.ready
                    text: Math.round(viewer.textSize * 100 / 16) + "%"
                    Accessible.name: "还原字号"; onClicked: viewer.zoom(0)
                }
                GlowButton {
                    objectName: "viewerLarger"; compact: true; quiet: true
                    text: "A+"; Accessible.name: "增大字号"; visible: viewer.ready
                    enabled: viewer.textSize < 32; onClicked: viewer.zoom(2)
                }
            }
        }
        DropArea {
            anchors.fill: parent
            z: 10
            enabled: !picker.visible && !marksDialog.visible && !collectionHost.item?.visible && !viewer.textCompareVisible
            onEntered: event => { event.accepted = event.hasUrls }
            onDropped: event => {
                if (viewer.receive(event.urls)) event.accept(Qt.CopyAction)
                else event.accepted = false
            }
            Rectangle {
                visible: parent.containsDrag
                anchors.fill: parent
                color: Theme.drop
                border.color: Theme.emphasis
                radius: Theme.radius
                Label { anchors.centerIn: parent; text: "松开以添加到查看会话"; color: Theme.emphasis; font.pixelSize: 18 }
            }
        }
    }
}
