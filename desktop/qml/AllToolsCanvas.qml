pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import "visual" as Visual
import QtQuick.Layouts
import "WorkspaceInputFilter.js" as InputFilter
import "WorkspaceIntakeBatch.js" as IntakeBatch
import "WorkspaceInputOrder.js" as Order

ScrollView {
    id: canvas
    property var visualUi: Window.window?.visualUi || null
    objectName: "allToolsCanvas"
    required property var controller
    property var files: []
    // Main supplies the same one-pass snapshot used for tool admission.
    // The canvas must not stat files again, even transiently on input changes.
    required property var inputProfile
    readonly property var queueRows: inputProfile?.displayRows || []
    readonly property var inputIndex: InputFilter.prepare(queueRows)
    readonly property var inputProjection: InputFilter.filter(inputIndex, queueFilter.query,
                                                              queueFilter.mode, queueFilter.extension)
    readonly property var visibleInputs: inputProjection.matches
    readonly property bool filteringInputs: inputProjection.active
    property int inputFilterRevision: 0
    property bool intakeBatchActive: false
    readonly property bool canStartIntakeBatch: !intakeBatchActive && !nonFileMode && filteringInputs &&
        queueRows.length === files.length && IntakeBatch.canActivate(files.length, visibleInputs.length)
    signal intakeBatchRequested()
    readonly property bool manualBatchAvailable: !intakeBatchActive && !nonFileMode &&
        queueRows.length === files.length && IntakeBatch.canActivate(files.length, 1)
    signal manualBatchRequested()
    property double inputContext: 0
    readonly property bool inputOrderVisible: orderReview.visible
    signal orderRequested(var paths)
    InputOrderReview {
        id: orderReview
        paths: canvas.files
        rows: canvas.queueRows
        revision: String(canvas.inputContext) + ":" + String(canvas.inputFilterRevision)
        available: canvas.visible && !canvas.nonFileMode && !canvas.filteringInputs && !canvas.intakeBatchActive &&
            canvas.files.length >= 2 && canvas.files.length <= Order.MAX_INPUTS &&
            canvas.files.length === canvas.queueRows.length
        onOrdered: paths => canvas.orderRequested(paths)
    }
    property var conflictRows: []
    property int conflictCursor: -1
    readonly property int focusedConflict: conflictRows[conflictCursor] ?? -1
    property int locatedInput: -1
    property int locatorRevision: 0
    property string inputLocationNotice: ""
    onConflictRowsChanged: conflictCursor = -1
    onFilesChanged: {
        conflictCursor = -1
        clearInputLocation()
        if (!files.length) queueFilter.reset()
    }
    property var recommendations: []
    property var favoriteTools: []
    property var recentTools: []
    property var matchingPresets: []
    property string notice: ""
    property string nonFileMode: ""
    property string markdownDraft: ""
    signal markdownEdited(string draft)
    signal resultFileRequested(int index, string path)
    // Matches TaskList.entries: { task: controller.jobs[index], index }.
    property var resultTask: null
    signal filesRequested()
    signal folderRequested()
    signal folderContentsRequested(int index)
    property bool canUndoFolderContents: false
    signal undoFolderContentsRequested()
    signal clipboardRequested()
    signal imported(var urls)
    signal previewRequested(string path)
    signal removeRequested(int index)
    signal moveRequested(int from, int to)
    signal clearRequested()
    signal toolChosen(var tool)
    signal presetChosen(var preset)
    signal resultRequested(int index, string directory)
    signal resultDirectoryRequested(string directory)
    signal continueRequested(string toolId)
    signal useOutputsRequested(int index, var paths)

    readonly property bool hasInputs: files.length > 0
    readonly property real inset: availableWidth < 500 ? 12 : 24
    readonly property var task: resultTask ? resultTask.task : null
    readonly property int resultIndex: resultTask ? resultTask.index : -1
    readonly property bool hasResult: !!task && resultIndex >= 0 && !!task.directory
    readonly property var outputs: hasResult ? Array.from(controller.resultItems(resultIndex)) : []
    readonly property bool reviewOutputs: outputs.length > 256 || outputs.some(item => !item.canReuse)

    clip: true
    contentWidth: availableWidth
    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

    function currentFilteredSourceIndices() {
        if (!canStartIntakeBatch) return []
        const indices = []
        let previous = -1
        for (const row of visibleInputs) {
            if (!Number.isSafeInteger(row.source) || row.source <= previous || row.source >= files.length ||
                    queueRows[row.source]?.snapshot !== row.snapshot)
                return []
            indices.push(row.source)
            previous = row.source
        }
        return indices
    }

    function clearInputFilters() {
        queueFilter.reset()
    }

    function inputFilterChanged() {
        ++inputFilterRevision
        clearInputLocation()
    }

    function clearInputLocation() {
        ++locatorRevision
        locatedInput = -1
        inputLocationNotice = ""
    }

    function currentInput(row) {
        // QML delegates can hold a QVariantMap copy, not the JS object
        // itself. A sequence marker avoids applying an old row to new inputs.
        return row && row.source < files.length &&
               queueRows[row.source]?.snapshot === row.snapshot &&
               InputFilter.position(visibleInputs, row.source) >= 0
    }

    // Visit only the definite row-level conflicts supplied by admission,
    // regardless of the display filter. The full input selection is unchanged.
    function locateConflict(direction) {
        const count = conflictRows.length
        if (!count) return
        const next = conflictCursor < 0 ? (direction > 0 ? 0 : count - 1)
                                        : (conflictCursor + direction + count) % count
        const source = conflictRows[next]
        if (!Number.isInteger(source) || source < 0 || source >= files.length) return
        clearInputLocation()
        if (InputFilter.position(visibleInputs, source) < 0) {
            queueFilter.reset()
            inputLocationNotice = qsTr("筛选已清除，定位到第 %1 项不兼容输入。").arg(source + 1)
        }
        conflictCursor = next
        revealInput(source)
    }

    function locateInput(row) {
        if (!currentInput(row)) return
        const source = row.source
        queueFilter.reset()
        conflictCursor = -1
        locatedInput = source
        inputLocationNotice = qsTr("已显示完整队列，并定位到原顺序的第 %1 项。").arg(source + 1)
        revealInput(source)
    }

    function revealInput(source) {
        const revision = ++locatorRevision
        Qt.callLater(() => {
            if (!canvas.visible || revision !== locatorRevision) return
            const position = InputFilter.position(visibleInputs, source)
            if (position < 0) return
            inputQueue.forceLayout()
            inputQueue.positionViewAtIndex(position, ListView.Center)
            Qt.callLater(() => {
                if (!canvas.visible || revision !== locatorRevision) return
                const row = inputQueue.itemAtIndex(position)
                if (!row || row.sourceIndex !== source) return
                const viewport = contentItem
                const y = row.mapToItem(viewport, 0, 0).y
                const shift = y < 0 ? y : Math.max(0, y + row.height - viewport.height)
                if (shift)
                    viewport.contentY = Math.max(0, Math.min(viewport.contentHeight - viewport.height,
                                                              viewport.contentY + shift))
            })
        })
    }

    function toolsFor(entries) {
        const models = Array.from(controller.tools)
        return Array.from(entries).map(entry => typeof entry === "string" ?
            models.find(tool => tool.id === entry) : entry).filter(Boolean)
    }

    function sizeLabel(bytes) {
        if (!Number.isFinite(bytes) || bytes < 0)
            return ""
        if (bytes < 1024)
            return bytes + " B"
        if (bytes < 1048576)
            return (bytes / 1024).toFixed(1) + " KiB"
        if (bytes < 1073741824)
            return (bytes / 1048576).toFixed(1) + " MiB"
        return (bytes / 1073741824).toFixed(1) + " GiB"
    }

    component SectionHeading: RowLayout {
        required property string number
        required property string title
        property string detail: ""
        Layout.fillWidth: true
        spacing: 8

        Label {
            text: parent.number
            font.pixelSize: 11
            font.weight: Font.DemiBold
            color: Theme.emphasis
        }
        Label {
            text: parent.title
            Layout.fillWidth: true
            font.pixelSize: 16
            font.weight: Font.DemiBold
            color: Theme.ink
        }
        Label {
            visible: !!parent.detail
            text: parent.detail
            font.pixelSize: 11
            color: Theme.muted
        }
    }

    component ToolShortcuts: ColumnLayout {
        id: shortcuts
        required property string title
        required property string glyph
        required property var choices
        Layout.fillWidth: true
        visible: choices.length > 0
        spacing: 6

        Label {
            text: shortcuts.title
            color: Theme.secondary
            font.pixelSize: 12
            font.weight: Font.DemiBold
        }
        Flow {
            id: shortcutFlow
            Layout.fillWidth: true
            spacing: 6
            Repeater {
                model: shortcuts.choices
                delegate: GlowButton {
                    required property var modelData
                    width: Math.min(implicitWidth, shortcutFlow.width)
                    text: modelData.label
                    glyph: shortcuts.glyph
                    enabled: !(modelData.missing_engines || []).length
                    compact: true
                    onClicked: canvas.toolChosen(modelData)
                }
            }
        }
    }

    ColumnLayout {
        x: (canvas.availableWidth - width) / 2
        width: Math.max(0, Math.min(970, canvas.availableWidth - canvas.inset * 2))
        spacing: 13

        Item { Layout.preferredHeight: 5 }

        SectionHeading {
            number: "01"
            title: canvas.nonFileMode ? qsTr("文档输入") :
                canvas.intakeBatchActive ? qsTr("临时批次输入") : qsTr("待处理文件")
            detail: canvas.hasInputs ? canvas.files.length + " 项" : ""
        }

        ColumnLayout {
            Layout.fillWidth: true
            visible: !!canvas.nonFileMode
            spacing: 8
            Label {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                color: Theme.muted
                text: canvas.nonFileMode === "doc.markdown" ?
                          "在下方编辑 Markdown，右侧选择输出格式，结果会显示在本页。" :
                          "此工具不需要导入文件。在右侧选择模板及填写标题。"
            }
            ScrollView {
                Layout.fillWidth: true
                Layout.preferredHeight: 220
                visible: canvas.nonFileMode === "doc.markdown"
                contentWidth: availableWidth
                TextArea {
                    objectName: "workspaceMarkdownInput"
                    text: canvas.markdownDraft
                    placeholderText: "输入 Markdown 正文"
                    Accessible.name: placeholderText
                    wrapMode: TextEdit.Wrap
                    selectByMouse: true
                    onTextChanged: if (visible && canvas.nonFileMode === "doc.markdown" && canvas.markdownDraft !== text)
                        canvas.markdownEdited(text)
                }
            }
            GlowButton {
                visible: canvas.nonFileMode === "doc.markdown"
                text: "导入 Markdown 文件"; compact: true; quiet: true
                onClicked: canvas.filesRequested()
            }
        }
        Visual.ProductionSurface {
            id: dropCard
            visible: !canvas.nonFileMode
            objectName: "homeFileDrop"
            Layout.fillWidth: true
            implicitHeight: importBody.implicitHeight + (canvas.hasInputs ? 28 : 51)
            visuals: canvas.visualUi
            dark: Theme.dark
            kind: "panel"
            radius: Theme.panelRadius
            fillColor: dropTarget.containsDrag ? Theme.selection : canvas.hasInputs ? Theme.surface : Theme.drop
            borderColor: dropTarget.containsDrag ? Theme.emphasis : Theme.border
            active: dropTarget.containsDrag
            Behavior on fillColor {
                enabled: !Theme.reduceMotion && !canvas.visualUi?.effectsEnabled
                ColorAnimation { duration: 130 }
            }

            DropArea {
                id: dropTarget
                anchors.fill: parent
                onEntered: event => {
                    event.accepted = event.hasUrls && event.urls.some(url => !!canvas.controller.localPath(url))
                }
                onDropped: event => {
                    if (event.hasUrls && event.urls.some(url => !!canvas.controller.localPath(url))) {
                        canvas.imported(event.urls)
                        event.acceptProposedAction()
                    }
                }
            }
            ColumnLayout {
                id: importBody
                anchors.centerIn: parent
                width: Math.max(0, parent.width - 26)
                spacing: canvas.hasInputs ? 5 : 9

                Item {
                    Layout.alignment: Qt.AlignHCenter
                    Layout.preferredWidth: 80
                    Layout.preferredHeight: 59
                    visible: !canvas.hasInputs
                    Rectangle {
                        width: 38; height: 43; x: 12; y: 7
                        color: Theme.surface; border.color: Theme.border
                        radius: 8; rotation: -15
                        LineIcon { anchors.centerIn: parent; name: "image"; tint: Theme.muted }
                    }
                    Rectangle {
                        width: 38; height: 43; x: 33; y: 5
                        color: Theme.surface; border.color: Theme.emphasis
                        radius: 8; rotation: 14
                        LineIcon { anchors.centerIn: parent; name: "file"; tint: Theme.emphasis }
                    }
                    Rectangle {
                        width: 23; height: 23; x: 57; y: 34
                        color: Theme.primary; radius: 7
                        LineIcon { anchors.centerIn: parent; name: "upload"; tint: "white"; width: 14; height: 14 }
                    }
                }
                Label {
                    Layout.fillWidth: true
                    text: dropTarget.containsDrag ? "松开以添加文件"
                          : canvas.hasInputs ? "可继续拖入文件" : "把文件拖到这里"
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    font.pixelSize: canvas.hasInputs ? 14 : 23
                    font.weight: Font.DemiBold
                    color: Theme.ink
                }
                Label {
                    Layout.fillWidth: true
                    visible: !canvas.hasInputs
                    text: "导入后选择工具。文件在本机处理，原件保留。"
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    color: Theme.secondary
                }
                Item {
                    Layout.fillWidth: true
                    implicitHeight: importButtons.implicitHeight + 6
                    Visual.GlassSurface {
                        id: importGlass
                        objectName: "importGlass"
                        anchors.fill: importButtons
                        anchors.margins: -3
                        visible: importButtons.implicitHeight <= addFiles.height + 1
                        group: importButtons
                    }
                    Flow {
                        id: importButtons
                        y: 3
                        width: Math.min(Math.max(0, parent.width - 6), addFiles.implicitWidth + addFolder.implicitWidth
                                        + pasteButton.implicitWidth + spacing * 2)
                        anchors.horizontalCenter: parent.horizontalCenter
                        spacing: 7
                        GlowButton {
                            id: addFiles
                            grouped: importGlass.visible
                            text: canvas.hasInputs ? "添加文件" : "选择文件"
                            glyph: "upload"; compact: canvas.hasInputs
                            width: Math.min(importButtons.width, implicitWidth)
                            primary: !canvas.hasInputs
                            onClicked: canvas.filesRequested()
                        }
                        GlowButton {
                            id: addFolder
                            grouped: importGlass.visible
                            text: "选择文件夹"; glyph: "folder"; compact: canvas.hasInputs
                            width: Math.min(importButtons.width, implicitWidth)
                            onClicked: canvas.folderRequested()
                        }
                        GlowButton {
                            id: pasteButton
                            grouped: importGlass.visible
                            objectName: "pasteClipboardButton"
                            text: "粘贴图片或文字"
                            width: Math.min(importButtons.width, implicitWidth)
                            quiet: true; compact: canvas.hasInputs
                            onClicked: canvas.clipboardRequested()
                        }
                    }
                }
            }
        }

        Visual.ProductionSurface {
            visuals: canvas.visualUi
            kind: "panel"
            Layout.fillWidth: true
            implicitHeight: queueBody.implicitHeight + 12
            visible: canvas.hasInputs
            radius: Theme.panelRadius
            fillColor: Theme.surface
            borderColor: Theme.border

            ColumnLayout {
                id: queueBody
                anchors.top: parent.top
                anchors.topMargin: 6
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.margins: 6
                spacing: 4

                RowLayout {
                    Layout.fillWidth: true
                    Layout.leftMargin: 6
                    Label {
                        text: !canvas.conflictRows.length ? "输入顺序" :
                              canvas.conflictCursor < 0 ? canvas.conflictRows.length + " 处不兼容" :
                              "第 " + (canvas.focusedConflict + 1) + " 项 · " +
                              (canvas.conflictCursor + 1) + "/" + canvas.conflictRows.length
                        color: canvas.conflictRows.length ? Theme.warning : Theme.muted
                        font.pixelSize: 12; Layout.fillWidth: true; elide: Text.ElideRight
                    }
                    GlowButton {
                        objectName: "workspacePreviousConflict"
                        visible: canvas.conflictRows.length > 1
                        text: "上一处"; quiet: true; compact: true
                        Accessible.name: "定位上一处不兼容的输入"
                        onClicked: canvas.locateConflict(-1)
                    }
                    GlowButton {
                        objectName: "workspaceNextConflict"
                        visible: canvas.conflictRows.length > 0
                        text: canvas.conflictRows.length === 1 ? "定位" : "下一处"
                        quiet: true; compact: true
                        Accessible.name: "定位下一处不兼容的输入"
                        onClicked: canvas.locateConflict(1)
                    }
                    GlowButton {
                        text: canvas.intakeBatchActive ? qsTr("清空本批") : qsTr("清空队列")
                        quiet: true; compact: true
                        Accessible.name: canvas.intakeBatchActive ? qsTr("清空临时批次，不影响原队列") :
                                                                   qsTr("清空当前输入队列")
                        onClicked: canvas.clearRequested()
                    }
                }
                RowLayout {
                    visible: canvas.canUndoFolderContents
                    Layout.fillWidth: true; spacing: 6
                    GlowButton {
                        objectName: "workspaceUndoFolderContents"
                        text: qsTr("撤销选文件"); glyph: "back"; compact: true
                        Accessible.description: qsTr("恢复刚才的文件夹和原队列顺序，不撤回任务，不改磁盘")
                        onClicked: if (canvas.canUndoFolderContents) canvas.undoFolderContentsRequested()
                    }
                    Label {
                        Layout.fillWidth: true; Layout.minimumWidth: 0
                        text: qsTr("恢复原文件夹和输入顺序，不撤回任务。")
                        textFormat: Text.PlainText; elide: Text.ElideRight; color: Theme.secondary; font.pixelSize: 12
                    }
                }
                WorkspaceInputFilter {
                    id: queueFilter
                    Layout.fillWidth: true
                    total: canvas.files.length
                    shown: canvas.visibleInputs.length
                    filtered: canvas.filteringInputs
                    hiddenConflicts: filtered ? InputFilter.hiddenConflicts(canvas.visibleInputs, canvas.conflictRows) : 0
                    locationNote: canvas.inputLocationNotice
                    batchActive: canvas.intakeBatchActive
                    canStartBatch: canvas.canStartIntakeBatch
                    manualAvailable: canvas.manualBatchAvailable
                    onManualRequested: if (canvas.manualBatchAvailable) canvas.manualBatchRequested()
                    batchLimit: IntakeBatch.MAX_ORIGINAL_INPUTS
                    orderAvailable: orderReview.available
                    undoAvailable: orderReview.canUndo
                    orderLimit: Order.MAX_INPUTS
                    onOrderRequested: orderReview.show()
                    onUndoRequested: orderReview.undo()
                    onBatchRequested: if (canvas.canStartIntakeBatch) canvas.intakeBatchRequested()
                    onQueryChanged: canvas.inputFilterChanged()
                    onModeChanged: canvas.inputFilterChanged()
                    onExtensionChanged: canvas.inputFilterChanged()
                }
                Label {
                    objectName: "workspaceNoMatchingInputs"
                    Layout.fillWidth: true
                    Layout.preferredHeight: visible ? 44 : 0
                    visible: canvas.filteringInputs && !canvas.visibleInputs.length
                    text: qsTr("没有匹配的输入。可重置筛选查看全部。")
                    wrapMode: Text.Wrap
                    verticalAlignment: Text.AlignVCenter
                    horizontalAlignment: Text.AlignHCenter
                    color: Theme.muted
                }
                ListView {
                    id: inputQueue
                    objectName: "allToolsInputQueue"
                    Layout.fillWidth: true
                    Layout.preferredHeight: Math.min(canvas.visibleInputs.length, 6) * 46
                    visible: count > 0
                    model: canvas.visibleInputs
                    clip: true
                    reuseItems: true
                    ScrollBar.vertical: ScrollBar {}
                    delegate: Rectangle {
                        id: input
                        required property var modelData
                        readonly property var details: modelData
                        readonly property int sourceIndex: details.source
                        readonly property bool sameName: InputFilter.duplicated(canvas.inputIndex, sourceIndex)
                        readonly property string actionName: qsTr("第 %1 项：%2").arg(sourceIndex + 1).arg(details.name)
                        width: inputQueue.width - 6
                        height: 46
                        radius: Theme.radius
                        readonly property bool conflicts: canvas.focusedConflict === sourceIndex
                        readonly property bool located: conflicts || canvas.locatedInput === sourceIndex
                        color: located ? Theme.selection : inputHover.hovered ? Theme.hover : "transparent"
                        border.color: located ? (conflicts ? Theme.warning : Theme.focusRim) : "transparent"
                        HoverHandler { id: inputHover }
                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 6
                            anchors.rightMargin: 2
                            spacing: 5
                            Label {
                                objectName: "workspaceInputRowNumber"
                                text: input.sourceIndex + 1
                                horizontalAlignment: Text.AlignHCenter
                                Layout.preferredWidth: Math.max(21, String(canvas.files.length).length * 8)
                                color: Theme.muted
                                font.pixelSize: 11
                            }
                            LineIcon {
                                name: input.details.kind === "folder" ? "folder" : "file"
                                tint: Theme.emphasis
                            }
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 1
                                Label {
                                    id: inputName
                                    objectName: "workspaceInputBasename"
                                    Layout.fillWidth: true
                                    text: input.details.name
                                    textFormat: Text.PlainText
                                    elide: Text.ElideMiddle
                                    activeFocusOnTab: input.sameName
                                    Accessible.description: input.sameName ? qsTr("同名输入，聚焦或悬停可查看路径") : ""
                                    ToolTip {
                                        id: identityTip
                                        objectName: "workspaceInputPathTip"
                                        delay: 500
                                        timeout: 6500
                                        visible: (inputName.truncated || input.sameName) &&
                                                 (inputHover.hovered || inputName.activeFocus) &&
                                                 canvas.currentInput(input.details)
                                        // Only this deliberate, local disambiguation reads the
                                        // displayed path. It is never indexed or persisted.
                                        text: visible ? (canvas.files[input.sourceIndex] || "") : ""
                                        width: Math.max(110, Math.min(380, canvas.width - 16))
                                        contentItem: Label {
                                            text: identityTip.text
                                            textFormat: Text.PlainText
                                            wrapMode: Text.WrapAnywhere
                                        }
                                    }
                                }
                                Label {
                                    Layout.fillWidth: true
                                    visible: input.details.kind !== "folder"
                                    text: input.details.kind === "file" ?
                                              [input.details.suffix === null ? qsTr("后缀不可确认") :
                                               input.details.suffix ? "." + input.details.suffix : qsTr("无后缀"),
                                               canvas.sizeLabel(input.details.bytes)].filter(Boolean).join(" · ")
                                              : qsTr("不可确认")
                                    textFormat: Text.PlainText
                                    elide: Text.ElideRight
                                    color: Theme.muted
                                    font.pixelSize: 11
                                }
                                ToolButton {
                                    id: folderContentsAction
                                    objectName: "workspaceFolderContents"
                                    visible: input.details.kind === "folder"
                                    Layout.fillWidth: true; Layout.minimumWidth: 0; Layout.preferredWidth: 1
                                    Layout.preferredHeight: 20; padding: 0
                                    text: qsTr("选文件")
                                    Accessible.name: qsTr("从第 %1 项文件夹选入文件：%2").arg(input.sourceIndex + 1).arg(input.details.name)
                                    ToolTip.text: Accessible.name; ToolTip.visible: hovered
                                    contentItem: Label {
                                        text: folderContentsAction.width < 94 ? qsTr("选文件 ›") : qsTr("文件夹 · 选文件 ›")
                                        textFormat: Text.PlainText; elide: Text.ElideRight
                                        font.pixelSize: 12; color: Theme.emphasis
                                        verticalAlignment: Text.AlignVCenter
                                    }
                                    onClicked: if (canvas.currentInput(input.details))
                                        canvas.folderContentsRequested(input.sourceIndex)
                                }
                            }
                            GlowButton {
                                objectName: "workspaceInputLocate"
                                text: qsTr("定位"); quiet: true; compact: true
                                visible: canvas.filteringInputs
                                Accessible.name: qsTr("在原队列定位 %1").arg(input.actionName)
                                onClicked: canvas.locateInput(input.details)
                            }
                            GlowButton {
                                objectName: "workspaceInputPreview"
                                text: qsTr("预览"); quiet: true; compact: true
                                visible: input.details.kind === "file" && input.width >= 300
                                enabled: !canvas.controller.inspecting
                                Accessible.name: qsTr("预览 %1").arg(input.actionName)
                                onClicked: if (canvas.currentInput(input.details) && !canvas.controller.inspecting)
                                    canvas.previewRequested(canvas.files[input.sourceIndex])
                            }
                            GlowButton {
                                objectName: "workspaceInputUp"
                                text: "↑"; quiet: true; compact: true
                                Accessible.name: qsTr("上移 %1").arg(input.actionName)
                                ToolTip.visible: hovered; ToolTip.text: qsTr("在原队列上移")
                                visible: !canvas.filteringInputs
                                enabled: !canvas.filteringInputs && input.sourceIndex > 0
                                onClicked: if (enabled && canvas.currentInput(input.details))
                                    canvas.moveRequested(input.sourceIndex, input.sourceIndex - 1)
                            }
                            GlowButton {
                                objectName: "workspaceInputDown"
                                text: "↓"; quiet: true; compact: true
                                Accessible.name: qsTr("下移 %1").arg(input.actionName)
                                ToolTip.visible: hovered; ToolTip.text: qsTr("在原队列下移")
                                visible: !canvas.filteringInputs
                                enabled: !canvas.filteringInputs && input.sourceIndex + 1 < canvas.files.length
                                onClicked: if (enabled && canvas.currentInput(input.details))
                                    canvas.moveRequested(input.sourceIndex, input.sourceIndex + 1)
                            }
                            GlowButton {
                                objectName: "workspaceInputRemove"
                                glyph: "close"; quiet: true; compact: true; destructive: true
                                Accessible.name: qsTr("从队列移除 %1").arg(input.actionName)
                                ToolTip.visible: hovered; ToolTip.text: qsTr("从队列移除（不删除文件）")
                                onClicked: if (canvas.currentInput(input.details))
                                    canvas.removeRequested(input.sourceIndex)
                            }
                        }
                    }
                }
            }
        }

        Label {
            Layout.fillWidth: true
            visible: !!canvas.notice
            text: canvas.notice
            textFormat: Text.PlainText
            color: Theme.warning
            wrapMode: Text.Wrap
        }

        SectionHeading { number: "02"; title: "选工具处理" }

        ToolShortcuts {
            title: "适合这组输入"
            glyph: "check"
            choices: canvas.toolsFor(canvas.recommendations).slice(0, 6)
        }
        Label {
            Layout.fillWidth: true
            visible: canvas.hasInputs && !canvas.recommendations.length
            text: "暂无直接推荐。可搜索工具，或按分类选择。"
            color: Theme.muted
            wrapMode: Text.WordWrap
        }
        Flow {
            id: presetFlow
            Layout.fillWidth: true
            visible: canvas.matchingPresets.length > 0
            spacing: 6
            Repeater {
                model: canvas.matchingPresets.slice(0, 2)
                delegate: GlowButton {
                    required property var modelData
                    width: Math.min(implicitWidth, presetFlow.width)
                    text: "预设 · " + modelData.name
                    compact: true
                    quiet: true
                    onClicked: canvas.presetChosen(modelData)
                }
            }
        }
        ToolShortcuts { title: "收藏"; glyph: "star"; choices: canvas.toolsFor(canvas.favoriteTools).slice(0, 5) }
        ToolShortcuts { title: "最近用过"; glyph: "clock"; choices: canvas.toolsFor(canvas.recentTools).slice(0, 4) }

        Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border }
        SectionHeading { number: "03"; title: "最近结果"; detail: canvas.outputs.length ? canvas.outputs.length + " 项" : "" }
        Visual.ProductionSurface {
            visuals: canvas.visualUi
            kind: "panel"
            Layout.fillWidth: true
            implicitHeight: resultBody.implicitHeight + 22
            radius: Theme.panelRadius
            fillColor: Theme.surface
            borderColor: Theme.border
            ColumnLayout {
                id: resultBody
                anchors.top: parent.top
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.margins: 11
                spacing: 7

                RowLayout {
                    Layout.fillWidth: true
                    LineIcon { name: canvas.hasResult ? "file" : "tasks"; tint: canvas.hasResult ? Theme.emphasis : Theme.muted }
                    Label {
                        Layout.fillWidth: true
                        text: canvas.hasResult ? canvas.task.title : canvas.task ?
                            (canvas.task.state === "失败" || canvas.task.state === "已中断" ? qsTr("这次任务没有可用输出。") :
                             canvas.task.state === "已取消" ? qsTr("任务已取消，没有可用输出。") : qsTr("尚未生成输出。")) :
                            "运行工具后，输出会显示在这里。"
                        color: canvas.hasResult ? Theme.ink : Theme.muted
                        font.weight: canvas.hasResult ? Font.DemiBold : Font.Normal
                        textFormat: Text.PlainText; elide: Text.ElideRight
                    }
                }
                Repeater {
                    model: canvas.outputs.slice(0, 3)
                    delegate: RowLayout {
                        id: outputRow
                        required property var modelData
                        Layout.fillWidth: true
                        Label {
                            Layout.fillWidth: true
                            text: outputRow.modelData.relativeName || outputRow.modelData.name
                            textFormat: Text.PlainText
                            elide: Text.ElideMiddle
                        }
                        Label {
                            text: !outputRow.modelData.available ? "不可用" : !outputRow.modelData.canReuse ? "已变化" :
                                  outputRow.modelData.folder ? "文件夹" : canvas.sizeLabel(outputRow.modelData.bytes)
                            color: Theme.muted
                            font.pixelSize: 11
                        }
                        GlowButton {
                            text: "打开"; quiet: true; compact: true
                            enabled: outputRow.modelData.canOpen
                            onClicked: canvas.resultFileRequested(canvas.resultIndex, outputRow.modelData.path)
                        }
                    }
                }
                Flow {
                    id: resultActions
                    Layout.fillWidth: true
                    visible: canvas.hasResult
                    spacing: 6
                    GlowButton {
                        text: "查看输出"; compact: true
                        width: Math.min(implicitWidth, resultActions.width)
                        onClicked: canvas.resultRequested(canvas.resultIndex, canvas.task.directory)
                    }
                    GlowButton {
                        text: "打开目录"; glyph: "folder"; quiet: true; compact: true
                        width: Math.min(implicitWidth, resultActions.width)
                        onClicked: canvas.resultDirectoryRequested(canvas.task.directory)
                    }
                    GlowButton {
                        text: "重开工具"; quiet: true; compact: true
                        width: Math.min(implicitWidth, resultActions.width)
                        visible: !!canvas.task?.toolId && canvas.controller.tools.some(tool => tool.id === canvas.task.toolId)
                        onClicked: canvas.continueRequested(canvas.task.toolId)
                    }
                    GlowButton {
                        objectName: "useWorkspaceResults"
                        text: canvas.reviewOutputs ? "选择结果作输入" : "用结果作输入"
                        quiet: true; compact: true
                        width: Math.min(implicitWidth, resultActions.width)
                        visible: canvas.outputs.length > 0
                        onClicked: {
                            if (canvas.reviewOutputs)
                                canvas.resultRequested(canvas.resultIndex, canvas.task.directory)
                            else
                                canvas.useOutputsRequested(canvas.resultIndex, canvas.outputs.map(item => item.path))
                        }
                    }
                }
            }
        }

        Item { Layout.preferredHeight: 13 }
    }
}
