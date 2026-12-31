pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs
import QtCore as Core
import QtQuick.Window
import "PdfReaderNavigation.js" as ReaderNavigation
import "PdfPageSelection.js" as PageSelection
import "PdfDraftSnapshot.js" as DraftSnapshot

SurfaceDialog {
    id: pane
    required property var controller
    helpProvider: controller
    helpId: "page.reader"
    required property string outputDirectory
    signal outputDirectorySelected(string directory)
    property bool returnsToViewer: false
    property string sourcePath: ""
    property string ocrTaskId: ""
    onSourcePathChanged: ocrTaskId = ""
    property string signature: ""
    property string message: ""
    property var sizes: []
    property var outline: []
    property var bookmarks: []
    property var annotations: []
    property var images: ({})
    property var originalAnnotations: ({})
    property var originalEdits: []
    property var originalNote: null
    property var matches: []
    property int hit: -1
    property int currentPage: 0
    property int pageZoomIndex: 0
    readonly property var pageZoomFactors: [1, .5, .75, 1, 1.25, 1.5, 2]
    readonly property int fitPageZoomIndex: pageZoomFactors.length
    // The preview worker removes PNGs on eviction. Keep one decoded image
    // independent of the live page map, never a second render request.
    property int pinnedPage: -1
    property int referenceSlot: 0
    property string referenceError: ""
    readonly property bool canSwapReference: canPin && validPage(pinnedPage) && pinnedImage.imageReady
    property real referenceZoom: 1
    onPinnedPageChanged: resetReferenceView()
    readonly property bool pinFits: width >= 1000
    readonly property bool canPin: jumpEnabled && pinFits && validPage(currentPage)
                                   && currentPage !== pinnedPage && !!images[currentPage]
    property var jumpPast: []
    property var jumpFuture: []
    readonly property int backIndex: jumpIndex(jumpPast)
    readonly property int forwardIndex: jumpIndex(jumpFuture)
    readonly property bool jumpEnabled: visible && shownDocument && !resetting && (!busy || action === "pages")
                                        && !fileDialog.visible && !folderDialog.visible && !discardDialog.visible
                                        && !noteDialog.visible && !bookmarkDialog.visible && !originalNoteDialog.visible && !exportReview.visible && !readingNotesDialog.visible && !searchScopeDialog.visible && !matchExportDialog.visible && !pageSubsetDialog.visible && !pageJump.visible && !ocrPrompt.visible && !draftSettings.visible
                                        && !zoom.popup.visible && !sideMode.popup.visible
                                        && !modeSelector.popup.visible && !markColor.popup.visible
    // The request owns its action and page indices together; a late reply
    // must not clear or reuse the state of the current request.
    property var pendingRequest: null
    property double readerRequestSequence: 0
    property bool currentPageOnly: false
    property string renderError: ""
    property int selectedNote: -1
    property int selectedBookmark: -1
    property bool annotationsCurrentOnly: false
    property bool bookmarksCurrentOnly: false
    property string annotationQuery: ""
    property string bookmarkQuery: ""
    property var lastRemovedItem: null
    property int organizerRevision: 0
    onAnnotationsChanged: organizerRevision += 1
    onBookmarksChanged: organizerRevision += 1
    onOutlineChanged: organizerRevision += 1
    onAnnotationQueryChanged: organizerRevision += 1
    onBookmarkQueryChanged: organizerRevision += 1
    onAnnotationsCurrentOnlyChanged: organizerRevision += 1
    onBookmarksCurrentOnlyChanged: organizerRevision += 1
    readonly property var annotationRows: organizerRows(annotations, annotationsCurrentOnly,
        annotationsCurrentOnly ? currentPage : -1, organizerRevision, annotationQuery, false)
    readonly property var bookmarkRows: outline.map(item => ({sourceIndex: -1, item: item, revision: organizerRevision}))
        .concat(organizerRows(bookmarks, bookmarksCurrentOnly, bookmarksCurrentOnly ? currentPage : -1,
                             organizerRevision, bookmarkQuery, true))
    readonly property var selectedAnnotationItem: userItemAt(false, selectedNote)
    readonly property var selectedBookmarkItem: userItemAt(true, selectedBookmark)
    readonly property var bookmarkReview: ReaderNavigation.reviewQueue(bookmarkRows, sizes.length)
    readonly property var annotationReview: ReaderNavigation.reviewQueue(annotationRows, sizes.length)
    readonly property string reviewKind: sideMode.currentIndex === 0 ? "bookmarks"
                                         : sideMode.currentIndex === 1 ? "annotations" : ""
    readonly property var reviewPages: reviewKind ? reviewFor(reviewKind).pages : []
    property bool dirty: false
    readonly property int draftHistoryLimit: 30
    property var draftUndo: []
    property var draftRedo: []
    property var savedDraft: ({annotations: [], bookmarks: [], originalEdits: []})
    property bool resetting: false
    property bool searchLimited: false
    property string submittedSearch: ""
    property bool submittedMatchCase: false
    property bool searchComplete: false
    property int searchScopeStart: -1
    property int searchScopeEnd: -1
    property bool searchWholeWord: false
    property int submittedScopeStart: -1
    property int submittedScopeEnd: -1
    property bool submittedWholeWord: false
    readonly property int effectiveScopeStart: searchScopeStart < 0 ? 0 : searchScopeStart
    readonly property int effectiveScopeEnd: searchScopeEnd < 0 ? sizes.length - 1 : searchScopeEnd
    property string pageText: ""
    property int textPage: -1
    property int requestedTextPage: -1
    property bool textTruncated: false
    property int failedTextPage: -1
    property string textError: ""
    readonly property var ocrTool: (controller.tools || []).find(tool => tool.id === "pdf.ocr")
    readonly property bool canOfferOcr: shownDocument && textPage === currentPage && !pageText.trim()
    readonly property bool shownPageText: textPage === currentPage && !!pageText.trim()
    readonly property string action: pendingRequest ? pendingRequest.operation : ""
    property var pendingNote: null
    property string switchingTo: ""
    // -1 means ordinary open; an explicit page (even page zero) wins.
    property int requestedPage: -1
    // Dialog lives with the window. Retain only identity and page in RAM.
    property var readingPositions: []
    property string exportDirectory: ""
    property var recoveryOffer: null
    readonly property string draftIdentity: sourcePath ? Qt.md5(sourcePath) : ""
    onDirtyChanged: { scheduleDraftWrite() }

    Core.Settings {
        id: recoveryStore
        objectName: "pdfRecoveryStore"
        category: "PdfReaderDraft"
        property bool recoveryEnabled: false
        property string snapshot: ""
    }

    Connections {
        target: pane
        function onAnnotationsChanged() { pane.scheduleDraftWrite() }
        function onBookmarksChanged() { pane.scheduleDraftWrite() }
        function onOriginalEditsChanged() { pane.scheduleDraftWrite() }
    }

    Timer { id: draftWriter; interval: 320; repeat: false; onTriggered: pane.persistDraft() }

    property bool exportNotesCurrentPage: false
    property bool includeNotesSourceName: false
    property int exportNotesPage: 0
    readonly property bool canExportReadingNotes: shownDocument && !busy && !controller.inspecting
                                                   && (annotations.length > 0 || bookmarks.length > 0)
    readonly property var notesToExport: selectReadingNotes(exportNotesCurrentPage, exportNotesPage)
    property var exportReport: null
    readonly property bool editingLocked: action === "export" || action === "preflight" || action === "export-notes" || action === "export-match-pages" || action === "export-review-bundle"
    readonly property var matchedSearchPages: searchIsCurrent ? planSearchBookmarks(matches, [], sizes.length, searchLimited).pages : []
    readonly property string matchedPageRanges: formatPageRanges(matchedSearchPages)
    readonly property bool canCollectMatchPages: jumpEnabled && !controller.inspecting && matchedSearchPages.length > 0
    property var matchExportPages: []
    property string matchExportSignature: ""
    property string pageExportSignature: ""
    property int pageExportRevision: -1
    readonly property var bookmarkedExportPages: [...new Set(bookmarks.map(item => item.page))].sort((a, b) => a - b)
    property bool matchExportLimited: false
    readonly property bool canExportPdf: shownDocument && !busy && !controller.inspecting
                                         && (annotations.length > 0 || bookmarks.length > 0 || originalEdits.length > 0)
    readonly property bool shownDocument: sizes.length > 0
    readonly property bool busy: action !== ""
    readonly property string normalizedSearch: searchTerm.text.trim()
    readonly property bool searchIsCurrent: searchComplete && normalizedSearch === submittedSearch
                                            && matchCase.checked === submittedMatchCase && searchWholeWord === submittedWholeWord
                                            && effectiveScopeStart === submittedScopeStart && effectiveScopeEnd === submittedScopeEnd
    readonly property bool canSearch: jumpEnabled && !controller.inspecting && !!normalizedSearch
    readonly property bool canStepSearch: jumpEnabled && searchIsCurrent && matches.length > 0
    readonly property var currentMatch: searchIsCurrent && hit >= 0 && hit < matches.length ? matches[hit] : null
    readonly property var searchBookmarkPreview: searchIsCurrent && matches.length
        ? planSearchBookmarks(matches, bookmarks, sizes.length, searchLimited) : null
    readonly property bool canAddSearchBookmarks: jumpEnabled && !editingLocked && !!searchBookmarkPreview
        && searchBookmarkPreview.pages.length > 0 && !searchBookmarkPreview.overflow
    readonly property var modes: ["read", "highlight", "underline", "strike", "box", "note"]
    readonly property var colorIds: ["yellow", "green", "blue", "pink"]
    readonly property var inks: ["#ffc857", "#5bd6a3", "#66acff", "#ff87a7"]
    readonly property color pageBackground: Theme.artboard

    title: "PDF 阅读与批注"
    anchors.centerIn: Overlay.overlay
    width: Math.min(parent.width - 24, 1280)
    height: Math.min(parent.height - 24, 850)
    modal: true
    closePolicy: Popup.NoAutoClose

    function request(operation, params) {
        if (controller.inspecting || pendingRequest)
            return
        readerRequestSequence += 1
        const id = String(readerRequestSequence)
        const options = Object.assign({}, params || {}, {
            action: operation, path: sourcePath, signature: signature, requestId: id
        })
        pendingRequest = {id: id, operation: operation,
                          pages: operation === "pages" ? options.pages.slice() : []}
        controller.previewPdfReader(options)
    }

    function takeReaderReply(operation, id) {
        const submitted = pendingRequest
        if (!visible || !submitted || submitted.id !== id || submitted.operation !== operation)
            return null
        pendingRequest = null
        return submitted
    }

    function resetDocument() {
        resetting = true
        pendingRequest = null
        recoveryOffer = null
        message = ""
        sourcePath = ""
        signature = ""
        sizes = []
        outline = []
        bookmarks = []
        annotations = []
        pinnedPage = -1
        clearReferenceImages()
        referenceError = ""
        images = {}
        originalAnnotations = {}
        originalEdits = []
        originalNote = null
        matches = []
        searchLimited = false
        submittedSearch = ""
        submittedMatchCase = false
        searchComplete = false
        matchExportPages = []
        matchExportSignature = ""
        pageExportSignature = ""
        pageExportRevision = -1
        matchExportLimited = false
        searchScopeStart = -1
        searchScopeEnd = -1
        searchWholeWord = false
        submittedScopeStart = -1
        submittedScopeEnd = -1
        submittedWholeWord = false
        hit = -1
        jumpPast = []
        jumpFuture = []
        currentPage = 0
        currentPageOnly = false
        renderError = ""
        selectedNote = -1
        selectedBookmark = -1
        annotationsCurrentOnly = false
        bookmarksCurrentOnly = false
        annotationQuery = ""
        bookmarkQuery = ""
        lastRemovedItem = null
        draftUndo = []
        draftRedo = []
        savedDraft = {annotations: annotations, bookmarks: bookmarks, originalEdits: originalEdits}
        dirty = false
        pendingNote = null
        pageText = ""
        textPage = -1
        requestedTextPage = -1
        textTruncated = false
        failedTextPage = -1
        textError = ""
        exportReport = null
        switchingTo = ""
        requestedPage = -1
        searchTerm.text = ""
        modeSelector.currentIndex = 0
        sideMode.currentIndex = 0
        pageZoomIndex = 0
        resetting = false
    }

    function scheduleDraftWrite() {
        if (!resetting && recoveryStore.recoveryEnabled && shownDocument)
            draftWriter.restart()
    }

    function clearRecoverySnapshot(matchingOnly) {
        draftWriter.stop()
        const entry = DraftSnapshot.envelope(recoveryStore.snapshot)
        if (!matchingOnly || (entry && entry.identity === draftIdentity && entry.signature === signature)) {
            recoveryStore.snapshot = ""
            if (typeof recoveryStore.sync === "function")
                recoveryStore.sync()
        }
        recoveryOffer = null
    }

    function persistDraft() {
        if (!recoveryStore.recoveryEnabled || resetting || !shownDocument || recoveryOffer)
            return
        if (!dirty) {
            clearRecoverySnapshot(true)
            return
        }
        const state = {annotations: annotations, bookmarks: bookmarks, originalEdits: originalEdits}
        const value = DraftSnapshot.write(draftIdentity, signature, state, sizes.length)
        if (!value)
            clearRecoverySnapshot(true)
        else {
            recoveryStore.snapshot = value
            if (typeof recoveryStore.sync === "function")
                recoveryStore.sync()
        }
    }

    function offerRecovery() {
        recoveryOffer = recoveryStore.recoveryEnabled && !dirty
            ? DraftSnapshot.read(recoveryStore.snapshot, draftIdentity, signature, sizes.length)
            : null
    }

    function recoverDraftNow() {
        if (busy || controller.inspecting || dirty || !recoveryOffer)
            return
        const state = DraftSnapshot.read(recoveryStore.snapshot, draftIdentity, signature, sizes.length)
        recoveryOffer = null
        if (state) {
            installRestoredDraft(state.annotations, state.bookmarks, state.originalEdits)
            message = "已恢复本机草稿，原 PDF 未改动。"
        }
    }

    function openDocument(path) {
        beginDocument(path, -1)
    }

    function openDocumentAt(path, page) {
        beginDocument(path, Number.isInteger(page) && page >= 0 ? page : 0)
    }

    function rememberReadingPosition() {
        const positions = ReaderNavigation.rememberPosition(readingPositions, sourcePath, signature,
                                                            currentPage, sizes.length)
        if (positions !== readingPositions)
            readingPositions = positions
    }

    function readingStartPage(page) {
        const start = ReaderNavigation.startPosition(readingPositions, sourcePath, signature, page, sizes.length)
        if (start.positions !== readingPositions)
            readingPositions = start.positions
        return start.page
    }

    function beginDocument(path, page) {
        if (!path || controller.inspecting)
            return
        if (dirty && shownDocument) {
            switchingTo = path
            requestedPage = page
            discardDialog.open()
            return
        }
        rememberReadingPosition()
        resetDocument()
        requestedPage = page
        sourcePath = path
        const saved = readingPositions.find(entry => entry.path === path)
        const hint = page >= 0 ? page : (saved ? saved.page : 0)
        request("open", {initial_page: Math.min(hint, 1499)})
    }

    function clearReferenceImages() {
        for (let i = 0; i < referenceImages.count; ++i)
            referenceImages.itemAt(i).source = ""
    }

    function setReference(index) {
        if (index !== -1 && (!canPin || index !== currentPage))
            return false
        if (index !== -1) {
            // Decode into the inactive slot first. The old slot can be the
            // only surviving copy of an evicted reference; never reload it
            // or discard it just to discover that this decode failed.
            const next = 1 - referenceSlot
            const candidate = referenceImages.itemAt(next)
            candidate.source = images[index]
            if (candidate.status !== Image.Ready) {
                candidate.source = ""
                referenceError = pinnedPage >= 0 ? "当前页预览不可用，原参考页未更换。" : "当前页预览不可用，未固定。"
                return false
            }
            const previousSlot = referenceSlot
            referenceSlot = next
            referenceImages.itemAt(previousSlot).source = ""
        }
        const page = currentPage
        const previous = pinnedPage
        resetting = true
        pinnedPage = index
        if (index < 0)
            clearReferenceImages()
        referenceError = ""
        // A width change alters the height of every sheet. Anchor the active
        // page without recording a jump or clearing the page failure state.
        if (pinFits && (previous < 0) !== (index < 0)) {
            pages.cancelFlick()
            pages.forceLayout()
            pages.positionViewAtIndex(page, ListView.Beginning)
            pageFetch.restart()
        }
        resetting = false
        return true
    }

    function swapReference() {
        if (!canSwapReference)
            return
        const target = pinnedPage
        if (setReference(currentPage)) {
            pages.cancelFlick()
            jumpToPage(target)
        }
    }

    function resetReferenceView() {
        referenceViewport.cancelFlick()
        referenceZoom = 1
        referenceViewport.contentX = 0
        referenceViewport.contentY = 0
    }

    function zoomReference(scale) {
        if (!pinFits || pinnedPage < 0 || !pinnedImage.imageReady
                || (scale !== 1 && scale !== 1.5 && scale !== 2) || scale === referenceZoom)
            return
        const view = referenceViewport
        view.cancelFlick()
        // Keep the image point under the middle of the pane in view across
        // fit and zoom; clamp at the edges rather than revealing blank space.
        const centerX = (view.contentX + view.width / 2 - pinnedImage.x) / Math.max(1, pinnedImage.width)
        const centerY = (view.contentY + view.height / 2 - pinnedImage.y) / Math.max(1, pinnedImage.height)
        referenceZoom = scale
        view.contentX = Math.max(0, Math.min(view.contentWidth - view.width,
                                pinnedImage.x + centerX * pinnedImage.width - view.width / 2))
        view.contentY = Math.max(0, Math.min(view.contentHeight - view.height,
                                pinnedImage.y + centerY * pinnedImage.height - view.height / 2))
    }

    function leave() {
        if (busy && action !== "pages" && action !== "page-labels")
            return
        if (dirty) {
            switchingTo = ""
            requestedPage = -1
            discardDialog.open()
        } else {
            close()
        }
    }

    function validPage(index) {
        return ReaderNavigation.validPage(index, sizes.length)
    }

    function jumpIndex(stack) {
        return ReaderNavigation.findJump(stack, currentPage, sizes.length)
    }

    function applyReaderJump(state) {
        if (!state)
            return
        if (state.past !== jumpPast)
            jumpPast = state.past
        if (state.future !== jumpFuture)
            jumpFuture = state.future
        goToPage(state.page)
    }

    function jumpToPage(index) {
        applyReaderJump(ReaderNavigation.recordJump(jumpPast, jumpFuture, currentPage, index, sizes.length))
    }

    function visitJump(backward) {
        if (jumpEnabled)
            applyReaderJump(ReaderNavigation.travel(jumpPast, jumpFuture, currentPage, sizes.length, backward))
    }

    function fittedPageWidth(aspect, viewWidth, viewHeight) {
        if (!Number.isFinite(aspect) || aspect <= 0)
            return 0
        // The page number and its bottom gap take the final 26 pixels.
        return Math.min(Math.max(1, viewWidth - 18), Math.max(2, viewHeight - 26) * aspect)
    }

    function setPageZoom(index) {
        if (!Number.isInteger(index) || index < 0 || index > fitPageZoomIndex || index === pageZoomIndex)
            return
        if (!shownDocument) {
            pageZoomIndex = index
            return
        }
        // Change delegate geometry under the same guard as an explicit jump,
        // but do not add history or pick a different page while it relayouts.
        const page = currentPage
        resetting = true
        pages.cancelFlick()
        pageZoomIndex = index
        pages.forceLayout()
        if (index === fitPageZoomIndex)
            pages.contentX = 0
        pages.positionViewAtIndex(page, ListView.Beginning)
        resetting = false
        pageFetch.restart()
    }

    function handleReadingKey(key, modifiers, viewportOwnsFocus) {
        if (!viewportOwnsFocus || !jumpEnabled || !validPage(currentPage))
            return false
        if (modifiers === Qt.ShiftModifier && (key === Qt.Key_PageUp || key === Qt.Key_PageDown))
            return stepReview(key === Qt.Key_PageUp)
        if (modifiers !== Qt.NoModifier)
            return false
        if (key === Qt.Key_Home)
            jumpToPage(0)
        else if (key === Qt.Key_End)
            jumpToPage(sizes.length - 1)
        else if (key === Qt.Key_PageUp)
            goToPage(Math.max(0, currentPage - 1))
        else if (key === Qt.Key_PageDown)
            goToPage(Math.min(sizes.length - 1, currentPage + 1))
        else
            return false
        return true
    }

    function goToPage(index) {
        if (index < 0 || index >= sizes.length)
            return
        const uncachedJump = index !== currentPage && !images[index]
        resetting = true
        currentPage = index
        pages.positionViewAtIndex(index, ListView.Beginning)
        resetting = false
        pageFetch.restart()
        // Deliberate navigation to an uncached page need not wait behind
        // scrolling debounce. Cached and same-page actions keep existing timing.
        if (uncachedJump)
            Qt.callLater(pane.fetchVisible)
    }

    function updatePage() {
        if (resetting || !shownDocument)
            return
        const index = pages.indexAt(pages.contentX + pages.width / 2, pages.contentY + pages.height / 2)
        if (index >= 0)
            currentPage = index
        pageFetch.restart()
    }

    onCurrentPageChanged: {
        currentPageOnly = false
        renderError = ""
        if (annotationsCurrentOnly || bookmarksCurrentOnly)
            organizerRevision += 1
    }

    function retryPage() {
        if (!renderError || controller.inspecting)
            return
        renderError = ""
        fetchVisible()
    }

    function handleRenderFailure(indices, error) {
        if (indices.length === 1 && indices[0] === currentPage) {
            currentPageOnly = true
            renderError = error
            return
        }
        currentPageOnly = !!images[currentPage] || indices.includes(currentPage)
        if (!images[currentPage])
            Qt.callLater(pane.fetchVisible)
    }

    function fetchVisible() {
        // A background render started during document selection can make
        // beginDocument() ignore the user's accept/discard action.
        if (!visible || !shownDocument || controller.inspecting || renderError ||
            fileDialog.visible || discardDialog.visible || exportReview.visible || readingNotesDialog.visible || searchScopeDialog.visible || matchExportDialog.visible || pageSubsetDialog.visible || pageJump.visible || ocrPrompt.visible || draftSettings.visible)
            return
        if (currentPageOnly || !Object.keys(images).length) {
            if (!images[currentPage])
                request("pages", {pages: [currentPage]})
            return
        }
        const candidates = [currentPage]
        const x = pages.contentX + pages.width / 2
        const first = pages.indexAt(x, pages.contentY + 1)
        const last = pages.indexAt(x, pages.contentY + pages.height - 1)
        candidates.push(first, last, currentPage + 1, currentPage - 1, currentPage + 2)
        const missing = [...new Set(candidates)].filter(i => i >= 0 && i < sizes.length && !images[i]).slice(0, 4)
        if (missing.length)
            request("pages", {pages: missing})
    }

    function moveHit(index) {
        if (!matches.length)
            return
        hit = (index + matches.length) % matches.length
        jumpToPage(matches[hit].page)
    }

    function searchDocument() {
        if (!canSearch)
            return
        message = ""
        hit = -1
        matches = []
        searchLimited = false
        searchComplete = false
        submittedSearch = normalizedSearch
        submittedMatchCase = matchCase.checked
        submittedWholeWord = searchWholeWord
        submittedScopeStart = effectiveScopeStart
        submittedScopeEnd = effectiveScopeEnd
        request("search", {query: submittedSearch, match_case: submittedMatchCase,
                           start_page: submittedScopeStart, end_page: submittedScopeEnd,
                           whole_word: submittedWholeWord})
    }

    function scopeLabel() {
        if (searchScopeStart < 0)
            return "搜索全文"
        const first = searchScopeStart + 1
        const last = searchScopeEnd + 1
        return first === last ? "第 " + first + " 页" : "第 " + first + "–" + last + " 页"
    }

    function selectSearchScope(start, end, wholeWord) {
        if (!shownDocument || !searchScopeDialog.visible)
            return false
        const allPages = start === -1 && end === -1
        if (!allPages && (!validPage(start) || !validPage(end) || start > end))
            return false
        searchScopeStart = start
        searchScopeEnd = end
        searchWholeWord = wholeWord
        return true
    }

    function finishSearch(result) {
        matches = result.matches
        searchLimited = result.limited
        searchComplete = true
        // The field remains editable during search. Late results should
        // never jump to a different query or show a stale highlight.
        if (!searchIsCurrent)
            return
        sideMode.currentIndex = 2
        if (matches.length)
            moveHit(0)
    }

    function stepSearch(backward) {
        if (!canStepSearch)
            return
        sideMode.currentIndex = 2
        moveHit(hit < 0 ? (backward ? matches.length - 1 : 0) : hit + (backward ? -1 : 1))
    }

    function handleSearchKey(key, modifiers, composing) {
        if (composing || (key !== Qt.Key_Return && key !== Qt.Key_Enter))
            return false
        const flags = modifiers & ~Qt.KeypadModifier
        if (flags !== Qt.NoModifier && flags !== Qt.ShiftModifier)
            return false
        if (searchIsCurrent)
            stepSearch(flags === Qt.ShiftModifier)
        else
            searchDocument()
        return true
    }

    function searchStatusText(accessible) {
        if (action === "search")
            return "正在搜索 PDF"
        if (!normalizedSearch)
            return ""
        if (!searchIsCurrent)
            return searchComplete ? "按 Enter 更新搜索结果" : ""
        const count = matches.length
        if (!count)
            return accessible ? "没有找到匹配。搜索使用 PDF 已有的文字层。" : "没有匹配"
        if (!currentMatch)
            return (searchLimited ? "已列出前 " : "找到 ") + count + " 项"
        const page = currentMatch.page + 1
        if (accessible)
            return "当前匹配第 " + (hit + 1) + " 项，在第 " + page + " 页；"
                   + (searchLimited ? "只列出前 " : "共 ") + count + " 项"
        return (hit + 1) + "/" + count + (searchLimited ? "+" : "") + " · 第 " + page + " 页"
    }

    function readPageText() {
        if (!shownDocument || busy || controller.inspecting || !validPage(currentPage))
            return
        message = ""
        textPage = -1
        requestedTextPage = currentPage
        pageText = ""
        textTruncated = false
        failedTextPage = -1
        textError = ""
        request("text", {page: requestedTextPage})
    }

    function copyPageQuote() {
        if (!shownPageText || busy)
            return
        const selected = pageTextView.selectedText
        const excerpt = selected || pageText
        const file = sourcePath.split(/[/\\]/).pop().replace(/[\u0000-\u001f\u007f]/g, " ")
        const suffix = "来源：" + file + "，第 " + (textPage + 1) + " 页"
        const truncated = !selected && textTruncated ? "\n（本页文字过长，摘录仅含前 50,000 字符）" : ""
        message = controller.copyText(excerpt + "\n\n" + suffix + truncated)
                  || (selected ? "已复制选中文字和页码" : "已复制本页摘录和页码")
    }

    function snapshotDraft() {
        return {annotations: annotations, bookmarks: bookmarks, originalEdits: originalEdits, removed: lastRemovedItem}
    }

    function equalDraftItems(left, right) {
        if (left === right)
            return true
        if (left.length !== right.length)
            return false
        return left.every((item, index) => item === right[index] || JSON.stringify(item) === JSON.stringify(right[index]))
    }

    function equalDraftContent(left, right) {
        return equalDraftItems(left.annotations, right.annotations)
            && equalDraftItems(left.bookmarks, right.bookmarks)
            && equalDraftItems(left.originalEdits, right.originalEdits)
    }

    function writeDraft(snapshot) {
        if (annotations !== snapshot.annotations)
            annotations = snapshot.annotations
        if (bookmarks !== snapshot.bookmarks)
            bookmarks = snapshot.bookmarks
        if (originalEdits !== snapshot.originalEdits)
            originalEdits = snapshot.originalEdits
        lastRemovedItem = snapshot.removed
        dirty = !equalDraftContent(savedDraft, snapshot)
    }

    function insertDraftHistory(stack, snapshot) {
        return stack.slice(1 - draftHistoryLimit).concat([snapshot])
    }

    function commitDraft(change) {
        if (editingLocked)
            return false
        const before = snapshotDraft()
        const after = {
            annotations: change.annotations ?? before.annotations,
            bookmarks: change.bookmarks ?? before.bookmarks,
            originalEdits: change.originalEdits ?? before.originalEdits,
            removed: change.removed === undefined ? before.removed : change.removed
        }
        if (equalDraftContent(before, after))
            return false
        draftUndo = insertDraftHistory(draftUndo, before)
        draftRedo = []
        writeDraft(after)
        return true
    }

    function moveDraftHistory(backward) {
        if (!jumpEnabled || editingLocked)
            return false
        const stack = backward ? draftUndo : draftRedo
        if (!stack.length)
            return false
        const current = snapshotDraft()
        if (backward) {
            draftUndo = stack.slice(0, -1)
            draftRedo = insertDraftHistory(draftRedo, current)
        } else {
            draftRedo = stack.slice(0, -1)
            draftUndo = insertDraftHistory(draftUndo, current)
        }
        writeDraft(stack[stack.length - 1])
        selectedNote = -1
        selectedBookmark = -1
        pendingNote = null
        message = backward ? "已撤销一次草稿编辑" : "已重做一次草稿编辑"
        return true
    }

    function undoDraft() { return moveDraftHistory(true) }
    function redoDraft() { return moveDraftHistory(false) }

    // Install only a caller-validated draft for the active PDF revision.
    // Recovery starts its own timeline; it cannot revive an old remove action.
    function installRestoredDraft(restoredAnnotations, restoredBookmarks, restoredOriginalEdits) {
        if (!shownDocument || editingLocked)
            return false
        draftUndo = []
        draftRedo = []
        selectedNote = -1
        selectedBookmark = -1
        pendingNote = null
        writeDraft({annotations: restoredAnnotations, bookmarks: restoredBookmarks,
                    originalEdits: restoredOriginalEdits, removed: null})
        return true
    }

    function saveDraftCheckpoint() {
        lastRemovedItem = null
        savedDraft = snapshotDraft()
        draftUndo = []
        draftRedo = []
        dirty = false
    }

    function mark(index, rect) {
        if (annotations.length >= 400) {
            message = "当前副本最多可添加 400 条批注"
            return
        }
        const kind = modes[modeSelector.currentIndex]
        if (kind === "read")
            return
        const entry = {page: index, rect: rect, kind: kind, color: colorIds[markColor.currentIndex],
                       ink: inks[markColor.currentIndex], text: ""}
        if (kind === "note") {
            pendingNote = entry
            noteEdit.text = ""
            noteDialog.open()
        } else {
            if (commitDraft({annotations: annotations.concat([entry])}))
                selectedNote = annotations.length - 1
        }
    }

    function planSearchBookmarks(hits, personalBookmarks, count, limited) {
        const existing = new Set(personalBookmarks.map(bookmark => bookmark.page))
        const unique = new Set()
        for (const hit of hits) {
            const page = hit && hit.page
            if (Number.isInteger(page) && page >= 0 && page < count)
                unique.add(page)
        }
        const pages = Array.from(unique).filter(page => !existing.has(page)).sort((a, b) => a - b)
        const remaining = Math.max(0, 200 - personalBookmarks.length)
        return {pages: pages, skipped: unique.size - pages.length, remaining: remaining,
                overflow: pages.length > remaining, limited: !!limited}
    }

    function searchBookmarkStatusText(plan) {
        if (!plan)
            return ""
        let text
        if (plan.overflow)
            text = "需新增 " + plan.pages.length + " 页，剩余 " + plan.remaining + " 个书签名额；不会部分添加。"
        else if (!plan.pages.length)
            text = plan.skipped ? "这些命中页已有本次书签。" : "没有可加入书签的命中页。"
        else
            text = "可新增 " + plan.pages.length + " 页" + (plan.skipped ? "，跳过已有的 " + plan.skipped + " 页。" : "。")
        return text + (plan.limited ? "仅根据已列出的搜索结果。" : "")
    }

    function addSearchBookmarks() {
        if (!jumpEnabled || editingLocked || !searchIsCurrent)
            return false
        const plan = planSearchBookmarks(matches, bookmarks, sizes.length, searchLimited)
        if (!plan.pages.length || plan.overflow) {
            message = searchBookmarkStatusText(plan)
            return false
        }
        // Append draft bookmarks; never edit the source outline or copy the
        // search term into new bookmark titles.
        const additions = plan.pages.map(page => ({page: page, title: "搜索命中 · 第 " + (page + 1) + " 页"}))
        if (!commitDraft({bookmarks: bookmarks.concat(additions)}))
            return false
        message = "已将 " + plan.pages.length + " 个命中页加入本次书签。"
                  + (plan.skipped ? "跳过已有的 " + plan.skipped + " 页。" : "")
                  + (plan.limited ? "仅使用已列出的搜索结果。" : "")
        return true
    }

    function formatPageRanges(pages) {
        return PageSelection.format(pages)
    }

    function copyMatchSnippet() {
        const match = currentMatch
        if (!jumpEnabled || !match || !match.snippet || !validPage(match.page))
            return
        message = controller.copyText(match.snippet + "\n\n第 " + (match.page + 1) + " 页")
                  || "已复制当前命中的上下文和页码"
    }

    function beginPageSubset(kind) {
        if (!jumpEnabled || busy || controller.inspecting)
            return
        pageExportSignature = signature
        pageExportRevision = organizerRevision
        pageSubsetDialog.initialReviewKind = kind || ""
        pageSubsetDialog.open()
    }

    function savePageSubset(selectedPages, bundle, kind) {
        if (!shownDocument || busy || controller.inspecting || !pageExportSignature ||
                signature !== pageExportSignature || !selectedPages.length)
            return
        const parsed = PageSelection.parse(PageSelection.format(selectedPages), sizes.length, 250)
        if (parsed.error || !parsed.pages.length)
            return
        const queue = reviewFor(kind)
        if (kind && (!queue || pageExportRevision !== organizerRevision ||
                     queue.pages.length !== parsed.pages.length ||
                     !queue.pages.every((page, i) => page === parsed.pages[i]))) {
            message = "复习范围已变化，请重新确认选页。"
            return
        }
        pageExportSignature = ""
        exportDirectory = outputDirectory
        message = ""
        if (bundle) {
            // Page membership alone must not include hidden notes on a shared page.
            const notes = queue ? {annotations: [], bookmarks: []} : {annotations: annotations, bookmarks: bookmarks}
            if (queue)
                notes[kind] = queue.items
            request("export-review-bundle", Object.assign({pages: parsed.pages}, notes))
        } else {
            request("export-match-pages", {pages: parsed.pages})
        }
    }

    function copyMatchPageRanges() {
        if (!canCollectMatchPages)
            return
        message = controller.copyText(matchedPageRanges)
                  || (searchLimited ? "已复制已列出的命中页码；搜索结果有截断。" : "已复制命中页码")
    }

    function reviewMatchPageExport() {
        if (!canCollectMatchPages)
            return
        matchExportPages = matchedSearchPages.slice()
        matchExportSignature = signature
        matchExportLimited = searchLimited
        matchExportDialog.open()
    }

    function exportMatchedPages() {
        const sameSearch = searchIsCurrent && signature === matchExportSignature
                         && matchedSearchPages.length === matchExportPages.length
                         && matchExportPages.every((page, index) => page === matchedSearchPages[index])
        if (!sameSearch || !matchExportPages.length || busy || controller.inspecting) {
            message = "搜索结果已变化，请重新检查后导出。"
            return
        }
        exportDirectory = outputDirectory
        message = ""
        request("export-match-pages", {pages: matchExportPages.slice()})
    }

    function markSearchHit() {
        const match = currentMatch
        if (!match || !match.boxes.length || annotations.length + match.boxes.length > 400)
            return
        const ink = inks[markColor.currentIndex]
        const color = colorIds[markColor.currentIndex]
        const additions = match.boxes.map(box => ({
            page: match.page, rect: box, kind: "highlight", color: color, ink: ink, text: ""
        }))
        if (!commitDraft({annotations: annotations.concat(additions)}))
            return
        selectedNote = annotations.length - 1
        message = "已将本处匹配添加为高亮"
    }

    function finishNote() {
        if (editingLocked || !pendingNote || !noteEdit.text.trim())
            return
        const note = Object.assign({}, pendingNote, {text: noteEdit.text.trim()})
        const next = annotations.slice()
        if (noteDialog.editing) {
            if (annotations[selectedNote] !== pendingNote)
                return
            next[selectedNote] = note
        } else {
            if (next.length >= 400)
                return
            next.push(note)
        }
        if (commitDraft({annotations: next}) && !noteDialog.editing)
            selectedNote = annotations.length - 1
        pendingNote = null
    }

    function addBookmark() {
        const text = bookmarkName.text.trim()
        if (!text || bookmarks.length >= 200)
            return
        if (commitDraft({bookmarks: bookmarks.concat([{title: text, page: currentPage}])}))
            selectedBookmark = bookmarks.length - 1
    }

    function beginBookmarkRename() {
        if (!jumpEnabled || !selectedBookmarkItem)
            return
        bookmarkDialog.renameIndex = selectedBookmark
        bookmarkDialog.renameRevision = organizerRevision
        bookmarkDialog.open()
    }

    function finishBookmarkEditor() {
        const index = bookmarkDialog.renameIndex
        const revision = bookmarkDialog.renameRevision
        bookmarkDialog.renameIndex = -1
        if (index < 0) {
            addBookmark()
            return
        }
        const title = bookmarkName.text.trim()
        const item = userItemAt(true, index)
        if (editingLocked || revision !== organizerRevision || !item || !title || title === item.title)
            return
        const next = bookmarks.slice()
        next[index] = {title: title, page: item.page}
        if (commitDraft({bookmarks: next}))
            message = "已重命名本次书签"
    }

    function organizerRows(collection, onlyCurrent, page, revision, query, isBookmark) {
        const rows = []
        const needle = (query || "").trim().toLowerCase()
        collection.forEach((item, index) => {
            if (organizerMatches(item, isBookmark, onlyCurrent, page, needle))
                rows.push({sourceIndex: index, item: item, revision: revision})
        })
        return rows
    }

    function organizerMatches(item, isBookmark, onlyCurrent, page, needle) {
        if (onlyCurrent && item.page !== page)
            return false
        if (!needle)
            return true
        if (isBookmark)
            return (item.title || "").toLowerCase().includes(needle)
        return (item.text || "").toLowerCase().includes(needle)
               || annotationKindLabel(item.kind).includes(needle)
    }

    function organizerCountText(isBookmark) {
        const total = isBookmark ? bookmarks.length : annotations.length
        const displayed = isBookmark ? bookmarkRows.length - outline.length : annotationRows.length
        const kind = isBookmark ? "书签" : "批注"
        const query = (isBookmark ? bookmarkQuery : annotationQuery).trim()
        if (query && !displayed)
            return "未匹配本次" + kind + "（共 " + total + " 条）"
        return "本次" + kind + " " + displayed + " / " + total
    }

    function reviewFor(kind) {
        return kind === "bookmarks" ? bookmarkReview : kind === "annotations" ? annotationReview : null
    }

    function stepReview(backward) {
        if (!jumpEnabled || !reviewKind || !validPage(currentPage))
            return false
        const queue = reviewFor(reviewKind)
        const page = ReaderNavigation.reviewTarget(queue.pages, currentPage, backward)
        if (page < 0)
            return false
        const isBookmark = reviewKind === "bookmarks"
        const index = queue.rowByPage[page]
        const row = (isBookmark ? bookmarkRows : annotationRows)[index]
        if (!row || row.revision !== organizerRevision || row.item.page !== page || row.sourceIndex < 0)
            return false
        selectUserRow(isBookmark, row)
        const list = isBookmark ? bookmarkList : annotationList
        list.positionViewAtIndex(index, ListView.Contain)
        return true
    }

    function userItemAt(isBookmark, index) {
        const collection = isBookmark ? bookmarks : annotations
        if (!Number.isInteger(index) || index < 0 || index >= collection.length)
            return null
        const item = collection[index]
        const onlyCurrent = isBookmark ? bookmarksCurrentOnly : annotationsCurrentOnly
        const needle = ((isBookmark ? pane.bookmarkQuery : pane.annotationQuery) || "").trim().toLowerCase()
        return organizerMatches(item, isBookmark, onlyCurrent, currentPage, needle) ? item : null
    }

    function selectUserRow(isBookmark, row) {
        if (!jumpEnabled || !row || row.revision !== organizerRevision)
            return
        if (isBookmark && row.sourceIndex === -1) {
            selectedBookmark = -1
            jumpToPage(row.item.page)
            return
        }
        const item = userItemAt(isBookmark, row.sourceIndex)
        if (!item)
            return
        if (isBookmark)
            selectedBookmark = row.sourceIndex
        else
            selectedNote = row.sourceIndex
        jumpToPage(item.page)
    }

    function annotationKindLabel(kind) {
        const labels = {highlight: "高亮", underline: "下划线", strike: "删除线", box: "矩形框", note: "便签"}
        return labels[kind] || "批注"
    }

    function removeItem(isBookmark, index) {
        if (!jumpEnabled)
            return
        const item = userItemAt(isBookmark, index)
        if (!item)
            return
        const remaining = (isBookmark ? bookmarks : annotations).slice()
        remaining.splice(index, 1)
        const change = {removed: {isBookmark: isBookmark, index: index, item: item}}
        if (isBookmark)
            change.bookmarks = remaining
        else
            change.annotations = remaining
        if (!commitDraft(change))
            return
        if (isBookmark)
            selectedBookmark = -1
        else
            selectedNote = -1
        message = isBookmark ? "已移除本次书签，可恢复最近一次移除。" : "已移除本次批注，可恢复最近一次移除。"
    }

    function canRestoreItem(isBookmark) {
        return jumpEnabled && !!lastRemovedItem && lastRemovedItem.isBookmark === isBookmark
            && (isBookmark ? bookmarks.length < 200 : annotations.length < 400)
    }

    function restoreLastRemoval(isBookmark) {
        if (!canRestoreItem(isBookmark))
            return
        const removed = lastRemovedItem
        const collection = (isBookmark ? bookmarks : annotations).slice()
        const index = Math.min(removed.index, collection.length)
        collection.splice(index, 0, removed.item)
        const change = {removed: null}
        if (isBookmark)
            change.bookmarks = collection
        else
            change.annotations = collection
        if (!commitDraft(change))
            return
        if (isBookmark)
            selectedBookmark = index
        else
            selectedNote = index
        message = "已恢复第 " + (removed.item.page + 1) + " 页的" + (isBookmark ? "本次书签。" : "本次批注。")
    }

    function originalChange(page, index) {
        return originalEdits.find(item => item.page === page && item.index === index)
    }

    function showOriginal(page, item) {
        const change = originalChange(page, item.index)
        originalNote = Object.assign({page: page}, item)
        originalEdit.text = change?.operation === "text" ? change.text : item.text
        originalNoteDialog.open()
    }

    function changeOriginal(operation) {
        if (editingLocked || !originalNote)
            return
        const page = originalNote.page
        const index = originalNote.index
        const prior = originalChange(page, index)
        if ((prior && prior.operation === operation && (operation !== "text" || prior.text === originalEdit.text))
                || (!prior && operation === "text" && (originalNote.text || "") === originalEdit.text)) {
            originalNoteDialog.close()
            return
        }
        const pending = originalEdits.filter(item => item.page !== page || item.index !== index)
        if (operation) {
            if (pending.length >= 400) {
                message = "最多修改 400 条原有批注"
                return
            }
            pending.push({page: page, index: index, operation: operation, text: originalEdit.text})
        }
        commitDraft({originalEdits: pending})
        originalNoteDialog.close()
    }

    function selectReadingNotes(onlyCurrent, page) {
        if (!onlyCurrent)
            return {annotations: annotations, bookmarks: bookmarks}
        return {
            annotations: annotations.filter(item => item.page === page),
            bookmarks: bookmarks.filter(item => item.page === page)
        }
    }

    function openReadingNotesExport() {
        if (!canExportReadingNotes)
            return
        exportNotesPage = currentPage
        exportNotesCurrentPage = false
        includeNotesSourceName = false
        readingNotesDialog.open()
    }

    function saveReadingNotes() {
        if (!canExportReadingNotes || !(notesToExport.annotations.length || notesToExport.bookmarks.length))
            return
        exportDirectory = outputDirectory
        message = ""
        request("export-notes", Object.assign({}, notesToExport, {include_source_name: includeNotesSourceName}))
    }

    function exportChanges() {
        return {annotations: annotations, bookmarks: bookmarks, existing_edits: originalEdits}
    }

    function checkExport() {
        if (!canExportPdf || exportReview.visible)
            return
        message = ""
        exportReport = null
        request("preflight", exportChanges())
    }

    function exportPdf() {
        if (!canExportPdf || exportReview.visible)
            return
        exportDirectory = outputDirectory
        message = ""
        request("export", exportChanges())
    }

    onClosed: {
        pageJump.close()
        pageFetch.stop()
        rememberReadingPosition()
        resetDocument()
        controller.clearWorkbench("reader")
    }
    Timer { id: pageFetch; interval: 120; repeat: false; onTriggered: pane.fetchVisible() }
    Shortcut { sequence: "Alt+Left"; enabled: jumpBack.enabled; onActivated: pane.visitJump(true) }
    Shortcut { sequence: "Alt+Right"; enabled: jumpForward.enabled; onActivated: pane.visitJump(false) }
    Shortcut { sequence: "Ctrl+G"; enabled: locatePage.enabled; onActivated: pageJump.open() }
    Shortcut { sequence: "Ctrl+F"; enabled: pane.jumpEnabled; onActivated: searchTerm.forceActiveFocus() }
    Shortcut {
        sequence: "Escape"
        enabled: pane.visible && !discardDialog.visible && !noteDialog.visible && !bookmarkDialog.visible && !originalNoteDialog.visible && !exportReview.visible && !readingNotesDialog.visible && !searchScopeDialog.visible && !matchExportDialog.visible && !pageSubsetDialog.visible && !pageJump.visible && !ocrPrompt.visible && !draftSettings.visible
        onActivated: pane.leave()
    }
    Connections {
        target: pane.controller
        function onPdfReaderReady(action, result, error, requestId) {
            const submitted = pane.takeReaderReply(action, requestId)
            if (!submitted)
                return
            if (action === "page-labels") {
                pageJump.finishLookup(result, error)
                pageFetch.restart()
                return
            }
            if (error) {
                if (action === "pages")
                    pane.handleRenderFailure(submitted.pages, error)
                else if (action === "text") {
                    pane.failedTextPage = pane.requestedTextPage
                    pane.requestedTextPage = -1
                    pane.textError = error
                    pageFetch.restart()
                } else {
                    pane.message = error
                    pageFetch.restart()
                }
                return
            }
            if (action === "open") {
                pane.signature = result.signature
                pane.sizes = result.sizes
                pane.outline = result.outline
                pane.offerRecovery()
                const start = pane.readingStartPage(pane.requestedPage)
                // A remembered position is only a hint until the new revision is known.
                const first = result.pages && result.pages.length === 1 ? result.pages[0] : null
                if (first && first.page === start) {
                    pane.images = ({[start]: first.image})
                    pane.originalAnnotations = ({[start]: first.annotations})
                }
                pane.goToPage(start)
                pane.requestedPage = -1
                if (!pane.images[start])
                    Qt.callLater(pane.fetchVisible)
            } else if (action === "pages") {
                const next = Object.assign({}, pane.images)
                const notes = Object.assign({}, pane.originalAnnotations)
                result.evicted.forEach(index => { delete next[index]; delete notes[index] })
                result.pages.forEach(row => { next[row.page] = row.image; notes[row.page] = row.annotations })
                pane.images = next
                pane.originalAnnotations = notes
            } else if (action === "search") {
                pane.finishSearch(result)
            } else if (action === "text") {
                pane.textPage = result.page
                pane.requestedTextPage = -1
                pane.pageText = result.text
                pane.textTruncated = result.truncated
            } else if (action === "preflight") {
                pane.exportReport = result
                exportReview.open()
            } else if (action === "export-notes") {
                const error = pane.controller.saveWorkbench("reader-notes", pane.exportDirectory, -1)
                pane.message = error || "已导出 Markdown 笔记；如需保存带批注的 PDF，请另行导出副本。"
            } else if (action === "export-review-bundle") {
                const error = pane.controller.saveWorkbench("reader-review-bundle", pane.exportDirectory, -1)
                pane.message = error || "已导出复习包：选定页、阅读笔记和页码对照。"
            } else if (action === "export-match-pages") {
                const error = pane.controller.saveWorkbench("reader-match-pages", pane.exportDirectory, -1)
                pane.message = error || "已另存选定页面，任务中心可查看。"
            } else if (action === "export") {
                const error = pane.controller.saveWorkbench("reader", pane.exportDirectory, -1)
                pane.message = error || "已导出带批注和书签的副本，任务中心可查看"
                if (!error) {
                    pane.saveDraftCheckpoint()
                    pane.clearRecoverySnapshot(true)
                }
            }
            pageFetch.restart()
        }
    }
    PdfReaderPageJump {
        id: pageJump
        objectName: "pdfPageJump"
        readerWidth: pane.width
        pageCount: pane.sizes.length
        readerPage: pane.currentPage
        signature: pane.signature
        onLookupRequested: pane.request("page-labels")
        onPageChosen: page => pane.jumpToPage(page)
        onClosed: pageFetch.restart()
    }
    Dialog {
        id: exportReview
        objectName: "pdfExportReview"
        title: "导出前检查"
        anchors.centerIn: Overlay.overlay
        width: Math.min(pane.width - 32, 440)
        modal: true
        footer: GlassDialogButtons {}
        standardButtons: Dialog.Ok
        onClosed: {
            pane.exportReport = null
            pageFetch.restart()
        }
        contentItem: ColumnLayout {
            Label {
                Layout.fillWidth: true
                objectName: "pdfExportReviewSummary"
                text: pane.exportReport ? (
                    "新增批注 " + pane.exportReport.annotations_added + " 条，新增书签 " + pane.exportReport.bookmarks_added + " 个\n"
                    + "改写原有便签 " + pane.exportReport.existing_edited + " 条，从副本移除原有批注 " + pane.exportReport.existing_removed + " 条"
                ) : ""
                wrapMode: Text.Wrap
            }
            Label {
                Layout.fillWidth: true
                text: "只检查源文件和改动，未生成文件，也未验证输出目录。正式导出时会重新检查；原 PDF 不会被修改。"
                wrapMode: Text.Wrap
                color: Theme.secondary
            }
        }
    }
    Dialog {
        id: readingNotesDialog
        objectName: "pdfReadingNotesDialog"
        title: "导出阅读笔记"
        anchors.centerIn: Overlay.overlay
        width: Math.min(pane.width - 32, 415)
        modal: true
        onClosed: pageFetch.restart()
        contentItem: ColumnLayout {
            CheckBox {
                objectName: "pdfNotesOnlyCurrent"
                text: "只导出第 " + (pane.exportNotesPage + 1) + " 页"
                checked: pane.exportNotesCurrentPage
                onToggled: pane.exportNotesCurrentPage = checked
            }
            CheckBox {
                objectName: "pdfNotesIncludeSourceName"
                text: "包含 PDF 文件名（不包含路径）"
                checked: pane.includeNotesSourceName
                onToggled: pane.includeNotesSourceName = checked
            }
            Label {
                Layout.fillWidth: true
                text: "将导出 " + pane.notesToExport.annotations.length + " 条新增批注和 "
                      + pane.notesToExport.bookmarks.length + " 个书签到 Markdown。"
                wrapMode: Text.Wrap
            }
            Label {
                Layout.fillWidth: true
                text: "不含原 PDF 的批注或完整路径，不会修改原文件，也不会清除 PDF 的未保存提示。"
                wrapMode: Text.Wrap
                color: Theme.secondary
            }
            RowLayout {
                Item { Layout.fillWidth: true }
                GlowButton { text: "取消"; onClicked: readingNotesDialog.close() }
                GlowButton {
                    objectName: "pdfSaveReadingNotes"
                    text: "保存 Markdown"
                    primary: true
                    enabled: pane.canExportReadingNotes &&
                             (pane.notesToExport.annotations.length + pane.notesToExport.bookmarks.length > 0)
                    onClicked: {
                        pane.saveReadingNotes()
                        readingNotesDialog.close()
                    }
                }
            }
        }
    }
    PdfSearchScopeDialog {
        id: searchScopeDialog
        readerWidth: pane.width
        pageCount: pane.sizes.length
        currentPage: pane.currentPage
        initialStartPage: pane.effectiveScopeStart
        initialEndPage: pane.effectiveScopeEnd
        initialWholeWord: pane.searchWholeWord
        property bool restoreReaderFocus: false
        onScopeSelected: (start, end, wholeWord) => {
            restoreReaderFocus = pane.selectSearchScope(start, end, wholeWord)
        }
        onClosed: {
            if (restoreReaderFocus) {
                restoreReaderFocus = false
                searchTerm.forceActiveFocus()
            }
            pageFetch.restart()
        }
    }
    Dialog {
        id: matchExportDialog
        objectName: "pdfMatchExportDialog"
        width: Math.min(pane.width - 32, 435)
        title: "导出命中页 PDF"
        anchors.centerIn: Overlay.overlay
        modal: true
        footer: GlassDialogButtons {}
        standardButtons: Dialog.Save | Dialog.Cancel
        onAccepted: pane.exportMatchedPages()
        onClosed: pageFetch.restart()
        contentItem: ColumnLayout {
            Label {
                Layout.fillWidth: true
                text: "将另存 " + pane.matchExportPages.length + " 页，按原页序。"
                      + (pane.matchExportLimited ? "搜索结果已截断，只导出当前列出的命中页。" : "")
                wrapMode: Text.Wrap
            }
            Label {
                Layout.fillWidth: true
                objectName: "pdfMatchExportRanges"
                elide: Text.ElideRight
                text: "页码：" + pane.formatPageRanges(pane.matchExportPages)
            }
            Label {
                Layout.fillWidth: true
                text: "保留页面内容，不带批注、表单控件、链接、书签或附件。原 PDF 不会修改。"
                color: Theme.secondary
                wrapMode: Text.Wrap
            }
        }
    }
    PdfPageSubsetDialog {
        id: pageSubsetDialog
        objectName: "pdfPageSubsetDialog"
        parent: Overlay.overlay
        readerWidth: pane.width
        pageCount: pane.sizes.length
        readerPage: pane.currentPage
        bookmarkedPages: pane.bookmarkedExportPages
        bookmarkReview: pane.bookmarkReview
        annotationReview: pane.annotationReview
        reviewValid: pane.pageExportRevision === pane.organizerRevision
        onSelectionReady: (selectedPages, bundle, kind) => pane.savePageSubset(selectedPages, bundle, kind)
        onClosed: {
            pane.pageExportSignature = ""
            pane.pageExportRevision = -1
            pageFetch.restart()
        }
    }
    Dialog {
        id: draftSettings
        objectName: "pdfDraftSettings"
        title: "本机草稿恢复"
        anchors.centerIn: Overlay.overlay
        width: Math.min(pane.width - 40, 435)
        modal: true
        footer: GlassDialogButtons {}
        standardButtons: Dialog.Close
        onClosed: pageFetch.restart()
        contentItem: ColumnLayout {
            Label {
                Layout.fillWidth: true
                text: "仅在开启后保留最近一份未导出的批注草稿。草稿未加密，包含批注文字和文档标识，不建议用于敏感文档。关闭此设置立即清除草稿。"
                wrapMode: Text.Wrap
            }
            CheckBox {
                objectName: "pdfRecoveryEnabled"
                text: "允许本机草稿恢复"
                checked: recoveryStore.recoveryEnabled
                onToggled: {
                    recoveryStore.recoveryEnabled = checked
                    if (!checked)
                        pane.clearRecoverySnapshot(false)
                    else
                        pane.scheduleDraftWrite()
                    if (typeof recoveryStore.sync === "function")
                        recoveryStore.sync()
                }
            }
        }
    }
    Dialog {
        id: ocrPrompt
        objectName: "pdfOcrPrompt"
        title: "生成可搜索 PDF 副本"
        anchors.centerIn: Overlay.overlay
        width: Math.min(pane.width - 32, 430)
        modal: true
        footer: GlassDialogButtons {}
        standardButtons: Dialog.Ok | Dialog.Cancel
        onClosed: pageFetch.restart()
        onAccepted: {
            if (pane.canOfferOcr && pane.ocrTool && !pane.ocrTool.missing_engines.length &&
                    !pane.controller.inspecting && language.text.trim()) {
                pane.ocrTaskId = pane.controller.submit("pdf.ocr", [pane.sourcePath],
                                       {language: language.text.trim()}, pane.outputDirectory) || ""
                if (!pane.ocrTaskId) pane.message = pane.controller.status || qsTr("OCR 未加入队列，请检查文档、语言和输出目录。")
            }
        }
        contentItem: ColumnLayout {
            Label {
                Layout.fillWidth: true
                text: "只给没有文字层的页面添加可搜索文字。任务将在本机处理整份文档，输出新副本，不修改原件或本次批注。"
                wrapMode: Text.Wrap
            }
            TextField {
                id: language
                objectName: "pdfOcrLanguage"
                Layout.fillWidth: true
                text: "chi_sim+eng"
                maximumLength: 60
                Accessible.name: "OCR 语言"
            }
        }
    }
    FileDialog {
        id: fileDialog
        title: "打开 PDF"
        nameFilters: ["PDF (*.pdf)"]
        onAccepted: pane.openDocument(pane.controller.localPath(selectedFile))
        onVisibleChanged: {
            if (!visible)
                pageFetch.restart()
        }
    }
    FolderDialog {
        id: folderDialog
        title: "选择导出目录"
        onAccepted: pane.outputDirectorySelected(pane.controller.localPath(selectedFolder))
    }
    Dialog {
        id: discardDialog
        title: "还有未导出的批注或书签"
        anchors.centerIn: Overlay.overlay
        modal: true
        footer: GlassDialogButtons {}
        standardButtons: Dialog.Discard | Dialog.Cancel
        onClosed: pageFetch.restart()
        Label { text: "可以先导出一个 PDF 副本，保存本次编辑。"; wrapMode: Text.WordWrap }
        onDiscarded: {
            pane.clearRecoverySnapshot(true)
            pane.dirty = false
            const next = pane.switchingTo
            if (next)
                pane.beginDocument(next, pane.requestedPage)
            else
                pane.close()
        }
    }
    Dialog {
        id: originalNoteDialog
        objectName: "pdfOriginalNoteDialog"
        title: "PDF 原有批注"
        anchors.centerIn: Overlay.overlay
        width: Math.min(parent.width - 32, 430)
        modal: true
        contentItem: ColumnLayout {
            ScrollView {
                Layout.fillWidth: true
                Layout.preferredHeight: 140
                TextArea {
                    id: originalEdit
                    objectName: "pdfOriginalNoteEdit"
                    readOnly: !pane.originalNote?.editable
                    selectByMouse: true
                    wrapMode: TextEdit.Wrap
                }
            }
            RowLayout {
                Layout.fillWidth: true
                GlowButton {
                    objectName: "pdfOriginalNoteSave"
                    text: "保存便签"
                    enabled: !!pane.originalNote?.editable && originalEdit.length <= 1000
                    onClicked: pane.changeOriginal("text")
                }
                GlowButton { text: "从副本移除"; onClicked: pane.changeOriginal("remove") }
                GlowButton {
                    text: "撤销改动"
                    enabled: !!pane.originalNote && !!pane.originalChange(pane.originalNote.page, pane.originalNote.index)
                    onClicked: pane.changeOriginal("")
                }
                GlowButton { text: "关闭"; onClicked: originalNoteDialog.close() }
            }
        }
    }
    Dialog {
        id: noteDialog
        title: "添加 PDF 便签"
        anchors.centerIn: Overlay.overlay
        width: Math.min(parent.width - 32, 410)
        modal: true
        property bool editing: false
        footer: GlassDialogButtons {}
        standardButtons: Dialog.Save | Dialog.Cancel
        onOpened: {
            standardButton(Dialog.Save).enabled = noteEdit.text.trim().length > 0
            noteEdit.forceActiveFocus()
        }
        onAccepted: pane.finishNote()
        onClosed: editing = false
        ScrollView {
            width: noteDialog.availableWidth
            height: 132
            TextArea {
                id: noteEdit
                placeholderText: "输入便签内容"
                wrapMode: TextEdit.Wrap
                onTextChanged: {
                    if (noteDialog.visible)
                        noteDialog.standardButton(Dialog.Save).enabled = text.trim().length > 0 && text.length <= 1000
                }
            }
        }
    }
    Dialog {
        id: bookmarkDialog
        objectName: "pdfBookmarkEditor"
        property int renameIndex: -1
        property int renameRevision: -1
        title: renameIndex < 0 ? "给第 " + (pane.currentPage + 1) + " 页添加书签" : "重命名本次书签"
        anchors.centerIn: Overlay.overlay
        width: Math.min(parent.width - 32, 370)
        modal: true
        footer: GlassDialogButtons {}
        standardButtons: Dialog.Save | Dialog.Cancel
        onOpened: {
            const existing = pane.bookmarks[renameIndex]
            bookmarkName.text = renameIndex >= 0 && existing ? existing.title : "第 " + (pane.currentPage + 1) + " 页"
            bookmarkName.forceActiveFocus()
            bookmarkName.selectAll()
        }
        onAccepted: pane.finishBookmarkEditor()
        onRejected: renameIndex = -1
        TextField {
            id: bookmarkName
            objectName: "pdfBookmarkTitle"
            width: bookmarkDialog.availableWidth
            maximumLength: 100
            placeholderText: "书签名称"
        }
    }

    contentItem: ColumnLayout {
        TaskFeedbackReceipt {
            Layout.fillWidth: true
            controller: pane.controller; taskId: pane.ocrTaskId
            onRetryNotice: message => pane.message = message
        }

        spacing: 8
        RowLayout {
            Layout.fillWidth: true
            visible: !!pane.recoveryOffer
            Label { Layout.fillWidth: true; text: "找到此文件的本机草稿"; wrapMode: Text.Wrap }
            GlowButton {
                objectName: "pdfRestoreRecovery"
                text: "恢复草稿"
                enabled: !pane.dirty && !pane.busy
                onClicked: pane.recoverDraftNow()
            }
            GlowButton { text: "丢弃草稿"; onClicked: pane.clearRecoverySnapshot(true) }
        }
        RowLayout {
            GlowButton { text: "打开 PDF"; enabled: !pane.controller.inspecting; onClicked: fileDialog.open() }
            Label {
                Layout.fillWidth: true
                text: pane.sourcePath ? pane.sourcePath.split(/[\\/]/).pop() : "打开或拖入 PDF"
                elide: Text.ElideMiddle
                font.bold: !!pane.sourcePath
            }
            GlowButton { text: "‹"; compact: true; Accessible.name: "上一页"; enabled: pane.currentPage > 0; onClicked: pane.goToPage(pane.currentPage - 1) }
            SpinBox {
                from: 1; to: Math.max(1, pane.sizes.length); value: pane.currentPage + 1
                editable: true; enabled: pane.shownDocument; Accessible.name: "跳至页码"
                onValueModified: {
                    const index = value - 1
                    if (Math.abs(index - pane.currentPage) > 1)
                        pane.jumpToPage(index)
                    else
                        pane.goToPage(index)
                }
            }
            Label { text: "/ " + pane.sizes.length }
            GlowButton { text: "›"; compact: true; Accessible.name: "下一页"; enabled: pane.currentPage + 1 < pane.sizes.length; onClicked: pane.goToPage(pane.currentPage + 1) }
            GlowButton {
                id: locatePage
                objectName: "pdfLocatePage"
                text: "定位"
                compact: true
                enabled: pane.jumpEnabled && !pane.busy && !pane.controller.inspecting
                Accessible.name: "按 PDF 页标签或实际页序定位"
                ToolTip.visible: hovered
                ToolTip.text: "按 PDF 页标签或实际页序定位（Ctrl+G）"
                onClicked: pageJump.open()
            }
            ComboBox {
                id: zoom
                objectName: "pdfMainZoom"
                model: ["适应宽度", "50%", "75%", "100%", "125%", "150%", "200%", "适应整页"]
                currentIndex: pane.pageZoomIndex
                Accessible.name: "页面放大比例"
                onActivated: index => pane.setPageZoom(index)
            }
        }
        RowLayout {
            TextField {
                id: searchTerm
                objectName: "pdfSearchTerm"
                Layout.fillWidth: true
                Layout.minimumWidth: 100
                placeholderText: "搜索 PDF 文字"
                maximumLength: 120
                enabled: pane.shownDocument
                Accessible.description: "Enter 搜索或看下一项，Shift+Enter 看上一项"
                Keys.onPressed: event => {
                    if (pane.handleSearchKey(event.key, event.modifiers, searchTerm.inputMethodComposing))
                        event.accepted = true
                }
            }
            CheckBox { id: matchCase; text: "区分大小写"; visible: pane.width > 880; onVisibleChanged: { if (!visible) checked = false } }
            GlowButton {
                objectName: "pdfSearchScope"
                text: pane.scopeLabel()
                compact: true
                enabled: pane.shownDocument && !pane.busy && !pane.controller.inspecting
                Accessible.description: "设置搜索页码范围及整词匹配"
                onClicked: searchScopeDialog.open()
            }
            GlowButton { text: "搜索"; compact: true; enabled: pane.canSearch; onClicked: pane.searchDocument() }
            GlowButton {
                objectName: "pdfSearchPrev"
                text: "‹"; compact: true; Accessible.name: "上个匹配"
                enabled: pane.canStepSearch
                ToolTip.visible: hovered
                ToolTip.text: "上个匹配（在搜索框按 Shift+Enter）"
                onClicked: pane.stepSearch(true)
            }
            Label {
                objectName: "pdfSearchStatus"
                text: pane.searchStatusText(false)
                visible: !!text
                Accessible.role: Accessible.StaticText
                Accessible.name: pane.searchStatusText(true)
            }
            GlowButton {
                objectName: "pdfSearchNext"
                text: "›"; compact: true; Accessible.name: "下个匹配"
                enabled: pane.canStepSearch
                ToolTip.visible: hovered
                ToolTip.text: "下个匹配（在搜索框按 Enter）"
                onClicked: pane.stepSearch(false)
            }
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            ColumnLayout {
                Layout.fillWidth: false
                Layout.preferredWidth: pane.width >= 1000 ? 193 : 157
                Layout.fillHeight: true
                Label { text: "文档导航"; color: Theme.muted; font.pixelSize: 11 }
                RowLayout {
                    Layout.fillWidth: true
                    GlowButton {
                        id: jumpBack
                        objectName: "pdfJumpBack"
                        Layout.fillWidth: true
                        text: "← 后退"
                        compact: true
                        enabled: pane.jumpEnabled && pane.backIndex >= 0
                        Accessible.name: "跳转历史后退"
                        Accessible.description: ToolTip.text
                        ToolTip.visible: hovered && enabled
                        ToolTip.text: pane.backIndex >= 0 ? "返回第 " + (pane.jumpPast[pane.backIndex] + 1) + " 页（Alt+←）" : "暂无后退记录"
                        onClicked: pane.visitJump(true)
                    }
                    GlowButton {
                        id: jumpForward
                        objectName: "pdfJumpForward"
                        Layout.fillWidth: true
                        text: "前进 →"
                        compact: true
                        enabled: pane.jumpEnabled && pane.forwardIndex >= 0
                        Accessible.name: "跳转历史前进"
                        Accessible.description: ToolTip.text
                        ToolTip.visible: hovered && enabled
                        ToolTip.text: pane.forwardIndex >= 0 ? "前往第 " + (pane.jumpFuture[pane.forwardIndex] + 1) + " 页（Alt+→）" : "暂无前进记录"
                        onClicked: pane.visitJump(false)
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    visible: pane.shownDocument
                    GlowButton {
                        objectName: "pdfUndoDraft"
                        Layout.fillWidth: true
                        text: "撤销编辑"
                        compact: true
                        enabled: pane.jumpEnabled && !pane.editingLocked && pane.draftUndo.length > 0
                        Accessible.name: "撤销上一次批注或书签草稿编辑"
                        onClicked: pane.undoDraft()
                    }
                    GlowButton {
                        objectName: "pdfRedoDraft"
                        Layout.fillWidth: true
                        text: "重做编辑"
                        compact: true
                        enabled: pane.jumpEnabled && !pane.editingLocked && pane.draftRedo.length > 0
                        Accessible.name: "重做上一次批注或书签草稿编辑"
                        onClicked: pane.redoDraft()
                    }
                }
                ComboBox {
                    id: sideMode
                    objectName: "pdfSidebarMode"
                    Layout.fillWidth: true
                    model: ["目录与书签", "本次批注", "搜索结果", "页面文字", "原有批注"]
                }
                RowLayout {
                    id: reviewBar
                    Layout.fillWidth: true
                    spacing: 3
                    visible: pane.shownDocument && pane.reviewPages.length > 0
                    readonly property int position: pane.reviewPages.indexOf(pane.currentPage)
                    readonly property string kindLabel: pane.reviewKind === "bookmarks" ? "书签" : "批注"
                    GlowButton {
                        objectName: "pdfReviewPrevious"
                        text: "‹"; compact: true
                        Accessible.name: "上一个" + reviewBar.kindLabel + "复习页"
                        ToolTip.visible: hovered
                        ToolTip.text: "上一复习页（阅读区 Shift+PgUp，首尾循环）"
                        enabled: pane.jumpEnabled && ReaderNavigation.reviewTarget(pane.reviewPages, pane.currentPage, true) >= 0
                        onClicked: pane.stepReview(true)
                    }
                    GlowButton {
                        objectName: "pdfReviewSelection"
                        Layout.fillWidth: true
                        compact: true
                        font.pixelSize: 11
                        text: "复习 " + (reviewBar.position < 0 ? "–" : reviewBar.position + 1) + "/" + pane.reviewPages.length
                        Accessible.name: reviewBar.kindLabel + text + "，查看选页和导出选项"
                        ToolTip.visible: hovered
                        ToolTip.text: "按筛选出的" + reviewBar.kindLabel + "所在页复习，点击查看选页和导出选项"
                        enabled: pane.jumpEnabled && !pane.busy && !pane.controller.inspecting
                        onClicked: pane.beginPageSubset(pane.reviewKind)
                    }
                    GlowButton {
                        objectName: "pdfReviewNext"
                        text: "›"; compact: true
                        Accessible.name: "下一个" + reviewBar.kindLabel + "复习页"
                        ToolTip.visible: hovered
                        ToolTip.text: "下一复习页（阅读区 Shift+PgDown，首尾循环）"
                        enabled: pane.jumpEnabled && ReaderNavigation.reviewTarget(pane.reviewPages, pane.currentPage, false) >= 0
                        onClicked: pane.stepReview(false)
                    }
                }
                StackLayout {
                    currentIndex: sideMode.currentIndex
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    ColumnLayout {
                        RowLayout {
                            GlowButton { text: "添加书签"; compact: true; enabled: pane.shownDocument && pane.bookmarks.length < 200 && !pane.editingLocked; onClicked: bookmarkDialog.open() }
                            GlowButton {
                                objectName: "pdfRenameBookmark"
                                text: "改名"; compact: true
                                Accessible.name: "重命名选中的本次书签"
                                enabled: !!pane.selectedBookmarkItem && pane.jumpEnabled
                                onClicked: pane.beginBookmarkRename()
                            }
                            GlowButton {
                                objectName: "pdfRemoveBookmark"
                                text: "移除"; compact: true
                                Accessible.name: "移除选中的本次书签"
                                enabled: !!pane.selectedBookmarkItem && pane.jumpEnabled
                                onClicked: pane.removeItem(true, pane.selectedBookmark)
                            }
                        }
                        CheckBox {
                            objectName: "pdfBookmarksCurrentOnly"
                            text: "只看本页书签"
                            Accessible.description: "只筛选本次添加的书签，原 PDF 的目录不受影响"
                            enabled: pane.shownDocument
                            checked: pane.bookmarksCurrentOnly
                            onToggled: pane.bookmarksCurrentOnly = checked
                        }
                        TextField {
                            objectName: "pdfBookmarkQuery"
                            Layout.fillWidth: true
                            placeholderText: "筛选书签标题"
                            Accessible.name: "筛选本次书签标题，原目录不参与筛选"
                            maximumLength: 120
                            enabled: pane.shownDocument
                            text: pane.bookmarkQuery
                            onTextEdited: pane.bookmarkQuery = text
                        }
                        Label {
                            objectName: "pdfBookmarkFilterCount"
                            Layout.fillWidth: true
                            visible: pane.shownDocument
                            color: Theme.muted
                            font.pixelSize: 11
                            wrapMode: Text.Wrap
                            text: pane.organizerCountText(true)
                        }
                        GlowButton {
                            objectName: "pdfRestoreBookmark"
                            text: "恢复最近移除"
                            compact: true
                            visible: !!pane.lastRemovedItem && pane.lastRemovedItem.isBookmark
                            enabled: pane.canRestoreItem(true)
                            Accessible.name: "恢复最近移除的本次书签"
                            onClicked: pane.restoreLastRemoval(true)
                        }
                        ListView {
                            id: bookmarkList
                            objectName: "pdfBookmarksAndOutline"
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            clip: true
                            model: pane.bookmarkRows
                            ScrollBar.vertical: ScrollBar { }
                            Label {
                                anchors.centerIn: parent
                                text: pane.bookmarkQuery.trim() ? "没有可显示的项目" : "暂无目录或书签"
                                visible: parent.count === 0
                            }
                            delegate: ItemDelegate {
                                required property var modelData
                                width: ListView.view.width
                                text: (modelData.sourceIndex < 0 ? "  ".repeat(Math.min(5, modelData.item.level)) : "★ ")
                                      + modelData.item.title + " · 第 " + (modelData.item.page + 1) + " 页"
                                highlighted: modelData.sourceIndex >= 0 && modelData.sourceIndex === pane.selectedBookmark
                                onClicked: pane.selectUserRow(true, modelData)
                            }
                        }
                    }
                    ColumnLayout {
                        RowLayout {
                            GlowButton {
                                text: "编辑便签"; compact: true
                                enabled: pane.selectedAnnotationItem?.kind === "note" && pane.jumpEnabled
                                onClicked: {
                                    pane.pendingNote = pane.selectedAnnotationItem
                                    noteDialog.editing = true
                                    noteEdit.text = pane.pendingNote.text
                                    noteDialog.open()
                                }
                            }
                            GlowButton {
                                objectName: "pdfRemoveUserNote"
                                text: "移除"; compact: true
                                Accessible.name: "移除选中的本次批注"
                                enabled: !!pane.selectedAnnotationItem && pane.jumpEnabled
                                onClicked: pane.removeItem(false, pane.selectedNote)
                            }
                        }
                        CheckBox {
                            objectName: "pdfAnnotationsCurrentOnly"
                            text: "只看本页批注"
                            enabled: pane.shownDocument
                            checked: pane.annotationsCurrentOnly
                            onToggled: pane.annotationsCurrentOnly = checked
                        }
                        TextField {
                            objectName: "pdfAnnotationQuery"
                            Layout.fillWidth: true
                            placeholderText: "筛选批注文字或类型"
                            Accessible.name: "筛选本次批注的文字或类型"
                            maximumLength: 120
                            enabled: pane.shownDocument
                            text: pane.annotationQuery
                            onTextEdited: pane.annotationQuery = text
                        }
                        Label {
                            objectName: "pdfAnnotationFilterCount"
                            Layout.fillWidth: true
                            visible: pane.shownDocument
                            color: Theme.muted
                            font.pixelSize: 11
                            wrapMode: Text.Wrap
                            text: pane.organizerCountText(false)
                        }
                        GlowButton {
                            objectName: "pdfRestoreNote"
                            text: "恢复最近移除"
                            compact: true
                            visible: !!pane.lastRemovedItem && !pane.lastRemovedItem.isBookmark
                            enabled: pane.canRestoreItem(false)
                            Accessible.name: "恢复最近移除的本次批注"
                            onClicked: pane.restoreLastRemoval(false)
                        }
                        ListView {
                            id: annotationList
                            objectName: "pdfUserNotes"
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            clip: true
                            model: pane.annotationRows
                            ScrollBar.vertical: ScrollBar { }
                            Label {
                                anchors.centerIn: parent
                                text: pane.annotationQuery.trim() ? "没有可显示的匹配项" :
                                      pane.annotationsCurrentOnly ? "本页暂无新增批注" : "暂无新增批注"
                                visible: parent.count === 0
                            }
                            delegate: ItemDelegate {
                                required property var modelData
                                width: ListView.view.width
                                highlighted: pane.selectedNote === modelData.sourceIndex
                                text: "第 " + (modelData.item.page + 1) + " 页 · " + pane.annotationKindLabel(modelData.item.kind)
                                      + (modelData.item.text ? " · " + modelData.item.text : "")
                                onClicked: pane.selectUserRow(false, modelData)
                            }
                        }
                    }
                    ColumnLayout {
                        GlowButton {
                            text: "高亮当前匹配"; compact: true
                            enabled: !!pane.currentMatch && pane.currentMatch.boxes.length > 0 &&
                                     pane.annotations.length + pane.currentMatch.boxes.length <= 400 && !pane.editingLocked
                            onClicked: pane.markSearchHit()
                        }
                        GlowButton {
                            objectName: "pdfCopyMatchContext"
                            text: "复制当前匹配上下文"
                            compact: true
                            enabled: pane.jumpEnabled && !!pane.currentMatch?.snippet
                            onClicked: pane.copyMatchSnippet()
                        }
                        GlowButton {
                            objectName: "pdfAddSearchBookmarks"
                            text: "将命中页加入书签"
                            compact: true
                            enabled: pane.canAddSearchBookmarks
                            Accessible.description: "每个命中页加一个本次书签，跳过已有书签，不改动原 PDF"
                            onClicked: pane.addSearchBookmarks()
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            GlowButton {
                                objectName: "pdfCopyMatchPages"
                                text: "复制页码"
                                compact: true
                                enabled: pane.canCollectMatchPages
                                onClicked: pane.copyMatchPageRanges()
                            }
                            GlowButton {
                                objectName: "pdfExportMatchPages"
                                text: "另存命中页"
                                compact: true
                                enabled: pane.canCollectMatchPages
                                onClicked: pane.reviewMatchPageExport()
                            }
                        }
                        Label {
                            objectName: "pdfSearchBookmarkStatus"
                            Layout.fillWidth: true
                            visible: !!pane.searchBookmarkPreview
                            text: pane.searchBookmarkStatusText(pane.searchBookmarkPreview)
                            color: Theme.muted
                            font.pixelSize: 11
                            wrapMode: Text.Wrap
                        }
                        ListView {
                            id: searchResults
                            objectName: "pdfSearchResults"
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            clip: true
                            model: pane.searchIsCurrent ? pane.matches : []
                            currentIndex: pane.searchIsCurrent ? pane.hit : -1
                            keyNavigationEnabled: false
                            function showCurrent() {
                                if (visible && currentIndex >= 0 && currentIndex < count)
                                    positionViewAtIndex(currentIndex, ListView.Contain)
                            }
                            onCurrentIndexChanged: showCurrent()
                            onCountChanged: showCurrent()
                            onVisibleChanged: showCurrent()
                            ScrollBar.vertical: ScrollBar { }
                            Label { anchors.centerIn: parent; text: "暂无匹配"; visible: parent.count === 0 }
                            delegate: ItemDelegate {
                                required property var modelData
                                required property int index
                                width: ListView.view.width
                                highlighted: index === pane.hit
                                enabled: pane.canStepSearch
                                objectName: "pdfSearchHit" + index
                                text: (index + 1) + " · 第 " + (modelData.page + 1) + " 页"
                                Accessible.name: text + (modelData.snippet ? "：" + modelData.snippet : "")
                                contentItem: ColumnLayout {
                                    spacing: 2
                                    Label {
                                        Layout.fillWidth: true
                                        text: (index + 1) + " · 第 " + (modelData.page + 1) + " 页"
                                        textFormat: Text.PlainText
                                    }
                                    Label {
                                        Layout.fillWidth: true
                                        visible: !!modelData.snippet
                                        text: modelData.snippet || ""
                                        textFormat: Text.PlainText
                                        color: Theme.secondary
                                        font.pixelSize: 11
                                        elide: Text.ElideRight
                                        maximumLineCount: 2
                                        wrapMode: Text.Wrap
                                    }
                                }
                                onClicked: pane.moveHit(index)
                            }
                        }
                    }
                    ColumnLayout {
                        GlowButton {
                            objectName: "pdfReadPageText"
                            text: "读取第 " + (pane.currentPage + 1) + " 页"
                            compact: true
                            enabled: pane.shownDocument && !pane.busy && !pane.controller.inspecting
                            onClicked: pane.readPageText()
                        }
                        GlowButton {
                            objectName: "pdfOfferOcr"
                            compact: true
                            text: "转可搜索 PDF（OCR）"
                            visible: pane.canOfferOcr
                            enabled: !pane.busy && !pane.controller.inspecting && !!pane.ocrTool
                                     && !pane.ocrTool.missing_engines.length
                            ToolTip.visible: hovered && !enabled
                            ToolTip.text: "OCR 需要本机的 Tesseract 与 PDF 引擎。"
                            onClicked: ocrPrompt.open()
                        }
                        GlowButton {
                            objectName: "pdfCopyPageQuote"
                            text: pageTextView.selectedText.length ? "复制选区和页码" : "复制本页和页码"
                            compact: true
                            enabled: pane.shownPageText && !pane.busy
                            Accessible.description: "有选中文字时复制选中部分，否则复制已提取的本页文字。附文件名和页码，不含路径。"
                            onClicked: pane.copyPageQuote()
                        }
                        Label {
                            objectName: "pdfTextTruncated"
                            Layout.fillWidth: true
                            visible: pane.textPage === pane.currentPage && pane.textTruncated
                            text: "本页文字较长，仅显示前 50,000 字符。"
                            font.pixelSize: 11
                            wrapMode: Text.Wrap
                        }
                        ScrollView {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            TextArea {
                                id: pageTextView
                                objectName: "pdfPageTextView"
                                // Clicking or tabbing to Copy must not silently widen a selected
                                // excerpt to the full page. A new page/document resets the text.
                                persistentSelection: true
                                selectByKeyboard: true
                                textFormat: TextEdit.PlainText
                                text: pane.textPage === pane.currentPage ? pane.pageText : ""
                                readOnly: true
                                selectByMouse: true
                                wrapMode: TextEdit.Wrap
                                placeholderText: pane.requestedTextPage === pane.currentPage ? "正在提取页面文字…" :
                                    pane.failedTextPage === pane.currentPage ? "读取失败，请重试。" :
                                    pane.textPage !== pane.currentPage ? "读取后可在这里选中并复制文字" :
                                    "该页没有可读取的文字层"
                            }
                        }
                        Label {
                            Layout.fillWidth: true
                            visible: pane.failedTextPage === pane.currentPage && !!pane.textError
                            text: pane.textError
                            font.pixelSize: 11
                            wrapMode: Text.Wrap
                        }
                    }
                    ListView {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        model: pane.originalAnnotations[pane.currentPage] || []
                        ScrollBar.vertical: ScrollBar { }
                        Label { anchors.centerIn: parent; text: "本页无已读取的批注"; visible: parent.count === 0 }
                        delegate: ItemDelegate {
                            required property var modelData
                            readonly property var change: pane.originalChange(pane.currentPage, modelData.index)
                            width: ListView.view.width
                            text: modelData.kind + (change?.operation === "remove" ? " · 待移除" :
                                (change?.text || modelData.text ? " · " + (change?.text ?? modelData.text) : ""))
                            enabled: !pane.busy
                            onClicked: pane.showOriginal(pane.currentPage, modelData)
                        }
                    }
                }
            }
            Rectangle {
                Layout.fillHeight: true
                Layout.fillWidth: true
                Layout.minimumWidth: 180
                Layout.preferredWidth: 620
                color: pane.pageBackground
                radius: 6
                clip: true
                DropArea {
                    anchors.fill: parent
                    onEntered: event => { event.accepted = event.hasUrls && !pane.controller.inspecting }
                    onDropped: event => {
                        if (event.hasUrls && !pane.controller.inspecting) {
                            pane.openDocument(pane.controller.localPath(event.urls[0]))
                            event.acceptProposedAction()
                        }
                    }
                }
                Label { anchors.centerIn: parent; text: pane.busy ? "正在读取…" : "将 PDF 拖到这里"; visible: !pane.shownDocument }
                Item {
                    id: reference
                    objectName: "pdfReferencePane"
                    visible: pane.pinFits && pane.pinnedPage >= 0
                    anchors.left: parent.left
                    anchors.top: parent.top
                    anchors.bottom: parent.bottom
                    width: pane.pinFits && pane.pinnedPage >= 0 ? Math.floor(parent.width * 0.44) : 0
                    clip: true
                    Label {
                        id: referenceTitle
                        anchors.top: parent.top
                        anchors.topMargin: 8
                        anchors.horizontalCenter: parent.horizontalCenter
                        text: "原稿 · 第 " + (pane.pinnedPage + 1) + " 页 · 只读"
                        color: Theme.secondary
                        font.pixelSize: 12
                    }
                    RowLayout {
                        id: referenceScale
                        anchors.top: referenceTitle.bottom
                        anchors.topMargin: 5
                        anchors.horizontalCenter: parent.horizontalCenter
                        spacing: 4

                        GlowButton {
                            objectName: "pdfPinFit"
                            compact: true
                            text: "适应"
                            selected: pane.referenceZoom === 1
                            enabled: pinnedImage.imageReady
                            Accessible.name: "参考页适应窗口"
                            onClicked: pane.zoomReference(1)
                        }
                        GlowButton {
                            objectName: "pdfPinZoom150"
                            compact: true
                            text: "150%"
                            selected: pane.referenceZoom === 1.5
                            enabled: pinnedImage.imageReady
                            Accessible.name: "参考页放大至适应尺寸的 150%"
                            onClicked: pane.zoomReference(1.5)
                        }
                        GlowButton {
                            objectName: "pdfPinZoom200"
                            compact: true
                            text: "200%"
                            selected: pane.referenceZoom === 2
                            enabled: pinnedImage.imageReady
                            Accessible.name: "参考页放大至适应尺寸的 200%"
                            onClicked: pane.zoomReference(2)
                        }
                    }
                    Flickable {
                        id: referenceViewport
                        objectName: "pdfPinViewport"
                        anchors.top: referenceScale.bottom
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.bottom: parent.bottom
                        anchors.margins: 8
                        readonly property real aspect: pinnedImage.imageReady
                                                       ? pinnedImage.sourceSize.width / Math.max(1, pinnedImage.sourceSize.height) : 1
                        readonly property real fitWidth: Math.max(0, Math.min(width, height * aspect))
                        contentWidth: Math.max(width, pinnedImage.width)
                        contentHeight: Math.max(height, pinnedImage.height)
                        clip: true
                        boundsBehavior: Flickable.StopAtBounds
                        flickableDirection: Flickable.AutoFlickIfNeeded
                        interactive: pane.referenceZoom > 1
                        ScrollBar.horizontal: ScrollBar { objectName: "pdfPinHorizontalScroll" }
                        ScrollBar.vertical: ScrollBar { objectName: "pdfPinVerticalScroll" }

                        Item {
                            id: pinnedImage
                            objectName: "pdfPinnedImage"
                            readonly property var active: referenceImages.itemAt(pane.referenceSlot)
                            readonly property int status: active ? active.status : Image.Null
                            readonly property size sourceSize: active ? active.sourceSize : Qt.size(0, 0)
                            readonly property real paintedWidth: active ? active.paintedWidth : 0
                            readonly property bool imageReady: status === Image.Ready
                            x: Math.max(0, (referenceViewport.contentWidth - width) / 2)
                            y: Math.max(0, (referenceViewport.contentHeight - height) / 2)
                            width: referenceViewport.fitWidth * pane.referenceZoom
                            height: width / Math.max(0.001, referenceViewport.aspect)

                            Repeater {
                                id: referenceImages
                                model: 2
                                Image {
                                    required property int index
                                    anchors.fill: parent
                                    asynchronous: false
                                    cache: false
                                    fillMode: Image.PreserveAspectFit
                                    visible: pane.referenceSlot === index
                                    Accessible.ignored: !visible
                                    Accessible.name: referenceTitle.text
                                }
                            }
                        }
                    }
                    Rectangle {
                        anchors.right: parent.right
                        height: parent.height
                        width: 1
                        color: Theme.border
                    }
                }
                ListView {
                    id: pages
                    anchors.fill: parent
                    anchors.margins: 8
                    anchors.leftMargin: reference.width + 8
                    visible: pane.shownDocument
                    model: pane.sizes
                    objectName: "pdfPageList"
                    reuseItems: pane.visible
                    cacheBuffer: 120
                    spacing: 12
                    clip: true
                    flickableDirection: Flickable.AutoFlickIfNeeded
                    readonly property bool fitFullPage: pane.pageZoomIndex === pane.fitPageZoomIndex
                    readonly property real pageWidth: Math.max(100, (width - 18) * (pane.pageZoomFactors[pane.pageZoomIndex] ?? 1))
                    // ListView is a focus scope; Qt gives focus to its current
                    // plain page delegate, not to the ListView itself.
                    readonly property bool ownsReadingFocus: activeFocus && !!Window.window
                        && (Window.window.activeFocusItem === pages || Window.window.activeFocusItem === pages.currentItem)
                    contentWidth: fitFullPage ? width : Math.max(width, pageWidth + 18)
                    activeFocusOnTab: true
                    keyNavigationEnabled: false
                    Accessible.name: "PDF 阅读区"
                    Accessible.description: "焦点在阅读区时，Home 和 End 跳到第一页和最后一页，Page Up 和 Page Down 逐页翻阅；按住 Shift 则在当前书签或批注的复习页间循环。"
                    Keys.onPressed: event => {
                        if (pane.handleReadingKey(event.key, event.modifiers, ownsReadingFocus))
                            event.accepted = true
                    }
                    TapHandler {
                        acceptedButtons: Qt.LeftButton
                        gesturePolicy: TapHandler.DragThreshold
                        enabled: pane.modes[modeSelector.currentIndex] === "read"
                        onTapped: pages.forceActiveFocus(Qt.MouseFocusReason)
                    }
                    ScrollBar.vertical: ScrollBar { }
                    ScrollBar.horizontal: ScrollBar { }
                    onContentYChanged: pane.updatePage()
                    onHeightChanged: pageFetch.restart()
                    delegate: Item {
                        id: sheet
                        required property var modelData
                        required property int index
                        readonly property bool imageReady: paper.imageStatus === Image.Ready
                        readonly property real aspect: modelData[0] / modelData[1]
                        width: pages.contentWidth
                        height: paper.height + 26
                        ListView.onPooled: paper.draft = null
                        PdfReadingPage {
                            id: paper
                            objectName: "pdfMainReadingPage"
                            width: Math.min(pages.fitFullPage ? pane.fittedPageWidth(sheet.aspect, pages.width, pages.height)
                                                           : pages.pageWidth, 9000 * sheet.aspect)
                            height: Math.max(2, width / sheet.aspect)
                            anchors.horizontalCenter: parent.horizontalCenter
                            source: pane.images[sheet.index] || ""
                            mode: pane.editingLocked ? "read" : pane.modes[modeSelector.currentIndex]
                            ink: pane.inks[markColor.currentIndex]
                            annotations: pane.annotations.filter(item => item.page === sheet.index)
                            hitBoxes: pane.currentMatch && pane.currentMatch.page === sheet.index ? pane.currentMatch.boxes : []
                            onMarked: region => pane.mark(sheet.index, region)
                        }
                        Label { anchors.top: paper.bottom; anchors.horizontalCenter: parent.horizontalCenter; text: "第 " + (sheet.index + 1) + " 页"; font.pixelSize: 12 }
                    }
                }
                Rectangle {
                    anchors.fill: pages
                    visible: pages.ownsReadingFocus
                    color: "transparent"
                    border.color: Theme.emphasis
                    radius: 4
                }
            }
            Rectangle { Layout.fillHeight: true; Layout.fillWidth: false; Layout.preferredWidth: 1; color: Theme.border }
            ColumnLayout {
                Layout.fillWidth: false
                Layout.preferredWidth: pane.width >= 1000 ? 158 : 117
                Layout.fillHeight: true
                spacing: 7
                Label { text: "批注属性"; font.weight: Font.DemiBold }
                Label { text: "工具"; color: Theme.muted; font.pixelSize: 11 }
                ComboBox {
                    id: modeSelector
                    objectName: "pdfAnnotationMode"
                    Layout.fillWidth: true
                    model: ["阅读", "高亮", "下划线", "删除线", "矩形框", "便签"]
                    Accessible.name: "批注工具"
                    enabled: pane.shownDocument && !pane.editingLocked
                }
                Label { text: "颜色"; color: Theme.muted; font.pixelSize: 11 }
                ComboBox {
                    id: markColor
                    Layout.fillWidth: true
                    model: ["黄色", "绿色", "蓝色", "粉色"]
                    Accessible.name: "批注颜色"
                    enabled: pane.shownDocument && modeSelector.currentIndex !== 0
                }
                Label {
                    Layout.fillWidth: true
                    visible: pane.shownDocument && modeSelector.currentIndex > 0
                    text: modeSelector.currentIndex === 5 ? "点击页面放置便签" : "在页面上拖动选区"
                    color: Theme.secondary
                    wrapMode: Text.Wrap
                    font.pixelSize: 11
                }
                Item { Layout.fillHeight: true }
                Label {
                    Layout.fillWidth: true
                    visible: pane.shownDocument
                    text: pane.pinFits ? "原稿对照" : pane.pinnedPage >= 0
                          ? "加宽窗口恢复对照" : "加宽窗口可对照"
                    color: Theme.muted
                    wrapMode: Text.Wrap
                    font.pixelSize: 11
                }
                GlowButton {
                    objectName: "pdfPinPage"
                    Layout.fillWidth: true
                    visible: pane.shownDocument && pane.pinFits
                    enabled: pane.canPin
                    compact: true
                    text: pane.pinnedPage < 0 ? "固定当前页" : "换为当前页"
                    Accessible.description: ToolTip.text
                    ToolTip.visible: hovered
                    ToolTip.text: "只读对照原稿，不包含本次批注或搜索标记"
                    onClicked: pane.setReference(pane.currentPage)
                }
                GlowButton {
                    objectName: "pdfSwapReference"
                    Layout.fillWidth: true
                    visible: pane.pinFits && pane.pinnedPage >= 0
                    enabled: pane.canSwapReference
                    compact: true
                    text: "交换主览与参考"
                    Accessible.description: "将参考页打开到主阅读区，并把原主阅读页固定为参考"
                    onClicked: pane.swapReference()
                }
                GlowButton {
                    objectName: "pdfClearPin"
                    Layout.fillWidth: true
                    visible: pane.pinnedPage >= 0
                    enabled: pane.jumpEnabled && pane.pinnedPage >= 0
                    compact: true
                    text: "取消固定 · " + (pane.pinnedPage + 1)
                    Accessible.name: "取消固定第 " + (pane.pinnedPage + 1) + " 页"
                    onClicked: pane.setReference(-1)
                }
            }
        }
        RowLayout {
            Label {
                Layout.fillWidth: true
                elide: Text.ElideRight
                text: pane.renderError || pane.referenceError || pane.message || (pane.action === "search" ? "正在搜索整份 PDF…" :
                      pane.action === "export" ? "正在生成可在其他阅读器打开的副本…" :
                      pane.action === "preflight" ? "正在检查批注与书签…" :
                      pane.action === "export-notes" ? "正在整理 Markdown 笔记…" :
                      pane.action === "export-match-pages" ? "正在另存选定页面…" :
                      pane.action === "export-review-bundle" ? "正在打包复习资料…" :
                      pane.dirty ? "有未导出的编辑" : "")
            }
            GlowButton {
                text: "重试本页"
                visible: !!pane.renderError
                enabled: !pane.controller.inspecting
                onClicked: pane.retryPage()
            }
            GlowButton {
                objectName: "pdfRecoverySettingsButton"
                text: "草稿设置"
                compact: true
                enabled: pane.jumpEnabled && !pane.busy
                onClicked: draftSettings.open()
            }
            GlowButton { text: "输出目录"; onClicked: folderDialog.open() }
            GlowButton {
                objectName: "pdfReadingNotesExport"
                text: "导出笔记"
                compact: true
                enabled: pane.canExportReadingNotes
                onClicked: pane.openReadingNotesExport()
            }
            GlowButton {
                objectName: "pdfPageSubset"
                compact: true
                text: "选页另存"
                enabled: pane.jumpEnabled && !pane.busy && !pane.controller.inspecting
                onClicked: pane.beginPageSubset()
            }
            GlowButton {
                objectName: "pdfExportPreflight"
                compact: true
                text: "导出预检"
                enabled: pane.canExportPdf
                onClicked: pane.checkExport()
            }
            GlowButton {
                text: "导出 PDF 副本"; primary: true
                enabled: pane.canExportPdf
                onClicked: pane.exportPdf()
            }
            GlowButton {
                objectName: "pdfReaderExit"
                text: pane.returnsToViewer ? (pane.width < 780 ? qsTr("返回") : qsTr("返回查看器")) : qsTr("关闭")
                Accessible.name: pane.returnsToViewer ? qsTr("返回万能文档查看器") : qsTr("关闭 PDF 阅读器")
                ToolTip.text: Accessible.name
                ToolTip.visible: hovered
                enabled: !pane.busy || pane.action === "pages" || pane.action === "page-labels"
                onClicked: pane.leave()
            }
        }
    }
}
