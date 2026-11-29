pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: panel
    required property var studio
    readonly property bool markdown: studio.isMarkdown
    readonly property bool ebook: studio.isEpub
    readonly property bool captions: studio.isCaption
    readonly property var cue: studio.cues[cueList.currentIndex] || null
    property bool cueModified: false

    function editCue(index) {
        cueList.currentIndex = index
        const item = studio.cues[index]
        if (!item) {
            fromTime.text = ""
            untilTime.text = ""
            cueText.text = ""
            return
        }
        fromTime.text = (item.start / 1000).toFixed(3)
        untilTime.text = (item.end / 1000).toFixed(3)
        cueText.text = item.text
        cueModified = false
    }

    function applyCue() {
        if (!cue)
            return false
        const start = Number(fromTime.text)
        const end = Number(untilTime.text)
        if (!fromTime.text.trim() || !untilTime.text.trim() || !Number.isFinite(start) || !Number.isFinite(end) ||
                start < 0 || Math.round(end * 1000) <= Math.round(start * 1000) || !cueText.text.trim()) {
            studio.note = "请填写正文和有效的起止秒数"
            return false
        }
        const entries = studio.cues.slice()
        entries[cueList.currentIndex] = {start: Math.round(start * 1000), end: Math.round(end * 1000), text: cueText.text}
        studio.cues = entries
        studio.note = "当前条目已更新"
        cueModified = false
        return true
    }

    function commitDraft() {
        if (cueModified && !applyCue())
            return false
        if (!studio.cues.every(item => item.text.trim().length > 0)) {
            studio.note = "请补齐每条字幕的正文"
            return false
        }
        return true
    }

    RowLayout {
        visible: panel.markdown
        Label { text: "Markdown" }
        Item { Layout.fillWidth: true }
        GlowButton {
            text: "刷新预览"; compact: true
            enabled: panel.studio.documentDraft.trim().length > 0 && !panel.studio.controller.inspecting
            onClicked: panel.studio.request("evaluate")
        }
        ComboBox {
            model: ["md", "html", "pdf"]
            currentIndex: Math.max(0, model.indexOf(panel.studio.options.format || "html"))
            onActivated: panel.studio.setOption("format", currentText)
        }
    }
    RowLayout {
        visible: panel.markdown
        Layout.fillHeight: panel.markdown
        ScrollView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.preferredWidth: 1
            TextArea {
                text: panel.studio.documentDraft
                placeholderText: "输入 Markdown 正文"
                wrapMode: TextEdit.Wrap
                selectByMouse: true
                onTextChanged: if (panel.markdown && panel.studio.documentDraft !== text) panel.studio.documentDraft = text
            }
        }
        ScrollView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.preferredWidth: 1
            TextArea {
                text: panel.studio.documentHtml
                textFormat: TextEdit.RichText
                placeholderText: "刷新后显示排版预览"
                readOnly: true
                selectByMouse: true
                wrapMode: TextEdit.Wrap
            }
        }
    }
    RowLayout {
        visible: panel.ebook
        Label { text: "章节" }
        ComboBox {
            id: chapterList
            Layout.fillWidth: true
            model: panel.studio.chapters.map(chapter => chapter.name)
        }
        ComboBox {
            model: ["md", "txt"]
            currentIndex: Math.max(0, model.indexOf(panel.studio.options.format || "md"))
            onActivated: panel.studio.setOption("format", currentText)
        }
    }
    ScrollView {
        visible: panel.ebook
        Layout.fillHeight: panel.ebook
        Layout.fillWidth: true
        TextArea {
            text: (panel.studio.chapters[chapterList.currentIndex]?.text || "").slice(0, 50000)
            readOnly: true
            selectByMouse: true
            wrapMode: TextEdit.Wrap
        }
    }
    RowLayout {
        visible: panel.captions
        Layout.fillHeight: panel.captions
        Layout.fillWidth: true
        ListView {
            id: cueList
            Layout.preferredWidth: 315
            Layout.fillHeight: true
            model: panel.studio.cues
            clip: true
            ScrollBar.vertical: ScrollBar {}
            delegate: ItemDelegate {
                required property var modelData
                required property int index
                width: cueList.width
                highlighted: cueList.currentIndex === index
                text: (modelData.start / 1000).toFixed(3) + " 秒 · " + modelData.text.replaceAll("\n", " ")
                onClicked: {
                    if (!panel.cueModified || panel.applyCue())
                        panel.editCue(index)
                }
            }
        }
        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            RowLayout {
                Label { text: "起点秒" }
                TextField { id: fromTime; Layout.fillWidth: true; enabled: !!panel.cue; onTextEdited: panel.cueModified = true }
                Label { text: "终点秒" }
                TextField { id: untilTime; Layout.fillWidth: true; enabled: !!panel.cue; onTextEdited: panel.cueModified = true }
            }
            ScrollView {
                Layout.fillWidth: true
                Layout.fillHeight: true
                TextArea {
                    id: cueText; enabled: !!panel.cue; placeholderText: "选择左侧条目编辑"; wrapMode: TextEdit.Wrap
                    onTextChanged: if (activeFocus) panel.cueModified = true
                }
            }
            RowLayout {
                GlowButton {
                    text: "新增"; compact: true
                    enabled: panel.studio.cues.length < 2500
                    onClicked: {
                        if (panel.cueModified && !panel.applyCue())
                            return
                        const last = panel.studio.cues.at(-1)
                        const start = last ? last.end : 0
                        panel.studio.cues = panel.studio.cues.concat([{start: start, end: start + 1000, text: ""}])
                        panel.editCue(panel.studio.cues.length - 1)
                    }
                }
                GlowButton {
                    text: "移除"; compact: true; enabled: !!panel.cue
                    onClicked: {
                        const next = Math.min(cueList.currentIndex, panel.studio.cues.length - 2)
                        panel.studio.cues = panel.studio.cues.filter((cue, i) => i !== cueList.currentIndex)
                        panel.editCue(next)
                    }
                }
                GlowButton { text: "应用到当前条目"; compact: true; enabled: !!panel.cue; onClicked: panel.applyCue() }
                ComboBox {
                    model: ["srt", "vtt"]
                    currentIndex: Math.max(0, model.indexOf(panel.studio.options.format || "srt"))
                    onActivated: panel.studio.setOption("format", currentText)
                }
            }
        }
    }
}
