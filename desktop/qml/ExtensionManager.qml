pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs

SurfaceDialog {
    id: pane
    helpProvider: pane.controller
    helpId: "page.extension"
    required property var controller
    property var plugins: []
    property var inputs: []
    property string output: ""
    property string selectedId: ""
    property string notice: ""
    readonly property var selected: plugins.find(plugin => plugin.id === selectedId) || null
    signal submitted()
    title: "本地插件"
    anchors.centerIn: Overlay.overlay
    modal: true
    width: Math.min(parent.width - 32, 760)
    height: Math.min(parent.height - 32, 540)

    function refresh() {
        const result = controller.extensions()
        plugins = result.plugins || []
        if (!selected) selectedId = plugins.length ? plugins[0].id : ""
        if (result.error) notice = result.error
    }
    function show(paths, destination) {
        inputs = Array.from(paths)
        output = destination
        notice = ""
        refresh()
        open()
    }
    function install(url) {
        const error = controller.installExtension(url)
        notice = error || "已安装。查看工具步骤和权限后可启用。"
        refresh()
        return !error
    }
    function setEnabled(enabled) {
        const error = controller.enableExtension(selectedId, enabled)
        notice = error || (enabled ? "已启用" : "已禁用")
        refresh()
        return !error
    }
    function uninstall(id) {
        const error = controller.uninstallExtension(id)
        notice = error || "已卸载"
        refresh()
        return !error
    }
    function run() {
        const error = controller.runExtension(selectedId, inputs, output)
        if (error) {
            notice = error
            refresh()
            return false
        }
        close()
        submitted()
        return true
    }
    FileDialog {
        id: picker
        title: "安装本地声明式插件"
        nameFilters: ["万象插件清单 (*.omnora-plugin.json)"]
        onAccepted: pane.install(selectedFile)
    }
    NativeExtensionManager {
        id: nativePane
        objectName: "nativeExtensionManager"
        controller: pane.controller
        onSubmitted: { pane.close(); pane.submitted() }
    }
    function openNativePlugins() {
        nativePane.show(inputs, output)
    }
    Dialog {
        id: removal
        property string pluginId: ""
        title: "卸载插件"
        anchors.centerIn: Overlay.overlay
        modal: true
        footer: GlassDialogButtons {}
        standardButtons: Dialog.Ok | Dialog.Cancel
        Label { text: "卸载后，已生成的产物和任务历史仍可查看。"; wrapMode: Text.WordWrap }
        onAccepted: pane.uninstall(pluginId)
    }
    contentItem: ColumnLayout {
        RowLayout {
            Layout.fillWidth: true
            GlowButton { text: "安装插件…"; onClicked: picker.open() }
            GlowButton {
                text: "签名插件…"
                visible: pane.controller.nativePluginsAvailable()
                onClicked: pane.openNativePlugins()
            }
            Item { Layout.fillWidth: true }
            Label { text: pane.plugins.length + " 个插件"; color: Theme.secondary }
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            ListView {
                id: pluginList
                Layout.preferredWidth: Math.min(pane.width * 0.36, 230)
                Layout.fillHeight: true
                model: pane.plugins
                clip: true
                spacing: 6
                ScrollBar.vertical: ScrollBar {}
                delegate: GlowButton {
                    required property var modelData
                    width: pluginList.width - 10
                    text: modelData.name
                    primary: pane.selectedId === modelData.id
                    onClicked: { pane.selectedId = modelData.id; pane.notice = "" }
                }
            }
            ScrollView {
                id: detail
                Layout.fillWidth: true
                Layout.fillHeight: true
                contentWidth: availableWidth
                ColumnLayout {
                    width: detail.availableWidth
                    Label {
                        Layout.fillWidth: true
                        text: pane.selected ? pane.selected.name : "请选择本地插件清单进行安装"
                        textFormat: Text.PlainText
                        font.bold: true
                        wrapMode: Text.WrapAnywhere
                    }
                    Label {
                        Layout.fillWidth: true
                        visible: !!pane.selected
                        text: pane.selected ? pane.selected.version + " · API " + pane.selected.api + " · " +
                            (pane.selected.enabled ? "已启用" : "已禁用") : ""
                        textFormat: Text.PlainText
                        color: Theme.secondary
                    }
                    Label {
                        Layout.fillWidth: true
                        visible: !!pane.selected
                        text: pane.selected ? pane.selected.id + " · " + pane.selected.author + " · " + pane.selected.license : ""
                        textFormat: Text.PlainText
                        wrapMode: Text.WrapAnywhere
                    }
                    Label {
                        Layout.fillWidth: true
                        visible: !!pane.selected
                        text: pane.selected ? pane.selected.description : ""
                        textFormat: Text.PlainText
                        wrapMode: Text.WrapAnywhere
                    }
                    Label {
                        Layout.fillWidth: true
                        visible: !!pane.selected
                        text: "插件可读取工作台所选文件，并在所选输出目录生成产物。"
                        wrapMode: Text.WordWrap
                    }
                    Repeater {
                        model: pane.selected ? pane.selected.steps : []
                        Label {
                            required property var modelData
                            required property int index
                            Layout.fillWidth: true
                            text: (index + 1) + ". " + modelData.tool + " " + JSON.stringify(modelData.params)
                            textFormat: Text.PlainText
                            wrapMode: Text.WrapAnywhere
                        }
                    }
                }
            }
        }
        Label {
            Layout.fillWidth: true
            text: pane.notice || (pane.inputs.length ? "将处理工作台已选的 " + pane.inputs.length + " 个输入。" : "请先在工作台添加要处理的文件。")
            textFormat: Text.PlainText
            wrapMode: Text.WrapAnywhere
        }
        RowLayout {
            Item { Layout.fillWidth: true }
            GlowButton {
                text: pane.selected && pane.selected.enabled ? "禁用" : "启用"
                enabled: !!pane.selected
                onClicked: pane.setEnabled(!pane.selected.enabled)
            }
            GlowButton {
                text: "卸载"
                enabled: !!pane.selected
                onClicked: { removal.pluginId = pane.selectedId; removal.open() }
            }
            GlowButton {
                text: "运行"
                primary: true
                enabled: !!pane.selected && pane.selected.enabled && pane.inputs.length > 0 && !!pane.output.trim()
                onClicked: pane.run()
            }
            GlowButton { text: "关闭"; onClicked: pane.close() }
        }
    }
}
