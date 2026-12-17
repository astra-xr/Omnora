pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts

SurfaceDialog {
    id: review
    objectName: "viewerCollectionSummary"
    required property var controller
    required property var service
    // Revoked by the search dialog before clearing its query, scope, or result.
    required property real currentRequestId
    property var snapshot: null
    property var chosenIndices: []
    property string previewText: ""
    property string notice: ""
    property bool noticeError: false
    property bool includeNames: false
    property bool includeSnippets: false
    property int previewRevision: 0
    property int saveRevision: -1
    readonly property bool valid: !!snapshot && currentRequestId === snapshot.requestId
    readonly property bool canExport: visible && valid && !!previewText && chosenIndices.length > 0
    readonly property bool canCopy: canExport && typeof controller?.copyText === "function"
    readonly property bool sideBySide: availableWidth >= 540
    readonly property var choices: snapshot?.rows || []

    title: qsTr("整理查找摘要")
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(786, Math.max(0, (parent?.width || 0) - 34))
    height: Math.min(560, Math.max(0, (parent?.height || 0) - 34))
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape
    padding: 14
    spacing: 7

    function show(report) {
        if (!report || !Number.isSafeInteger(report.requestId) || report.requestId <= 0 ||
                report.requestId !== currentRequestId ||
                typeof service?.searchReport !== "function" || typeof service?.saveSearchReport !== "function")
            return false
        const matches = report.rows.filter(row => row.status === "match" && !!row.hit)
        if (!matches.length || matches.length > 32) return false
        // The dialog needs only original result slots and local display names.
        // Never keep a query, document path, token, or snippet in this selection.
        snapshot = {requestId: report.requestId, rows: matches.map(row => ({
            index: row.index, name: row.name.replace(/[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]/g, " ")
        }))}
        chosenIndices = matches.map(row => row.index)
        includeNames = false
        includeSnippets = false
        open()
        rebuildPreview()
        return true
    }

    function discard() {
        if (savePicker.visible) savePicker.close()
        saveRevision = -1
        snapshot = null
        chosenIndices = []
        previewText = ""
        includeNames = false
        includeSnippets = false
        notice = ""
        noticeError = false
    }

    function setSelected(fileIndex, selected) {
        if (!visible || !valid || !choices.some(row => row.index === fileIndex)) return false
        const present = chosenIndices.includes(fileIndex)
        if (present === selected) return true
        chosenIndices = selected ? chosenIndices.concat(fileIndex).sort((a, b) => a - b) :
                                    chosenIndices.filter(i => i !== fileIndex)
        rebuildPreview()
        return true
    }

    function selectAll(selected) {
        if (!visible || !valid) return
        chosenIndices = selected ? choices.map(row => row.index) : []
        rebuildPreview()
    }

    function currentPreview() {
        if (!valid || !chosenIndices.length) return ""
        return service.searchReport(snapshot.requestId, chosenIndices, includeNames, includeSnippets)
    }

    function rebuildPreview() {
        previewRevision += 1
        previewText = currentPreview()
        noticeError = valid && chosenIndices.length > 0 && !previewText
        notice = noticeError ? qsTr("查找结果已过期。关闭后请重新查找，再整理摘要。") : ""
        previewScroll.contentItem.contentY = 0
    }

    function verifyPreview() {
        if (!canExport) return false
        if (currentPreview() === previewText) return true
        previewText = ""
        noticeError = true
        notice = qsTr("查找结果已过期。没有复制或保存，请重新查找。")
        return false
    }

    function copyReport() {
        if (!canCopy || savePicker.visible || !verifyPreview()) return false
        const error = controller.copyText(previewText)
        noticeError = !!error
        notice = error || qsTr("已复制预览中的摘要。")
        return !error
    }

    function saveReport(destination) {
        if (!verifyPreview()) return false
        const error = service.saveSearchReport(snapshot.requestId, chosenIndices, includeNames,
                                               includeSnippets, previewText, destination)
        noticeError = !!error
        notice = error || qsTr("已将预览中的摘要保存为 TXT。")
        return !error
    }

    function beginSave() {
        if (savePicker.visible || !verifyPreview()) return false
        saveRevision = previewRevision
        savePicker.open()
        return true
    }

    onCurrentRequestIdChanged: {
        if (!snapshot || currentRequestId === snapshot.requestId) return
        discard()
        close()
    }
    onOpened: closeButton.forceActiveFocus()
    onClosed: discard()

    FileDialog {
        id: savePicker
        objectName: "viewerCollectionSummarySavePicker"
        title: qsTr("另存查找摘要（选择新文件名）")
        fileMode: FileDialog.SaveFile
        nameFilters: [qsTr("纯文本摘要 (*.txt)")]
        defaultSuffix: "txt"
        // The backend never overwrites; do not offer an OS-level replace prompt.
        options: FileDialog.DontConfirmOverwrite
        onAccepted: {
            const original = review.saveRevision
            review.saveRevision = -1
            if (original === review.previewRevision)
                review.saveReport(selectedFile)
            else if (review.valid) {
                review.noticeError = true
                review.notice = qsTr("预览已变更。请先检查新版摘要，再重新选择保存位置。")
            }
        }
        onRejected: review.saveRevision = -1
    }

    contentItem: ColumnLayout {
        spacing: 7
        Label {
            Layout.fillWidth: true
            text: qsTr("只整理本次查找的匹配快照，不读取新内容，不修改文档。")
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            color: Theme.secondary
        }
        Flow {
            Layout.fillWidth: true
            Layout.preferredHeight: implicitHeight
            spacing: 8
            ReportCheck {
                objectName: "viewerCollectionSummaryNames"
                text: qsTr("附上文件名")
                checked: review.includeNames
                onToggled: { review.includeNames = checked; review.rebuildPreview() }
            }
            ReportCheck {
                objectName: "viewerCollectionSummarySnippets"
                text: qsTr("附上原文片段")
                accessibleHint: qsTr("原文可能含隐私，请检查预览后再分享。")
                checked: review.includeSnippets
                onToggled: { review.includeSnippets = checked; review.rebuildPreview() }
            }
        }
        Label {
            Layout.fillWidth: true
            text: review.includeSnippets ?
                qsTr("原文片段可能含关键词、路径或私密信息，请核对后再分享。") :
                qsTr("默认不附文件名或原文，不单独列出关键词或文件路径。")
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            color: review.includeSnippets ? Theme.warning : Theme.muted
        }
        GridLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            columns: review.sideBySide ? 2 : 1
            rowSpacing: 8
            columnSpacing: 10
            ColumnLayout {
                Layout.fillHeight: true
                Layout.fillWidth: true
                Layout.preferredWidth: review.sideBySide ? 268 : 300
                Layout.minimumWidth: review.sideBySide ? 190 : 0
                spacing: 4
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 4
                    Label {
                        Layout.fillWidth: true
                        text: qsTr("纳入 %1 / %2").arg(review.chosenIndices.length).arg(review.choices.length)
                        textFormat: Text.PlainText
                        color: Theme.ink
                        font.weight: Font.DemiBold
                    }
                    GlowButton {
                        objectName: "viewerCollectionSummaryAll"
                        text: qsTr("全选")
                        compact: true
                        quiet: true
                        enabled: review.chosenIndices.length < review.choices.length
                        onClicked: review.selectAll(true)
                    }
                    GlowButton {
                        objectName: "viewerCollectionSummaryNone"
                        text: qsTr("清空")
                        compact: true
                        quiet: true
                        enabled: review.chosenIndices.length > 0
                        onClicked: review.selectAll(false)
                    }
                }
                Rectangle {
                    Layout.fillHeight: true
                    Layout.fillWidth: true
                    Layout.minimumHeight: 44
                    color: Theme.canvas
                    border.color: Theme.border
                    radius: Theme.radius
                    ListView {
                        id: documents
                        objectName: "viewerCollectionSummaryRows"
                        anchors.fill: parent
                        anchors.margins: 4
                        clip: true
                        model: review.choices
                        spacing: 2
                        Accessible.name: qsTr("要纳入摘要的匹配文档")
                        ScrollBar.vertical: ScrollBar {}
                        activeFocusOnTab: true
                        Keys.onSpacePressed: if (currentItem) currentItem.toggleCurrent()
                        delegate: ReportCheck {
                            id: row
                            objectName: "viewerCollectionSummaryRow"
                            required property var modelData
                            width: Math.max(0, documents.width - 9)
                            text: (modelData.index + 1) + ". " + modelData.name
                            accessibleHint: qsTr("这里的文件名用于勾选，导出内容以文本预览为准。")
                            checked: review.chosenIndices.includes(modelData.index)
                            activeFocusOnTab: false
                            emphasized: ListView.isCurrentItem && documents.activeFocus
                            function toggleCurrent() { review.setSelected(modelData.index, !checked) }
                            onToggled: {
                                documents.currentIndex = review.choices.findIndex(item => item.index === modelData.index)
                                review.setSelected(modelData.index, checked)
                            }
                        }
                    }
                }
            }
            ColumnLayout {
                Layout.fillHeight: true
                Layout.fillWidth: true
                Layout.preferredWidth: 446
                spacing: 4
                Label {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 28
                    verticalAlignment: Text.AlignVCenter
                    text: qsTr("复制和保存的文本预览")
                    textFormat: Text.PlainText
                    color: Theme.ink
                    font.weight: Font.DemiBold
                }
                ScrollView {
                    id: previewScroll
                    Layout.fillHeight: true
                    Layout.fillWidth: true
                    Layout.minimumHeight: 52
                    contentWidth: availableWidth
                    clip: true
                    activeFocusOnTab: true
                    Accessible.name: qsTr("滚动阅读 TXT 预览")
                    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                    background: Rectangle {
                        color: Theme.canvas
                        border.color: previewScroll.activeFocus ? Theme.focusRim : Theme.border
                        radius: Theme.radius
                    }
                    TextArea {
                        objectName: "viewerCollectionSummaryPreview"
                        text: review.previewText
                        textFormat: TextEdit.PlainText
                        readOnly: true
                        // The Copy button verifies the complete displayed preview.
                        selectByMouse: false
                        focusPolicy: Qt.NoFocus
                        wrapMode: TextEdit.WrapAnywhere
                        placeholderText: qsTr("先勾选要纳入摘要的匹配文档。")
                        color: Theme.ink
                        placeholderTextColor: Theme.muted
                        padding: 8
                        background: null
                        Accessible.name: qsTr("摘要纯文本预览")
                    }
                }
            }
        }
        Label {
            objectName: "viewerCollectionSummaryNotice"
            Layout.fillWidth: true
            visible: !!text
            text: review.notice
            textFormat: Text.PlainText
            color: review.noticeError ? Theme.warning : Theme.success
            wrapMode: Text.Wrap
        }
    }

    footer: RowLayout {
        spacing: 6
        Item { Layout.fillWidth: true }
        GlowButton {
            id: closeButton
            objectName: "viewerCollectionSummaryClose"
            text: qsTr("返回查找")
            compact: true
            quiet: true
            Layout.bottomMargin: 9
            onClicked: review.close()
        }
        GlowButton {
            objectName: "viewerCollectionSummaryCopy"
            text: qsTr("复制摘要")
            compact: true
            enabled: review.canCopy && !savePicker.visible
            Layout.bottomMargin: 9
            onClicked: review.copyReport()
        }
        GlowButton {
            objectName: "viewerCollectionSummarySave"
            text: qsTr("另存 TXT")
            compact: true
            primary: true
            enabled: review.canExport && !savePicker.visible
            Accessible.description: qsTr("保存预览中的纯文本，不覆盖已有文件")
            Layout.rightMargin: 12; Layout.bottomMargin: 9
            onClicked: review.beginSave()
        }
    }

    component ReportCheck: CheckBox {
        id: check
        property string accessibleHint: ""
        property bool emphasized: false
        Accessible.description: accessibleHint
        implicitHeight: Math.max(28, implicitContentHeight + topPadding + bottomPadding)
        implicitWidth: implicitContentWidth + leftPadding + rightPadding
        padding: 5
        spacing: 6
        indicator: Rectangle {
            x: check.leftPadding
            y: (check.height - height) / 2
            width: 15; height: 15; radius: 4
            color: check.checked ? Theme.primary : Theme.surface
            border.color: check.visualFocus || check.emphasized ? Theme.focusRim :
                check.checked ? Theme.primary : Theme.muted
            Label {
                anchors.centerIn: parent
                text: "✓"
                textFormat: Text.PlainText
                color: "white"
                visible: check.checked
                font.pixelSize: 11
                font.weight: Font.DemiBold
            }
        }
        contentItem: Label {
            text: check.text
            textFormat: Text.PlainText
            color: Theme.ink
            leftPadding: check.indicator.width + check.spacing
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideMiddle
        }
        background: Rectangle {
            color: check.hovered || check.emphasized ? Theme.hover : "transparent"
            radius: Theme.radius
            border.color: Theme.focusRim
            border.width: check.visualFocus || check.emphasized ? 1 : 0
        }
    }
}
