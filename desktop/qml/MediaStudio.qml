pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: panel
    required property var studio
    readonly property bool video: studio.isTimeline
    readonly property bool audio: studio.isAudioTimeline
    readonly property var clip: video ? (studio.rows[clipSelector.currentIndex] || null) : null
    readonly property real duration: Number(studio.mediaDuration) || 1
    property var chapterMarks: []
    readonly property string chapterSource: studio.paths.join("\n")
    onChapterSourceChanged: chapterMarks = []
    spacing: 6

    function timeText(value) {
        const minutes = Math.floor(value / 60)
        return minutes + ":" + (value % 60).toFixed(3).padStart(6, "0")
    }

    RowLayout {
        visible: panel.video
        ComboBox {
            id: clipSelector
            Layout.preferredWidth: 190
            model: panel.studio.rows.map(item => item.name)
            Accessible.name: "定位视频片段"
            onActivated: seek.value = 0
        }
        Slider {
            id: seek
            Layout.fillWidth: true
            from: 0
            to: panel.clip ? panel.clip.duration : 1
            stepSize: .001
            Accessible.name: "视频定位"
            onPressedChanged: if (!pressed && panel.clip && !panel.studio.controller.inspecting) panel.seek()
        }
        Label { text: panel.timeText(seek.value) }
        GlowButton {
            text: "查看画面"; compact: true
            enabled: !!panel.clip && !panel.studio.controller.inspecting
            onClicked: panel.seek()
        }
    }
    function seek() {
        studio.request("seek", {index: clip.source, position: seek.value})
    }
    RowLayout {
        visible: panel.video
        GlowButton {
            text: "检测硬件编码"; compact: true
            enabled: panel.studio.ready && !panel.studio.controller.inspecting
            onClicked: panel.studio.request("hardware")
        }
        ComboBox {
            model: ["auto", ...new Set(["libx264", panel.studio.options.encoder || "libx264"].concat(panel.studio.encoders))]
            currentIndex: Math.max(0, model.indexOf(panel.studio.options.encoder || "libx264"))
            Accessible.name: "视频编码器"
            onActivated: panel.studio.setOption("encoder", currentText)
        }
        Label {
            Layout.fillWidth: true
            text: panel.clip && panel.clip.fps > 0 ? Number(panel.clip.fps).toFixed(2) + " 帧/秒" : ""
        }
        GlowButton {
            text: "前一帧"; compact: true
            enabled: !!panel.clip && panel.clip.fps > 0 && seek.value > 0 && !panel.studio.controller.inspecting
            onClicked: { seek.value = Math.max(0, seek.value - 1 / panel.clip.fps); panel.seek() }
        }
        GlowButton {
            text: "后一帧"; compact: true
            enabled: !!panel.clip && panel.clip.fps > 0 && seek.value < seek.to && !panel.studio.controller.inspecting
            onClicked: { seek.value = Math.min(seek.to, seek.value + 1 / panel.clip.fps); panel.seek() }
        }
    }
    Rectangle {
        visible: panel.video && !!panel.studio.frameUrl
        Layout.fillWidth: true
        Layout.preferredHeight: Math.max(130, Math.min(210, panel.studio.height * 0.26))
        color: Theme.artboard
        radius: 7
        Image {
            anchors.fill: parent
            anchors.margins: 6
            source: panel.studio.frameUrl
            fillMode: Image.PreserveAspectFit
            asynchronous: true
        }
    }
    RowLayout {
        visible: panel.audio
        Label { text: "音轨" }
        ComboBox {
            model: panel.studio.audioTracks.map((track, i) =>
                (i + 1) + " · " + track.codec + (track.language ? " · " + track.language : ""))
            currentIndex: Math.min(model.length - 1, Number(panel.studio.options.track || 0))
            enabled: !panel.studio.controller.inspecting
            onActivated: {
                panel.studio.setOption("track", currentIndex)
                panel.studio.request("initial")
            }
        }
        Item { Layout.fillWidth: true }
        Label { text: "导出" }
        ComboBox {
            model: ["wav", "flac", "mp3"]
            currentIndex: Math.max(0, model.indexOf(panel.studio.options.format || "wav"))
            onActivated: panel.studio.setOption("format", currentText)
        }
        Label { text: "增益 dB" }
        SpinBox {
            from: -36; to: 18; editable: true
            value: Number(panel.studio.options.gain || 0)
            onValueModified: panel.studio.setOption("gain", value)
        }
    }
    Rectangle {
        id: waveform
        visible: panel.audio
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.minimumHeight: 155
        radius: 6
        color: Theme.artboard
        clip: true
        Rectangle {
            x: range.first.value / range.to * parent.width
            width: (range.second.value - range.first.value) / range.to * parent.width
            height: parent.height
            color: Theme.selection
        }
        Canvas {
            id: graph
            anchors.fill: parent
            readonly property var samples: panel.studio.peaks
            onSamplesChanged: requestPaint()
            onWidthChanged: requestPaint()
            onHeightChanged: requestPaint()
            onPaint: {
                const painter = getContext("2d")
                painter.clearRect(0, 0, width, height)
                painter.strokeStyle = Theme.emphasis
                painter.lineWidth = 1
                painter.beginPath()
                painter.moveTo(0, height / 2)
                painter.lineTo(width, height / 2)
                for (let index = 0; index < samples.length; ++index) {
                    const x = (index + .5) / samples.length * width
                    const peak = samples[index] * height * .46
                    painter.moveTo(x, height / 2 - peak)
                    painter.lineTo(x, height / 2 + peak)
                }
                painter.stroke()
            }
        }
        Repeater {
            model: panel.chapterMarks
            delegate: Rectangle {
                required property var modelData
                x: modelData.time / panel.duration * waveform.width
                width: 2
                height: waveform.height
                color: Theme.emphasis
                Accessible.name: modelData.title
            }
        }
        Connections {
            target: Theme
            function onDarkChanged() { graph.requestPaint() }
        }
        Label { anchors.centerIn: parent; visible: !panel.studio.peaks.length; text: "等待音轨波形" }
    }
    RangeSlider {
        id: range
        visible: panel.audio
        Layout.fillWidth: true
        from: 0; to: panel.duration; stepSize: .001
        first.value: Number(panel.studio.options.start || 0)
        second.value: panel.studio.options.end ? Number(panel.studio.options.end) : to
        first.onMoved: panel.studio.setOption("start", first.value)
        second.onMoved: panel.studio.setOption("end", second.value)
    }
    RowLayout {
        visible: panel.audio
        Label { Layout.fillWidth: true; text: panel.timeText(range.first.value) + " → " + panel.timeText(range.second.value) }
        GlowButton {
            text: "试听选段"; compact: true
            enabled: panel.studio.ready && !panel.studio.controller.inspecting
            onClicked: panel.studio.request("listen")
        }
        CheckBox { id: fetchModel; text: "允许首次下载模型" }
        GlowButton {
            text: "离线转写"; compact: true
            enabled: panel.studio.ready && !panel.studio.speechRunning
            onClicked: panel.studio.startSpeech(fetchModel.checked)
        }
        GlowButton {
            text: "编辑转写字幕"; compact: true
            enabled: !!panel.studio.speechCaption && !panel.studio.controller.inspecting
            onClicked: panel.studio.openSpeechCaption()
        }
    }
    RowLayout {
        visible: panel.audio
        TextField {
            id: chapterTitle
            Layout.fillWidth: true
            maximumLength: 160
            placeholderText: "章节名：用上方选段的起点作为标记"
            Accessible.name: "播客章节标题"
        }
        GlowButton {
            text: "标记起点"; compact: true
            enabled: panel.studio.ready && chapterTitle.text.trim().length > 0 &&
                     !/[;\r\n]/.test(chapterTitle.text) && panel.chapterMarks.length < 200 &&
                     Math.round(range.first.value * 1000) < Math.round(panel.duration * 1000)
            onClicked: {
                const time = Math.round(range.first.value * 1000) / 1000
                panel.chapterMarks = panel.chapterMarks.filter(mark => mark.time !== time)
                                              .concat([{time: time, title: chapterTitle.text.trim()}])
                                              .sort((left, right) => left.time - right.time)
                chapterTitle.clear()
            }
        }
        GlowButton {
            text: "清空标记"; compact: true
            enabled: panel.chapterMarks.length > 0
            onClicked: panel.chapterMarks = []
        }
        GlowButton {
            text: "导出章节 " + panel.chapterMarks.length; compact: true
            enabled: panel.studio.ready && !panel.studio.controller.inspecting &&
                     panel.chapterMarks.length > 0 && panel.chapterMarks[0].time === 0
            onClicked: {
                const id = panel.studio.controller.submit("audio.podcast_chapters", panel.studio.paths,
                    {markers: panel.chapterMarks.map(mark => mark.time.toFixed(3) + " " + mark.title).join("\n")},
                    panel.studio.outputDirectory)
                panel.studio.auxiliaryId = id || ""
                panel.studio.note = id ? qsTr("章节导出已提交。") :
                    (panel.studio.controller.status || qsTr("章节导出未加入队列，请检查标记与目标目录。"))
            }
        }
    }

}
