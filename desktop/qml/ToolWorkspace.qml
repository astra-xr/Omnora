pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs
import "ToolNavigation.js" as ToolNavigation

SurfaceDialog {
    id: pane
    required property var controller
    required property string outputDirectory
    signal outputDirectorySelected(string directory)
    signal operationRequested(var spec, var paths, var parameters)
    property var toolIds: []
    property var paths: []
    property var parameters: ({})
    readonly property var operations: toolIds.map(id => controller.tools.find(tool => tool.id === id)).filter(Boolean)
    readonly property var selected: operations.length > 0 ? operations[operationList.currentIndex] : null
    readonly property bool opensImagePrivacy: !!selected &&
        ToolNavigation.toolOperation(selected.id, parameters) === "imagePrivacy"
    readonly property bool admissible: opensImagePrivacy || (!!selected && paths.length >= selected.minimum &&
                                      (!selected.maximum || paths.length <= selected.maximum))
    anchors.centerIn: Overlay.overlay
    width: Math.min(parent.width - 32, 910)
    height: Math.min(parent.height - 32, 625)
    modal: true

    function show(name, ids, inputs) {
        title = name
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
        if (!admissible || selected.missing_engines.length || controller.inspecting)
            return
        operationRequested(selected, paths.slice(), Object.assign({}, parameters))
    }

    onSelectedChanged: loadParameters()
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
                text: pane.selected ? pane.selected.description : ""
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
                    Repeater {
                        model: pane.selected && !pane.opensImagePrivacy ?
                                   pane.selected.params.filter(option => option.kind !== "internal") : []
                        delegate: RowLayout {
                            id: field
                            required property var modelData
                            Layout.fillWidth: true
                            Label {
                                Layout.preferredWidth: Math.min(195, optionView.availableWidth / 2)
                                text: field.modelData.label
                                wrapMode: Text.WordWrap
                            }
                            Loader {
                                Layout.fillWidth: true
                                sourceComponent: field.modelData.kind === "choice" ? choiceControl :
                                                 field.modelData.kind === "bool" ? boolControl : textControl
                            }
                            Component {
                                id: choiceControl
                                ComboBox {
                                    model: field.modelData.choices
                                    currentIndex: Math.max(0, model.indexOf(String(pane.parameters[field.modelData.key] ?? field.modelData.default)))
                                    Accessible.name: field.modelData.label
                                    onActivated: pane.setParameter(field.modelData.key, currentText)
                                }
                            }
                            Component {
                                id: boolControl
                                CheckBox {
                                    checked: String(pane.parameters[field.modelData.key] ?? field.modelData.default) === "true"
                                    Accessible.name: field.modelData.label
                                    onToggled: pane.setParameter(field.modelData.key, checked ? "true" : "false")
                                }
                            }
                            Component {
                                id: textControl
                                TextField {
                                    text: String(pane.parameters[field.modelData.key] ?? field.modelData.default)
                                    echoMode: field.modelData.kind === "password" ? TextInput.Password : TextInput.Normal
                                    Accessible.name: field.modelData.label
                                    onTextEdited: pane.setParameter(field.modelData.key, text)
                                }
                            }
                        }
                    }
                }
            }
            Label {
                Layout.fillWidth: true
                visible: !!text
                wrapMode: Text.WordWrap
                text: pane.selected && pane.selected.missing_engines.length ? "缺少引擎 " + pane.selected.missing_engines.join("、") :
                      pane.selected && !pane.admissible ? "此工具需要 " + pane.selected.minimum +
                      (pane.selected.maximum && pane.selected.maximum !== pane.selected.minimum ?
                      "–" + pane.selected.maximum : "") + " 份文件" : ""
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
                    enabled: pane.admissible && !pane.selected.missing_engines.length && !pane.controller.inspecting
                    onClicked: pane.runOperation()
                }
                GlowButton { text: "关闭"; onClicked: pane.close() }
            }
        }
    }
}
