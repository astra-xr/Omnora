pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs
import "TaskFeedback.js" as Feedback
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
    // Only this open workspace and this input batch own these drafts.
    // Use the same schema whitelist as the main inspector (no passwords or internal fields).
    property var sessionDrafts: ({})
    property double admissionRevision: 0
    property var admissionFeedback: null
    property string submittedJobId: ""
    readonly property var submittedRow: submittedJobId ? controller.jobs.find(row => row.taskId === submittedJobId) : null
    function invalidateIssue() {
        ++admissionRevision
        admissionFeedback = null
        if (submittedRow && Feedback.isIssue(submittedRow.state)) submittedJobId = ""
    }
    onPathsChanged: { sessionDrafts = ({}); invalidateIssue() }
    onParametersChanged: invalidateIssue()
    onOutputDirectoryChanged: invalidateIssue()
    onOpened: invalidateIssue()
    onClosed: {
        invalidateIssue()
        submittedJobId = ""
        sessionDrafts = ({})
        parameters = ({})
    }
    property var inputAssistance: null
    readonly property var operations: toolIds.map(id => controller.tools.find(tool => tool.id === id)).filter(Boolean)
    readonly property var selected: operations.length > 0 ? operations[operationList.currentIndex] : null
    readonly property bool opensImagePrivacy: !!selected &&
        ToolNavigation.toolOperation(selected.id, parameters) === "imagePrivacy"
    readonly property var inputMetadata: paths.map(path => controller.inputMetadata(path))
    readonly property var admission: AllToolsState.directCompatibility(selected, inputMetadata)
    // The privacy editor has its own file picker; opening it isn't a submission.
    readonly property bool admissible: !!selected && (opensImagePrivacy
        ? !(selected.missing_engines || []).length : admission.state !== "conflict")
    anchors.centerIn: Overlay.overlay
    // The popup is centered on the full overlay. Measuring the page content
    // instead would subtract the main header/footer a second time on small windows.
    width: Math.min((Overlay.overlay?.width ?? parent.width) - 32, 910)
    height: Math.min((Overlay.overlay?.height ?? parent.height) - 32, 625)
    modal: true

    function show(name, ids, inputs, id = "") {
        sessionDrafts = ({})
        title = name
        workspaceId = id
        toolIds = ids
        paths = Array.from(inputs)
        operationList.currentIndex = 0
        loadParameters()
        open()
    }

    function loadParameters() {
        parameters = AllToolsState.restoreDraft(sessionDrafts, selected)
    }

    function setParameter(key, value) {
        const next = Object.assign({}, parameters)
        next[key] = value
        parameters = next
        sessionDrafts = AllToolsState.saveDraft(sessionDrafts, selected, next)
    }

    function addFiles(urls) {
        const known = Object.create(null)
        for (const path of paths) known[path] = true
        const added = []
        for (const url of urls) {
            const path = controller.localPath(url)
            if (path && !known[path]) {
                known[path] = true
                added.push(path)
            }
        }
        // Dropping the same files again is not a different batch.
        if (added.length) paths = paths.concat(added)
    }

    function runOperation() {
        if (!admissible || controller.inspecting)
            return
        operationRequested(selected, paths.slice(), Object.assign({}, parameters))
    }

    onSelectedChanged: {
        invalidateIssue()
        submittedJobId = ""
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
            // Load only once a receipt exists. Constructing a diagnostic popup while
            // the parent dialog/layout is still initializing caused recursive bindings.
            Loader {
                Layout.fillWidth: true
                visible: !!pane.admissionFeedback || !!(pane.submittedRow &&
                         (Feedback.isIssue(pane.submittedRow.state) || pane.submittedRow.batch?.total))
                active: pane.visible && visible
                sourceComponent: ErrorFeedback {
                    objectName: "groupErrorFeedback"
                    controller: pane.controller
                    feedback: pane.admissionFeedback || Feedback.forJob(pane.submittedRow)
                    batch: pane.admissionFeedback ? null : pane.submittedRow?.batch || null
                    heading: pane.admissionFeedback ? qsTr("尚未提交") : pane.submittedRow?.state || ""
                    identity: pane.admissionFeedback ? String(pane.admissionRevision) : pane.submittedJobId
                    retryFailed: !pane.admissionFeedback && !!pane.submittedRow?.canRetryFailed
                    retryStarted: !pane.admissionFeedback && !!pane.submittedRow?.batchRetriedAs
                    onRetryRequested: {
                        const error = pane.controller.retryTask(pane.submittedJobId)
                        if (error) pane.admissionFeedback = {reason: error}
                    }
                    fixLabel: feedback?.field && (pane.selected?.params || []).some(p => p.key === feedback.field)
                        ? qsTr("定位参数") : ""
                    onFixRequested: {
                        for (let i = 0; i < options.count; ++i) {
                            const e = options.itemAt(i)
                            if (e?.parameter?.key !== feedback.field || !e.control) continue
                            e.control.forceActiveFocus()
                            const y = e.mapToItem(optionView.contentItem.contentItem, 0, 0).y
                            optionView.contentItem.contentY = Math.max(0, Math.min(y, optionView.contentItem.contentHeight - optionView.availableHeight))
                            break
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
                        id: options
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
