import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs

SurfaceDialog {
    id: pane
    required property var controller
    helpProvider: controller
    helpId: "page.image"
    required property string outputDirectory
    signal outputDirectorySelected(string directory)
    property string sourcePath: ""
    property string logoPath: ""
    property string message: ""
    property var preview: null
    property var crop: null
    property int rotation: 0
    property int revision: 0
    property int displayedRevision: -1
    property bool pending: false
    property bool cropMode: false
    property real panX: 0
    property real panY: 0
    readonly property bool currentPreview: !!preview && revision === displayedRevision && !controller.inspecting
    title: "图片工作台"
    anchors.centerIn: Overlay.overlay
    width: Math.min(parent.width - 24, 1240)
    height: Math.min(parent.height - 24, 840)
    modal: true
    closePolicy: Popup.NoAutoClose

    function openImage(path) {
        if (!path || controller.inspecting)
            return
        sourcePath = path
        preview = null
        frame.to = 1
        frame.value = 1
        resetEdits()
    }

    function resetEdits() {
        crop = null
        cropMode = false
        rotation = 0
        flipX.checked = false
        flipY.checked = false
        brightness.value = 100
        contrast.value = 100
        saturation.value = 100
        watermark.text = ""
        logoPath = ""
        opacity.value = 70
        quality.value = 85
        target.value = 0
        format.currentIndex = 0
        fit()
        change()
    }

    function change() {
        ++revision
        message = ""
        pending = sourcePath.length > 0
        debounce.restart()
    }

    function requestPreview() {
        if (!visible || !pending || controller.inspecting)
            return
        pending = false
        controller.previewImageWorkbench(sourcePath, {
            frame: frame.value - 1, format: format.currentText, quality: quality.value,
            target_kib: target.value, crop: crop, rotation: rotation,
            flip_horizontal: flipX.checked, flip_vertical: flipY.checked,
            brightness: Math.round(brightness.value), contrast: Math.round(contrast.value),
            saturation: Math.round(saturation.value), text: watermark.text,
            watermark: logoPath, opacity: opacity.value
        }, revision)
    }

    function fit() {
        zoom.value = 1
        panX = 0
        panY = 0
    }

    function resizeView(delta) { zoom.value = Math.min(zoom.to, Math.max(zoom.from, zoom.value + delta)) }
    function pan(x, y) { panX = x; panY = y }

    function formatSize(bytes) {
        if (bytes >= 1048576)
            return (bytes / 1048576).toFixed(2) + " MiB"
        return (bytes / 1024).toFixed(1) + " KiB"
    }

    function exportImage() {
        if (!currentPreview)
            return
        const error = controller.saveWorkbench("image", outputDirectory, revision)
        message = error || "已导出到输出目录，任务中心可查看结果"
    }

    function confirmWallpaper() {
        if (!currentPreview || !controller.desktopWallpaperSupported())
            return
        wallpaperConfirmation.candidateRevision = revision
        wallpaperImage.source = preview.after
        wallpaperSize.text = preview.width + " × " + preview.height + " 像素"
        wallpaperConfirmation.open()
    }

    onClosed: {
        wallpaperConfirmation.close()
        debounce.stop()
        controller.clearWorkbench("image")
        pending = false
        preview = null
        sourcePath = ""
        message = ""
    }
    Timer {
        id: debounce
        interval: 210
        repeat: false
        onTriggered: pane.requestPreview()
    }
    Shortcut { sequence: "Escape"; enabled: pane.visible; onActivated: pane.close() }
    Shortcut { sequence: "Ctrl+S"; enabled: pane.visible && pane.currentPreview; onActivated: pane.exportImage() }
    Connections {
        target: pane.controller
        function onInspectionChanged() {
            if (pane.visible && pane.pending && !pane.controller.inspecting)
                debounce.restart()
        }
        function onImageWorkbenchReady(revision, result, error) {
            if (!pane.visible || revision !== pane.revision)
                return
            pane.message = error
            if (!error) {
                pane.displayedRevision = revision
                pane.preview = result
                frame.to = result.frames
            }
        }
    }
    SurfaceDialog {
        id: wallpaperConfirmation
        objectName: "wallpaperConfirmation"
        property int candidateRevision: -1
        title: "设为 Windows 桌面壁纸"
        parent: Overlay.overlay
        anchors.centerIn: parent
        modal: true
        width: Math.min(490, parent ? parent.width - 32 : 490)
        closePolicy: Popup.CloseOnEscape
        onClosed: {
            candidateRevision = -1
            wallpaperImage.source = ""
        }
        contentItem: ColumnLayout {
            spacing: 10
            Image {
                id: wallpaperImage
                Layout.fillWidth: true
                Layout.preferredHeight: 220
                fillMode: Image.PreserveAspectFit
                asynchronous: true
                cache: false
            }
            Label {
                id: wallpaperSize
                Layout.fillWidth: true
            }
            Label {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                text: "将当前编辑结果设为桌面背景，沿用系统显示方式。万象保留本机副本，不改原图；透明区域会填充为深色。不设置锁屏，也不支持单独选某块显示器。"
            }
            RowLayout {
                Layout.fillWidth: true
                Item { Layout.fillWidth: true }
                GlowButton { text: "取消"; onClicked: wallpaperConfirmation.close() }
                GlowButton {
                    objectName: "wallpaperConfirmApply"
                    text: "确认设置"
                    primary: true
                    enabled: pane.visible && pane.currentPreview && wallpaperImage.status === Image.Ready
                             && wallpaperConfirmation.candidateRevision === pane.revision
                    onClicked: {
                        if (!enabled)
                            return
                        const error = pane.controller.applyImageWorkbenchWallpaper(wallpaperConfirmation.candidateRevision)
                        pane.message = error || "已设为桌面壁纸；可在 Windows 个性化中换回"
                        wallpaperConfirmation.close()
                    }
                }
            }
        }
    }
    FileDialog {
        id: sourceDialog
        title: "选择要编辑的图片"
        nameFilters: ["图片 (*.png *.jpg *.jpeg *.webp *.avif *.bmp *.gif *.tiff *.tif *.ico *.heic *.heif)", "全部文件 (*)"]
        onAccepted: pane.openImage(pane.controller.localPath(selectedFile))
    }
    FileDialog {
        id: logoDialog
        title: "选择图片水印"
        nameFilters: ["图片 (*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff)"]
        onAccepted: { pane.logoPath = pane.controller.localPath(selectedFile); pane.change() }
    }
    FolderDialog {
        id: outputDialog
        title: "选择导出目录"
        onAccepted: pane.outputDirectorySelected(pane.controller.localPath(selectedFolder))
    }

    contentItem: ColumnLayout {
        spacing: 10
        RowLayout {
            GlowButton { text: "打开图片"; enabled: !pane.controller.inspecting; onClicked: sourceDialog.open() }
            Label {
                Layout.fillWidth: true
                elide: Text.ElideMiddle
                text: pane.sourcePath ? pane.sourcePath.split(/[\\/]/).pop() : "拖入一张图片，或点「打开图片」"
                font.bold: !!pane.sourcePath
            }
            Label { text: "同步缩放 " + Math.round(zoom.value * 100) + "%" }
            Slider { id: zoom; Layout.preferredWidth: 116; from: 1; to: 6; stepSize: 0.05; Accessible.name: "同步缩放" }
            GlowButton { text: "适应窗口"; compact: true; onClicked: pane.fit() }
        }
        RowLayout {
            Layout.fillHeight: true
            Layout.fillWidth: true
            spacing: 8
            Item {
                Layout.fillWidth: true
                Layout.fillHeight: true
                DropArea {
                    anchors.fill: parent
                    onEntered: event => { event.accepted = event.hasUrls && !pane.controller.inspecting }
                    onDropped: event => {
                        if (event.hasUrls && !pane.controller.inspecting) {
                            pane.openImage(pane.controller.localPath(event.urls[0]))
                            event.acceptProposedAction()
                        }
                    }
                }
                RowLayout {
                    anchors.fill: parent
                    spacing: 8
                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.preferredWidth: 1
                        Label { text: pane.preview ? "原图 · " + pane.preview.original_width + " × " +
                                                      pane.preview.original_height : "原图" }
                        ImageComparePane {
                            objectName: "imageBeforePane"
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            source: pane.preview ? pane.preview.before : ""
                            imageWidth: pane.preview ? pane.preview.original_width : 1
                            imageHeight: pane.preview ? pane.preview.original_height : 1
                            zoom: zoom.value
                            panX: pane.panX
                            panY: pane.panY
                            cropMode: pane.cropMode && pane.currentPreview
                            crop: pane.crop
                            onPanRequested: (x, y) => pane.pan(x, y)
                            onCropRequested: region => { pane.crop = region; pane.cropMode = false; pane.change() }
                            onZoomRequested: amount => pane.resizeView(amount)
                        }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.preferredWidth: 1
                        Label { text: pane.preview ? "导出结果 · " + pane.preview.width + " × " + pane.preview.height : "导出结果" }
                        ImageComparePane {
                            objectName: "imageAfterPane"
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            source: pane.preview ? pane.preview.after : ""
                            imageWidth: pane.preview ? pane.preview.width : 1
                            imageHeight: pane.preview ? pane.preview.height : 1
                            zoom: zoom.value
                            panX: pane.panX
                            panY: pane.panY
                            onPanRequested: (x, y) => pane.pan(x, y)
                            onZoomRequested: amount => pane.resizeView(amount)
                        }
                    }
                }
            }
            ScrollView {
                Layout.preferredWidth: 235
                Layout.fillHeight: true
                contentWidth: availableWidth
                clip: true
                ColumnLayout {
                    width: parent.width
                    enabled: !!pane.sourcePath
                    RowLayout {
                        GlowButton {
                            text: "框选裁剪"
                            compact: true
                            selected: pane.cropMode
                            enabled: pane.currentPreview
                            onClicked: pane.cropMode = !pane.cropMode
                        }
                        GlowButton {
                            text: "取消裁剪"
                            compact: true
                            enabled: !!pane.crop
                            onClicked: { pane.crop = null; pane.change() }
                        }
                    }
                    RowLayout {
                        GlowButton { text: "左转"; compact: true; onClicked: { pane.rotation = (pane.rotation + 270) % 360; pane.change() } }
                        GlowButton { text: "右转"; compact: true; onClicked: { pane.rotation = (pane.rotation + 90) % 360; pane.change() } }
                        Label { text: pane.rotation + "°" }
                    }
                    RowLayout {
                        CheckBox { id: flipX; text: "水平翻转"; onToggled: pane.change() }
                        CheckBox { id: flipY; text: "垂直翻转"; onToggled: pane.change() }
                    }
                    Label { text: "亮度 " + Math.round(brightness.value) + "%" }
                    Slider { id: brightness; Layout.fillWidth: true; from: 0; to: 200; value: 100; onMoved: pane.change() }
                    Label { text: "对比度 " + Math.round(contrast.value) + "%" }
                    Slider { id: contrast; Layout.fillWidth: true; from: 0; to: 200; value: 100; onMoved: pane.change() }
                    Label { text: "饱和度 " + Math.round(saturation.value) + "%" }
                    Slider { id: saturation; Layout.fillWidth: true; from: 0; to: 200; value: 100; onMoved: pane.change() }
                    TextField {
                        id: watermark
                        Layout.fillWidth: true
                        placeholderText: "文字水印（右下角）"
                        maximumLength: 160
                        onTextEdited: pane.change()
                    }
                    RowLayout {
                        GlowButton { text: pane.logoPath ? "更换水印" : "图片水印"; compact: true; onClicked: logoDialog.open() }
                        GlowButton {
                            text: "移除"
                            compact: true
                            enabled: !!pane.logoPath
                            onClicked: { pane.logoPath = ""; pane.change() }
                        }
                    }
                    RowLayout {
                        Label { text: "水印不透明度" }
                        SpinBox { id: opacity; from: 5; to: 100; value: 70; editable: true; onValueModified: pane.change() }
                    }
                    RowLayout {
                        visible: frame.to > 1
                        Label { text: "导出单帧" }
                        SpinBox { id: frame; from: 1; to: 1; value: 1; editable: true; onValueModified: pane.change() }
                    }
                    RowLayout {
                        Label { text: "格式" }
                        ComboBox { id: format; model: ["png", "jpg", "webp", "avif"]; onActivated: pane.change() }
                    }
                    RowLayout {
                        Label { text: "质量" }
                        SpinBox { id: quality; from: 1; to: 100; value: 85; editable: true; enabled: format.currentText !== "png"; onValueModified: pane.change() }
                    }
                    RowLayout {
                        Label { text: "目标 KiB" }
                        SpinBox {
                            id: target
                            from: 0; to: 1048576
                            editable: true
                            Accessible.name: "目标大小 KiB，0 为不限"
                            onValueModified: pane.change()
                        }
                    }
                    Label { text: "0 为不限。按体积压缩可能缩小尺寸。"; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                    GlowButton { text: "重置编辑"; onClicked: pane.resetEdits() }
                }
            }
        }
        RowLayout {
            Label {
                Layout.fillWidth: true
                elide: Text.ElideRight
                text: pane.message || (pane.pending || pane.controller.inspecting ? "正在生成真实导出预览…"
                    : pane.cropMode ? "在左侧原图中拖动框选"
                    : pane.currentPreview ? pane.formatSize(pane.preview.original) + " → " + pane.formatSize(pane.preview.size)
                        + " · 体积变化 " + ((pane.preview.size / pane.preview.original - 1) * 100).toFixed(1) + "%"
                        + (pane.preview.target ? " · 已达到目标" : "") : "")
            }
            GlowButton { text: "输出目录"; onClicked: outputDialog.open() }
            GlowButton {
                objectName: "wallpaperOpenConfirm"
                text: "设为壁纸"
                visible: pane.controller.desktopWallpaperSupported()
                enabled: pane.currentPreview
                onClicked: pane.confirmWallpaper()
            }
            GlowButton { text: "导出预览文件"; primary: true; enabled: pane.currentPreview; onClicked: pane.exportImage() }
            GlowButton { text: "关闭"; onClicked: pane.close() }
        }
    }
}
