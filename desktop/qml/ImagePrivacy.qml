pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "ToolHelpData.js" as HelpData
import QtQuick.Dialogs

SurfaceDialog {
    id: pane
    required property var controller
    helpProvider: controller
    helpId: "image.privacy_clean"
    helpTool: controller.tools?.find(spec => spec.id === helpId) || null
    property var inputPaths: []
    property var images: []
    property var preview: null
    property var reportData: null
    property var replacement: null
    property string pending: ""
    property string notice: ""
    property string page: "setup"
    property string selectedPath: ""
    property int reportJob: -1
    property var selectedCategories: []
    property alias outputDirectory: outputField.text
    property alias modeIndex: mode.currentIndex
    readonly property var groups: ({
        location: "定位", time: "拍摄与编辑时间", device: "设备标识", camera: "镜头与拍摄参数",
        identity: "作者、版权与联系方式", software: "编辑软件与记录", description: "说明与注释",
        maker: "厂商私有信息", preview: "内嵌缩略图与预览", text: "其他文本", unknown: "未知字段",
        exif: "全部 EXIF", xmp: "全部 XMP", iptc: "全部 IPTC", render: "显示所需信息"
    })
    readonly property var modes: ["thorough", "privacy", "location", "custom"]
    readonly property var statuses: ({success: "清理成功", partial: "部分成功 · 请核对残留",
                                      failed: "清理失败", skipped: "已跳过"})
    readonly property bool working: pending.length > 0 || controller.inspecting
    signal submitted()

    title: page === "report" ? "图片隐私验证报告" : "图片隐私清理"
    anchors.centerIn: Overlay.overlay
    width: Math.min(parent.width - 36, 1040)
    height: Math.min(parent.height - 36, 740)
    modal: true
    closePolicy: pending ? Popup.NoAutoClose : Popup.CloseOnEscape

    function request(action, fields) {
        if (pending)
            return false
        pending = action
        const error = controller.previewImagePrivacy(action, fields)
        if (error) {
            pending = ""
            notice = error
            return false
        }
        return true
    }

    function scan() {
        if (!inputPaths.length) {
            images = []
            preview = null
            selectedPath = ""
            return false
        }
        return request("scan", {inputs: inputPaths, recursive: recursive.checked})
    }

    function show(paths, destination) {
        inputPaths = Array.from(paths)
        outputDirectory = destination
        preview = null
        reportData = null
        images = []
        notice = ""
        page = "setup"
        open()
        if (inputPaths.length)
            scan()
    }

    function addUrls(urls) {
        if (working)
            return false
        const next = inputPaths.slice()
        for (const url of urls) {
            const path = controller.localPath(url)
            if (path && !next.includes(path))
                next.push(path)
        }
        inputPaths = next
        return scan()
    }

    function select(path) {
        if (working)
            return false
        selectedPath = path
        preview = null
        notice = ""
        return request("inspect", {path: path})
    }

    function showReport(index, path) {
        if (working)
            return false
        reportJob = index
        preview = null
        reportData = null
        notice = ""
        page = "report"
        pending = "report"
        open()
        const error = controller.readImagePrivacyReport(index, path)
        if (error) {
            pending = ""
            notice = error
            return false
        }
        return true
    }

    function previewOutput(row) {
        if (!row.output)
            return false
        const item = Array.from(controller.resultItems(reportJob)).find(output => output.name === row.output &&
            output.available && output.path)
        return !!item && select(item.path)
    }

    function toggleGroup(key, checked) {
        selectedCategories = checked ? selectedCategories.concat([key]) : selectedCategories.filter(item => item !== key)
    }

    function options() {
        return {mode: modes[modeIndex], categories: selectedCategories.join(","), recursive: recursive.checked,
                naming: nameRule.text, conflict: ["rename", "skip", "fail"][collision.currentIndex],
                anonymous: anonymous.checked, reset_times: resetTimes.checked, allow_tiff_rewrite: rewriteTiff.checked}
    }

    function replaceSelected(restore) {
        if (working || !preview || !selectedPath)
            return false
        if (restore && (!replacement || replacement.path !== selectedPath))
            return false
        return request(restore ? "restore" : "replace", {
            path: selectedPath, snapshot: preview.snapshot, confirmed: true, params: options(),
            backup: restore ? replacement.backup : "", backup_snapshot: restore ? replacement.backup_snapshot : ""
        })
    }

    function run() {
        if (working || !images.length || !outputDirectory.trim() || (modeIndex === 3 && !selectedCategories.length))
            return false
        if (!anonymous.checked && !nameRule.text.trim()) {
            notice = "请输入产物文件名规则"
            return false
        }
        const before = controller.jobs.length
        controller.submit("image.privacy_clean", Array.from(images, item => item.path), options(), outputDirectory)
        if (controller.jobs.length === before) {
            notice = "任务未能提交"
            return false
        }
        close()
        submitted()
        return true
    }

    function summarize(counts) {
        return Object.keys(counts || {}).map(key => (groups[key] || "未知字段") + " " + counts[key]).join("、") || "无"
    }

    function fileSize(bytes) {
        return bytes >= 1048576 ? (bytes / 1048576).toFixed(2) + " MiB" :
            bytes >= 1024 ? (bytes / 1024).toFixed(1) + " KiB" : bytes + " B"
    }

    function dataTime(value) {
        return value ? Qt.formatDateTime(new Date(value), "yyyy-MM-dd HH:mm:ss") : "未知"
    }

    onClosed: {
        preview = null
        reportData = null
        selectedPath = ""
    }
    onAboutToHide: closeConfirmation.close()

    Connections {
        target: pane.controller
        function onImagePrivacyReady(action, result, error) {
            if (action !== pane.pending)
                return
            pane.pending = ""
            if (!pane.visible)
                return
            if (error) {
                if (action === "scan") {
                    pane.images = []
                    pane.preview = null
                }
                pane.notice = error
                return
            }
            if (action === "scan") {
                pane.images = result.items || []
                if (pane.images.length) {
                    // The shared inspection runner has cleared the old request by this point.
                    pane.selectedPath = pane.images[0].path
                    pane.preview = null
                    pane.request("inspect", {path: pane.selectedPath})
                } else {
                    pane.preview = null
                    pane.notice = "所选范围内没有可检查的图片"
                }
            } else if (action === "inspect") {
                pane.preview = result
            } else if (action === "report") {
                pane.reportData = result
            } else if (action === "replace" || action === "restore") {
                pane.replacement = action === "replace" ? result : null
                const basedOn = action === "replace" ? "已通过复验并覆盖原件。原件备份 " : "已恢复原件。替换前的图片备份 "
                pane.notice = basedOn + result.backup + (result.time_warning ? "　" + result.time_warning : "")
                pane.preview = null
                pane.request("inspect", {path: pane.selectedPath})
            }
        }
    }

    FileDialog {
        id: filePicker
        fileMode: FileDialog.OpenFiles
        title: "导入图片"
        nameFilters: ["图片 (*.jpg *.jpeg *.png *.webp *.gif *.bmp *.tif *.tiff *.heic *.heif *.avif)", "所有文件 (*)"]
        onAccepted: pane.addUrls(selectedFiles)
    }

    FolderDialog {
        id: inputFolder
        title: "导入图片文件夹"
        onAccepted: pane.addUrls([selectedFolder])
    }

    Dialog {
        id: closeConfirmation
        property bool restoring: false
        title: restoring ? "恢复原件备份" : "覆盖原件"
        width: Math.min(pane.width - 28, 610)
        anchors.centerIn: Overlay.overlay
        modal: true
        footer: GlassDialogButtons {}
        standardButtons: Dialog.Ok | Dialog.Cancel
        contentItem: ColumnLayout {
            Label { Layout.fillWidth: true; text: pane.selectedPath; textFormat: Text.PlainText; wrapMode: Text.WrapAnywhere }
            Label {
                Layout.fillWidth: true
                text: closeConfirmation.restoring ? "恢复时会备份当前图片。" :
                    "清理和复验通过后才替换原文件。包含原始元数据的备份会保存在同一目录，请留意分享范围。"
                wrapMode: Text.WordWrap
            }
        }
        onAccepted: pane.replaceSelected(restoring)
    }

    FolderDialog {
        id: outputFolder
        title: "选择清理产物目录"
        onAccepted: pane.outputDirectory = pane.controller.localPath(selectedFolder)
    }

    contentItem: ColumnLayout {
        Label {
            Layout.fillWidth: true
            text: "清理只能移除文件里的元数据。请另行检查画面中可见的地址、人脸、车牌、二维码和通知，清理后的图片仍可能暴露身份。"
            textFormat: Text.PlainText
            wrapMode: Text.WordWrap
            color: Theme.secondary
        }
        RowLayout {
            visible: pane.page === "setup"
            enabled: visible
            Layout.fillWidth: true
            GlowButton { text: "添加图片…"; enabled: !pane.working; onClicked: filePicker.open() }
            GlowButton { text: "添加文件夹…"; enabled: !pane.working; onClicked: inputFolder.open() }
            CheckBox {
                id: recursive
                text: "扫描子文件夹"
                checked: true
                enabled: !pane.working
                onToggled: pane.scan()
            }
            GlowButton {
                text: "清空"
                enabled: !pane.working && pane.inputPaths.length > 0
                onClicked: { pane.inputPaths = []; pane.notice = ""; pane.scan() }
            }
            Item { Layout.fillWidth: true }
            Label { text: pane.images.length + " 张"; color: Theme.secondary }
        }

        RowLayout {
            visible: pane.page === "setup"
            enabled: visible
            Layout.fillWidth: true
            Layout.fillHeight: visible
            ColumnLayout {
                Layout.preferredWidth: Math.min(265, pane.width * 0.29)
                Layout.fillHeight: true
                Image {
                    Layout.fillWidth: true
                    Layout.preferredHeight: pane.preview ? 120 : 28
                    fillMode: Image.PreserveAspectFit
                    source: pane.page === "setup" && pane.preview ? pane.preview.thumbnail : ""
                    cache: false
                }
                Item {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    ListView {
                        id: fileList
                        anchors.fill: parent
                        clip: true
                        model: pane.images
                        spacing: 4
                        ScrollBar.vertical: ScrollBar {}
                        delegate: GlowButton {
                            required property var modelData
                            width: fileList.width - 8
                            text: modelData.name
                            centered: false
                            compact: true
                            enabled: !pane.working
                            selected: modelData.path === pane.selectedPath
                            onClicked: pane.select(modelData.path)
                        }
                    }
                    Label {
                        anchors.centerIn: parent
                        visible: !pane.images.length
                        text: "将图片或文件夹拖到这里"
                        color: Theme.secondary
                    }
                    DropArea {
                        anchors.fill: parent
                        enabled: !pane.working
                        onDropped: drop => {
                            if (drop.hasUrls && pane.addUrls(drop.urls))
                                drop.acceptProposedAction()
                        }
                    }
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Label {
                    Layout.fillWidth: true
                    font.bold: true
                    text: pane.preview ? pane.preview.format + " · " + pane.preview.width + " × " + pane.preview.height +
                          " · " + pane.preview.frames + " 帧/页 · " + pane.preview.count + " 个元数据项" : "图片元数据"
                    textFormat: Text.PlainText
                    wrapMode: Text.WordWrap
                }
                Label {
                    Layout.fillWidth: true
                    visible: !!pane.preview
                    text: pane.preview ? "创建 " + pane.dataTime(pane.preview.created_ms) + "　修改 " +
                                          pane.dataTime(pane.preview.modified_ms) : ""
                    wrapMode: Text.WordWrap
                    color: Theme.secondary
                }
                Label {
                    Layout.fillWidth: true
                    visible: !!pane.preview
                    color: pane.preview && pane.preview.sensitive.length ? Theme.error : Theme.secondary
                    text: pane.preview && pane.preview.sensitive.length ?
                        "发现敏感信息　" + Array.from(pane.preview.sensitive, key => pane.groups[key]).join("、") :
                        "已识别的字段中未发现高敏信息，仍请核对未知字段。"
                    wrapMode: Text.WordWrap
                }
                ListView {
                    id: fieldList
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    model: pane.preview ? pane.preview.fields : []
                    ScrollBar.vertical: ScrollBar {}
                    delegate: Column {
                        required property var modelData
                        width: fieldList.width - 12
                        spacing: 3
                        Label {
                            width: parent.width
                            text: modelData.category + " · " + modelData.name + " · " + modelData.risk
                            textFormat: Text.PlainText
                            wrapMode: Text.WrapAnywhere
                            color: modelData.risk === "高" ? Theme.error : Theme.ink
                        }
                        Label {
                            width: parent.width
                            text: modelData.value
                            textFormat: Text.PlainText
                            color: Theme.secondary
                            wrapMode: Text.WrapAnywhere
                        }
                    }
                }
                Label {
                    visible: !!pane.preview && pane.preview.field_count > 300
                    text: "预览列出前 300 项，清理时仍按完整可验证字段处理。"
                    color: Theme.secondary
                }
            }
        }

        ScrollView {
            id: settings
            visible: pane.page === "setup"
            enabled: visible
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(settingsBody.implicitHeight + 6, Math.max(115, pane.height * 0.32))
            contentWidth: availableWidth
            clip: true
            ColumnLayout {
                id: settingsBody
                width: settings.availableWidth
                RowLayout {
                    Layout.fillWidth: true
                    Label { text: "清理模式" }
                    ComboBox {
                        id: mode
                        readonly property string fieldHelp: HelpData.tip(pane.controller, pane.helpTool, {key: "mode"}, pane.helpEntry)
                        hoverEnabled: !!fieldHelp
                        Accessible.description: fieldHelp
                        ToolHelpTip { target: mode; description: mode.fieldHelp }
                        model: ["彻底清理", "隐私清理", "仅清除定位", "自定义清理"]
                        Accessible.name: "清理模式"
                    }
                    Label { text: "重名" }
                    ComboBox {
                        id: collision
                        readonly property string fieldHelp: HelpData.tip(pane.controller, pane.helpTool, {key: "conflict"}, pane.helpEntry)
                        hoverEnabled: !!fieldHelp
                        Accessible.description: fieldHelp
                        ToolHelpTip { target: collision; description: collision.fieldHelp }
                        model: ["自动编号", "跳过", "该文件失败"]; Accessible.name: "重名处理"
                    }
                    Item { Layout.fillWidth: true }
                }
                Flow {
                    Layout.fillWidth: true
                    visible: pane.modeIndex === 3
                    spacing: 5
                    Repeater {
                        model: Object.keys(pane.groups).filter(key => key !== "render")
                        CheckBox {
                            required property string modelData
                            text: pane.groups[modelData]
                            checked: pane.selectedCategories.includes(modelData)
                            onToggled: pane.toggleGroup(modelData, checked)
                        }
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    Label { text: "输出目录" }
                    TextField { id: outputField; Layout.fillWidth: true; Accessible.name: "图片清理输出目录" }
                    GlowButton { text: "选择…"; onClicked: outputFolder.open() }
                }
                RowLayout {
                    Layout.fillWidth: true
                    Label { text: "文件名规则" }
                    TextField {
                        id: nameRule
                        readonly property string fieldHelp: HelpData.tip(pane.controller, pane.helpTool, {key: "naming"}, pane.helpEntry)
                        hoverEnabled: !!fieldHelp
                        Accessible.description: fieldHelp
                        ToolHelpTip { target: nameRule; description: nameRule.fieldHelp }
                        Layout.fillWidth: true
                        enabled: !anonymous.checked
                        text: "{stem}-已清理"
                        placeholderText: "{stem} 原名，{n} 序号"
                        Accessible.name: "图片清理文件名规则"
                    }
                    CheckBox {
                        id: anonymous
                        readonly property string fieldHelp: HelpData.tip(pane.controller, pane.helpTool, {key: "anonymous"}, pane.helpEntry)
                        hoverEnabled: !!fieldHelp
                        Accessible.description: fieldHelp
                        ToolHelpTip { target: anonymous; description: anonymous.fieldHelp }
                        text: "匿名文件名"
                    }
                    CheckBox {
                        id: resetTimes
                        readonly property string fieldHelp: HelpData.tip(pane.controller, pane.helpTool, {key: "reset_times"}, pane.helpEntry)
                        hoverEnabled: !!fieldHelp
                        Accessible.description: fieldHelp
                        ToolHelpTip { target: resetTimes; description: resetTimes.fieldHelp }
                        text: "重置文件时间"
                    }
                }
                CheckBox {
                    id: rewriteTiff
                    readonly property string fieldHelp: HelpData.tip(pane.controller, pane.helpTool, {key: "allow_tiff_rewrite"}, pane.helpEntry)
                    hoverEnabled: !!fieldHelp
                    Accessible.description: fieldHelp
                    ToolHelpTip { target: rewriteTiff; description: rewriteTiff.fieldHelp }
                    text: "允许无损重写 TIFF（可能改变文件大小）"
                    enabled: pane.modeIndex === 0
                }
                Label {
                    Layout.fillWidth: true
                    color: Theme.secondary
                    text: "JPEG、PNG、WebP、GIF、标准 BMP 和受支持的单图 AVIF 可按结构清理。HEIC / HEIF 和复杂 AVIF 仅检查。"
                    wrapMode: Text.WordWrap
                }
            }
        }

        ColumnLayout {
            visible: pane.page === "report"
            enabled: visible
            Layout.fillHeight: visible
            Layout.fillWidth: true
            Label {
                Layout.fillWidth: true
                font.bold: true
                text: {
                    const counts = pane.reportData ? pane.reportData.counts : ({})
                    return "成功 " + (counts.success || 0) + "　部分成功 " + (counts.partial || 0) +
                           "　失败 " + (counts.failed || 0) + "　跳过 " + (counts.skipped || 0)
                }
            }
            Image {
                Layout.fillWidth: true
                Layout.preferredHeight: 120
                visible: !!pane.preview
                source: visible ? pane.preview.thumbnail : ""
                fillMode: Image.PreserveAspectFit
                cache: false
            }
            ListView {
                id: reportList
                Layout.fillHeight: true
                Layout.fillWidth: true
                clip: true
                spacing: 9
                model: pane.reportData ? pane.reportData.images : []
                ScrollBar.vertical: ScrollBar {}
                delegate: RowLayout {
                    required property var modelData
                    width: reportList.width - 12
                    ColumnLayout {
                        Layout.fillWidth: true
                        Label {
                            Layout.fillWidth: true
                            font.bold: true
                            text: modelData.item + " · " + (pane.statuses[modelData.status] || "状态未知")
                            textFormat: Text.PlainText
                            wrapMode: Text.WrapAnywhere
                        }
                        Label {
                            Layout.fillWidth: true
                            text: modelData.decoded ? modelData.before_count + " → " + modelData.after_count + " 项 · " +
                                  pane.fileSize(modelData.before_bytes) + " → " + pane.fileSize(modelData.after_bytes) +
                                  " · 可解码，像素与帧结构一致" : modelData.reason || "没有通过复验的产物"
                            textFormat: Text.PlainText
                            wrapMode: Text.WrapAnywhere
                        }
                        Label {
                            Layout.fillWidth: true
                            visible: !!modelData.decoded
                            text: "已去除 " + pane.summarize(modelData.removed) + "　残留 " + pane.summarize(modelData.residual) +
                                  (modelData.sensitive_remaining ? "　仍有敏感信息" : "") +
                                  (modelData.metadata_uncertain ? "　有字段无法确认" : "")
                            textFormat: Text.PlainText
                            wrapMode: Text.WrapAnywhere
                        }
                    }
                    GlowButton {
                        visible: !!modelData.output
                        text: "预览副本"
                        enabled: !pane.working
                        onClicked: pane.previewOutput(modelData)
                    }
                }
            }
        }

        Label {
            Layout.fillWidth: true
            visible: pane.notice.length > 0 || pane.working
            text: pane.working ? "正在本机读取…" : pane.notice
            textFormat: Text.PlainText
            color: Theme.secondary
            wrapMode: Text.WordWrap
        }
        RowLayout {
            GlowButton {
                text: "覆盖原件…"
                visible: Qt.platform.os === "windows" && pane.page === "setup" && pane.images.length === 1
                enabled: visible && !pane.working && !!pane.preview && !anonymous.checked &&
                         (pane.modeIndex !== 3 || pane.selectedCategories.length > 0)
                onClicked: { closeConfirmation.restoring = false; closeConfirmation.open() }
            }
            GlowButton {
                text: "恢复原件…"
                visible: pane.page === "setup" && !!pane.replacement && pane.replacement.path === pane.selectedPath
                enabled: visible && !pane.working && !!pane.preview
                onClicked: { closeConfirmation.restoring = true; closeConfirmation.open() }
            }
            Item { Layout.fillWidth: true }
            GlowButton { text: "关闭"; enabled: !pane.pending; onClicked: pane.close() }
            GlowButton {
                text: "清理并复验"
                visible: pane.page === "setup"
                primary: true
                enabled: !pane.working && pane.images.length > 0 && !!pane.outputDirectory.trim() &&
                         (pane.modeIndex !== 3 || pane.selectedCategories.length > 0)
                onClicked: pane.run()
            }
        }
    }
}
