pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

SurfaceDialog {
    id: pane
    required property var controller
    signal submitted()
    property var workflow: null
    property var files: []
    property var libraryScope: null
    property string workflowName: ""
    property string destination: ""
    property var rows: []
    property string notice: ""
    property bool pending: false
    property bool ready: false

    title: "运行前预演"
    anchors.centerIn: Overlay.overlay
    width: Math.min(760, parent.width - 32)
    height: Math.min(560, parent.height - 32)
    modal: true
    onClosed: {
        pending = false
        ready = false
        libraryScope = null
    }

    function showPlan(plan, paths) {
        workflow = plan
        files = Array.from(paths, path => String(path))
        libraryScope = null
        workflowName = ""
        open()
        scan()
    }

    function showLibraryPlan(scope, url, output) {
        libraryScope = scope
        destination = output
        workflow = null
        rows = []
        ready = false
        pending = false
        const path = controller.localPath(url)
        workflowName = path.split(/[/\\]/).pop()
        open()
        try {
            const text = controller.readWorkflow(url)
            if (!text) {
                notice = "无法读取工作流文件"
                return
            }
            workflow = JSON.parse(text)
            if (!workflow || typeof workflow !== "object" || Array.isArray(workflow)) {
                workflow = null
                notice = "请选择有效的工作流 JSON"
                return
            }
            scan()
        } catch (error) {
            notice = "无法解析工作流 JSON"
        }
    }

    function resolveLibraryFiles() {
        const scope = libraryScope
        const resolved = controller.selectedLibraryInputs(scope.id, scope.filter, scope.shown, scope.selection)
        if (resolved.error || !resolved.paths.length) {
            ready = false
            notice = resolved.error || "资料库中没有可用的所选输入"
            return false
        }
        files = Array.from(resolved.paths, path => String(path))
        return true
    }

    function scan() {
        rows = []
        ready = false
        if (!workflow || (libraryScope && !resolveLibraryFiles())) return
        pending = true
        notice = "正在检查工作流…"
        controller.previewGraph(workflow, files)
    }

    function run() {
        if (!libraryScope || !ready || !resolveLibraryFiles()) return false
        const error = controller.submitGraph(workflow, files, destination)
        if (error) {
            notice = error
            return false
        }
        close()
        submitted()
        return true
    }

    Connections {
        target: pane.controller
        function onFlowPreviewReady(result, error) {
            if (!pane.visible || !pane.pending) return
            pane.pending = false
            pane.ready = !error
            pane.rows = result.nodes || []
            pane.notice = error || ("检查了 " + result.inputs + " 个输入文件。每个节点最多列出 12 条路径。")
        }
    }

    contentItem: ColumnLayout {
        Label {
            Layout.fillWidth: true
            visible: !!pane.workflowName
            text: pane.workflowName
            textFormat: Text.PlainText
            elide: Text.ElideMiddle
            font.bold: true
        }
        Label {
            Layout.fillWidth: true
            text: pane.notice
            wrapMode: Text.WrapAnywhere
            textFormat: Text.PlainText
        }
        ListView {
            id: previewList
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 10
            model: pane.rows
            delegate: Column {
                id: row
                required property var modelData
                width: previewList.width - 10
                spacing: 3
                Label {
                    text: row.modelData.id + " · 输入 " + row.modelData.incoming + (row.modelData.kind === "filter"
                          ? " · 进入分支 " + row.modelData.matched : " · 预计处理 " + row.modelData.matched)
                          + (row.modelData.pending ? " · " + row.modelData.pending + " 项为预估" : "")
                    font.bold: true
                }
                Label {
                    width: parent.width
                    text: (row.modelData.incoming_estimates > 0 ? "含预估产物，以下为来源路径\n" : "") +
                        (row.modelData.input_files || []).join("\n")
                    visible: !!text
                    wrapMode: Text.WrapAnywhere
                    color: Theme.secondary
                    textFormat: Text.PlainText
                }
                Label {
                    width: parent.width
                    visible: row.modelData.kind === "filter" && row.modelData.matched !== row.modelData.incoming
                    text: row.modelData.matched > 0 ? "进入分支的文件\n" + (row.modelData.files || []).join("\n") : "此分支没有匹配文件"
                    wrapMode: Text.WrapAnywhere
                    textFormat: Text.PlainText
                }
                Label {
                    width: parent.width
                    text: (row.modelData.messages || []).join("\n")
                    visible: !!text
                    wrapMode: Text.WrapAnywhere
                    color: Theme.warning
                    textFormat: Text.PlainText
                }
            }
            ScrollBar.vertical: ScrollBar {}
        }
        RowLayout {
            Layout.fillWidth: true
            visible: !!pane.libraryScope
            Label { text: "输出目录" }
            TextField {
                Layout.fillWidth: true
                text: pane.destination
                onTextEdited: pane.destination = text
            }
        }
    }
    footer: RowLayout {
        GlowButton {
            text: "重新预演"
            visible: !!pane.libraryScope
            enabled: !!pane.workflow && !pane.pending && !pane.controller.inspecting
            onClicked: pane.scan()
        }
        Item { Layout.fillWidth: true }
        GlowButton { text: "关闭"; onClicked: pane.close() }
        GlowButton {
            objectName: "runLibraryWorkflow"
            text: "运行工作流"
            primary: true
            visible: !!pane.libraryScope
            enabled: pane.ready && pane.destination.trim().length > 0
            onClicked: pane.run()
        }
    }
}
