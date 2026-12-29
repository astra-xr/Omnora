pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs
import QtCore
import "visual" as Visual

Item {
    id: pane
    required property var controller
    required property var visuals
    required property string defaultOutput
    readonly property var service: controller.networkMedia
    readonly property string output: prefs.folder || defaultOutput
    signal diagnosticsRequested(var ids)
    signal recordsRequested(var task)
    signal resultRequested(int index, string directory)
    signal continueRequested(int index, string tool)
    property var manager: null
    signal chooseManifest()
    signal droppedFiles(var urls)
    readonly property var launchState: manager?.states?.shiguang || ({phase: "idle"})
    readonly property bool opened: ["opening", "running", "other"].includes(launchState.phase)
    property bool encoderMissing: false
    readonly property string issue: launchState.error || (encoderMissing ?
        qsTr("缺少内置 FFmpeg。请修复完整安装包后重试。仍可采集无需转码的内容。") : "")
    function refreshEncoder() { encoderMissing = manager && !manager.hasMediaEncoder() }
    DropArea {
        anchors.fill: parent
        onDropped: drop => {
            if (drop.hasUrls) {
                pane.droppedFiles(drop.urls)
                drop.acceptProposedAction()
            }
        }
    }
    property int tab: 0
    property var links: []
    property var chosenLinks: []
    property var chosenHits: []
    property var covers: ({})
    property var submission: null
    property string notice: ""
    readonly property bool searching: tab === 1
    readonly property var entries: searching ? (service?.items || []) : links
    readonly property var chosen: searching ? chosenHits : chosenLinks
    readonly property bool busy: !!service?.pending
    readonly property bool narrow: width < 700

    Settings {
        id: prefs
        category: "NetworkMedia"
        property string folder: ""
        property bool compatible: false
    }
    FolderDialog {
        id: directory
        title: "保存网络媒体"
        onAccepted: prefs.folder = pane.controller.localPath(selectedFolder)
    }
    FileDialog {
        id: txt
        objectName: "mediaTxtDialog"
        nameFilters: ["UTF-8 文本 (*.txt *.TXT)"]
        onAccepted: {
            shares.clear()
            // A previous TXT import can leave the text field empty already.
            pane.clearLinks()
            pane.service.importTxt(selectedFile)
        }
    }
    function clearLinks() {
        links = []
        chosenLinks = []
        notice = ""
    }
    function clearSearchSelection() {
        covers = ({})
        chosenHits = []
    }
    function enter() {
        refreshEncoder()
        if (service && !busy) service.detect()
    }
    function key(item) { return item.URL || item.ID }
    function select(keys) {
        if (searching) chosenHits = keys
        else chosenLinks = keys
    }
    function changeTab(index) {
        tab = index
        notice = ""
    }
    function submit(rows, compat, destination) {
        const result = controller.submitNetworkMedia(rows, compat, destination)
        notice = result.message
        if (result.accepted) tab = 2
    }
    function download() {
        if (!chosen.length || busy) return
        if (searching) {
            submission = { compat: prefs.compatible, destination: output }
            service.selectHits(chosenHits)
        } else {
            submit(links.filter(item => chosenLinks.includes(item.URL)), prefs.compatible, output)
        }
    }
    function duration(n) {
        if (!n) return "时长未知"
        return Math.floor(n / 60) + ":" + String(n % 60).padStart(2, "0")
    }
    function stopIfHidden() {
        if (!visible && service?.live && !busy) service.stop()
    }
    onVisibleChanged: stopIfHidden()
    Connections {
        target: pane.service || null
        function onSearchChanged() {
            if (!pane.service.items.length) pane.clearSearchSelection()
            pane.stopIfHidden()
        }
        function onPendingChanged() { if (!pane.busy) Qt.callLater(pane.stopIfHidden) }
        function onFailed(reason) { pane.submission = null; pane.notice = reason }
        function onNewSearch() { pane.clearSearchSelection(); pane.notice = "" }
        function onCoverReady(id, data) {
            const update = Object.assign({}, pane.covers)
            update[id] = data
            pane.covers = update
        }
        function onLinksReady(rows) {
            if (pane.submission) {
                const pending = pane.submission
                pane.submission = null
                pane.submit(rows, pending.compat, pending.destination)
            } else {
                pane.links = Array.from(rows)
                pane.chosenLinks = pane.links.map(item => item.URL)
                pane.notice = "去重后识别到 " + rows.length + " 项，请确认后下载"
            }
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: pane.narrow ? 10 : 18
        spacing: pane.height < 500 ? 5 : 10
        RowLayout {
            Image {
                visible: !!pane.manager
                source: visible ? "qrc:/modules/Shiguang/logo.svg" : ""
                Layout.preferredHeight: 30; Layout.preferredWidth: 30
                sourceSize: Qt.size(64, 64)
            }
            Label { text: qsTr("拾光 · 视频采集"); color: Theme.ink; font.pixelSize: pane.narrow ? 18 : 22; font.bold: true }
            Label { text: "2.0.8"; color: Theme.secondary }
            Item { Layout.fillWidth: true }
            Label {
                visible: !pane.narrow
                text: pane.service?.browsers || "检测浏览器中"
                color: Theme.secondary; font.pixelSize: 12
            }
            ToolHelpButton { provider: pane.controller; guideId: "page.network"; toolTitle: "网络媒体" }
        }
        RowLayout {
            visible: !!pane.manager
            GlowButton {
                objectName: "openShiguang"
                primary: true
                compact: pane.narrow
                enabled: !pane.opened
                text: pane.launchState.phase === "opening" ? qsTr("正在连接…") : pane.opened ?
                      qsTr("请切回拾光") : pane.launchState.error ? qsTr("重试打开拾光") : qsTr("打开拾光")
                onClicked: { pane.refreshEncoder(); pane.manager.launch("shiguang", Theme.dark) }
            }
            GlowButton {
                objectName: "importShiguang"
                compact: pane.narrow
                text: qsTr("导入拾光清单")
                onClicked: pane.chooseManifest()
            }
            Label {
                Layout.fillWidth: true
                visible: !pane.narrow
                color: Theme.secondary
                elide: Text.ElideRight
                text: pane.opened ? qsTr("请切回拾光，点「退出」后可重新打开。") : qsTr("B 站与抖音 · 仅采集获授权作品")
            }
        }
        ErrorFeedback {
            Layout.fillWidth: true
            controller: pane.controller
            feedback: pane.issue ? {reason: pane.issue, code: "shiguang_start", detail: pane.issue,
                copyText: "Shiguang 2.0.8 · " + pane.issue} : null
            fixLabel: pane.encoderMissing ? qsTr("重新检测") : ""
            onFixRequested: pane.refreshEncoder()
        }
        RowLayout {
            Label { text: qsTr("抖音"); color: Theme.secondary; visible: !pane.narrow }
            Repeater {
                model: ["批量链接", "关键词搜索", "下载任务"]
                GlowButton {
                    required property int index
                    required property string modelData
                    objectName: "mediaTab" + index
                    text: modelData; selected: pane.tab === index; quiet: !selected
                    compact: pane.narrow; enabled: !pane.busy
                    onClicked: pane.changeTab(index)
                }
            }
            Item { Layout.fillWidth: true }
            GlowButton {
                visible: !!pane.service?.live
                text: "停止搜索"; enabled: !pane.busy; compact: true
                onClicked: pane.service.stop()
            }
        }
        RowLayout {
            visible: pane.tab === 0
            ScrollView {
                Layout.fillWidth: true
                Layout.preferredHeight: Math.max(62, Math.min(114, pane.height * .16))
                clip: true
                TextArea {
                    id: shares
                    objectName: "mediaShares"
                    placeholderText: "粘贴抖音分享文案、短链接或完整链接，每行一条"
                    readOnly: pane.busy; wrapMode: TextEdit.WrapAnywhere
                    selectByMouse: true
                    color: Theme.ink; placeholderTextColor: Theme.secondary
                    background: Rectangle { radius: 9; color: Theme.surface; border.color: Theme.border }
                    onTextChanged: pane.clearLinks()
                }
            }
            ColumnLayout {
                GlowButton {
                    text: "导入 TXT"; compact: true; Layout.fillWidth: true; enabled: !pane.busy
                    onClicked: txt.open()
                }
                GlowButton {
                    objectName: "mediaParse"
                    text: "识别链接"; compact: true; Layout.fillWidth: true
                    enabled: !pane.busy && !!shares.text.trim()
                    onClicked: pane.service.parse(shares.text)
                }
            }
        }
        RowLayout {
            visible: pane.searching
            TextField {
                id: query
                objectName: "mediaKeyword"
                placeholderText: "输入关键词，按回车打开抖音搜索"
                color: Theme.ink; placeholderTextColor: Theme.secondary
                background: Rectangle { radius: 9; color: Theme.surface; border.color: Theme.border }
                Layout.fillWidth: true; maximumLength: 160; selectByMouse: true
                onAccepted: if (start.enabled) start.clicked()
            }
            GlowButton {
                id: start
                text: "搜索"; objectName: "mediaSearch"
                enabled: !pane.busy && !!query.text.trim()
                onClicked: { pane.notice = ""; pane.service.search(query.text) }
            }
            GlowButton {
                text: "加载更多"; objectName: "mediaMore"
                enabled: !pane.busy && !!pane.service?.live && pane.entries.length < 100
                onClicked: { pane.notice = ""; pane.service.more() }
            }
        }
        Label {
            Layout.fillWidth: true; color: Theme.secondary
            text: pane.notice || (pane.searching ? pane.service?.note || "使用独立临时浏览器，验证请在抖音官网完成" :
                  pane.tab === 0 ? "搜索、查看原作或下载时联网。请只保存自己发布或获授权的作品。" : "")
            visible: !!text; textFormat: Text.PlainText
            wrapMode: Text.Wrap; maximumLineCount: 3; elide: Text.ElideRight
        }
        RowLayout {
            visible: pane.tab !== 2
            Label { color: Theme.ink; text: "已选 " + pane.chosen.length + " / " + pane.entries.length }
            Item { Layout.fillWidth: true }
            GlowButton {
                text: "全选"; quiet: true; compact: true; objectName: "mediaAll"
                enabled: !!pane.entries.length
                onClicked: pane.select(Array.from(pane.entries, pane.key))
            }
            GlowButton {
                text: "反选"; quiet: true; compact: true; objectName: "mediaInvert"
                enabled: !!pane.entries.length
                onClicked: pane.select(Array.from(pane.entries, pane.key).filter(k => !pane.chosen.includes(k)))
            }
            GlowButton {
                text: "取消选择"; quiet: true; compact: true
                enabled: !!pane.chosen.length
                onClicked: pane.select([])
            }
        }
        Item {
            visible: pane.tab !== 2
            Layout.fillWidth: true; Layout.fillHeight: true
            Visual.ProductionSurface {
                anchors.fill: parent; kind: "panel"; visuals: pane.visuals
                radius: Theme.panelRadius; fillColor: Theme.surface; borderColor: Theme.border
            }
            Label {
                anchors.centerIn: parent; color: Theme.secondary
                visible: !pane.entries.length
                text: pane.searching ? "搜索结果将在这里显示" : "识别链接后可勾选作品"
            }
            ListView {
                anchors.fill: parent; anchors.margins: 7; clip: true
                id: results
                model: pane.entries; spacing: 3
                ScrollBar.vertical: ScrollBar {}
                delegate: Rectangle {
                    id: row
                    required property var modelData
                    readonly property string key: pane.key(modelData)
                    readonly property bool picked: pane.chosen.includes(key)
                    width: results.width - 12; height: pane.searching ? 86 : 40; radius: 8
                    color: picked ? Qt.alpha(Theme.emphasis, .11) : "transparent"
                    RowLayout {
                        anchors.fill: parent; anchors.margins: 4
                        CheckBox {
                            objectName: "mediaPick"
                            checked: row.picked
                            Accessible.name: row.modelData.Title || row.key
                            onClicked: pane.select(row.picked ? pane.chosen.filter(k => k !== row.key) : pane.chosen.concat([row.key]))
                        }
                        Rectangle {
                            visible: pane.searching; color: Theme.surface; radius: 6
                            Layout.preferredWidth: 66; Layout.fillHeight: true
                            Label { anchors.centerIn: parent; color: Theme.secondary; text: "视频"; visible: !cover.source.toString() }
                            Image {
                                id: cover
                                anchors.fill: parent; asynchronous: true; cache: false
                                source: pane.covers[row.key] || ""; fillMode: Image.PreserveAspectFit
                            }
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            Label {
                                Layout.fillWidth: true; color: Theme.ink; elide: Text.ElideRight
                                textFormat: Text.PlainText; text: row.modelData.Title || row.key
                            }
                            Label {
                                Layout.fillWidth: true; color: Theme.secondary; visible: pane.searching
                                textFormat: Text.PlainText; elide: Text.ElideRight
                                text: (row.modelData.Author || "作者未知") + "  ·  " + pane.duration(row.modelData.Seconds)
                            }
                        }
                        GlowButton {
                            text: "原作"; compact: true; quiet: true; visible: !!row.modelData.ID
                            onClicked: pane.service.original(row.modelData.ID)
                        }
                    }
                }
            }
        }
        RowLayout {
            visible: pane.tab !== 2
            GlowButton { text: "保存到"; compact: true; onClicked: directory.open() }
            Label {
                Layout.fillWidth: true; textFormat: Text.PlainText; elide: Text.ElideMiddle
                text: pane.output; color: Theme.secondary
            }
            GlowButton { text: "用默认目录"; compact: true; quiet: true; visible: !!prefs.folder; onClicked: prefs.folder = "" }
        }
        RowLayout {
            visible: pane.tab !== 2
            GlowButton { text: "画质优先"; selected: !prefs.compatible; compact: true; onClicked: prefs.compatible = false }
            GlowButton { text: "兼容优先 · H.264"; selected: prefs.compatible; compact: true; onClicked: prefs.compatible = true }
            Item { Layout.fillWidth: true }
            GlowButton {
                objectName: "mediaDownload"
                primary: true; text: "下载所选 (" + pane.chosen.length + ")"
                enabled: !pane.busy && !!pane.chosen.length
                onClicked: pane.download()
            }
        }
        TaskList {
            visible: pane.tab === 2
            Layout.fillWidth: true; Layout.fillHeight: true
            controller: pane.controller; scope: "network"
            onDiagnosticsRequested: ids => pane.diagnosticsRequested(ids)
            onRecordsRequested: task => pane.recordsRequested(task)
            onResultRequested: (index, directory) => pane.resultRequested(index, directory)
            onContinueRequested: (index, tool) => pane.continueRequested(index, tool)
        }
    }
}
