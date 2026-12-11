pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs

SurfaceDialog {
    id: pane
    required property var controller
    required property string outputDirectory
    signal outputDirectorySelected(string directory)
    property string sourcePath: ""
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
    property int renderFailedPage: -1
    property int selectedNote: -1
    property int selectedBookmark: -1
    property bool dirty: false
    property bool resetting: false
    property bool searchLimited: false
    property string pageText: ""
    property int textPage: -1
    property string action: ""
    property var pendingNote: null
    property string switchingTo: ""
    property int requestedPage: 0
    property string exportDirectory: ""
    readonly property bool shownDocument: sizes.length > 0
    readonly property bool busy: action !== ""
    readonly property var currentMatch: hit >= 0 && hit < matches.length ? matches[hit] : null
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
        if (controller.inspecting)
            return
        action = operation
        controller.previewPdfReader(Object.assign({action: operation, path: sourcePath, signature: signature}, params || {}))
    }

    function resetDocument() {
        resetting = true
        action = ""
        message = ""
        sourcePath = ""
        signature = ""
        sizes = []
        outline = []
        bookmarks = []
        annotations = []
        images = {}
        originalAnnotations = {}
        originalEdits = []
        originalNote = null
        matches = []
        searchLimited = false
        hit = -1
        currentPage = 0
        renderFailedPage = -1
        selectedNote = -1
        selectedBookmark = -1
        dirty = false
        pageText = ""
        textPage = -1
        searchTerm.text = ""
        modeSelector.currentIndex = 0
        sideMode.currentIndex = 0
        zoom.currentIndex = 0
        resetting = false
    }

    function openDocument(path) {
        openDocumentAt(path, 0)
    }

    function openDocumentAt(path, page) {
        if (!path || controller.inspecting)
            return
        if (dirty && shownDocument) {
            switchingTo = path
            requestedPage = page
            discardDialog.open()
            return
        }
        resetDocument()
        requestedPage = page
        sourcePath = path
        request("open")
    }

    function leave() {
        if (busy && action !== "pages")
            return
        if (dirty) {
            switchingTo = ""
            requestedPage = 0
            discardDialog.open()
        } else {
            close()
        }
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

    function fetchVisible() {
        if (!visible || !shownDocument || controller.inspecting || renderFailedPage === currentPage)
            return
        if (!Object.keys(images).length) {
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
        goToPage(matches[hit].page)
    }

    function searchDocument() {
        if (!shownDocument || !searchTerm.text.trim() || controller.inspecting)
            return
        message = ""
        hit = -1
        matches = []
        searchLimited = false
        request("search", {query: searchTerm.text, match_case: matchCase.checked})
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
            annotations = annotations.concat([entry])
            dirty = true
            selectedNote = annotations.length - 1
        }
    }

    function markSearchHit() {
        const match = currentMatch
        if (!match || !match.boxes.length || annotations.length + match.boxes.length > 400)
            return
        const ink = inks[markColor.currentIndex]
        const color = colorIds[markColor.currentIndex]
        annotations = annotations.concat(match.boxes.map(box => ({
            page: match.page, rect: box, kind: "highlight", color: color, ink: ink, text: ""
        })))
        dirty = true
        selectedNote = annotations.length - 1
        message = "已将本处匹配添加为高亮"
    }

    function finishNote() {
        if (!pendingNote || !noteEdit.text.trim())
            return
        const note = Object.assign({}, pendingNote, {text: noteEdit.text.trim()})
        const next = annotations.slice()
        if (noteDialog.editing)
            next[selectedNote] = note
        else
            next.push(note)
        annotations = next
        if (!noteDialog.editing)
            selectedNote = annotations.length - 1
        dirty = true
        pendingNote = null
    }

    function addBookmark() {
        const text = bookmarkName.text.trim()
        if (!text || bookmarks.length >= 200)
            return
        bookmarks = bookmarks.concat([{title: text, page: currentPage}])
        selectedBookmark = bookmarks.length - 1
        dirty = true
    }

    function removeItem(isBookmark, index) {
        const collection = isBookmark ? bookmarks : annotations
        if (index < 0 || index >= collection.length)
            return
        const remaining = collection.slice()
        remaining.splice(index, 1)
        if (isBookmark) {
            bookmarks = remaining
            selectedBookmark = -1
        } else {
            annotations = remaining
            selectedNote = -1
        }
        dirty = true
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
        if (!originalNote)
            return
        const page = originalNote.page
        const index = originalNote.index
        const pending = originalEdits.filter(item => item.page !== page || item.index !== index)
        if (operation) {
            if (pending.length >= 400) {
                message = "最多修改 400 条原有批注"
                return
            }
            pending.push({page: page, index: index, operation: operation, text: originalEdit.text})
        }
        originalEdits = pending
        dirty = true
        originalNoteDialog.close()
    }

    function exportPdf() {
        if (!shownDocument || controller.inspecting || !(annotations.length || bookmarks.length || originalEdits.length))
            return
        exportDirectory = outputDirectory
        message = ""
        request("export", {annotations: annotations, bookmarks: bookmarks, existing_edits: originalEdits})
    }

    onClosed: {
        pageFetch.stop()
        resetDocument()
        controller.clearWorkbench("reader")
    }
    Timer { id: pageFetch; interval: 120; repeat: false; onTriggered: pane.fetchVisible() }
    Shortcut { sequence: "Ctrl+F"; enabled: pane.visible; onActivated: searchTerm.forceActiveFocus() }
    Shortcut {
        sequence: "Escape"
        enabled: pane.visible && !discardDialog.visible && !noteDialog.visible && !bookmarkDialog.visible && !originalNoteDialog.visible
        onActivated: pane.leave()
    }
    Connections {
        target: pane.controller
        function onPdfReaderReady(action, result, error) {
            if (!pane.visible)
                return
            pane.action = ""
            if (error) {
                pane.message = error
                if (action === "pages")
                    pane.renderFailedPage = pane.currentPage
                return
            }
            if (action === "open") {
                pane.signature = result.signature
                pane.sizes = result.sizes
                pane.outline = result.outline
                pane.goToPage(Math.min(pane.requestedPage, pane.sizes.length - 1))
                pane.requestedPage = 0
                Qt.callLater(pane.fetchVisible)
            } else if (action === "pages") {
                const next = Object.assign({}, pane.images)
                const notes = Object.assign({}, pane.originalAnnotations)
                result.evicted.forEach(index => { delete next[index]; delete notes[index] })
                result.pages.forEach(row => { next[row.page] = row.image; notes[row.page] = row.annotations })
                pane.images = next
                pane.originalAnnotations = notes
            } else if (action === "search") {
                pane.matches = result.matches
                pane.searchLimited = result.limited
                sideMode.currentIndex = 2
                if (pane.matches.length)
                    pane.moveHit(0)
                else
                    pane.message = "没有找到匹配。搜索使用 PDF 已有的文字层。"
            } else if (action === "text") {
                pane.pageText = result.text
                sideMode.currentIndex = 3
            } else if (action === "export") {
                const error = pane.controller.saveWorkbench("reader", pane.exportDirectory, -1)
                pane.message = error || "已导出带批注和书签的副本，任务中心可查看"
                if (!error)
                    pane.dirty = false
            }
            pageFetch.restart()
        }
    }
    FileDialog {
        id: fileDialog
        title: "打开 PDF"
        nameFilters: ["PDF (*.pdf)"]
        onAccepted: pane.openDocument(pane.controller.localPath(selectedFile))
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
        standardButtons: Dialog.Discard | Dialog.Cancel
        Label { text: "可以先导出一个 PDF 副本，保存本次编辑。"; wrapMode: Text.WordWrap }
        onDiscarded: {
            pane.dirty = false
            const next = pane.switchingTo
            if (next)
                pane.openDocumentAt(next, pane.requestedPage)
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
        title: "给第 " + (pane.currentPage + 1) + " 页添加书签"
        anchors.centerIn: Overlay.overlay
        width: Math.min(parent.width - 32, 370)
        modal: true
        standardButtons: Dialog.Save | Dialog.Cancel
        onOpened: {
            bookmarkName.text = "第 " + (pane.currentPage + 1) + " 页"
            bookmarkName.forceActiveFocus()
            bookmarkName.selectAll()
        }
        onAccepted: pane.addBookmark()
        TextField {
            id: bookmarkName
            width: bookmarkDialog.availableWidth
            maximumLength: 100
            placeholderText: "书签名称"
        }
    }

    contentItem: ColumnLayout {
        spacing: 8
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
                onValueModified: pane.goToPage(value - 1)
            }
            Label { text: "/ " + pane.sizes.length }
            GlowButton { text: "›"; compact: true; Accessible.name: "下一页"; enabled: pane.currentPage + 1 < pane.sizes.length; onClicked: pane.goToPage(pane.currentPage + 1) }
            ComboBox {
                id: zoom
                model: ["适应宽度", "50%", "75%", "100%", "125%", "150%", "200%"]
                Accessible.name: "页面放大比例"
                onActivated: pane.goToPage(pane.currentPage)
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
                onAccepted: pane.searchDocument()
            }
            CheckBox { id: matchCase; text: "区分大小写"; visible: pane.width > 880; onVisibleChanged: { if (!visible) checked = false } }
            GlowButton { text: "搜索"; compact: true; enabled: pane.shownDocument && !!searchTerm.text.trim() && !pane.busy; onClicked: pane.searchDocument() }
            GlowButton { text: "‹"; compact: true; Accessible.name: "上个匹配"; enabled: pane.matches.length > 0; onClicked: pane.moveHit(pane.hit - 1) }
            Label { text: pane.matches.length ? (pane.hit + 1) + "/" + pane.matches.length + (pane.searchLimited ? "+" : "") : "" }
            GlowButton { text: "›"; compact: true; Accessible.name: "下个匹配"; enabled: pane.matches.length > 0; onClicked: pane.moveHit(pane.hit + 1) }
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            ColumnLayout {
                Layout.preferredWidth: pane.width >= 1000 ? 193 : 157
                Layout.fillHeight: true
                Label { text: "文档导航"; color: Theme.muted; font.pixelSize: 11 }
                ComboBox {
                    id: sideMode
                    Layout.fillWidth: true
                    model: ["目录与书签", "本次批注", "搜索结果", "页面文字", "原有批注"]
                }
                StackLayout {
                    currentIndex: sideMode.currentIndex
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    ColumnLayout {
                        RowLayout {
                            GlowButton { text: "添加书签"; compact: true; enabled: pane.shownDocument && pane.bookmarks.length < 200 && pane.action !== "export"; onClicked: bookmarkDialog.open() }
                            GlowButton { text: "移除"; compact: true; enabled: pane.selectedBookmark >= 0 && pane.action !== "export"; onClicked: pane.removeItem(true, pane.selectedBookmark) }
                        }
                        ListView {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            clip: true
                            model: pane.outline.concat(pane.bookmarks)
                            ScrollBar.vertical: ScrollBar { }
                            Label { anchors.centerIn: parent; text: "暂无目录或书签"; visible: parent.count === 0 }
                            delegate: ItemDelegate {
                                required property var modelData
                                required property int index
                                width: ListView.view.width
                                text: (index < pane.outline.length ? "  ".repeat(Math.min(5, modelData.level)) : "★ ")
                                      + modelData.title + " · " + (modelData.page + 1)
                                highlighted: index - pane.outline.length === pane.selectedBookmark && pane.selectedBookmark >= 0
                                onClicked: {
                                    pane.selectedBookmark = index < pane.outline.length ? -1 : index - pane.outline.length
                                    pane.goToPage(modelData.page)
                                }
                            }
                        }
                    }
                    ColumnLayout {
                        RowLayout {
                            GlowButton {
                                text: "编辑便签"; compact: true
                                enabled: pane.selectedNote >= 0 && pane.annotations[pane.selectedNote]?.kind === "note" && pane.action !== "export"
                                onClicked: {
                                    pane.pendingNote = pane.annotations[pane.selectedNote]
                                    noteDialog.editing = true
                                    noteEdit.text = pane.pendingNote.text
                                    noteDialog.open()
                                }
                            }
                            GlowButton { text: "移除"; compact: true; enabled: pane.selectedNote >= 0 && pane.action !== "export"; onClicked: pane.removeItem(false, pane.selectedNote) }
                        }
                        ListView {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            clip: true
                            model: pane.annotations
                            ScrollBar.vertical: ScrollBar { }
                            Label { anchors.centerIn: parent; text: "暂无新增批注"; visible: parent.count === 0 }
                            delegate: ItemDelegate {
                                required property var modelData
                                required property int index
                                width: ListView.view.width
                                highlighted: pane.selectedNote === index
                                text: "第 " + (modelData.page + 1) + " 页 · " +
                                      (modelData.text || modeSelector.model[pane.modes.indexOf(modelData.kind)])
                                onClicked: { pane.selectedNote = index; pane.goToPage(modelData.page) }
                            }
                        }
                    }
                    ColumnLayout {
                        GlowButton {
                            text: "高亮当前匹配"; compact: true
                            enabled: !!pane.currentMatch && pane.currentMatch.boxes.length > 0 &&
                                     pane.annotations.length + pane.currentMatch.boxes.length <= 400 && pane.action !== "export"
                            onClicked: pane.markSearchHit()
                        }
                        ListView {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            clip: true
                            model: pane.matches
                            ScrollBar.vertical: ScrollBar { }
                            Label { anchors.centerIn: parent; text: "暂无匹配"; visible: parent.count === 0 }
                            delegate: ItemDelegate {
                                required property var modelData
                                required property int index
                                width: ListView.view.width
                                highlighted: index === pane.hit
                                text: (index + 1) + " · 第 " + (modelData.page + 1) + " 页"
                                onClicked: pane.moveHit(index)
                            }
                        }
                    }
                    ColumnLayout {
                        GlowButton {
                            text: "读取第 " + (pane.currentPage + 1) + " 页"
                            compact: true
                            enabled: pane.shownDocument && !pane.busy
                            onClicked: {
                                pane.pageText = ""
                                pane.textPage = pane.currentPage
                                pane.request("text", {page: pane.currentPage})
                            }
                        }
                        ScrollView {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            TextArea {
                                text: pane.textPage === pane.currentPage ? pane.pageText : ""
                                readOnly: true
                                selectByMouse: true
                                wrapMode: TextEdit.Wrap
                                placeholderText: pane.action === "text" ? "正在提取页面文字…" :
                                                 pane.textPage === pane.currentPage ? "该页没有可读取的文字层" :
                                                 "读取后可在这里选中并复制文字"
                            }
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
                ListView {
                    id: pages
                    anchors.fill: parent
                    anchors.margins: 8
                    visible: pane.shownDocument
                    model: pane.sizes
                    objectName: "pdfPageList"
                    reuseItems: pane.visible
                    cacheBuffer: 120
                    spacing: 12
                    clip: true
                    flickableDirection: Flickable.AutoFlickIfNeeded
                    readonly property real pageWidth: Math.max(100, (width - 18) * [1, .5, .75, 1, 1.25, 1.5, 2][zoom.currentIndex])
                    contentWidth: Math.max(width, pageWidth + 18)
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
                            width: Math.min(pages.pageWidth, 9000 * sheet.aspect)
                            height: Math.max(2, width / sheet.aspect)
                            anchors.horizontalCenter: parent.horizontalCenter
                            source: pane.images[sheet.index] || ""
                            mode: pane.action === "export" ? "read" : pane.modes[modeSelector.currentIndex]
                            ink: pane.inks[markColor.currentIndex]
                            annotations: pane.annotations.filter(item => item.page === sheet.index)
                            hitBoxes: pane.currentMatch && pane.currentMatch.page === sheet.index ? pane.currentMatch.boxes : []
                            onMarked: region => pane.mark(sheet.index, region)
                        }
                        Label { anchors.top: paper.bottom; anchors.horizontalCenter: parent.horizontalCenter; text: "第 " + (sheet.index + 1) + " 页"; font.pixelSize: 12 }
                    }
                }
            }
            Rectangle { Layout.fillHeight: true; Layout.preferredWidth: 1; color: Theme.border }
            ColumnLayout {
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
                    enabled: pane.shownDocument && pane.action !== "export"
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
            }
        }
        RowLayout {
            Label {
                Layout.fillWidth: true
                elide: Text.ElideRight
                text: pane.message || (pane.action === "search" ? "正在搜索整份 PDF…" :
                      pane.action === "export" ? "正在生成可在其他阅读器打开的副本…" :
                      pane.dirty ? "有未导出的编辑" : "")
            }
            GlowButton { text: "输出目录"; onClicked: folderDialog.open() }
            GlowButton {
                text: "导出 PDF 副本"; primary: true
                enabled: !pane.busy && (pane.annotations.length > 0 || pane.bookmarks.length > 0 || pane.originalEdits.length > 0)
                onClicked: pane.exportPdf()
            }
            GlowButton { text: "关闭"; enabled: !pane.busy || pane.action === "pages"; onClicked: pane.leave() }
        }
    }
}
