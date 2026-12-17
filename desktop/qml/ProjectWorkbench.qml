pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs

SurfaceDialog {
    id: pane
    required property var controller
    helpProvider: controller
    helpId: "page.projects"
    required property var libraryView
    signal inputsActivated(var paths)
    signal previewRequested(string path)
    signal pdfPageRequested(string path, int page)
    signal audioRangeRequested(string path, real start, real end, int track)
    property var currentInputs: []
    property var assets: []
    property string selectedId: ""
    property string message: ""
    property string relocationSource: ""
    property string relocationProject: ""
    property bool showSearch: false
    property bool searchPending: false
    property var searchResults: []
    property var searchIssues: []
    property string searchMessage: ""
    property var taskTrace: ({})
    property var lineageBackstack: []
    readonly property var selected: controller.projects.find(item => item.id === selectedId) || null
    readonly property string activeName: (controller.projects.find(item => item.id === controller.activeProject) || {}).name || ""
    title: "本地项目管理"
    anchors.centerIn: Overlay.overlay
    width: Math.min(parent.width - 32, 1030)
    height: Math.min(parent.height - 32, 660)
    modal: true
    onClosed: stopSearch()

    function show(paths) {
        currentInputs = paths.slice()
        const error = controller.reloadProjects()
        if (controller.projects.length) {
            const id = controller.activeProject || (selected ? selectedId : controller.projects[0].id)
            edit(id)
        } else {
            newProject()
        }
        message = error
        open()
    }
    function edit(id) {
        resetSearch("")
        selectedId = id
        nameField.text = selected ? selected.name : ""
        assets = selected ? Array.from(selected.inputs) : []
        message = ""
        showSearch = false
        searchBox.clear()
    }
    function newProject() {
        edit("")
        assets = currentInputs.slice()
    }
    function addAssets(urls) {
        const paths = Array.from(urls).map(url => controller.localPath(url)).filter(Boolean)
        assets = [...new Set(assets.concat(paths))]
    }
    function save() {
        const result = controller.saveProject(selectedId, nameField.text, assets)
        if (result.error) {
            message = result.error
            return false
        }
        selectedId = result.id
        resetSearch(showSearch ? "项目已保存，可重新搜索" : "")
        message = "项目已保存"
        return true
    }
    function useProject() {
        if (save() && controller.activateProject(selectedId)) {
            inputsActivated(assets.slice())
            close()
        }
    }

    function beginRelocation(path) {
        relocationSource = path
        relocationProject = selectedId
        relocation.open()
    }

    function relocate(url) {
        if (!selected || relocationProject !== selectedId)
            return false
        const result = controller.relocateProjectInput(relocationProject, relocationSource, url)
        if (result.error) {
            message = result.error
            return false
        }
        assets = [...new Set(assets.map(path => path === relocationSource ? result.path : path))]
        resetSearch("项目引用已更新，可重新搜索")
        message = "已更新项目引用，已有任务和产物记录保留"
        relocation.close()
        return true
    }

    function searchText(query) {
        searchResults = []
        searchIssues = []
        const error = controller.searchProject(selectedId, query)
        searchPending = !error
        searchMessage = error || (selected && selected.indexEnabled ? "正在核对项目文件并更新索引…" : "正在读取项目正文…")
        return searchPending
    }

    function setIndexEnabled(enabled) {
        const error = controller.setProjectIndexEnabled(selectedId, enabled)
        if (error) {
            searchMessage = error
            return false
        }
        resetSearch(enabled ? "已开启，将在下次搜索时建立索引" : "已清除本项目的本地正文索引")
        return true
    }

    function stopSearch() {
        if (!searchPending)
            return
        searchPending = false
        controller.cancelProjectSearch()
        searchMessage = "已停止搜索"
    }

    function resetSearch(status) {
        stopSearch()
        searchResults = []
        searchIssues = []
        searchMessage = status
    }

    function showTaskTrace(taskId, follow) {
        const next = controller.projectTaskTrace(selectedId, taskId)
        if (next.error) {
            message = next.error
            traceDialog.notice = next.error
            return false
        }
        if (follow && taskTrace.taskId)
            lineageBackstack = lineageBackstack.concat([taskTrace.taskId]).slice(-30)
        else if (!follow)
            lineageBackstack = []
        taskTrace = next
        traceDialog.notice = ""
        traceEntries.positionViewAtBeginning()
        traceDialog.open()
        return true
    }

    function backInLineage() {
        const history = lineageBackstack.slice(0, -1)
        if (lineageBackstack.length && showTaskTrace(lineageBackstack[lineageBackstack.length - 1], false))
            lineageBackstack = history
    }

    function previewTraceFile(path) {
        traceDialog.close()
        previewRequested(path)
    }

    function openLibraries(project, task, path) {
        libraryView.show(project, task, path)
    }

    function openSearchHit(hit) {
        if (!controller.isCurrentProjectHit(hit)) {
            searchMessage = "文件已移动或修改，请重新搜索"
            return false
        }
        if (hit.suffix === "pdf" && hit.page > 0) {
            close()
            pdfPageRequested(hit.path, hit.page - 1)
        } else {
            previewRequested(hit.path)
        }
        return true
    }

    Connections {
        target: pane.controller
        function onProjectSearchReady(projectId, result, error) {
            if (!pane.searchPending || projectId !== pane.selectedId)
                return
            pane.searchPending = false
            pane.searchResults = result.matches || []
            pane.searchIssues = result.issues || []
            const counts = result.indexed ? "复用 " + result.reused + " 份 · 提取 " + (result.scanned - result.reused) + " 份" :
                                           "已读取 " + result.scanned + " 份"
            pane.searchMessage = error || counts + " · 命中 " + pane.searchResults.length + " 项" +
                                 (result.skipped ? " · 跳过 " + result.skipped + " 项" : "") +
                                 (result.limited ? " · 已达到搜索上限，显示部分结果" : "")
        }
    }

    FileDialog {
        id: files
        fileMode: FileDialog.OpenFiles
        onAccepted: pane.addAssets(selectedFiles)
    }
    FolderDialog {
        id: folders
        onAccepted: pane.addAssets([selectedFolder])
    }
    FileDialog {
        id: replacementFile
        title: "选择原件的新位置"
        onAccepted: pane.relocate(selectedFile)
    }
    FolderDialog {
        id: replacementFolder
        title: "选择项目文件夹的新位置"
        onAccepted: pane.relocate(selectedFolder)
    }
    SurfaceDialog {
        id: relocation
        title: "重新定位项目引用"
        anchors.centerIn: Overlay.overlay
        width: Math.min(parent.width - 32, 570)
        modal: true
        contentItem: ColumnLayout {
            Label { text: "为下列项目引用选择新的位置" }
            Label {
                Layout.fillWidth: true
                text: pane.relocationSource
                textFormat: Text.PlainText
                wrapMode: Text.WrapAnywhere
                maximumLineCount: 3
                elide: Text.ElideMiddle
            }
        }
        footer: RowLayout {
            GlowButton { text: "选择文件"; onClicked: { relocation.close(); replacementFile.open() } }
            GlowButton { text: "选择文件夹"; onClicked: { relocation.close(); replacementFolder.open() } }
            Item { Layout.fillWidth: true }
            GlowButton { text: "取消"; onClicked: relocation.close() }
        }
    }
    Dialog {
        id: removeConfirmation
        title: "移除项目记录"
        anchors.centerIn: Overlay.overlay
        footer: GlassDialogButtons {}
        standardButtons: Dialog.Discard | Dialog.Cancel
        modal: true
        Label { text: "文件和已导出的产物会保留在原处。"; wrapMode: Text.WordWrap }
        onDiscarded: {
            const error = pane.controller.removeProject(pane.selectedId)
            if (!error)
                pane.newProject()
            pane.message = error
        }
    }
    SurfaceDialog {
        id: traceDialog
        objectName: "projectTaskTrace"
        title: "任务来源与产物血缘"
        property string notice: ""
        anchors.centerIn: Overlay.overlay
        width: Math.min(parent.width - 32, 760)
        height: Math.min(parent.height - 32, 530)
        modal: true

        contentItem: ColumnLayout {
            Label {
                Layout.fillWidth: true
                text: (pane.taskTrace.title || "") + " · " + (pane.taskTrace.state || "")
                textFormat: Text.PlainText
                font.bold: true
                elide: Text.ElideRight
            }
            Label {
                Layout.fillWidth: true
                text: pane.taskTrace.sourcesKnown
                    ? "本任务记录 " + pane.taskTrace.sources.length + " 项输入" +
                      (pane.taskTrace.sourcesLimited ? " · 显示前 200 项" : "")
                    : "这条任务没有可用的输入来源记录"
                color: Theme.secondary
            }
            ListView {
                id: traceEntries
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                spacing: 12
                ScrollBar.vertical: ScrollBar {}
                model: Array.from(pane.taskTrace.sources || []).concat(Array.from(pane.taskTrace.outputs || []))
                delegate: RowLayout {
                    id: traceEntry
                    required property var modelData
                    width: traceEntries.width - 12
                    readonly property bool isInput: !!modelData.pathAtUse
                    readonly property string originalPath: isInput ? modelData.pathAtUse : modelData.path
                    readonly property string currentPath: isInput ? (modelData.currentPath || "") : modelData.path

                    ColumnLayout {
                        Layout.fillWidth: true
                        Label {
                            Layout.fillWidth: true
                            text: !traceEntry.isInput ? "生成产物" :
                                  traceEntry.modelData.kind === "artifact" ? "作为输入的项目产物" :
                                  traceEntry.modelData.kind === "projectInput" ? "项目输入" : "提交时选入的文件或文件夹"
                            font.bold: true
                        }
                        Label {
                            Layout.fillWidth: true
                            text: traceEntry.originalPath
                            textFormat: Text.PlainText
                            elide: Text.ElideMiddle
                        }
                        Label {
                            Layout.fillWidth: true
                            visible: traceEntry.isInput && traceEntry.currentPath !== traceEntry.originalPath
                            text: traceEntry.currentPath ? "当前位置 · " + traceEntry.currentPath : "该项目引用已移除"
                            textFormat: Text.PlainText
                            elide: Text.ElideMiddle
                            color: Theme.secondary
                        }
                        Label {
                            Layout.fillWidth: true
                            visible: !!traceEntry.modelData.producerTaskId
                            text: "生成任务 · " + (traceEntry.modelData.producerTitle || traceEntry.modelData.producerTaskId || "")
                            textFormat: Text.PlainText
                            elide: Text.ElideRight
                            color: Theme.secondary
                        }
                        Label {
                            visible: !!traceEntry.currentPath && !traceEntry.modelData.available
                            text: "当前位置不可用"
                            color: Theme.warning
                        }
                        Label {
                            visible: !traceEntry.isInput && (traceEntry.modelData.consumers || []).length === 0
                            text: "当前项目历史没有记录此产物被后续任务使用"
                            color: Theme.secondary
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                        Repeater {
                            model: traceEntry.modelData.consumers || []
                            GlowButton {
                                required property var modelData
                                text: "使用此产物 · " + (modelData.title || modelData.taskId)
                                compact: true
                                Layout.fillWidth: true
                                onClicked: pane.showTaskTrace(modelData.taskId, true)
                            }
                        }
                    }
                    GlowButton {
                        text: "查看生成任务"
                        compact: true
                        visible: !!traceEntry.modelData.producerTitle
                        onClicked: pane.showTaskTrace(traceEntry.modelData.producerTaskId, true)
                    }
                    GlowButton {
                        text: "预览"
                        compact: true
                        enabled: !!traceEntry.modelData.available && !pane.controller.inspecting
                        onClicked: pane.previewTraceFile(traceEntry.currentPath)
                    }
                }
            }
        }
        footer: RowLayout {
            GlowButton { text: "返回上一任务"; enabled: pane.lineageBackstack.length > 0; onClicked: pane.backInLineage() }
            Label {
                Layout.fillWidth: true
                text: traceDialog.notice || "仅显示本项目仍保存的明确来源，不按相同文件名推断"
                textFormat: Text.PlainText
                elide: Text.ElideRight
            }
            GlowButton { text: "关闭"; onClicked: traceDialog.close() }
        }
    }
    contentItem: RowLayout {
        spacing: 12
        ColumnLayout {
            Layout.preferredWidth: 216
            Layout.fillHeight: true
            GlowButton { text: "从当前输入新建"; onClicked: pane.newProject() }
            GlowButton { text: "本地资料库"; onClicked: pane.openLibraries("", "", "") }
            ListView {
                id: projects
                Layout.fillWidth: true
                Layout.fillHeight: true
                model: pane.controller.projects
                clip: true
                ScrollBar.vertical: ScrollBar {}
                delegate: ItemDelegate {
                    required property var modelData
                    width: projects.width
                    text: modelData.name + (pane.controller.activeProject === modelData.id ? " · 当前" : "")
                    highlighted: pane.selectedId === modelData.id
                    onClicked: pane.edit(modelData.id)
                }
            }
            GlowButton { text: "移除记录"; enabled: !!pane.selected; onClicked: removeConfirmation.open() }
        }
        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 8
            TextField { id: nameField; Layout.fillWidth: true; maximumLength: 60; placeholderText: "项目名称" }
            Label { text: pane.activeName ? "当前工作项目 · " + pane.activeName : "尚未启用项目"; textFormat: Text.PlainText }
            RowLayout {
                GlowButton { text: "项目文件"; compact: true; primary: !pane.showSearch; onClicked: pane.showSearch = false }
                GlowButton {
                    text: "正文搜索"
                    compact: true
                    primary: pane.showSearch
                    enabled: !!pane.selected
                    onClicked: pane.showSearch = true
                }
            }
            StackLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                currentIndex: pane.showSearch ? 1 : 0
                ColumnLayout {
                    RowLayout {
                        Label { text: "输入 · " + pane.assets.length }
                        Item { Layout.fillWidth: true }
                        GlowButton { text: "添加文件"; compact: true; onClicked: files.open() }
                        GlowButton { text: "添加文件夹"; compact: true; onClicked: folders.open() }
                    }
                    ListView {
                        id: assetsList
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.preferredHeight: 145
                        clip: true
                        model: pane.assets
                        ScrollBar.vertical: ScrollBar {}
                        delegate: RowLayout {
                            required property string modelData
                            required property int index
                            width: assetsList.width
                            Label { Layout.fillWidth: true; text: modelData; textFormat: Text.PlainText; elide: Text.ElideMiddle }
                            GlowButton { text: "预览"; compact: true; enabled: !pane.controller.inspecting; onClicked: pane.previewRequested(modelData) }
                            GlowButton {
                                text: "入库"; compact: true
                                visible: !!pane.selected && Array.from(pane.selected.inputs).includes(modelData)
                                onClicked: pane.openLibraries(pane.selectedId, "", modelData)
                            }
                            GlowButton {
                                text: "重新定位"
                                compact: true
                                visible: !!pane.selected && Array.from(pane.selected.inputs).includes(modelData)
                                enabled: !pane.searchPending
                                onClicked: pane.beginRelocation(modelData)
                            }
                            GlowButton { text: "移除"; compact: true; onClicked: pane.assets = pane.assets.filter((path, i) => i !== index) }
                        }
                    }
                    Label { text: "任务和产物"; font.bold: true }
                    ListView {
                        id: taskList
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.preferredHeight: 210
                        clip: true
                        spacing: 8
                        model: pane.selected ? Array.from(pane.selected.tasks).reverse() : []
                        ScrollBar.vertical: ScrollBar {}
                        delegate: ColumnLayout {
                            id: task
                            required property var modelData
                            width: taskList.width
                            readonly property var taskInfo: pane.controller.jobs.find(row => row.taskId === modelData.taskId) || modelData
                            RowLayout {
                                Layout.fillWidth: true
                                Label {
                                    Layout.fillWidth: true
                                    text: task.taskInfo.title + " · " + task.taskInfo.state
                                    font.bold: true
                                    textFormat: Text.PlainText
                                    elide: Text.ElideRight
                                }
                                GlowButton { text: "查看来源"; compact: true; onClicked: pane.showTaskTrace(task.modelData.taskId) }
                            }
                            Repeater {
                                model: task.taskInfo.outputs || []
                                delegate: RowLayout {
                                    required property var modelData
                                    Layout.fillWidth: true
                                    Label { Layout.fillWidth: true; text: modelData.path; textFormat: Text.PlainText; elide: Text.ElideMiddle }
                                    GlowButton { text: "预览产物"; compact: true; enabled: !pane.controller.inspecting; onClicked: pane.previewRequested(modelData.path) }
                                    GlowButton {
                                        text: "入库"; compact: true
                                        visible: task.taskInfo.state === "完成" && !modelData.folder && modelData.modifiedMs !== undefined
                                        onClicked: pane.openLibraries(pane.selectedId, task.taskInfo.taskId, modelData.path)
                                    }
                                }
                            }
                        }
                    }
                }
                ColumnLayout {
                    RowLayout {
                        TextField {
                            id: searchBox
                            Layout.fillWidth: true
                            maximumLength: 255
                            placeholderText: "搜索已保存的项目输入和文件产物"
                            onAccepted: if (searchButton.enabled) pane.searchText(text)
                        }
                        GlowButton {
                            id: searchButton
                            text: "搜索正文"
                            primary: true
                            enabled: !!pane.selected && !!searchBox.text.trim() && !pane.controller.inspecting
                            onClicked: pane.searchText(searchBox.text)
                        }
                        GlowButton { text: "停止"; visible: pane.searchPending; onClicked: pane.stopSearch() }
                    }
                    RowLayout {
                        GlowButton {
                            compact: true
                            text: pane.selected && pane.selected.indexEnabled ? "关闭并清除索引" : "开启本地索引"
                            enabled: !!pane.selected && !pane.controller.inspecting
                            onClicked: pane.setIndexEnabled(!pane.selected.indexEnabled)
                        }
                        Label {
                            Layout.fillWidth: true
                            text: "开启后，提取的正文保存在此电脑，下次搜索可以复用。"
                            wrapMode: Text.WordWrap
                        }
                    }
                    Label {
                        Layout.fillWidth: true
                        text: pane.searchMessage || "支持 PDF 文字层、DOCX 和常见文本格式"
                        textFormat: Text.PlainText
                        wrapMode: Text.WrapAnywhere
                    }
                    Label {
                        Layout.fillWidth: true
                        visible: pane.searchIssues.length > 0
                        text: visible ? pane.searchIssues[0].path + " · " + pane.searchIssues[0].reason : ""
                        textFormat: Text.PlainText
                        wrapMode: Text.WrapAnywhere
                        maximumLineCount: 2
                        elide: Text.ElideRight
                        color: Theme.warning
                    }
                    SearchHitList {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        model: pane.searchResults
                        inspectionBusy: pane.controller.inspecting
                        onHitChosen: hit => pane.openSearchHit(hit)
                    }
                }
            }
            Label { Layout.fillWidth: true; text: pane.message; visible: !!text; wrapMode: Text.WordWrap }
            RowLayout {
                GlowButton {
                    text: "停用当前项目"
                    enabled: !!pane.activeName
                    onClicked: pane.controller.activateProject("")
                }
                Item { Layout.fillWidth: true }
                GlowButton { text: "保存项目"; enabled: !!nameField.text.trim(); onClicked: pane.save() }
                GlowButton { text: "启用并载入输入"; primary: true; enabled: !!nameField.text.trim(); onClicked: pane.useProject() }
                GlowButton { text: "关闭"; onClicked: pane.close() }
            }
        }
    }
}
