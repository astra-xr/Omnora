import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

SurfaceDialog {
    id: dialog
    required property var controller
    property int jobIndex: -1
    property string taskId: ""
    property string directory: ""
    property var items: []
    property var selected: []
    readonly property var selectedFiles: items
        .filter(item => item.available && !item.folder && selected.includes(item.path))
        .map(item => item.path)
    readonly property var scanPdfs: items.some(item => item.scanIndex) ?
        items.filter(item => item.available && item.pdf).map(item => item.path) : []
    property string notice: ""
    property var retryItem: null
    property var retryPaths: []
    signal resultFilesChosen(var paths)
    signal libraryRequested(string taskId, var paths)
    signal scanSearchRequested(string path)
    signal privacyReportRequested(int job, string path)
    required property string outputPath

    title: "任务结果"
    anchors.centerIn: Overlay.overlay
    width: Math.min(parent.width - 32, 850)
    height: Math.min(parent.height - 32, 580)
    modal: true

    function showJob(index, folder) {
        jobIndex = index
        taskId = controller.jobs[index]?.taskId || ""
        directory = folder
        items = Array.from(controller.resultItems(index))
        selected = []
        notice = ""
        open()
    }

    function choose(path, checked) {
        selected = checked ? selected.concat([path]) : selected.filter(item => item !== path)
    }

    function selectScanPdfs() {
        selected = scanPdfs.slice()
    }

    function openLibrary() {
        if (!taskId || !selectedFiles.length)
            return false
        close()
        libraryRequested(taskId, selectedFiles)
        return true
    }

    function useSelected() {
        const paths = Array.from(controller.useResults(jobIndex, selected))
        if (!paths.length) {
            notice = "选中的输出已移走或删除"
            items = Array.from(controller.resultItems(jobIndex))
            selected = []
            return
        }
        resultFilesChosen(paths)
        close()
    }

    function openItem(path) {
        notice = controller.openResult(jobIndex, path) ? "" : "无法打开此文件，请查看输出目录"
    }

    function searchScan(path) {
        if (!controller.useResults(jobIndex, [path]).length) {
            notice = "索引已移走或删除"
            return
        }
        close()
        scanSearchRequested(path)
    }

    function openPrivacyReport(path) {
        close()
        privacyReportRequested(jobIndex, path)
    }

    function reviewRetry(item) {
        retryItem = item
        retryPaths = [item.scanFailures[0].path]
        scanRetry.open()
    }

    function submitRetry() {
        if (!retryItem)
            return
        notice = controller.submitScanRetry(jobIndex, retryItem.path, retryPaths, outputPath)
        scanRetry.close()
        if (!notice.length)
            close()
    }

    function sizeLabel(bytes) {
        if (bytes < 1024)
            return bytes + " B"
        if (bytes < 1048576)
            return (bytes / 1024).toFixed(1) + " KiB"
        return (bytes / 1048576).toFixed(2) + " MiB"
    }

    contentItem: ColumnLayout {
        spacing: 8
        RowLayout {
            Layout.fillWidth: true
            Label {
                Layout.fillWidth: true
                text: dialog.items.length ? "输出 " + dialog.items.length + " 项" : "这条记录仅保留了输出目录"
                font.bold: true
            }
            GlowButton {
                objectName: "selectScanPdfs"
                text: "选中扫描 PDF"
                compact: true
                visible: dialog.scanPdfs.length > 0
                onClicked: dialog.selectScanPdfs()
            }
            GlowButton {
                text: "清空选择"
                compact: true
                enabled: dialog.selected.length > 0
                onClicked: dialog.selected = []
            }
        }
        ListView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 4
            model: dialog.items
            delegate: RowLayout {
                id: entry
                required property var modelData
                width: ListView.view.width - 8
                CheckBox {
                    enabled: entry.modelData.available
                    checked: dialog.selected.includes(entry.modelData.path)
                    onToggled: dialog.choose(entry.modelData.path, checked)
                    Accessible.name: "选择 " + entry.modelData.name
                }
                ItemDelegate {
                    Layout.fillWidth: true
                    Layout.preferredHeight: caption.implicitHeight + 16
                    enabled: entry.modelData.canOpen
                    onDoubleClicked: dialog.openItem(entry.modelData.path)
                    contentItem: Column {
                        id: caption
                        spacing: 3
                        Label {
                            width: parent.width
                            text: entry.modelData.name
                            textFormat: Text.PlainText
                            elide: Text.ElideMiddle
                        }
                        Label {
                            width: parent.width
                            elide: Text.ElideRight
                            font.pixelSize: 12
                            text: {
                                const item = entry.modelData
                                if (!item.available)
                                    return "文件已移走或删除"
                                if (item.folder)
                                    return "文件夹"
                                let info = dialog.sizeLabel(item.bytes)
                                if (item.scanSucceeded !== undefined)
                                    info = "已入库 " + item.scanSucceeded + " 份 · " + item.scanFailures.length + " 份待重试"
                                if (item.imagePrivacy)
                                    info = "成功 " + item.imagePrivacy.success + " · 部分成功 " + item.imagePrivacy.partial +
                                           " · 失败 " + item.imagePrivacy.failed + " · 跳过 " + item.imagePrivacy.skipped
                                if (item.imagePrivacyPartial)
                                    info += " · 部分成功，请查看残留"
                                if (item.original_bytes !== undefined)
                                    info = dialog.sizeLabel(item.original_bytes) + " → " + info
                                if (item.target_bytes > 0)
                                    info += " · 目标 " + dialog.sizeLabel(item.target_bytes) +
                                             (item.bytes <= item.target_bytes ? " · 已达标" : " · 超出目标")
                                if (item.sizeChanged)
                                    info += " · 当前文件大小已变化"
                                return info
                            }
                        }
                    }
                }
                GlowButton {
                    visible: !!entry.modelData.scanIndex
                    text: "搜索这批资料"
                    enabled: entry.modelData.available && !dialog.controller.inspecting
                    onClicked: dialog.searchScan(entry.modelData.path)
                }
                GlowButton {
                    visible: (entry.modelData.scanFailures || []).length > 0
                    text: "重试失败项"
                    enabled: entry.modelData.available
                    onClicked: dialog.reviewRetry(entry.modelData)
                }
                GlowButton {
                    text: "打开"
                    visible: !entry.modelData.scanIndex && !entry.modelData.imagePrivacy
                    enabled: entry.modelData.canOpen
                    onClicked: dialog.openItem(entry.modelData.path)
                }
                GlowButton {
                    text: "查看验证报告"
                    visible: !!entry.modelData.imagePrivacy
                    enabled: entry.modelData.available && !dialog.controller.inspecting
                    onClicked: dialog.openPrivacyReport(entry.modelData.path)
                }
            }
            ScrollBar.vertical: ScrollBar {}
        }
        Label { Layout.fillWidth: true; text: dialog.notice; visible: text.length > 0; wrapMode: Text.Wrap }
        RowLayout {
            Layout.fillWidth: true
            GlowButton { text: "打开输出目录"; onClicked: dialog.controller.openFolder(dialog.directory) }
            Item { Layout.fillWidth: true }
            GlowButton { text: "关闭"; onClicked: dialog.close() }
            GlowButton {
                text: "加入资料库" + (dialog.selectedFiles.length ? " (" + dialog.selectedFiles.length + ")" : "")
                objectName: "openLibraryForTaskResults"
                enabled: !!dialog.taskId && dialog.selectedFiles.length > 0 && dialog.selectedFiles.length <= 200
                onClicked: dialog.openLibrary()
            }
            GlowButton {
                text: "用作当前输入" + (dialog.selected.length ? " (" + dialog.selected.length + ")" : "")
                highlighted: true
                enabled: dialog.selected.length > 0
                onClicked: dialog.useSelected()
            }
        }
    }

    Dialog {
        id: scanRetry
        title: "选择要重试的扫描件"
        anchors.centerIn: Overlay.overlay
        modal: true
        width: Math.min(parent.width - 40, 660)
        height: Math.min(parent.height - 40, 440)
        contentItem: ListView {
            clip: true
            spacing: 6
            model: dialog.retryItem ? dialog.retryItem.scanFailures : []
            delegate: RowLayout {
                id: failedFile
                required property var modelData
                width: ListView.view.width - 8
                CheckBox {
                    checked: dialog.retryPaths.includes(failedFile.modelData.path)
                    onToggled: dialog.retryPaths = checked ? dialog.retryPaths.concat([failedFile.modelData.path])
                        : dialog.retryPaths.filter(path => path !== failedFile.modelData.path)
                }
                Label {
                    Layout.fillWidth: true
                    text: failedFile.modelData.path + "\n" + failedFile.modelData.reason
                    textFormat: Text.PlainText
                    wrapMode: Text.WrapAnywhere
                }
            }
            ScrollBar.vertical: ScrollBar {}
        }
        footer: RowLayout {
            Item { Layout.fillWidth: true }
            GlowButton { text: "取消"; onClicked: scanRetry.close() }
            GlowButton {
                text: "重试所选 (" + dialog.retryPaths.length + ")"
                enabled: dialog.retryPaths.length > 0
                highlighted: true
                onClicked: dialog.submitRetry()
            }
        }
    }
}
