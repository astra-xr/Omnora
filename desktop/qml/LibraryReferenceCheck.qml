pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts

SurfaceDialog {
    id: pane
    required property var controller
    helpProvider: controller
    helpId: "page.libraryReference"
    signal referencesChanged()
    property string libraryId: ""
    property string libraryName: ""
    property bool pending: false
    property bool hasCheckResult: false
    property int checkedCount: 0
    property string notice: ""
    property var issues: []
    property var selected: []
    property var lastRelocation: null
    readonly property var issueLabels: ({
        missing: "路径已缺失", denied: "访问被拒绝", changed: "产物已变化",
        unsafe: "路径经过链接或类型不受支持", unavailable: "暂时无法读取",
        remote: "网络路径未检查"
    })

    title: "检查资料库引用"
    modal: true
    anchors.centerIn: Overlay.overlay
    width: Math.min(parent.width - 32, 800)
    height: Math.min(parent.height - 32, 500)
    onClosed: {
        lastRelocation = null
        if (reportSheet.visible) reportSheet.close()
    }

    function show(id, name) {
        libraryId = id
        libraryName = name
        open()
        scan()
    }
    function scan() {
        issues = []
        selected = []
        checkedCount = 0
        hasCheckResult = false
        notice = controller.checkLibraryReferences(libraryId)
        pending = !notice
    }
    function reviewRelink(row) {
        relink.reference = row
        relink.replacement = ""
        relink.notice = ""
        relink.open()
    }
    function confirmRelink() {
        relink.notice = controller.relinkLibraryReference(libraryId, relink.reference.assetId,
            relink.reference.path, relink.replacement)
        if (relink.notice) return false
        relink.close()
        referencesChanged()
        scan()
        return true
    }
    function removeSelected() {
        const paths = {}
        for (const row of issues)
            if (selected.includes(row.assetId)) paths[row.assetId] = row.path
        notice = controller.removeCheckedLibraryMembers(libraryId, paths)
        if (notice) return false
        referencesChanged()
        scan()
        return true
    }

    Connections {
        target: pane.controller
        function onLibraryReferencesChecked(id, result) {
            if (!pane.visible || !pane.pending || id !== pane.libraryId) return
            pane.pending = false
            pane.notice = result.error || ""
            pane.checkedCount = result.checked || 0
            pane.issues = result.issues || []
            pane.hasCheckResult = !pane.notice
        }
    }

    contentItem: ColumnLayout {
        Label {
            Layout.fillWidth: true
            text: pane.libraryName
            textFormat: Text.PlainText
            elide: Text.ElideRight
            font.bold: true
        }
        BusyIndicator { Layout.alignment: Qt.AlignHCenter; visible: pane.pending; running: visible }
        RowLayout {
            Layout.fillWidth: true
            Label {
                Layout.fillWidth: true
                text: pane.pending ? "正在检查引用…" :
                    "已检查 " + pane.checkedCount + " 项，" + pane.issues.length + " 项需要查看"
                visible: !pane.notice
            }
            GlowButton {
                objectName: "exportLibraryCheckReport"
                text: "导出检查报告"
                compact: true
                enabled: pane.hasCheckResult && !pane.pending
                onClicked: reportSheet.showReport("引用检查报告", {
                    mode: "reference_check", checked: pane.checkedCount, rows: pane.issues
                })
            }
            GlowButton {
                objectName: "exportLibraryCommittedReport"
                text: "导出搬迁结果"
                compact: true
                visible: !!pane.lastRelocation
                onClicked: reportSheet.showReport("已提交的搬迁报告", pane.lastRelocation)
            }
        }
        ListView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 6
            model: pane.issues
            delegate: RowLayout {
                id: entry
                required property var modelData
                width: ListView.view.width - 10
                CheckBox {
                    checked: pane.selected.includes(entry.modelData.assetId)
                    onToggled: pane.selected = checked ? pane.selected.concat([entry.modelData.assetId]) :
                        pane.selected.filter(asset => asset !== entry.modelData.assetId)
                    Accessible.name: "选择 " + entry.modelData.path
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    Label { text: pane.issueLabels[entry.modelData.issue]; color: Theme.secondary }
                    Label {
                        Layout.fillWidth: true
                        text: entry.modelData.path
                        textFormat: Text.PlainText
                        wrapMode: Text.WrapAnywhere
                    }
                }
                GlowButton { text: "重新关联"; compact: true; onClicked: pane.reviewRelink(entry.modelData) }
            }
            ScrollBar.vertical: ScrollBar {}
        }
        Label {
            Layout.fillWidth: true
            text: pane.notice
            textFormat: Text.PlainText
            wrapMode: Text.WrapAnywhere
            visible: !!text
        }
    }
    footer: RowLayout {
        GlowButton { text: "重新检查"; enabled: !pane.pending; onClicked: pane.scan() }
        GlowButton {
            objectName: "openLibraryBatchRelocation"
            text: "按目录重新关联"
            enabled: !pane.pending && pane.issues.length > 0
            onClicked: batchRelink.open()
        }
        Item { Layout.fillWidth: true }
        GlowButton {
            objectName: "reviewSelectedLibraryRemoval"
            text: "移出所选引用" + (pane.selected.length ? " (" + pane.selected.length + ")" : "")
            enabled: !pane.pending && pane.selected.length > 0
            onClicked: removeConfirm.open()
        }
        GlowButton { text: "关闭"; onClicked: pane.close() }
    }

    Dialog {
        id: removeConfirm
        objectName: "libraryRemovalConfirmation"
        // Size from the host and font rather than feeding the implicit size
        // of the wrapping text and button box back into their own layout.
        implicitWidth: Math.max(0, Math.min(420, pane.width - 24))
        implicitHeight: Math.min(pane.height, Math.max(148, 7 * promptFont.height + 32))
        FontMetrics { id: promptFont; font: removeConfirm.font }
        modal: true
        anchors.centerIn: Overlay.overlay
        title: "移出资料库引用"
        footer: GlassDialogButtons {}
        standardButtons: Dialog.Discard | Dialog.Cancel
        contentItem: Label {
            text: "将所选 " + pane.selected.length + " 项移出当前资料库。磁盘文件会保留。"
            wrapMode: Text.Wrap
            verticalAlignment: Text.AlignVCenter
        }
        onDiscarded: pane.removeSelected()
    }
    SurfaceDialog {
        id: batchRelink
        objectName: "libraryBatchRelocation"
        property alias oldRoot: oldDirectory.text
        property url newRoot: ""
        property bool pending: false
        property bool hasPreview: false
        property string notice: ""
        property var rows: []
        property var selected: []
        readonly property var available: rows.filter(row => row.ready).map(row => row.assetId)

        title: "按目录重新关联"
        modal: true
        anchors.centerIn: Overlay.overlay
        width: Math.min(parent.width - 24, 790)
        height: Math.min(parent.height - 24, 510)
        onClosed: invalidate()
        onNewRootChanged: invalidate()

        function invalidate() {
            pending = false
            hasPreview = false
            rows = []
            selected = []
            notice = ""
        }
        function preview() {
            invalidate()
            notice = pane.controller.previewLibraryRelocation(pane.libraryId, oldRoot, newRoot)
            pending = !notice
        }
        function commit() {
            const changes = {}
            for (const row of rows)
                if (selected.includes(row.assetId)) changes[row.assetId] = row
            notice = pane.controller.relocateLibraryReferences(pane.libraryId, oldRoot, newRoot, changes)
            if (notice) return false
            pane.lastRelocation = {mode: "relocation_commit", rows: rows, selected: selected}
            close()
            pane.referencesChanged()
            pane.scan()
            return true
        }

        Connections {
            target: pane.controller
            function onLibraryRelocationPreviewed(id, result) {
                if (!batchRelink.visible || !batchRelink.pending || id !== pane.libraryId) return
                batchRelink.pending = false
                batchRelink.notice = result.error || ""
                batchRelink.rows = result.rows || []
                batchRelink.hasPreview = !batchRelink.notice
            }
        }
        contentItem: ColumnLayout {
            TextField {
                id: oldDirectory
                Layout.fillWidth: true
                enabled: !batchRelink.pending
                placeholderText: "原目录的完整路径，原目录可以已不存在"
                Accessible.name: "原目录"
                maximumLength: 32767
                onTextChanged: batchRelink.invalidate()
            }
            RowLayout {
                Layout.fillWidth: true
                Label {
                    Layout.fillWidth: true
                    text: pane.controller.localPath(batchRelink.newRoot) || "请选择新目录"
                    textFormat: Text.PlainText
                    elide: Text.ElideMiddle
                }
                GlowButton { text: "选择新目录"; enabled: !batchRelink.pending; onClicked: newFolderPicker.open() }
                GlowButton {
                    objectName: "previewLibraryBatchRelocation"
                    text: "预演"
                    enabled: !batchRelink.pending && !!batchRelink.oldRoot.trim() &&
                        !!pane.controller.localPath(batchRelink.newRoot)
                    onClicked: batchRelink.preview()
                }
            }
            BusyIndicator {
                Layout.alignment: Qt.AlignHCenter
                visible: batchRelink.pending
                running: visible
            }
            Label {
                Layout.fillWidth: true
                visible: !batchRelink.pending && !batchRelink.notice
                text: batchRelink.hasPreview ?
                    batchRelink.rows.length + " 项异常引用，" + batchRelink.available.length + " 项可关联" :
                    "万象会把旧目录下的相对路径对应到新目录。"
                wrapMode: Text.Wrap
            }
            ListView {
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                spacing: 6
                model: batchRelink.rows
                delegate: RowLayout {
                    id: candidate
                    required property var modelData
                    width: ListView.view.width - 10
                    CheckBox {
                        enabled: candidate.modelData.ready
                        checked: batchRelink.selected.includes(candidate.modelData.assetId)
                        Accessible.name: "选择 " + candidate.modelData.path
                        onToggled: batchRelink.selected = checked ?
                            batchRelink.selected.concat([candidate.modelData.assetId]) :
                            batchRelink.selected.filter(asset => asset !== candidate.modelData.assetId)
                    }
                    Label {
                        Layout.fillWidth: true
                        text: candidate.modelData.path + "\n→ " + candidate.modelData.replacement
                        textFormat: Text.PlainText
                        wrapMode: Text.WrapAnywhere
                    }
                    Label {
                        Layout.preferredWidth: 124
                        text: candidate.modelData.error || (candidate.modelData.ready ? "可关联" :
                            pane.issueLabels[candidate.modelData.issue])
                        textFormat: Text.PlainText
                        color: Theme.secondary
                        wrapMode: Text.WrapAnywhere
                    }
                }
                ScrollBar.vertical: ScrollBar {}
            }
            Label {
                Layout.fillWidth: true
                visible: !!batchRelink.notice || batchRelink.selected.length > 0
                text: batchRelink.notice || "所选引用的新位置也会同步到关联项目和共享资产的资料库。"
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
            }
        }
        footer: RowLayout {
            GlowButton {
                text: batchRelink.selected.length ? "清空选择" : "选中可关联项"
                enabled: batchRelink.available.length > 0
                onClicked: batchRelink.selected = batchRelink.selected.length ? [] : batchRelink.available.slice()
            }
            GlowButton {
                objectName: "exportLibraryPreviewReport"
                text: "导出预演"
                enabled: batchRelink.hasPreview && !batchRelink.pending
                onClicked: reportSheet.showReport("搬迁预演报告", {
                    mode: "relocation_preview", rows: batchRelink.rows, selected: batchRelink.selected
                })
            }
            Item { Layout.fillWidth: true }
            GlowButton { text: "关闭"; onClicked: batchRelink.close() }
            GlowButton {
                objectName: "commitLibraryBatchRelocation"
                text: "确认关联" + (batchRelink.selected.length ? " (" + batchRelink.selected.length + ")" : "")
                enabled: batchRelink.selected.length > 0
                highlighted: true
                onClicked: batchRelink.commit()
            }
        }
    }
    FolderDialog {
        id: newFolderPicker
        onAccepted: batchRelink.newRoot = selectedFolder
    }
    SurfaceDialog {
        id: reportSheet
        objectName: "libraryMaintenanceReport"
        property var snapshot: null
        property alias includePaths: fullPaths.checked
        property string notice: ""

        title: "导出资料库报告"
        modal: true
        anchors.centerIn: Overlay.overlay
        width: Math.min(parent.width - 32, 580)
        onClosed: snapshot = null

        function showReport(label, report) {
            title = label
            snapshot = report
            includePaths = false
            notice = ""
            open()
        }
        function save(url) {
            const error = pane.controller.exportLibraryMaintenanceReport(snapshot, url, includePaths)
            notice = error || "报告已保存到所选位置"
            return !error
        }

        contentItem: ColumnLayout {
            Label {
                Layout.fillWidth: true
                text: {
                    if (!reportSheet.snapshot) return ""
                    const report = reportSheet.snapshot
                    if (report.mode === "reference_check")
                        return "已检查 " + report.checked + " 项，发现 " + report.rows.length + " 项异常"
                    if (report.mode === "relocation_commit")
                        return "已关联 " + report.selected.length + " 项，预演共 " + report.rows.length + " 项"
                    return "预演 " + report.rows.length + " 项，选中 " + report.selected.length + " 项 · 尚未提交"
                }
                wrapMode: Text.Wrap
            }
            Label {
                Layout.fillWidth: true
                text: "摘要包含编号、统计和状态。"
                color: Theme.secondary
                wrapMode: Text.Wrap
            }
            CheckBox {
                id: fullPaths
                text: "在报告中包含完整文件路径"
            }
            Label {
                Layout.fillWidth: true
                visible: !!reportSheet.notice
                text: reportSheet.notice
                textFormat: Text.PlainText
                wrapMode: Text.WrapAnywhere
            }
        }
        footer: RowLayout {
            Item { Layout.fillWidth: true }
            GlowButton { text: "关闭"; onClicked: reportSheet.close() }
            GlowButton { text: "保存 JSON"; highlighted: true; onClicked: saveReportPicker.open() }
        }
    }
    FileDialog {
        id: saveReportPicker
        title: "保存资料库报告"
        fileMode: FileDialog.SaveFile
        defaultSuffix: "json"
        nameFilters: ["JSON 报告 (*.json)"]
        onAccepted: reportSheet.save(selectedFile)
    }
    SurfaceDialog {
        id: relink
        objectName: "libraryReferenceRelink"
        property var reference: ({})
        property url replacement: ""
        property string notice: ""
        title: "重新关联引用"
        modal: true
        anchors.centerIn: Overlay.overlay
        width: Math.min(parent.width - 32, 600)
        contentItem: ColumnLayout {
            Label {
                Layout.fillWidth: true
                text: "原位置  " + (relink.reference.path || "")
                textFormat: Text.PlainText
                wrapMode: Text.WrapAnywhere
            }
            RowLayout {
                GlowButton { text: "选择文件"; onClicked: filePicker.open() }
                GlowButton {
                    text: "选择文件夹"
                    visible: relink.reference.kind !== "artifact"
                    onClicked: folderPicker.open()
                }
            }
            Label {
                Layout.fillWidth: true
                text: "新位置  " + pane.controller.localPath(relink.replacement)
                textFormat: Text.PlainText
                wrapMode: Text.WrapAnywhere
                visible: !!relink.replacement.toString()
            }
            Label {
                Layout.fillWidth: true
                text: "共享此引用的资料库会同步显示新位置。任务产物需要匹配原记录。"
                wrapMode: Text.Wrap
            }
            Label {
                Layout.fillWidth: true
                text: relink.notice
                textFormat: Text.PlainText
                wrapMode: Text.WrapAnywhere
                visible: !!text
            }
        }
        footer: RowLayout {
            Item { Layout.fillWidth: true }
            GlowButton { text: "取消"; onClicked: relink.close() }
            GlowButton {
                objectName: "confirmLibraryReferenceRelink"
                text: "确认关联"
                enabled: !!pane.controller.localPath(relink.replacement)
                highlighted: true
                onClicked: pane.confirmRelink()
            }
        }
    }
    FileDialog {
        id: filePicker
        fileMode: FileDialog.OpenFile
        onAccepted: relink.replacement = selectedFile
    }
    FolderDialog {
        id: folderPicker
        onAccepted: relink.replacement = selectedFolder
    }
}
