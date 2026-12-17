pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs
import "ToolNavigation.js" as ToolNavigation
import "ToolHelpData.js" as HelpData
import "AllToolsState.js" as AllToolsState

SurfaceDialog {
    id: pane
    required property var controller
    helpProvider: controller
    helpId: workspaceId ? "page." + workspaceId : ""
    property string workspaceId: ""
    required property string outputDirectory
    signal outputDirectorySelected(string directory)
    signal operationRequested(var spec, var paths, var parameters)
    property var toolIds: []
    property var paths: []
    property var parameters: ({})
    property var inputAssistance: null
    readonly property var operations: toolIds.map(id => controller.tools.find(tool => tool.id === id)).filter(Boolean)
    readonly property var selected: operations.length > 0 ? operations[operationList.currentIndex] : null
    readonly property bool opensImagePrivacy: !!selected &&
        ToolNavigation.toolOperation(selected.id, parameters) === "imagePrivacy"
    readonly property var inputMetadata: paths.map(path => controller.inputMetadata(path))
    readonly property var admission: AllToolsState.compatibility(selected, inputMetadata)
    // The privacy editor has its own file picker; opening it isn't a submission.
    readonly property bool admissible: !!selected && (opensImagePrivacy
        ? !(selected.missing_engines || []).length : admission.state !== "conflict")
    anchors.centerIn: Overlay.overlay
    width: Math.min(parent.width - 32, 910)
    height: Math.min(parent.height - 32, 625)
    modal: true

    function show(name, ids, inputs, id = "") {
        title = name
        workspaceId = id
        toolIds = ids
        paths = Array.from(inputs)
        operationList.currentIndex = 0
        loadParameters()
        open()
    }

    function loadParameters() {
        const next = {}
        if (selected)
            selected.params.forEach(item => { next[item.key] = item.default })
        parameters = next
    }

    function setParameter(key, value) {
        const next = Object.assign({}, parameters)
        next[key] = value
        parameters = next
    }

    function addFiles(urls) {
        const files = Array.from(urls).map(url => controller.localPath(url)).filter(Boolean)
        paths = [...new Set(paths.concat(files))]
    }

    function runOperation() {
        if (!admissible || controller.inspecting)
            return
        operationRequested(selected, paths.slice(), Object.assign({}, parameters))
    }

    onSelectedChanged: {
        loadParameters()
        if (optionView?.contentItem) optionView.contentItem.contentY = 0
    }
    FileDialog {
        id: files
        title: "选择输入文件"
        fileMode: FileDialog.OpenFiles
        onAccepted: pane.addFiles(selectedFiles)
    }
    FolderDialog {
        id: inputFolder
        title: "选择输入文件夹"
        onAccepted: pane.addFiles([selectedFolder])
    }
    FolderDialog {
        id: folder
        title: "选择输出目录"
        onAccepted: pane.outputDirectorySelected(pane.controller.localPath(selectedFolder))
    }

    contentItem: RowLayout {
        spacing: 16
        ListView {
            id: operationList
            objectName: "workspaceOperations"
            Layout.preferredWidth: 226
            Layout.fillHeight: true
            clip: true
            model: pane.operations
            ScrollBar.vertical: ScrollBar {}
            delegate: ItemDelegate {
                required property var modelData
                required property int index
                width: operationList.width
                text: modelData.label
                highlighted: index === operationList.currentIndex
                onClicked: operationList.currentIndex = index
            }
        }
        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 8
            Label {
                Layout.fillWidth: true
                text: pane.selected ? pane.selected.label : ""
                font.pixelSize: 19
                font.bold: true
                wrapMode: Text.WordWrap
            }
            Label {
                Layout.fillWidth: true
                objectName: "groupedToolSummary"
                text: guide.guideSummary
                maximumLineCount: 3
                elide: Text.ElideRight
                visible: !!text
                textFormat: Text.PlainText
                wrapMode: Text.WordWrap
            }
            Frame {
                Layout.fillWidth: true
                Layout.preferredHeight: 116
                DropArea {
                    anchors.fill: parent
                    onEntered: event => { event.accepted = event.hasUrls }
                    onDropped: event => { pane.addFiles(event.urls); event.acceptProposedAction() }
                }
                ColumnLayout {
                    anchors.fill: parent
                    RowLayout {
                        GlowButton { text: "添加文件"; compact: true; onClicked: files.open() }
                        GlowButton { text: "添加文件夹"; compact: true; onClicked: inputFolder.open() }
                        GlowButton { text: "清空"; compact: true; enabled: pane.paths.length > 0; onClicked: pane.paths = [] }
                        Label {
                            Layout.fillWidth: true
                            text: pane.paths.length ? "已选 " + pane.paths.length + " 份" :
                                  pane.selected && pane.selected.minimum === 0 ? "可以直接新建，或拖入文件" : "可拖入要处理的文件"
                            elide: Text.ElideRight
                        }
                    }
                    ListView {
                        id: fileList
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        model: pane.paths
                        clip: true
                        delegate: RowLayout {
                            required property string modelData
                            required property int index
                            width: fileList.width
                            Label { Layout.fillWidth: true; text: modelData; textFormat: Text.PlainText; elide: Text.ElideMiddle }
                            GlowButton {
                                text: "移除"; compact: true; Accessible.name: "移除 " + modelData
                                onClicked: pane.paths = pane.paths.filter((file, i) => i !== index)
                            }
                        }
                    }
                }
            }
            ScrollView {
                id: optionView
                Layout.fillWidth: true
                Layout.fillHeight: true
                contentWidth: availableWidth
                clip: true
                ColumnLayout {
                    width: optionView.availableWidth
                    ToolHelp {
                        id: guide
                        Layout.fillWidth: true
                        provider: pane.controller
                        tool: pane.selected
                        showSummary: false
                    }
                    Repeater {
                        model: pane.selected && !pane.opensImagePrivacy ?
                                   pane.selected.params.filter(option => option.kind !== "internal") : []
                        delegate: ToolParameterEditor {
                            required property var modelData
                            Layout.fillWidth: true
                            parameter: modelData
                            inlineLabel: true
                            labelWidth: Math.min(180, Math.round(optionView.availableWidth / 2))
                            value: pane.parameters[modelData.key] ?? modelData.default
                            hint: HelpData.tip(pane.controller, pane.selected, modelData, guide.guideEntry)
                            assistanceLabel: pane.inputAssistance?.actionLabel(modelData.key) || ""
                            assistanceReady: !!pane.inputAssistance?.canOpen(modelData.key)
                            onAssistanceRequested: pane.inputAssistance?.openFor(modelData.key)
                            onEdited: value => pane.setParameter(modelData.key, value)
                        }
                    }
                }
            }
            Label {
                Layout.fillWidth: true
                visible: !!text
                wrapMode: Text.WordWrap
                textFormat: Text.PlainText
                text: pane.admissible ? "" : AllToolsState.conflictMessage(pane.admission)
            }
            RowLayout {
                Layout.fillWidth: true
                GlowButton { text: "输出目录"; onClicked: folder.open() }
                Label { Layout.fillWidth: true; text: pane.outputDirectory; elide: Text.ElideMiddle; textFormat: Text.PlainText }
                GlowButton {
                    objectName: "workspaceRun"
                    text: pane.opensImagePrivacy ? "打开图片隐私工作台" :
                        pane.selected && ["pdf.table_xlsx", "pdf.clean_scan", "video.timeline", "audio.timeline",
                        "audio.silence", "subtitle.edit", "doc.markdown", "doc.epub", "file.dedupe_collection",
                        "file.inspect_asset", "file.archive", "file.rename", "privacy.assist"].includes(pane.selected.id) ? "打开编辑预览" : "运行"
                    primary: true
                    enabled: pane.admissible && !pane.controller.inspecting
                    onClicked: pane.runOperation()
                }
                GlowButton { text: "关闭"; onClicked: pane.close() }
            }
        }
    }
}
