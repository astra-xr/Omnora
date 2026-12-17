pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

SurfaceDialog {
    id: dialog
    required property var controller
    helpProvider: controller
    helpId: "file.rename"
    helpTool: controller.tools?.find(spec => spec.id === helpId) || null
    signal taskSubmitted(string taskId)
    property var rows: []
    property var inputs: []
    property var options: ({})
    property string destination: ""
    property string planId: ""
    property string presetIdentity: ""
    property string notice: ""
    property bool loading: false
    readonly property bool applicable: !loading && !manualEditor.visible && notice === "" && planId !== "" && rows.length > 0 &&
                                       !rows.some(row => row.error)

    title: "批量重命名预览"
    anchors.centerIn: Overlay.overlay
    width: Math.min(parent.width - 32, 880)
    height: Math.min(parent.height - 32, 570)
    modal: true
    onClosed: manualEditor.close()

    function showPreview(paths, params, output, identity) {
        if (controller.inspecting)
            return
        inputs = paths.slice()
        options = Object.assign({}, params)
        // A manual name is only valid against this preview's input and order.
        delete options.expected_plan
        delete options.manual_names
        destination = output
        presetIdentity = identity || ""
        rows = []
        planId = ""
        notice = ""
        loading = true
        open()
        controller.previewRename(inputs, options)
    }

    function editRow(row) {
        if (loading || controller.inspecting || !row || !row.source) return
        manualEditor.sourcePath = row.source
        manualField.text = row.custom ? options.manual_names[row.source] : row.name || row.old
        manualEditor.open()
    }

    function recheckName(path, name) {
        if (!visible || loading || controller.inspecting || !rows.some(row => row.source === path))
            return false
        const names = Object.assign({}, options.manual_names || {})
        if (name.trim())
            names[path] = name
        else
            delete names[path]
        options = Object.assign({}, options, {manual_names: names})
        planId = ""
        notice = ""
        loading = true
        controller.previewRename(inputs, options)
        return true
    }

    function submitPreview() {
        if (!applicable)
            return
        const confirmed = Object.assign({}, options, {expected_plan: planId})
        let taskId = ""
        if (presetIdentity) {
            if (!controller.submitPreset(presetIdentity, "file.rename", [], inputs, confirmed, destination)) {
                notice = "未能启动重命名预设"
                return
            }
            taskId = controller.jobs[controller.jobs.length - 1]?.taskId || ""
        } else {
            taskId = controller.submit("file.rename", inputs, confirmed, destination)
        }
        if (!taskId) {
            notice = "未能提交重命名任务"
            return
        }
        taskSubmitted(taskId)
        close()
    }

    Connections {
        target: dialog.controller
        function onRenamePreviewReady(rows, plan, error) {
            dialog.rows = Array.from(rows)
            dialog.planId = plan
            dialog.notice = error
            dialog.loading = false
        }
    }

    SurfaceDialog {
        id: manualEditor
        objectName: "editRenameRow"
        property string sourcePath: ""
        title: "修改输出文件名"
        modal: true
        anchors.centerIn: Overlay.overlay
        width: Math.min(parent.width - 32, 460)
        onOpened: { manualField.forceActiveFocus(); manualField.selectAll() }

        function apply(name) {
            if (dialog.recheckName(sourcePath, name))
                close()
        }

        contentItem: ColumnLayout {
            Label {
                Layout.fillWidth: true
                text: "输入完整文件名（含扩展名）。仅复制字节，不会转换格式。留空恢复批量规则。"
                wrapMode: Text.Wrap
            }
            TextField {
                id: manualField
                objectName: "renameRowName"
                Accessible.name: "自定义输出文件名"
                Layout.fillWidth: true
                maximumLength: 255
                onAccepted: manualEditor.apply(text)
            }
            RowLayout {
                Layout.fillWidth: true
                GlowButton { text: "恢复规则"; onClicked: manualEditor.apply("") }
                Item { Layout.fillWidth: true }
                GlowButton { text: "取消"; onClicked: manualEditor.close() }
                GlowButton {
                    objectName: "recheckRenameRow"
                    text: "重新检查"
                    primary: true
                    onClicked: manualEditor.apply(manualField.text)
                }
            }
        }
    }

    contentItem: ColumnLayout {
        spacing: 8
        Label {
            Layout.fillWidth: true
            text: dialog.loading ? "正在生成预览…" : dialog.notice ||
                  (dialog.rows.length + " 项 · " + dialog.rows.filter(item => item.error).length + " 项需要处理")
            font.bold: true
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
        }
        RowLayout {
            Layout.fillWidth: true
            Label { Layout.fillWidth: true; Layout.preferredWidth: 1; text: "原文件名"; font.bold: true }
            Label { Layout.fillWidth: true; Layout.preferredWidth: 1; text: "输出文件名"; font.bold: true }
        }
        ListView {
            id: rowsView
            objectName: "renamePreviewRows"
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 6
            model: dialog.rows
            delegate: RowLayout {
                id: item
                required property var modelData
                width: rowsView.width - 10
                Label {
                    Layout.fillWidth: true
                    Layout.preferredWidth: 1
                    text: item.modelData.old
                    textFormat: Text.PlainText
                    elide: Text.ElideMiddle
                    ToolTip.visible: sourceHover.hovered
                    ToolTip.text: item.modelData.source
                    HoverHandler { id: sourceHover }
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.preferredWidth: 1
                    Label {
                        Layout.fillWidth: true
                        text: item.modelData.name || "—"
                        textFormat: Text.PlainText
                        elide: Text.ElideMiddle
                    }
                    Label {
                        visible: !!item.modelData.error
                        Layout.fillWidth: true
                        text: item.modelData.error
                        textFormat: Text.PlainText
                        wrapMode: Text.Wrap
                    }
                }
                GlowButton {
                    text: item.modelData.custom ? "已改 · 编辑" : "编辑"
                    compact: true
                    enabled: !dialog.loading && !dialog.controller.inspecting
                    onClicked: dialog.editRow(item.modelData)
                }
            }
            ScrollBar.vertical: ScrollBar {}
        }
        Label { text: "输出为副本，原文件保留。"; Layout.fillWidth: true }
        RowLayout {
            Layout.fillWidth: true
            Item { Layout.fillWidth: true }
            GlowButton { text: "返回修改"; onClicked: dialog.close() }
            GlowButton { text: "复制并重命名"; highlighted: true; enabled: dialog.applicable; onClicked: dialog.submitPreview() }
        }
    }
}
