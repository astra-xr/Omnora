pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs

SurfaceDialog {
    id: pane
    required property var controller
    helpProvider: controller
    helpId: "page.library"
    required property var workspaceInputs
    required property string workspaceRevision
    required property bool temporaryBatch
    property double sourceRevision: 0
    readonly property bool inputReviewVisible: workspaceReview.visible
    signal inputsChosen(string mode, var paths)
    onShownMembersChanged: ++sourceRevision
    onSelectedMemberPathsChanged: ++sourceRevision
    signal workflowRequested(var scope, url workflowFile)
    signal previewRequested(string path)
    signal pdfPageRequested(string path, int page)
    signal audioRangeRequested(string path, real start, real end, int track)
    property string archiveDestination: controller.outputDefault
    property var libraries: []
    property string selectedId: ""
    readonly property var selected: libraries.find(row => row.id === selectedId) || null
    property string sourceFilter: ""
    readonly property var sourceKeys: ["", "projectInput", "artifact", "file"]
    readonly property var sourceNames: ["全部来源", "项目输入", "任务产物", "直接添加的文件"]
    // null includes all tags; the empty string selects untagged members.
    property var tagFilter: null
    readonly property var criteria: tagFilter === null ? ({source: sourceFilter}) : ({source: sourceFilter, tag: tagFilter})
    readonly property bool filtering: sourceFilter !== "" || tagFilter !== null
    readonly property var shownMembers: selected ? controller.filterLibraryMembers(selected.members, criteria) : []
    readonly property var savedWorkflows: selected ? (selected.savedWorkflows || []) : []
    readonly property var workflowLabels: selected ? (selected.workflowLabels || {}) : ({})
    readonly property var savedQueries: selected ? (selected.savedQueries || []) : []
    readonly property var tagOptions: {
        const labels = new Set()
        for (const member of (selected ? selected.members : []))
            for (const tag of member.tags) labels.add(tag)
        if (tagFilter) labels.add(tagFilter)
        return Array.from(labels).sort((a, b) => a.localeCompare(b))
    }
    onSelectedIdChanged: {
        ++sourceRevision
        if (studyArchive) studyArchive.leaveLibrary()
        if (memberRemoval?.visible) memberRemoval.close()
        if (dynamicCollection && dynamicCollection.visible) dynamicCollection.close()
        selectedMemberPaths = ({})
        resetFilters()
        if (searchDialog.visible) searchDialog.close()
        if (intakePreview && intakePreview.visible) intakePreview.close()
        if (labelEditor && labelEditor.visible) labelEditor.close()
        if (relocatePicker && relocatePicker.libraryId.length) relocatePicker.cancelRequest()
    }
    onCriteriaChanged: {
        ++sourceRevision
        selectedMemberPaths = ({})
        if (searchDialog && searchDialog.visible && !searchDialog.restoringScope) searchDialog.close()
    }
    onClosed: {
        if (workspaceReview.visible) workspaceReview.close()
        if (searchDialog.visible) searchDialog.close()
        if (tagEditor.visible) tagEditor.close()
        if (memberRemoval.visible) memberRemoval.close()
        if (referenceCheck.visible) referenceCheck.close()
        studyArchive.leaveLibrary()
        if (intakePreview.visible) intakePreview.close()
        if (relocatePicker.libraryId.length) relocatePicker.cancelRequest()
        if (labelEditor.visible) labelEditor.close()
        if (favoriteList.visible) favoriteList.close()
        if (comparison.visible) comparison.close()
        if (dynamicCollection.visible) dynamicCollection.close()
    }
    property string sourceProject: ""
    property string sourceTask: ""
    property string sourcePath: ""
    property string resultTask: ""
    property var resultPaths: []
    property var selectedMemberPaths: ({})
    readonly property var selectedMembers: Object.keys(selectedMemberPaths)
    property string message: ""
    title: "本地资料库"
    modal: true
    anchors.centerIn: Overlay.overlay
    width: Math.min(parent.width - 32, 900)
    height: Math.min(parent.height - 32, 580)

    function resetFilters() {
        sourceFilter = ""
        tagFilter = null
    }
    function refresh(keepSearch) {
        if (!keepSearch && searchDialog.visible) searchDialog.close()
        const result = controller.libraryView()
        libraries = result.libraries || []
        if (!libraries.some(row => row.id === selectedId))
            selectedId = libraries.length ? libraries[0].id : ""
        const shown = new Set(Array.from(shownMembers, member => member.assetId))
        const retained = {}
        for (const asset of selectedMembers) {
            if (shown.has(asset)) retained[asset] = selectedMemberPaths[asset]
        }
        selectedMemberPaths = retained
        if (result.error) message = result.error
        return !result.error
    }
    function show(project, task, path) {
        resetFilters()
        sourceProject = project
        sourceTask = task
        sourcePath = path
        resultTask = ""
        resultPaths = []
        selectedMemberPaths = ({})
        message = ""
        nameField.clear()
        refresh()
        open()
    }
    function create(name) {
        const result = controller.createLibrary(name)
        message = result.error || ""
        if (result.error) return false
        selectedId = result.id
        nameField.clear()
        return refresh()
    }
    // Resolves the catalog again, but never opens or reads the workflow file.
    function showFavoriteCommand(libraryId, path) {
        show("", "", "")
        if (!libraries.some(row => row.id === libraryId)) {
            if (!message) message = "该工作流所属的资料库已不存在"
            return false
        }
        selectedId = libraryId
        const index = savedWorkflows.indexOf(path)
        favoriteList.highlightedPath = index >= 0 ? path : ""
        if (index < 0) message = "该工作流收藏已不存在或位置已更改"
        favoriteList.open()
        Qt.callLater(() => {
            if (!favoriteList.visible || selectedId !== libraryId || favoriteList.highlightedPath !== path)
                return
            const currentIndex = savedWorkflows.indexOf(path)
            if (currentIndex >= 0)
                workflowList.positionViewAtIndex(currentIndex, ListView.Contain)
        })
        return index >= 0
    }
    function showTaskResults(task, paths) {
        show("", "", "")
        resultTask = task
        resultPaths = paths
    }
    function add(paths, project, task) {
        const error = controller.addLibraryMembers(selectedId, paths, project, task)
        message = error || "已加入资料库"
        return refresh() && !error
    }
    function addTaskResults() {
        return !!resultTask && previewImport(resultPaths, resultTask)
    }
    function openStudyArchive() {
        if (!selected) return
        const useSelection = selectedMembers.length > 0
        const paths = useSelection ? resolveSelectedMembers(selectedScope()) : []
        if (!selected || (useSelection && !paths.length)) return
        studyArchive.show(selectedId, selected.name, archiveDestination, paths)
    }
    function previewImport(paths, task, study = false) {
        if (!selected || !paths.length) return false
        intakePreview.study = study
        intakePreview.libraryId = selectedId
        intakePreview.libraryName = selected.name
        intakePreview.taskId = task
        intakePreview.paths = Array.from(paths)
        intakePreview.open()
        intakePreview.scan()
        return true
    }
    function selectMember(asset, checked) {
        const selection = Object.assign({}, selectedMemberPaths)
        if (checked) {
            const member = shownMembers.find(row => row.assetId === asset)
            if (!member || selection[asset] === member.path) return
            selection[asset] = member.path
        } else {
            delete selection[asset]
        }
        selectedMemberPaths = selection
    }
    function toggleVisibleSelection() {
        const selection = {}
        if (selectedMembers.length !== shownMembers.length) {
            for (const member of shownMembers) selection[member.assetId] = member.path
        }
        selectedMemberPaths = selection
    }
    function selectedScope() {
        return {id: selectedId, filter: criteria, shown: Array.from(shownMembers, member => member.assetId),
            selection: selectedMemberPaths}
    }
    function resolveSelectedMembers(scope) {
        const result = controller.selectedLibraryInputs(scope.id, scope.filter, scope.shown, scope.selection)
        if (result.error || !result.paths.length) {
            message = result.error || "当前没有可载入的所选成员"
            selectedMemberPaths = ({})
            refresh()
            return []
        }
        return Array.from(result.paths, path => String(path))
    }
    function useSelectedMembers() {
        return offerWorkspaceInputs("selected", "")
    }

    function workspaceScope(mode, asset) {
        if (!visible || !selected ||
                (mode !== "selected" && mode !== "single" && mode !== "visible")) return null
        const source = selectedScope()
        const selection = Object.create(null)
        if (mode === "selected") {
            for (const id of Object.keys(source.selection)) selection[id] = String(source.selection[id])
        } else {
            for (const member of shownMembers)
                if (mode === "visible" || member.assetId === asset) selection[member.assetId] = String(member.path)
        }
        return {mode, asset, id: selectedId, filter: Object.assign({}, criteria),
            shown: source.shown.slice(), selection}
    }

    function offerWorkspaceInputs(mode, asset) {
        if (workspaceReview.visible) return false
        const scope = workspaceScope(mode, asset)
        if (!scope) return false
        const error = workspaceReview.offer(scope)
        if (!error) return true
        // On initial failure make changes discoverable, without silently
        // consenting to a relocated checked item's new path.
        refresh(true)
        message = error
        return false
    }

    LibraryInputReview {
        id: workspaceReview
        controller: pane.controller
        workspaceInputs: pane.workspaceInputs
        workspaceRevision: pane.workspaceRevision
        temporaryBatch: pane.temporaryBatch
        sourceRevision: pane.sourceRevision
        sourceOpen: pane.visible
        currentSource: (mode, asset) => pane.workspaceScope(mode, asset)
        onRefreshRequested: {
            if (pane.refresh(true))
                pane.message = qsTr("已刷新列表。位置变化的成员请取消勾选后重新选择。")
        }
        onTransferred: (mode, paths) => { pane.close(); pane.inputsChosen(mode, paths) }
    }
    function previewSavedWorkflow(url, scope) {
        if (!resolveSelectedMembers(scope).length) return false
        workflowRequested(scope, url)
        return true
    }
    function openFavoriteWorkflow(path) {
        const result = controller.libraryWorkflow(selectedId, path)
        if (result.error) {
            message = result.error
            return false
        }
        const scope = selectedScope() // never remember an earlier member selection
        scope.favoritePath = path
        if (!resolveSelectedMembers(scope).length) return false
        favoriteList.close()
        workflowRequested(scope, result.url)
        return true
    }
    // A picker may outlive its delegate. Bind acceptance to the library and
    // original path at the time it opened, not the current selection.
    function finishRelocateWorkflow(libraryId, oldPath, url) {
        if (!libraryId || selectedId !== libraryId || !oldPath) return false
        const error = controller.relocateLibraryWorkflow(libraryId, oldPath, url)
        message = error || "收藏位置已更新，未运行工作流。勾选本次成员后可重新预演。"
        return refresh() && !error
    }
    function favoriteDisplayName(path) {
        return workflowLabels[path] || path.substring(path.lastIndexOf("/") + 1)
    }
    function openFavoriteLabel(path) {
        if (!selectedId || !savedWorkflows.includes(path)) return false
        labelEditor.libraryId = selectedId
        labelEditor.originalPath = path
        labelField.text = workflowLabels[path] || ""
        labelEditor.open()
        return true
    }
    function saveFavoriteLabel(libraryId, path, label) {
        if (!libraryId || selectedId !== libraryId || !path) return false
        const error = controller.setLibraryWorkflowLabel(libraryId, path, label)
        message = error || "收藏名称已更新，原文件未更改"
        return refresh() && !error
    }
    function forgetFavoriteWorkflow(path) {
        const error = controller.forgetLibraryWorkflow(selectedId, path)
        message = error || "已移除收藏，原工作流文件未更改"
        return refresh() && !error
    }
    function removeMember(asset) {
        const row = shownMembers.find(member => member.assetId === asset)
        return !!selected && !!row && memberRemoval.offer(selectedId, selected.name, row)
    }
    function removeLibrary(id) {
        const error = controller.removeLibrary(id)
        message = error || ""
        return refresh() && !error
    }
    function useMembers(asset, preview) {
        if (!preview) return offerWorkspaceInputs(asset ? "single" : "visible", asset)
        const result = !asset && filtering ?
            controller.filteredLibraryInputs(selectedId, criteria, Array.from(shownMembers, member => member.assetId)) :
            controller.libraryInputs(selectedId, asset)
        if (result.error || !result.paths.length) {
            message = result.error || (filtering ? "没有符合筛选条件的成员" : "资料库还没有成员")
            refresh()
            return false
        }
        close()
        previewRequested(result.paths[0])
        return true
    }

    function openBodySearch() {
        return openSearch(false)
    }
    function openSearch(metadata, batch = null) {
        if (!refresh() || !selected) return false
        if (batch && batch.library !== selectedId) {
            message = "目标库已变化，请重新选择。"
            return false
        }
        searchDialog.batch = batch
        searchDialog.batchOnly = !!batch
        searchDialog.metadata = metadata
        searchDialog.indexEnabled = !!selected.indexEnabled
        searchDialog.open()
        return true
    }

    SurfaceDialog {
        id: searchDialog
        helpProvider: pane.controller
        helpId: "page.library"
        objectName: "libraryBodySearch"
        property bool pending: false
        property bool metadata: false
        property bool indexEnabled: false
        property var batch: null
        property bool batchOnly: false
        readonly property var searchFilter: batchOnly ?
            Object.assign({}, pane.criteria, {studyBatch: batch}) : pane.criteria
        property bool restoringScope: false
        property string selectedQueryId: ""
        readonly property bool hasConditions: metadata ?
            [fileName.text, pathFragment.text, extension.text, minBytes.text, maxBytes.text, startDate.text, endDate.text]
                .some(value => !!value.trim()) || noExtension.checked :
            !!libraryQuery.text.trim()
        property var hits: []
        property var selectedRows: []
        property string studyRevision: ""
        property bool partial: false
        onHitsChanged: {
            selectedRows = []
            if (studyRevision) pane.controller.discardStudyReview(studyRevision)
            studyRevision = ""
            partial = false
        }
        function selectRow(index, select) {
            if (index < 0 || index >= hits.length || !studyRevision) return
            const keep = selectedRows.filter(i => i !== index)
            selectedRows = select ? keep.concat(index).sort((a, b) => a - b) : keep
        }
        property var issues: []
        property string notice: ""
        title: metadata ? "查找资料库文件" : "搜索资料库正文"
        modal: true
        anchors.centerIn: Overlay.overlay
        width: Math.min(parent.width - 32, 780)
        height: Math.min(parent.height - 32, metadata ? 580 : 520)
        onOpened: (metadata ? fileName : libraryQuery).forceActiveFocus()
        onClosed: {
            stop()
            batchOnly = false
            batch = null
            queryNameDialog.close()
            deleteQueryDialog.close()
            hits = []
            issues = []
            notice = ""
            selectedQueryId = ""
            libraryQuery.clear()
            fileName.clear()
            pathFragment.clear()
            extension.clear()
            noExtension.checked = false
            minBytes.clear()
            maxBytes.clear()
            startDate.clear()
            endDate.clear()
        }
        function memberIds() {
            return Array.from(pane.shownMembers, member => member.assetId)
        }
        function fileConditions() {
            return {
                name: fileName.text, pathFragment: pathFragment.text,
                extension: noExtension.checked ? "" : extension.text, noExtension: noExtension.checked,
                minBytes: minBytes.text, maxBytes: maxBytes.text,
                startDate: startDate.text, endDate: endDate.text
            }
        }
        function saveQuery(name) {
            const libraryId = pane.selectedId
            const result = pane.controller.saveLibraryQuery(libraryId, name, pane.criteria, fileConditions())
            if (result.error) {
                queryNameDialog.notice = result.error
                return false
            }
            queryNameDialog.close()
            if (!pane.refresh(true) || pane.selectedId !== libraryId) return false
            selectedQueryId = result.id
            notice = "已保存查询"
            return true
        }
        function replayQuery(id) {
            if (pending || pane.controller.inspecting) return false
            const libraryId = pane.selectedId
            if (!pane.refresh(true) || pane.selectedId !== libraryId) return false
            const saved = pane.savedQueries.find(query => query.id === id)
            if (!saved) {
                selectedQueryId = ""
                hits = []
                issues = []
                notice = "这条查询已移除"
                return false
            }
            selectedQueryId = id
            restoringScope = true
            pane.sourceFilter = saved.filter.source
            pane.tagFilter = saved.filter.tag === undefined ? null : saved.filter.tag
            restoringScope = false
            const fields = saved.fields
            fileName.text = fields.name || ""
            pathFragment.text = fields.pathFragment || ""
            extension.text = fields.extension || ""
            noExtension.checked = !!fields.noExtension
            minBytes.text = fields.minBytes || ""
            maxBytes.text = fields.maxBytes || ""
            startDate.text = fields.startDate || ""
            endDate.text = fields.endDate || ""
            return search("")
        }
        function deleteQuery(id) {
            const error = pane.controller.removeLibraryQuery(pane.selectedId, id)
            const refreshed = pane.refresh(true)
            if (!error) selectedQueryId = ""
            notice = error || (refreshed ? "已删除保存的查询" : pane.message)
            return !error && refreshed
        }
        function search(query) {
            if (pending) return false
            hits = []
            issues = []
            const error = metadata ? pane.controller.findLibraryFiles(pane.selectedId, pane.criteria, memberIds(), fileConditions()) :
                pane.controller.searchLibrary(pane.selectedId, searchFilter, memberIds(), query)
            pending = !error
            notice = error || (metadata ? "正在查找成员文件…" :
                indexEnabled && !batchOnly ? "正在校验文件并更新资料库索引…" : "正在读取成员正文…")
            return pending
        }
        function changeIndex(enabled, clear) {
            if (batchOnly) return false
            const error = pane.controller.configureLibraryIndex(pane.selectedId, enabled, clear)
            if (!error) {
                indexEnabled = enabled
                hits = []
                issues = []
            }
            notice = error || (enabled ? (clear ? "已清除缓存，下次搜索时重建" : "已开启，下次搜索时建立索引") : "已关闭并清除本库索引")
            return !error
        }
        function conditionsEdited() {
            hits = []
            issues = []
            notice = ""
        }
        function stop() {
            if (pending) {
                pending = false
                pane.controller.cancelProjectSearch()
                notice = "已停止搜索"
            }
        }
        function openHit(hit) {
            const error = pane.controller.validateLibraryHit(pane.selectedId, searchFilter, memberIds(), hit)
            if (error) {
                hits = []
                issues = []
                notice = error
                return false
            }
            close()
            pane.close()
            if (hit.suffix === "pdf" && hit.page > 0) pane.pdfPageRequested(hit.path, hit.page - 1)
            else pane.previewRequested(hit.path)
            return true
        }
        function openOrigin(hit) {
            const target = pane.controller.libraryHitOrigin(pane.selectedId, searchFilter, memberIds(), hit)
            if (target.error) {
                notice = target.error
                return false
            }
            close()
            pane.close()
            if (target.kind === "pdf") pane.pdfPageRequested(target.path, target.page - 1)
            else if (target.kind === "transcript") pane.audioRangeRequested(target.path, target.start, target.end, target.track)
            else pane.previewRequested(target.path)
            return true
        }
        SurfaceDialog {
            id: queryNameDialog
            objectName: "saveLibraryQueryDialog"
            property string notice: ""
            title: "保存当前查询"
            modal: true
            anchors.centerIn: Overlay.overlay
            width: Math.min(parent.width - 32, 460)
            onOpened: queryName.forceActiveFocus()
            function show() {
                notice = ""
                queryName.clear()
                open()
            }
            contentItem: ColumnLayout {
                Label {
                    Layout.fillWidth: true
                    text: searchDialog.scopeLabel
                    textFormat: Text.PlainText
                    wrapMode: Text.WrapAnywhere
                }
                TextField {
                    id: queryName
                    objectName: "savedLibraryQueryName"
                    Layout.fillWidth: true
                    placeholderText: "查询名称"
                    maximumLength: 60
                    onAccepted: if (saveQueryButton.enabled) searchDialog.saveQuery(text)
                }
                Label {
                    Layout.fillWidth: true
                    visible: !!text
                    text: queryNameDialog.notice
                    textFormat: Text.PlainText
                    color: Theme.warning
                    wrapMode: Text.WordWrap
                }
                RowLayout {
                    Layout.alignment: Qt.AlignRight
                    GlowButton { text: "取消"; onClicked: queryNameDialog.close() }
                    GlowButton {
                        id: saveQueryButton
                        objectName: "confirmSaveLibraryQuery"
                        text: "保存查询"
                        primary: true
                        enabled: !!queryName.text.trim()
                        onClicked: searchDialog.saveQuery(queryName.text)
                    }
                }
            }
        }
        Dialog {
            id: deleteQueryDialog
            property string queryId: ""
            title: "删除保存的查询"
            implicitWidth: 350
            modal: true
            anchors.centerIn: Overlay.overlay
            footer: GlassDialogButtons {}
            standardButtons: Dialog.Discard | Dialog.Cancel
            Label { text: "删除后无法从列表复跑这组条件。"; wrapMode: Text.WordWrap }
            onDiscarded: searchDialog.deleteQuery(queryId)
        }
        readonly property string scopeLabel: (pane.selected ? pane.selected.name : "") + " · " +
            pane.sourceNames[pane.sourceKeys.indexOf(pane.sourceFilter)] + " · " +
            (pane.tagFilter === null ? "全部标签" : (pane.tagFilter || "未标记"))
        Connections {
            target: pane.controller
            function onLibrarySearchReady(libraryId, result, error) {
                if (!searchDialog.pending || libraryId !== pane.selectedId) return
                searchDialog.pending = false
                searchDialog.hits = result.matches || []
                searchDialog.studyRevision = result.studyRevision || ""
                searchDialog.partial = !!(result.limited || result.skipped)
                searchDialog.issues = result.issues || []
                const counts = result.indexed ? "复用 " + result.reused + " 份 · 提取 " + (result.scanned - result.reused) + " 份" :
                    (searchDialog.metadata ? "已检查 " : "已读取 ") + result.scanned + " 份"
                searchDialog.notice = error || counts + " · 命中 " + searchDialog.hits.length + " 项" +
                    (result.skipped ? " · 跳过 " + result.skipped + " 项" : "") +
                    (result.limited ? " · 已达到搜索上限，显示部分结果" : "")
            }
        }
        StudyReview {
            id: review
            objectName: "studyReview"
            parent: pane.Overlay.overlay
            controller: pane.controller
            libraryId: pane.selectedId
            revision: searchDialog.studyRevision
            keyword: libraryQuery.text.trim()
            hits: searchDialog.hits
            selectedRows: searchDialog.selectedRows
            partial: searchDialog.partial
            batchOnly: searchDialog.batchOnly
            onVisit: (hit, origin) => {
                if (!(origin ? searchDialog.openOrigin(hit) : searchDialog.openHit(hit)))
                    review.notice = searchDialog.notice
            }
        }
        contentItem: ColumnLayout {
            RowLayout {
                Layout.fillWidth: true
                Label {
                    Layout.fillWidth: true
                    text: searchDialog.batchOnly && searchDialog.batch ?
                        (pane.selected?.name || "") + " · 仅本次入库的 " +
                        Object.keys(searchDialog.batch.selection).length + " 份副本" :
                        searchDialog.scopeLabel + " · " + pane.shownMembers.length + " 个引用"
                    textFormat: Text.PlainText
                    elide: Text.ElideMiddle
                }
                GlowButton {
                    objectName: "toggleStudySearchScope"
                    visible: !!searchDialog.batch
                    enabled: !searchDialog.pending && !pane.controller.inspecting
                    text: searchDialog.batchOnly ? "切到全库" : "只搜本批"
                    compact: true
                    onClicked: {
                        searchDialog.conditionsEdited()
                        searchDialog.batchOnly = !searchDialog.batchOnly
                        libraryQuery.forceActiveFocus()
                    }
                }
            }
            RowLayout {
                visible: searchDialog.metadata && pane.savedQueries.length > 0
                enabled: !searchDialog.pending && !pane.controller.inspecting
                Layout.fillWidth: true
                ComboBox {
                    id: savedPicker
                    objectName: "savedLibraryQueryPicker"
                    Layout.fillWidth: true
                    model: pane.savedQueries
                    textRole: "name"
                    currentIndex: pane.savedQueries.findIndex(query => query.id === searchDialog.selectedQueryId)
                    displayText: currentIndex < 0 ? "选择已保存的查询" : currentText
                    onActivated: index => searchDialog.selectedQueryId = pane.savedQueries[index].id
                }
                GlowButton {
                    objectName: "replaySavedLibraryQuery"
                    text: "复跑查询"
                    compact: true
                    enabled: savedPicker.currentIndex >= 0
                    onClicked: searchDialog.replayQuery(searchDialog.selectedQueryId)
                }
                GlowButton {
                    text: "删除查询"
                    compact: true
                    enabled: savedPicker.currentIndex >= 0
                    onClicked: {
                        deleteQueryDialog.queryId = searchDialog.selectedQueryId
                        deleteQueryDialog.open()
                    }
                }
            }
            GridLayout {
                visible: searchDialog.metadata
                enabled: !searchDialog.pending
                columns: 2
                Layout.fillWidth: true
                Label { text: "文件名" }
                TextField {
                    id: fileName
                    objectName: "libraryFindName"
                    Layout.fillWidth: true
                    placeholderText: "文件名中的文字"
                    maximumLength: 255
                    onTextChanged: searchDialog.conditionsEdited()
                    onAccepted: if (searchButton.enabled) searchDialog.search("")
                }
                Label { text: "路径" }
                TextField {
                    id: pathFragment
                    objectName: "libraryFindPath"
                    Layout.fillWidth: true
                    placeholderText: "文件路径中的文字"
                    maximumLength: 1024
                    onTextChanged: searchDialog.conditionsEdited()
                    onAccepted: if (searchButton.enabled) searchDialog.search("")
                }
                Label { text: "扩展名" }
                RowLayout {
                    Layout.fillWidth: true
                    TextField {
                        id: extension
                        objectName: "libraryFindExtension"
                        Layout.fillWidth: true
                        enabled: !noExtension.checked
                        placeholderText: "例如 .pdf"
                        maximumLength: 40
                        onTextChanged: searchDialog.conditionsEdited()
                        onAccepted: if (searchButton.enabled) searchDialog.search("")
                    }
                    CheckBox {
                        id: noExtension
                        objectName: "libraryFindNoExtension"
                        text: "无扩展名"
                        onCheckedChanged: searchDialog.conditionsEdited()
                    }
                }
                Label { text: "大小（字节）" }
                RowLayout {
                    Layout.fillWidth: true
                    TextField {
                        id: minBytes
                        objectName: "libraryFindMinBytes"
                        Layout.fillWidth: true
                        placeholderText: "最小字节数"
                        Accessible.name: placeholderText
                        maximumLength: 19
                        inputMethodHints: Qt.ImhDigitsOnly
                        onTextChanged: searchDialog.conditionsEdited()
                        onAccepted: if (searchButton.enabled) searchDialog.search("")
                    }
                    Label { text: "至" }
                    TextField {
                        id: maxBytes
                        objectName: "libraryFindMaxBytes"
                        Layout.fillWidth: true
                        placeholderText: "最大字节数"
                        Accessible.name: placeholderText
                        maximumLength: 19
                        inputMethodHints: Qt.ImhDigitsOnly
                        onTextChanged: searchDialog.conditionsEdited()
                        onAccepted: if (searchButton.enabled) searchDialog.search("")
                    }
                }
                Label { text: "修改日期" }
                RowLayout {
                    Layout.fillWidth: true
                    TextField {
                        id: startDate
                        objectName: "libraryFindStartDate"
                        Layout.fillWidth: true
                        placeholderText: "起始 YYYY-MM-DD"
                        Accessible.name: placeholderText
                        maximumLength: 10
                        onTextChanged: searchDialog.conditionsEdited()
                        onAccepted: if (searchButton.enabled) searchDialog.search("")
                    }
                    Label { text: "至" }
                    TextField {
                        id: endDate
                        objectName: "libraryFindEndDate"
                        Layout.fillWidth: true
                        placeholderText: "结束 YYYY-MM-DD"
                        Accessible.name: placeholderText
                        maximumLength: 10
                        onTextChanged: searchDialog.conditionsEdited()
                        onAccepted: if (searchButton.enabled) searchDialog.search("")
                    }
                }
            }
            RowLayout {
                TextField {
                    id: libraryQuery
                    objectName: "libraryBodyQuery"
                    visible: !searchDialog.metadata
                    Layout.fillWidth: true
                    readOnly: searchDialog.pending
                    onTextEdited: searchDialog.conditionsEdited()
                    placeholderText: searchDialog.batchOnly ? "搜索本次加入的 PDF 正文" : "搜索 PDF 文字层、DOCX 或文本"
                    maximumLength: 255
                    onAccepted: if (searchButton.enabled) searchDialog.search(text)
                }
                GlowButton {
                    id: searchButton
                    objectName: "runLibraryBodySearch"
                    text: "搜索"
                    primary: true
                    enabled: searchDialog.hasConditions && pane.shownMembers.length > 0 && !pane.controller.inspecting
                    onClicked: searchDialog.search(libraryQuery.text)
                }
                GlowButton { text: "停止"; visible: searchDialog.pending; onClicked: searchDialog.stop() }
                GlowButton {
                    objectName: "openSaveLibraryQuery"
                    text: "保存当前查询…"
                    visible: searchDialog.metadata
                    enabled: searchDialog.hasConditions && !searchDialog.pending
                    onClicked: queryNameDialog.show()
                }
            }
            Label {
                Layout.fillWidth: true
                text: searchDialog.notice || (searchDialog.metadata ? "范围包含上下界，也可只填一端。修改日期按本机日期计算。" :
                    "关闭此窗口即清除搜索词和命中片段。")
                textFormat: Text.PlainText
                wrapMode: Text.WrapAnywhere
            }
            ComboBox {
                Layout.fillWidth: true
                visible: searchDialog.issues.length > 0
                model: searchDialog.issues.map(issue => issue.path + " · " + issue.reason)
                displayText: "查看跳过原因 · " + currentText
            }
            RowLayout {
                visible: !searchDialog.metadata && !!searchDialog.studyRevision
                Layout.fillWidth: true
                GlowButton {
                    objectName: "selectStudyHits"
                    compact: true
                    text: searchDialog.selectedRows.length === searchDialog.hits.length ? "清空勾选" : "全选命中"
                    onClicked: searchDialog.selectedRows = searchDialog.selectedRows.length === searchDialog.hits.length
                        ? [] : Array.from(searchDialog.hits, (_, i) => i)
                }
                Label {
                    Layout.fillWidth: true
                    color: Theme.secondary
                    text: "已勾选 " + searchDialog.selectedRows.length + " 条"
                }
                GlowButton {
                    objectName: "openStudyReview"
                    text: "复习清单…"
                    compact: true
                    enabled: !!searchDialog.selectedRows.length && !pane.controller.inspecting
                    onClicked: review.begin()
                }
            }
            SearchHitList {
                selectable: !!searchDialog.studyRevision
                selectedRows: searchDialog.selectedRows
                onSelectionChangedByUser: (index, checked) => searchDialog.selectRow(index, checked)
                Layout.fillWidth: true
                Layout.fillHeight: true
                model: searchDialog.hits
                inspectionBusy: pane.controller.inspecting
                onHitChosen: hit => searchDialog.openHit(hit)
                onOriginChosen: hit => searchDialog.openOrigin(hit)
            }
            Label {
                Layout.fillWidth: true
                visible: !searchDialog.metadata
                wrapMode: Text.WordWrap
                text: searchDialog.batchOnly ? "本批直接检索，不读取或更新资料库的长期索引。" :
                    "开启后在本机保存当前搜索范围的正文。切换筛选并搜索会更新缓存范围。"
                color: Theme.secondary
            }
            RowLayout {
                visible: !searchDialog.metadata && !searchDialog.batchOnly
                GlowButton {
                    text: searchDialog.indexEnabled ? "关闭并清除索引" : "开启本库索引"
                    enabled: !pane.controller.inspecting
                    onClicked: searchDialog.changeIndex(!searchDialog.indexEnabled, false)
                }
                GlowButton {
                    text: "重建索引"
                    visible: searchDialog.indexEnabled
                    enabled: !pane.controller.inspecting
                    onClicked: searchDialog.changeIndex(true, true)
                }
            }
            GlowButton { Layout.alignment: Qt.AlignRight; text: "返回资料库"; onClicked: pane.refresh() }
        }
    }

    SurfaceDialog {
        id: dynamicCollection
        helpProvider: pane.controller
        helpId: "page.library"
        objectName: "libraryDynamicCollection"
        title: "动态集合"
        modal: true
        anchors.centerIn: Overlay.overlay
        width: Math.min(parent.width - 32, 750)
        height: Math.min(parent.height - 32, 520)
        property string libraryId: ""
        property string queryId: ""
        property var hits: []
        property var issues: []
        property string notice: ""
        property bool pending: false

        function show() {
            if (!pane.refresh() || !pane.selected || !pane.savedQueries.length || pane.controller.inspecting)
                return false
            libraryId = pane.selectedId
            recentDays.value = 0
            queryId = pane.savedQueries[0].id
            open()
            return reload()
        }
        function reload() {
            const shownLibrary = libraryId
            const shownQuery = queryId
            hits = []
            issues = []
            notice = ""
            if (!shownQuery || !shownLibrary || shownLibrary !== pane.selectedId || pending)
                return false
            const error = pane.controller.openLibraryCollection(shownLibrary, shownQuery, recentDays.value)
            pending = !error
            notice = error || "正在按保存条件查找当前文件…"
            return pending
        }
        function cancel() {
            if (!pending) return
            pending = false
            pane.controller.cancelProjectSearch()
            notice = "已停止刷新"
        }
        function openHit(hit) {
            if (!libraryId || libraryId !== pane.selectedId || pending) return false
            const error = pane.controller.validateLibraryCollectionHit(libraryId, queryId, hit)
            if (error) {
                hits = []
                notice = error
                return false
            }
            close()
            pane.close()
            pane.previewRequested(hit.path)
            return true
        }
        onClosed: {
            cancel()
            hits = []
            issues = []
            libraryId = ""
            queryId = ""
        }
        Connections {
            target: pane.controller
            function onLibraryCollectionReady(libraryId, queryId, result, error) {
                if (!dynamicCollection.visible || !dynamicCollection.pending ||
                    libraryId !== dynamicCollection.libraryId || queryId !== dynamicCollection.queryId ||
                    libraryId !== pane.selectedId) return
                dynamicCollection.pending = false
                dynamicCollection.hits = result.matches || []
                dynamicCollection.issues = result.issues || []
                dynamicCollection.notice = error || ("已检查 " + result.scanned + " 份 · 命中 " +
                    dynamicCollection.hits.length + " 项" +
                    (result.skipped ? " · 跳过 " + result.skipped + " 项" : "") +
                    (result.limited ? " · 已达到上限，显示部分结果" : ""))
            }
        }
        contentItem: ColumnLayout {
            Label {
                Layout.fillWidth: true
                text: "每次打开或刷新都会按原查询重新计算，不复制文件、不修改资料库筛选。"
                wrapMode: Text.Wrap
            }
            RowLayout {
                Layout.fillWidth: true
                ComboBox {
                    objectName: "dynamicCollectionQuery"
                    Layout.fillWidth: true
                    model: pane.savedQueries
                    textRole: "name"
                    currentIndex: pane.savedQueries.findIndex(query => query.id === dynamicCollection.queryId)
                    enabled: !dynamicCollection.pending && !pane.controller.inspecting
                    onActivated: index => {
                        dynamicCollection.queryId = pane.savedQueries[index].id
                        dynamicCollection.reload()
                    }
                }
                GlowButton {
                    objectName: "refreshDynamicCollection"
                    text: "刷新"
                    enabled: !!dynamicCollection.queryId && !dynamicCollection.pending && !pane.controller.inspecting
                    onClicked: dynamicCollection.reload()
                }
                GlowButton { text: "停止"; visible: dynamicCollection.pending; onClicked: dynamicCollection.cancel() }
            }
            RowLayout {
                Label { text: "最近修改天数（0 不限）" }
                SpinBox {
                    id: recentDays
                    objectName: "dynamicCollectionRecentDays"
                    from: 0
                    to: 365
                    editable: true
                    enabled: !dynamicCollection.pending && !pane.controller.inspecting
                    onValueModified: {
                        dynamicCollection.hits = []
                        dynamicCollection.issues = []
                        dynamicCollection.notice = "最近天数已变更，请刷新集合"
                    }
                }
                Label {
                    Layout.fillWidth: true
                    text: "以本机日期计算，与已保存的日期条件同时生效。"
                    wrapMode: Text.Wrap
                    color: Theme.secondary
                }
            }
            Label {
                Layout.fillWidth: true
                text: dynamicCollection.notice
                textFormat: Text.PlainText
                wrapMode: Text.WrapAnywhere
            }
            ComboBox {
                Layout.fillWidth: true
                visible: dynamicCollection.issues.length > 0
                model: dynamicCollection.issues
                textRole: "reason"
                displayText: "查看跳过原因 · " + currentText
            }
            SearchHitList {
                objectName: "dynamicCollectionHits"
                Layout.fillWidth: true
                Layout.fillHeight: true
                model: dynamicCollection.hits
                inspectionBusy: pane.controller.inspecting
                onHitChosen: hit => dynamicCollection.openHit(hit)
            }
        }
        footer: RowLayout {
            Item { Layout.fillWidth: true }
            GlowButton { text: "返回资料库"; onClicked: dynamicCollection.close() }
        }
    }

    function editTags(asset) {
        tagEditor.libraryId = selectedId
        tagEditor.assetId = asset
        tagEditor.batchIds = asset ? [] : selectedMembers.slice()
        tagEditor.notice = ""
        tagInput.clear()
        tagEditor.open()
    }
    function changeTag(label, add) {
        const assets = tagEditor.assetId ? [tagEditor.assetId] : tagEditor.batchIds
        const error = controller.changeMemberTags(tagEditor.libraryId, assets, label, add)
        tagEditor.notice = error || (tagEditor.batch ? (add ? "已添加标签" : "已移除标签") : "")
        if (error) return false
        if (add || tagEditor.batch) tagInput.clear()
        return refresh()
    }
    SurfaceDialog {
        id: tagEditor
        helpProvider: pane.controller
        helpId: "page.library"
        objectName: "libraryTagEditor"
        property string libraryId: ""
        property string assetId: ""
        property var batchIds: []
        readonly property bool batch: batchIds.length > 0
        property string notice: ""
        readonly property var member: pane.selected && pane.selectedId === libraryId ?
            pane.selected.members.find(item => item.assetId === assetId) : null
        title: batch ? "批量标签" : "本库成员标签"
        modal: true
        anchors.centerIn: Overlay.overlay
        width: Math.min(parent.width - 32, 520)
        height: Math.min(parent.height - 32, batch ? 220 : 380)
        onOpened: tagInput.forceActiveFocus()
        contentItem: ColumnLayout {
            Label {
                Layout.fillWidth: true
                text: tagEditor.batch ? "对选中的 " + tagEditor.batchIds.length + " 项资料操作" :
                    tagEditor.member ? tagEditor.member.path : "成员已移出资料库"
                textFormat: Text.PlainText
                elide: Text.ElideMiddle
            }
            RowLayout {
                TextField {
                    id: tagInput
                    objectName: "libraryTagInput"
                    Layout.fillWidth: true
                    maximumLength: 40
                    placeholderText: "输入一个标签"
                    onAccepted: if (addTag.enabled) pane.changeTag(text, true)
                }
                GlowButton {
                    id: addTag
                    objectName: "libraryAddTag"
                    text: "添加标签"
                    enabled: (tagEditor.batch || !!tagEditor.member) && !!tagInput.text.trim()
                    onClicked: pane.changeTag(tagInput.text, true)
                }
                GlowButton {
                    objectName: "libraryBatchRemoveTag"
                    text: "移除标签"
                    visible: tagEditor.batch
                    enabled: !!tagInput.text.trim()
                    onClicked: pane.changeTag(tagInput.text, false)
                }
            }
            ListView {
                id: tagList
                visible: !tagEditor.batch
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                ScrollBar.vertical: ScrollBar {}
                model: tagEditor.member ? tagEditor.member.tags : []
                delegate: RowLayout {
                    id: tagRow
                    required property string modelData
                    width: tagList.width - 10
                    Label { Layout.fillWidth: true; text: tagRow.modelData; textFormat: Text.PlainText; elide: Text.ElideRight }
                    GlowButton { text: "移除"; compact: true; onClicked: pane.changeTag(tagRow.modelData, false) }
                }
            }
            Label { text: tagEditor.notice; visible: !!text; textFormat: Text.PlainText; wrapMode: Text.WrapAnywhere; Layout.fillWidth: true }
        }
        footer: RowLayout {
            Item { Layout.fillWidth: true }
            GlowButton { text: "完成"; onClicked: tagEditor.close() }
        }
    }
    FileDialog {
        id: picker
        fileMode: FileDialog.OpenFiles
        onAccepted: pane.previewImport(Array.from(selectedFiles, url => pane.controller.localPath(url)), "")
    }
    SurfaceDialog {
        id: favoriteList
        helpProvider: pane.controller
        helpId: "page.library"
        objectName: "libraryFavoriteWorkflows"
        property string highlightedPath: ""
        onClosed: highlightedPath = ""
        title: "本库常用工作流"
        modal: true
        anchors.centerIn: Overlay.overlay
        width: Math.min(620, parent.width - 32)
        height: Math.min(400, parent.height - 32)
        contentItem: ColumnLayout {
            Label {
                Layout.fillWidth: true
                text: pane.savedWorkflows.length
                      ? "预演使用本次勾选的成员。移除收藏不会更改原文件。"
                      : "还没有收藏。勾选资料后打开工作流，预演通过即可收藏到本库。"
                wrapMode: Text.Wrap
            }
            ListView {
                id: workflowList
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                spacing: 6
                model: pane.savedWorkflows
                ScrollBar.vertical: ScrollBar {}
                delegate: Column {
                    id: favorite
                    required property string modelData
                    width: workflowList.width - 12
                    spacing: 2
                    Label {
                        width: parent.width
                        text: pane.favoriteDisplayName(favorite.modelData)
                        color: favoriteList.highlightedPath === favorite.modelData ? Theme.emphasis : Theme.ink
                        textFormat: Text.PlainText
                        font.weight: Font.DemiBold
                        elide: Text.ElideRight
                    }
                    Label {
                        width: parent.width
                        text: favorite.modelData
                        textFormat: Text.PlainText
                        color: Theme.muted
                        elide: Text.ElideMiddle
                        ToolTip.visible: hover.hovered && truncated
                        ToolTip.text: favorite.modelData
                        HoverHandler { id: hover }
                    }
                    Flow {
                        width: parent.width
                        spacing: 4
                        GlowButton {
                            text: "预演"
                            compact: true
                            enabled: pane.selectedMembers.length > 0 && !pane.controller.inspecting
                            onClicked: pane.openFavoriteWorkflow(favorite.modelData)
                        }
                        GlowButton {
                            objectName: "editLibraryFavoriteLabel"
                            text: "改名"
                            compact: true
                            onClicked: pane.openFavoriteLabel(favorite.modelData)
                        }
                        GlowButton {
                            objectName: "relocateLibraryFavoriteWorkflow"
                            text: "重新定位"
                            compact: true
                            onClicked: {
                                relocatePicker.libraryId = pane.selectedId
                                relocatePicker.originalPath = favorite.modelData
                                relocatePicker.open()
                            }
                        }
                        GlowButton {
                            text: "移除"
                            compact: true
                            onClicked: pane.forgetFavoriteWorkflow(favorite.modelData)
                        }
                    }
                }
            }
            Label {
                Layout.fillWidth: true
                visible: !!pane.message
                text: pane.message
                textFormat: Text.PlainText
                wrapMode: Text.WrapAnywhere
            }
        }
        footer: RowLayout {
            Item { Layout.fillWidth: true }
            GlowButton { text: "关闭"; onClicked: favoriteList.close() }
        }
    }
    FileDialog {
        id: configurationExport
        title: "导出资料库元数据备份"
        fileMode: FileDialog.SaveFile
        defaultSuffix: "json"
        nameFilters: ["万象配置备份 (*.json)"]
        onAccepted: {
            const error = pane.controller.exportLibraryConfiguration(selectedFile)
            comparison.notice = error || "配置备份已保存。没有复制原文件或索引，但名称、标签和查询条件可能含私人文字。"
        }
    }
    FileDialog {
        id: configurationBefore
        title: "选择变更前的配置备份"
        nameFilters: ["万象配置备份 (*.json)"]
        onAccepted: {
            comparison.beforeFile = selectedFile
            comparison.reviewConfigurations()
        }
    }
    FileDialog {
        id: configurationAfter
        title: "选择变更后的配置备份"
        nameFilters: ["万象配置备份 (*.json)"]
        onAccepted: {
            comparison.afterFile = selectedFile
            comparison.reviewConfigurations()
        }
    }
    SurfaceDialog {
        id: comparison
        helpProvider: pane.controller
        helpId: "page.library"
        objectName: "libraryComparison"
        title: "资料库对比与备份"
        modal: true
        anchors.centerIn: Overlay.overlay
        width: Math.min(parent.width - 32, 720)
        height: Math.min(parent.height - 32, 530)
        property url beforeFile: ""
        property url afterFile: ""
        property bool configurations: false
        property var comparisonResult: ({})
        property string notice: ""
        readonly property var otherLibraries: pane.libraries.filter(row => row.id !== pane.selectedId)
        readonly property var samples: {
            if (configurations) return comparisonResult.samples || []
            const rows = []
            const groups = [
                ["共有", comparisonResult.common || []],
                ["仅当前库", comparisonResult.leftOnly || []],
                ["仅对照库", comparisonResult.rightOnly || []]
            ]
            for (const pair of groups)
                for (const item of pair[1])
                    rows.push({name: item.name, label: pair[0]})
            return rows
        }
        function reviewConfigurations() {
            comparisonResult = ({})
            notice = ""
            if (!beforeFile.toString() || !afterFile.toString()) return
            comparisonResult = pane.controller.compareLibraryConfigurations(beforeFile, afterFile)
            notice = comparisonResult.error || ""
        }
        function reviewReferences(otherId) {
            comparisonResult = pane.controller.compareLibraryReferences(pane.selectedId, otherId)
            notice = comparisonResult.error || ""
            return !notice
        }
        function resetComparison(showConfiguration) {
            configurations = showConfiguration
            beforeFile = ""
            afterFile = ""
            comparisonResult = ({})
            notice = ""
        }
        onClosed: resetComparison(false)
        contentItem: ColumnLayout {
            RowLayout {
                GlowButton { text: "引用交集"; onClicked: comparison.resetComparison(false) }
                GlowButton { text: "配置备份"; onClicked: comparison.resetComparison(true) }
            }
            Label {
                Layout.fillWidth: true
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                text: comparison.configurations
                    ? "只导出和对比配置，不恢复、不合并。包含库名称、标签词表、保存的查询条件、索引开关与收藏数量。名称和查询条件可能含私人文字或路径，建议本地存放，分享前请检查。"
                    : "按引用身份计算。同名或同内容但来源不同的引用不会合并；包含当前目录记录中不可用的引用。仅预览前 30 项每组，不改变资料库。"
            }
            RowLayout {
                visible: !comparison.configurations
                Layout.fillWidth: true
                ComboBox {
                    id: compareLibrary
                    Layout.fillWidth: true
                    model: comparison.otherLibraries
                    textRole: "name"
                    valueRole: "id"
                    Accessible.name: "选择对照资料库"
                    onCurrentIndexChanged: if (comparison.visible) {
                        comparison.comparisonResult = ({})
                        comparison.notice = ""
                    }
                }
                GlowButton {
                    text: "对比当前库"
                    enabled: !!pane.selectedId && compareLibrary.currentIndex >= 0
                    onClicked: comparison.reviewReferences(compareLibrary.currentValue)
                }
            }
            RowLayout {
                visible: comparison.configurations
                GlowButton { text: "导出配置…"; onClicked: configurationExport.open() }
                GlowButton {
                    text: comparison.beforeFile.toString() ? "替换变更前备份…" : "选择变更前备份…"
                    onClicked: configurationBefore.open()
                }
                GlowButton {
                    text: comparison.afterFile.toString() ? "替换变更后备份…" : "选择变更后备份…"
                    onClicked: configurationAfter.open()
                }
            }
            Label {
                Layout.fillWidth: true
                visible: !!text
                text: comparison.notice || (comparison.configurations
                    ? (comparison.comparisonResult.same === undefined ? "" : "新增 " + comparison.comparisonResult.added +
                       " · 缺失 " + comparison.comparisonResult.missing + " · 配置变化 " + comparison.comparisonResult.conflicts +
                       " · 未变 " + comparison.comparisonResult.same + "（最多显示 30 项变化）")
                    : (comparison.comparisonResult.intersection === undefined ? "" : comparison.comparisonResult.leftName + " ↔ " +
                       comparison.comparisonResult.rightName + "：共有 " + comparison.comparisonResult.intersection +
                       " · 仅当前库 " + comparison.comparisonResult.leftOnlyCount + " · 仅对照库 " + comparison.comparisonResult.rightOnlyCount))
                textFormat: Text.PlainText
                wrapMode: Text.WrapAnywhere
            }
            ListView {
                id: comparisonItems
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                model: comparison.samples
                ScrollBar.vertical: ScrollBar {}
                delegate: Label {
                    required property var modelData
                    width: comparisonItems.width - 12
                    textFormat: Text.PlainText
                    text: (modelData.label || ({added: "新增", missing: "缺失", conflict: "配置变化"})[modelData.kind]) +
                          " · " + modelData.name + (modelData.beforeName && modelData.beforeName !== modelData.name
                              ? "（原名称：" + modelData.beforeName + "）" : "") +
                          (modelData.fields ? " · " + modelData.fields.join("、") : "")
                    wrapMode: Text.WrapAnywhere
                }
            }
        }
        footer: RowLayout {
            Item { Layout.fillWidth: true }
            GlowButton { text: "关闭"; onClicked: comparison.close() }
        }
    }
    SurfaceDialog {
        id: labelEditor
        objectName: "libraryFavoriteLabelEditor"
        property string libraryId: ""
        property string originalPath: ""
        property string notice: ""
        title: "编辑本库收藏名"
        modal: true
        anchors.centerIn: Overlay.overlay
        width: Math.min(460, parent.width - 32)
        function acceptLabel(value) {
            if (pane.saveFavoriteLabel(libraryId, originalPath, value)) close()
            else notice = pane.message || "收藏或资料库已变更，请重新打开"
        }
        onOpened: { notice = ""; labelField.forceActiveFocus(); labelField.selectAll() }
        onClosed: { libraryId = ""; originalPath = ""; notice = "" }
        contentItem: ColumnLayout {
            Label {
                Layout.fillWidth: true
                text: labelEditor.originalPath
                textFormat: Text.PlainText
                wrapMode: Text.WrapAnywhere
                maximumLineCount: 3
                elide: Text.ElideMiddle
            }
            TextField {
                id: labelField
                objectName: "libraryFavoriteLabelInput"
                Layout.fillWidth: true
                placeholderText: "留空使用文件名（最多 64 字符）"
                onAccepted: labelEditor.acceptLabel(text)
            }
            Label {
                Layout.fillWidth: true
                text: labelEditor.notice
                visible: !!text
                textFormat: Text.PlainText
                wrapMode: Text.WrapAnywhere
            }
        }
        footer: RowLayout {
            GlowButton { text: "恢复文件名"; compact: true; onClicked: labelEditor.acceptLabel("") }
            Item { Layout.fillWidth: true }
            GlowButton { text: "取消"; compact: true; onClicked: labelEditor.close() }
            GlowButton {
                objectName: "saveLibraryFavoriteLabel"
                text: "保存"
                compact: true
                primary: true
                onClicked: labelEditor.acceptLabel(labelField.text)
            }
        }
    }
    FileDialog {
        id: relocatePicker
        objectName: "relocateFavoriteWorkflowPicker"
        property string libraryId: ""
        property string originalPath: ""
        title: "选择同一个工作流的新位置"
        fileMode: FileDialog.OpenFile
        nameFilters: ["工作流 JSON (*.json)"]
        function cancelRequest() {
            libraryId = ""
            originalPath = ""
            close()
        }
        onAccepted: {
            const id = libraryId, previous = originalPath
            libraryId = ""
            originalPath = ""
            pane.finishRelocateWorkflow(id, previous, selectedFile)
        }
        onRejected: { libraryId = ""; originalPath = "" }
    }
    FileDialog {
        id: workflowPicker
        property var scope: null
        title: "选择已保存的工作流"
        fileMode: FileDialog.OpenFile
        nameFilters: ["工作流 JSON (*.json)"]
        onAccepted: {
            pane.previewSavedWorkflow(selectedFile, scope)
            scope = null
        }
        onRejected: scope = null
    }
    SurfaceDialog {
        id: intakePreview
        objectName: "libraryIntakePreview"
        property bool study: false
        property string libraryId: ""
        property string libraryName: ""
        property string taskId: ""
        property var paths: []
        property var rows: []
        property var picked: []
        property bool pending: false
        property bool ready: false
        property bool needsRefresh: false
        property string notice: ""
        readonly property var addPaths: rows.filter(row => row.status === "add").map(row => row.path)
        readonly property int unavailable: rows.filter(row => row.status === "unavailable").length
        readonly property var labels: ({
            add: "将新增", existing: "已引用", duplicate: "批次内重复", unavailable: "不可用"
        })

        title: "预演加入资料库"
        modal: true
        anchors.centerIn: Overlay.overlay
        width: Math.min(parent.width - 32, 790)
        height: Math.min(parent.height - 32, 510)
        onClosed: {
            pending = false
            ready = false
            paths = []
            rows = []
            picked = []
        }
        function scan() {
            ready = false
            needsRefresh = false
            rows = []
            picked = []
            notice = pane.controller.previewLibraryImport(libraryId, paths, taskId)
            pending = !notice
        }
        function commit() {
            const selection = rows.filter(row => row.status === "add" && picked.includes(row.path))
            const error = pane.controller.confirmLibraryImport(libraryId, selection, taskId)
            if (error) {
                notice = error
                needsRefresh = true
                return false
            }
            if (taskId && taskId === pane.resultTask) {
                pane.resultPaths = rows.filter(row => row.status === "unavailable" ||
                    (row.status === "add" && !picked.includes(row.path))).map(row => row.path)
                if (!pane.resultPaths.length) pane.resultTask = ""
                pane.resetFilters()
            }
            const searchAfter = study && libraryId === pane.selectedId
            const batch = {library: libraryId, task: taskId, selection: {}}
            if (searchAfter) {
                for (const row of selection) batch.selection[row.assetId] = row.resolvedPath
            }
            close()
            pane.message = "已加入 " + selection.length + " 项资料"
            if (!searchAfter) return pane.refresh()
            pane.resetFilters()
            return pane.openSearch(false, batch)
        }
        Connections {
            target: pane.controller
            function onLibraryImportPreviewed(id, result) {
                if (!intakePreview.visible || !intakePreview.pending || id !== intakePreview.libraryId) return
                intakePreview.pending = false
                intakePreview.notice = result.error || ""
                intakePreview.ready = !intakePreview.notice
                intakePreview.rows = result.rows || []
                intakePreview.picked = intakePreview.addPaths.slice()
            }
        }
        contentItem: ColumnLayout {
            Label {
                Layout.fillWidth: true
                text: intakePreview.libraryName
                textFormat: Text.PlainText
                elide: Text.ElideRight
                font.bold: true
            }
            BusyIndicator { Layout.alignment: Qt.AlignHCenter; visible: intakePreview.pending; running: visible }
            Label {
                Layout.fillWidth: true
                visible: intakePreview.pending || intakePreview.ready
                text: intakePreview.pending ? "正在校验来源…" : intakePreview.addPaths.length + " 项将新增 · " +
                    (intakePreview.rows.length - intakePreview.addPaths.length - intakePreview.unavailable) +
                    " 项已有或重复 · " + intakePreview.unavailable + " 项不可用"
                wrapMode: Text.Wrap
            }
            ListView {
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                model: intakePreview.rows
                delegate: RowLayout {
                    id: candidate
                    required property var modelData
                    width: ListView.view.width - 10
                    CheckBox {
                        enabled: candidate.modelData.status === "add" && !intakePreview.needsRefresh
                        checked: enabled && intakePreview.picked.includes(candidate.modelData.path)
                        Accessible.name: "选择 " + candidate.modelData.path
                        onToggled: intakePreview.picked = checked ? intakePreview.picked.concat([candidate.modelData.path]) :
                            intakePreview.picked.filter(path => path !== candidate.modelData.path)
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        Label {
                            Layout.fillWidth: true
                            text: candidate.modelData.path
                            textFormat: Text.PlainText
                            wrapMode: Text.WrapAnywhere
                        }
                        Label {
                            Layout.fillWidth: true
                            visible: !!text
                            text: candidate.modelData.reason || (candidate.modelData.resolvedPath &&
                                candidate.modelData.resolvedPath !== candidate.modelData.path ?
                                "当前位置  " + candidate.modelData.resolvedPath : "")
                            textFormat: Text.PlainText
                            color: Theme.secondary
                            wrapMode: Text.WrapAnywhere
                        }
                    }
                    Label {
                        text: intakePreview.labels[candidate.modelData.status]
                        color: Theme.secondary
                    }
                }
                ScrollBar.vertical: ScrollBar {}
            }
            Label {
                Layout.fillWidth: true
                text: intakePreview.notice
                visible: !!text
                textFormat: Text.PlainText
                wrapMode: Text.WrapAnywhere
            }
        }
        footer: RowLayout {
            GlowButton { text: "重新预演"; enabled: !intakePreview.pending; onClicked: intakePreview.scan() }
            GlowButton {
                text: intakePreview.picked.length ? "清空选择" : "选中可加入项"
                enabled: intakePreview.addPaths.length > 0 && !intakePreview.needsRefresh
                onClicked: intakePreview.picked = intakePreview.picked.length ? [] : intakePreview.addPaths.slice()
            }
            Item { Layout.fillWidth: true }
            GlowButton { text: "关闭"; onClicked: intakePreview.close() }
            GlowButton {
                objectName: "confirmLibraryIntake"
                text: (intakePreview.study ? "加入并打开搜索" : "确认加入") + (intakePreview.picked.length ? " (" + intakePreview.picked.length + ")" : "")
                enabled: intakePreview.ready && !intakePreview.needsRefresh && intakePreview.picked.length > 0
                highlighted: true
                onClicked: intakePreview.commit()
            }
        }
    }
    StudyArchive {
        id: studyArchive
        objectName: "studyArchive"
        controller: pane.controller
        currentLibrary: pane.selected
        onSearchRequested: batch => {
            if (!studyArchive.visible || !pane.visible || batch.library !== pane.selectedId ||
                studyArchive.taskId !== batch.task || !studyArchive.batch?.joined) return
            // Recheck the current catalog and the selected PDF snapshots before
            // dropping a sidebar filter; never fall back to a whole-library query.
            const check = pane.controller.selectedLibraryInputs(batch.library, {},
                Array.from(pane.selected.members, row => row.assetId), batch.selection)
            if (check.error || !check.paths?.length) {
                studyArchive.notice = check.error || "副本引用已变化，请刷新资料库后重试。"
                pane.refresh()
                return
            }
            studyArchive.handOff()
            pane.resetFilters()
            pane.openSearch(false, batch)
        }
        onImportRequested: (library, task, copies) => {
            if (pane.visible && pane.selectedId === library)
                pane.previewImport(copies, task, true)
        }
    }
    LibraryReferenceCheck {
        id: referenceCheck
        objectName: "libraryReferenceCheck"
        controller: pane.controller
        onReferencesChanged: pane.refresh()
    }
    LibraryMemberRemoval {
        id: memberRemoval
        controller: pane.controller
        libraryId: pane.selectedId
        onRefreshRequested: (result) => {
            pane.message = result
            pane.refresh()
        }
    }
    Dialog {
        id: confirm
        property string libraryId: ""
        title: "移除资料库"
        implicitWidth: 410
        modal: true
        anchors.centerIn: Overlay.overlay
        footer: GlassDialogButtons {}
        standardButtons: Dialog.Discard | Dialog.Cancel
        Label { text: "将移除此库的成员清单。其他资料库和磁盘文件会保留。"; wrapMode: Text.WordWrap }
        onDiscarded: pane.removeLibrary(libraryId)
    }
    contentItem: ColumnLayout {
        id: body
        readonly property bool compactCatalog: width < 740
        spacing: 6

        RowLayout {
            Layout.fillWidth: true
            visible: !body.compactCatalog || manage.checked || !pane.selected
            TextField {
                id: nameField
                objectName: "libraryNewName"
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                placeholderText: "新资料库名称"
                Accessible.name: placeholderText
                maximumLength: 60
                onAccepted: if (text.trim()) pane.create(text)
            }
            GlowButton { objectName: "createLibrary"; text: "新建资料库"; enabled: !!nameField.text.trim(); onClicked: pane.create(nameField.text) }
            GlowButton {
                visible: body.compactCatalog && !!pane.selected
                text: "移除资料库"
                onClicked: { confirm.libraryId = pane.selectedId; confirm.open() }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 10
            ColumnLayout {
                visible: !body.compactCatalog
                Layout.preferredWidth: 170
                Layout.maximumWidth: 170
                Layout.fillHeight: true
                Label { text: "资料库"; color: Theme.secondary }
                ListView {
                    id: libraryList
                    objectName: "libraryCatalogList"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    model: pane.libraries
                    clip: true
                    keyNavigationEnabled: false
                    function focusLibrary(index) {
                        if (index < 0 || index >= count) return
                        positionViewAtIndex(index, ListView.Contain)
                        forceLayout()
                        itemAtIndex(index)?.forceActiveFocus(Qt.TabFocusReason)
                    }
                    ScrollBar.vertical: ScrollBar {}
                    delegate: ItemDelegate {
                        id: catalogRow
                        required property var modelData
                        required property int index
                        onActiveFocusChanged: if (activeFocus) libraryList.positionViewAtIndex(index, ListView.Contain)
                        Keys.onUpPressed: libraryList.focusLibrary(index - 1)
                        Keys.onDownPressed: libraryList.focusLibrary(index + 1)
                        objectName: "chooseLibrary_" + modelData.id
                        width: libraryList.width - 10
                        text: modelData.name
                        contentItem: Label {
                            text: catalogRow.text
                            textFormat: Text.PlainText
                            elide: Text.ElideRight
                            verticalAlignment: Text.AlignVCenter
                        }
                        highlighted: modelData.id === pane.selectedId
                        onClicked: { pane.selectedId = modelData.id; pane.message = "" }
                    }
                }
                GlowButton {
                    text: "移除资料库"
                    enabled: !!pane.selected
                    onClicked: { confirm.libraryId = pane.selectedId; confirm.open() }
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumWidth: 0
                RowLayout {
                    Layout.fillWidth: true
                    ComboBox {
                        id: compactPicker
                        objectName: "libraryCompactPicker"
                        visible: body.compactCatalog
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        Accessible.name: "选择资料库"
                        model: pane.libraries
                        textRole: "name"
                        currentIndex: pane.libraries.findIndex(row => row.id === pane.selectedId)
                        displayText: pane.selected?.name || "请先新建资料库"
                        onActivated: index => {
                            pane.selectedId = pane.libraries[index].id
                            pane.message = ""
                        }
                    }
                    Label {
                        visible: !body.compactCatalog
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        text: pane.selected?.name || "请先新建资料库"
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                        font.weight: Font.DemiBold
                    }
                    Label {
                        objectName: "libraryMemberCount"
                        visible: !!pane.selected
                        text: pane.selected ? (pane.filtering ? pane.shownMembers.length + " / " : "") +
                                              pane.selected.members.length + " 项" : ""
                        color: Theme.secondary
                    }
                    GlowButton {
                        id: manage
                        objectName: "libraryManageCatalog"
                        visible: body.compactCatalog && !!pane.selected
                        text: "管理库"
                        compact: true; checkable: true; selected: checked
                        Accessible.description: "展开或收起新建和移除资料库"
                    }
                    GlowButton { text: "添加文件"; compact: true; enabled: !!pane.selected; onClicked: picker.open() }
                    GlowButton {
                        objectName: "openLibraryReferenceCheck"
                        text: "检查引用"
                        compact: true
                        enabled: !!pane.selected && pane.selected.members.length > 0
                        onClicked: referenceCheck.show(pane.selectedId, pane.selected.name)
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    visible: !!pane.sourcePath
                    Label { Layout.fillWidth: true; Layout.minimumWidth: 0; text: pane.sourcePath; textFormat: Text.PlainText; elide: Text.ElideMiddle }
                    GlowButton {
                        objectName: "addSelectedLibrarySource"
                        text: "加入所选资料库"
                        enabled: !!pane.selected
                        compact: true
                        onClicked: pane.add([pane.sourcePath], pane.sourceProject, pane.sourceTask)
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    visible: !!pane.resultTask
                    Label {
                        Layout.fillWidth: true
                        text: "待加入 " + pane.resultPaths.length + " 项任务产物"
                        elide: Text.ElideRight
                    }
                    GlowButton {
                        objectName: "addLibraryTaskResults"
                        text: "预演加入所选资料库"
                        enabled: !!pane.selected
                        compact: true
                        onClicked: pane.addTaskResults()
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    visible: !!pane.selected
                    Label { text: "来源" }
                    ComboBox {
                        id: sources
                        objectName: "librarySourceFilter"
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        Layout.preferredWidth: 120
                        Accessible.name: "筛选成员来源"
                        model: pane.sourceNames
                        currentIndex: pane.sourceKeys.indexOf(pane.sourceFilter)
                        onActivated: index => pane.sourceFilter = pane.sourceKeys[index]
                    }
                    Label { text: "标签" }
                    ComboBox {
                        objectName: "libraryTagFilter"
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        Layout.preferredWidth: 155
                        Accessible.name: "筛选成员标签"
                        model: ["全部标签", "未标记"].concat(pane.tagOptions.map(tag => "标签 · " + tag))
                        currentIndex: pane.tagFilter === null ? 0 : pane.tagFilter === "" ? 1 : pane.tagOptions.indexOf(pane.tagFilter) + 2
                        onActivated: index => pane.tagFilter = index === 0 ? null : index === 1 ? "" : pane.tagOptions[index - 2]
                    }
                }
                RowLayout {
                    visible: !!pane.selected
                    GlowButton {
                        objectName: "openStudyArchive"
                        text: "学习资料归档"
                        compact: true
                        onClicked: pane.openStudyArchive()
                    }
                    GlowButton {
                        objectName: "openLibraryFavoriteWorkflows"
                        text: "常用工作流" + (pane.savedWorkflows.length ? " · " + pane.savedWorkflows.length : "")
                        compact: true
                        onClicked: { pane.message = ""; favoriteList.open() }
                    }
                }
                Label {
                    visible: pane.filtering && !pane.shownMembers.length
                    text: "没有符合筛选条件的成员"
                    color: Theme.secondary
                }
                RowLayout {
                    Layout.fillWidth: true
                    visible: pane.shownMembers.length > 0
                    GlowButton {
                        objectName: "toggleVisibleLibrarySelection"
                        text: pane.selectedMembers.length === pane.shownMembers.length ? "清空选择" : "选中当前列表"
                        compact: true
                        onClicked: pane.toggleVisibleSelection()
                    }
                    Label {
                        objectName: "librarySelectionSummary"
                        Layout.fillWidth: true
                        text: "已选 " + pane.selectedMembers.length + " 项"
                        color: pane.selectedMembers.length ? Theme.ink : Theme.secondary
                    }
                    GlowButton {
                        objectName: "loadSelectedLibraryMembers"
                        text: "载入所选"
                        compact: true
                        enabled: pane.selectedMembers.length > 0
                        onClicked: pane.useSelectedMembers()
                    }
                    GlowButton {
                        text: "工作流预演"
                        compact: true
                        enabled: pane.selectedMembers.length > 0 && !pane.controller.inspecting
                        onClicked: {
                            workflowPicker.scope = pane.selectedScope()
                            workflowPicker.open()
                        }
                    }
                    GlowButton {
                        objectName: "libraryBatchTags"
                        text: "批量标签"
                        compact: true
                        enabled: pane.selectedMembers.length > 0
                        onClicked: pane.editTags("")
                    }
                }
                LibraryMemberList {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    libraryId: pane.selectedId
                    libraryOpen: pane.visible
                    inspectionBusy: pane.controller.inspecting
                    model: pane.shownMembers
                    checkedIds: pane.selectedMembers
                    onCheckRequested: (asset, checked) => pane.selectMember(asset, checked)
                    onPreviewRequested: asset => pane.useMembers(asset, true)
                    onLoadRequested: asset => pane.useMembers(asset, false)
                    onTagRequested: asset => pane.editTags(asset)
                    onRemovalRequested: asset => pane.removeMember(asset)
                }
            }
        }
        ScrollView {
            id: statusBox
            objectName: "libraryStatus"
            visible: !!pane.message
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(statusMessage.implicitHeight, 56)
            contentWidth: availableWidth
            contentHeight: statusMessage.implicitHeight
            clip: true
            activeFocusOnTab: contentHeight > height
            Accessible.name: "资料库消息"
            Label {
                id: statusMessage
                width: Math.max(0, statusBox.availableWidth - 12)
                text: pane.message
                textFormat: Text.PlainText
                wrapMode: Text.WrapAnywhere
            }
        }
        GridLayout {
            Layout.alignment: Qt.AlignRight
            // Use intrinsic control widths, not the number of characters: a
            // translated or enlarged caption must not collide with its neighbor.
            readonly property real singleRowWidth: dynamicButton.implicitWidth + compareButton.implicitWidth +
                searchFile.implicitWidth + searchBody.implicitWidth + loadVisible.implicitWidth + closeButton.implicitWidth + 5 * columnSpacing
            columns: body.width >= singleRowWidth ? 6 : 3
            columnSpacing: 6
            rowSpacing: 4
            GlowButton {
                id: dynamicButton
                objectName: "openLibraryDynamicCollection"
                text: "动态集合"
                enabled: pane.savedQueries.length > 0 && !pane.controller.inspecting
                onClicked: dynamicCollection.show()
            }
            GlowButton {
                id: compareButton
                text: "对比 / 备份"
                objectName: "openLibraryComparison"
                onClicked: comparison.open()
            }
            GlowButton {
                id: searchFile
                text: "查找文件"
                objectName: "openLibraryFileSearch"
                enabled: (pane.shownMembers.length > 0 || pane.savedQueries.length > 0) && !pane.controller.inspecting
                onClicked: pane.openSearch(true)
            }
            GlowButton {
                id: searchBody
                text: "搜索正文"
                objectName: "openLibraryBodySearch"
                enabled: pane.shownMembers.length > 0 && !pane.controller.inspecting
                onClicked: pane.openBodySearch()
            }
            GlowButton {
                id: loadVisible
                objectName: "loadVisibleLibraryMembers"
                text: pane.filtering ? "载入筛选结果" : "载入本库输入"
                primary: true
                enabled: pane.shownMembers.length > 0
                onClicked: pane.useMembers("", false)
            }
            GlowButton { id: closeButton; objectName: "closeLibraryWorkbench"; text: "关闭"; onClicked: pane.close() }
        }
    }
}
