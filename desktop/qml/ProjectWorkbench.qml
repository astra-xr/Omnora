pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs

SurfaceDialog {
    id: pane
    required property var controller
    signal inputsActivated(var paths)
    signal previewRequested(string path)
    property var currentInputs: []
    property var assets: []
    property string selectedId: ""
    property string message: ""
    readonly property var selected: controller.projects.find(item => item.id === selectedId) || null
    readonly property string activeName: (controller.projects.find(item => item.id === controller.activeProject) || {}).name || ""
    title: "本地项目管理"
    anchors.centerIn: Overlay.overlay
    width: Math.min(parent.width - 32, 1030)
    height: Math.min(parent.height - 32, 660)
    modal: true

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
        selectedId = id
        nameField.text = selected ? selected.name : ""
        assets = selected ? Array.from(selected.inputs) : []
        message = ""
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
        message = "项目已保存"
        return true
    }
    function useProject() {
        if (save() && controller.activateProject(selectedId)) {
            inputsActivated(assets.slice())
            close()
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
    Dialog {
        id: removeConfirmation
        title: "移除项目记录"
        anchors.centerIn: Overlay.overlay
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
    contentItem: RowLayout {
        spacing: 12
        ColumnLayout {
            Layout.preferredWidth: 216
            Layout.fillHeight: true
            GlowButton { text: "从当前输入新建"; onClicked: pane.newProject() }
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
                    Label { text: task.taskInfo.title + " · " + task.taskInfo.state; font.bold: true; textFormat: Text.PlainText }
                    Repeater {
                        model: task.taskInfo.outputs || []
                        delegate: RowLayout {
                            required property var modelData
                            Layout.fillWidth: true
                            Label { Layout.fillWidth: true; text: modelData.path; textFormat: Text.PlainText; elide: Text.ElideMiddle }
                            GlowButton { text: "预览产物"; compact: true; enabled: !pane.controller.inspecting; onClicked: pane.previewRequested(modelData.path) }
                        }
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
