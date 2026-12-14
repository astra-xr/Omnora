pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import "visual" as Visual
import QtQuick.Layouts

ScrollView {
    id: canvas
    property var visualUi: Window.window?.visualUi || null
    objectName: "allToolsCanvas"
    required property var controller
    property var files: []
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
    readonly property var availableOutputs: outputs.filter(item => item.available).map(item => item.path)

    clip: true
    contentWidth: availableWidth
    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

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
            title: canvas.nonFileMode ? "文档输入" : "待处理文件"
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
                        text: "输入顺序"; color: Theme.muted
                        font.pixelSize: 12; Layout.fillWidth: true; elide: Text.ElideRight
                    }
                    GlowButton {
                        text: "清空"; quiet: true; compact: true
                        Accessible.name: "清空当前输入"
                        onClicked: canvas.clearRequested()
                    }
                }
                ListView {
                    id: inputQueue
                    objectName: "allToolsInputQueue"
                    Layout.fillWidth: true
                    Layout.preferredHeight: Math.min(canvas.files.length, 6) * 46
                    model: canvas.files
                    clip: true
                    reuseItems: true
                    ScrollBar.vertical: ScrollBar {}
                    delegate: Rectangle {
                        id: input
                        required property int index
                        required property string modelData
                        readonly property var details: canvas.controller.inputMetadata(modelData)
                        width: inputQueue.width - 6
                        height: 46
                        radius: Theme.radius
                        color: inputHover.hovered ? Theme.hover : "transparent"
                        HoverHandler { id: inputHover }
                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 6
                            anchors.rightMargin: 2
                            spacing: 5
                            Label {
                                text: input.index + 1
                                horizontalAlignment: Text.AlignHCenter
                                Layout.preferredWidth: 21
                                color: Theme.muted
                                font.pixelSize: 11
                            }
                            LineIcon {
                                name: input.details.directory ? "folder" : "file"
                                tint: Theme.emphasis
                            }
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 1
                                Label {
                                    Layout.fillWidth: true
                                    text: input.details.name || input.modelData.replace(/^.*[\\/]/, "")
                                    textFormat: Text.PlainText
                                    elide: Text.ElideMiddle
                                    ToolTip.text: input.modelData
                                    ToolTip.visible: truncated && inputHover.hovered
                                }
                                Label {
                                    Layout.fillWidth: true
                                    text: input.details.directory ? "文件夹" :
                                          input.details.file ? [input.details.suffix, canvas.sizeLabel(input.details.bytes)]
                                              .filter(Boolean).join(" · ") : "不可用"
                                    textFormat: Text.PlainText
                                    elide: Text.ElideRight
                                    color: Theme.muted
                                    font.pixelSize: 11
                                }
                            }
                            GlowButton {
                                text: "预览"; quiet: true; compact: true
                                visible: !!input.details.file && input.width >= 300
                                enabled: !canvas.controller.inspecting
                                onClicked: canvas.previewRequested(input.modelData)
                            }
                            GlowButton {
                                text: "↑"; quiet: true; compact: true
                                Accessible.name: "上移 " + (input.details.name || "文件")
                                ToolTip.visible: hovered; ToolTip.text: Accessible.name
                                enabled: input.index > 0
                                onClicked: canvas.moveRequested(input.index, input.index - 1)
                            }
                            GlowButton {
                                text: "↓"; quiet: true; compact: true
                                Accessible.name: "下移 " + (input.details.name || "文件")
                                ToolTip.visible: hovered; ToolTip.text: Accessible.name
                                enabled: input.index + 1 < canvas.files.length
                                onClicked: canvas.moveRequested(input.index, input.index + 1)
                            }
                            GlowButton {
                                glyph: "close"; quiet: true; compact: true; destructive: true
                                Accessible.name: "移除 " + (input.details.name || "文件")
                                ToolTip.visible: hovered; ToolTip.text: Accessible.name
                                onClicked: canvas.removeRequested(input.index)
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
                        text: canvas.hasResult ? canvas.task.title : "运行工具后，输出会显示在这里。"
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
                            text: outputRow.modelData.name
                            textFormat: Text.PlainText
                            elide: Text.ElideMiddle
                        }
                        Label {
                            text: !outputRow.modelData.available ? "已移走或删除" :
                                  outputRow.modelData.folder ? "文件夹" : canvas.sizeLabel(outputRow.modelData.bytes)
                            color: Theme.muted
                            font.pixelSize: 11
                        }
                        GlowButton {
                            text: "打开"; quiet: true; compact: true
                            enabled: outputRow.modelData.available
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
                        text: "用结果作输入"; quiet: true; compact: true
                        width: Math.min(implicitWidth, resultActions.width)
                        visible: canvas.availableOutputs.length > 0
                        onClicked: {
                            if (canvas.availableOutputs.length > 256)
                                canvas.resultRequested(canvas.resultIndex, canvas.task.directory)
                            else
                                canvas.useOutputsRequested(canvas.resultIndex, canvas.availableOutputs)
                        }
                    }
                }
            }
        }

        Item { Layout.preferredHeight: 13 }
    }
}
