pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "ViewerCollection.js" as Collection
import "ViewerSession.js" as Session

SurfaceDialog {
    id: panel
    objectName: "viewerCollectionSearch"
    required property var controller
    required property var service
    required property var files
    required property bool windowsPaths
    required property bool canJump
    signal hitChosen(string key, var hit, string needle)
    property alias query: searchField.text
    property var activeRequest: null
    property real serial: 0
    property var report: null
    property var jump: null
    property string notice: ""
    property int selectedRow: -1
    readonly property bool searching: activeRequest !== null
    readonly property string scopeKey: JSON.stringify(files.map(file => file.key))
    readonly property var rows: report?.rows || []
    readonly property var hits: rows.filter(row => !!row.hit)
    readonly property bool available: typeof service?.searchCollection === "function" &&
        typeof service?.cancelCollectionSearch === "function"
    readonly property bool summaryAvailable: typeof service?.searchReport === "function" &&
        typeof service?.saveSearchReport === "function"
    readonly property real summaryRequestId: visible && !searching && report?.query === query ?
        report?.requestId || 0 : 0
    readonly property bool canStart: available && !!query.trim() && files.length > 0 && files.length <= Collection.capacity

    title: qsTr("查找已打开文档")
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(850, Math.max(0, (parent?.width || 0) - 40))
    height: Math.min(630, Math.max(0, (parent?.height || 0) - 40))
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape
    spacing: 8

    function nextSerial() { serial = serial >= 4294967295 ? 1 : serial + 1; return serial }

    function cancelSearch(message = "") {
        const running = !!activeRequest
        activeRequest = null
        if (running && available) {
            nextSerial()
            service.cancelCollectionSearch()
        }
        notice = message
        return running
    }

    function clearReport(message = "") {
        const hadResult = !!report
        report = null
        selectedRow = -1
        jump = null
        if (!cancelSearch(message) && hadResult && available) service.cancelCollectionSearch()
    }

    function resetSession() {
        clearReport()
        query = ""
        close()
    }

    function show() {
        if (!available || !files.length) return false
        jump = null
        open()
        searchField.forceActiveFocus()
        return true
    }

    function startSearch() {
        if (!visible || !canStart) return false
        clearReport()
        const tabs = files.map(file => ({key: file.key, path: file.path,
            name: Session.basename(file.path, windowsPaths) || qsTr("未命名文档")}))
        if (tabs.some(file => !file.key || Session.key(file.path, windowsPaths) !== file.key)) {
            notice = qsTr("文件列表有变化，请重新打开要查找的文档。")
            return false
        }
        const id = nextSerial(), needle = query
        activeRequest = {id, scope: scopeKey, query: needle, tabs}
        service.searchCollection(tabs.map(file => file.path), needle, id)
        return true
    }

    function openSummary() {
        if (!summaryAvailable || !summaryRequestId || !hits.length || summaryHost.item?.visible)
            return false
        summaryHost.active = true
        return !!summaryHost.item?.show(report)
    }

    function releaseSummary() {
        if (summaryHost.active && !summaryHost.item?.visible) summaryHost.active = false
    }

    function chooseCurrent() {
        const row = rows[selectedRow]
        if (!visible || searching || !canJump || summaryHost.item?.visible || !row?.hit || !report || report.query !== query ||
                files[row.index]?.key !== row.key) return false
        jump = {key: row.key, hit: row.hit, query: report.query, scope: scopeKey}
        close()
        return true
    }

    function selectResult(index) {
        const row = hits[index]
        if (!row) return false
        selectedRow = row.index
        return chooseCurrent()
    }

    onQueryChanged: clearReport()
    onScopeKeyChanged: clearReport(visible ? qsTr("打开的文档已变化，请重新查找。") : "")
    onOpened: searchField.forceActiveFocus()
    onClosed: {
        const target = jump
        clearReport(searching ? qsTr("已停止查找。") : "")
        if (target && target.scope === scopeKey && canJump)
            hitChosen(target.key, target.hit, target.query)
    }

    Connections {
        target: panel.service
        ignoreUnknownSignals: true
        function onSearchReady(result, error, requestId) {
            const request = panel.activeRequest
            if (!panel.visible || !request || request.id !== requestId ||
                    request.scope !== panel.scopeKey || request.query !== panel.query) return
            panel.activeRequest = null
            if (error) {
                // Render a safe category, not worker/internal paths.
                panel.notice = String(error).includes("超时") ?
                    qsTr("查找超时。请减少打开的文档后重试。") :
                    qsTr("查找未完成。可换个关键词或减少打开的文档后重试。")
                return
            }
            const checked = Collection.unpack(result, request.tabs, request.query)
            if (!checked) {
                panel.service.cancelCollectionSearch()
                panel.notice = qsTr("结果与当前查找不符。未跳转，请重试。")
                return
            }
            panel.report = Object.assign({requestId: request.id}, checked)
            panel.selectedRow = checked.rows.findIndex(row => !!row.hit)
            if (panel.selectedRow < 0 && checked.rows.length) panel.selectedRow = 0
            results.forceLayout()
            if (panel.selectedRow >= 0) results.positionViewAtIndex(panel.selectedRow, ListView.Contain)
            else results.positionViewAtBeginning()
        }
    }

    Loader {
        id: summaryHost
        active: false
        sourceComponent: ViewerCollectionSummary {
            controller: panel.controller
            service: panel.service
            currentRequestId: panel.summaryRequestId
            onClosed: {
                if (panel.visible && summarize.enabled) summarize.forceActiveFocus()
                Qt.callLater(panel.releaseSummary)
            }
        }
    }

    contentItem: ColumnLayout {
        spacing: 8
        Label {
            Layout.fillWidth: true
            text: qsTr("只检查当前会话的 %1 个文档，不扫描文件夹。每份只显示第一个可定位的匹配。").arg(panel.files.length)
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            color: Theme.secondary
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 6
            TextField {
                id: searchField
                objectName: "viewerCollectionQuery"
                Layout.fillWidth: true
                Layout.preferredHeight: 34
                maximumLength: Collection.maxQuery
                leftPadding: 10; rightPadding: 10
                selectByMouse: true
                placeholderText: qsTr("输入原文关键词 · 区分大小写")
                Accessible.name: qsTr("在已打开文档中查找")
                color: Theme.ink
                placeholderTextColor: Theme.muted
                selectionColor: Theme.primary
                selectedTextColor: "white"
                background: Rectangle {
                    color: Theme.canvas
                    border.color: searchField.activeFocus ? Theme.focusRim : Theme.border
                    radius: Theme.radius
                }
                onAccepted: if (!panel.searching) panel.startSearch()
                Keys.onDownPressed: if (panel.rows.length) results.forceActiveFocus()
            }
            GlowButton {
                objectName: "viewerCollectionStart"
                text: qsTr("查找")
                compact: true
                enabled: panel.canStart && !panel.searching
                onClicked: panel.startSearch()
            }
            GlowButton {
                objectName: "viewerCollectionCancel"
                text: qsTr("停止")
                compact: true
                visible: panel.searching
                onClicked: panel.cancelSearch(qsTr("已停止查找。"))
            }
        }
        Label {
            objectName: "viewerCollectionStatus"
            Layout.fillWidth: true
            visible: !!text
            text: panel.searching ? qsTr("正在读取已打开文档…") :
                panel.notice || (panel.report ?
                    qsTr("%1 份有匹配 · %2 份未在已查范围找到 · %3 份跳过")
                        .arg(panel.report.matchCount).arg(panel.report.missCount).arg(panel.report.skipCount) : "")
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            color: panel.notice ? Theme.warning : Theme.ink
            font.weight: Font.DemiBold
        }
        Rectangle {
            Layout.fillHeight: true
            Layout.fillWidth: true
            color: Theme.canvas
            border.color: Theme.border
            radius: Theme.radius
            ListView {
                id: results
                objectName: "viewerCollectionHits"
                anchors.fill: parent
                anchors.margins: 5
                clip: true
                spacing: 3
                model: panel.rows
                currentIndex: panel.selectedRow
                keyNavigationEnabled: false
                activeFocusOnTab: true
                Accessible.name: qsTr("文档查找报告")
                ScrollBar.vertical: ScrollBar {}
                Keys.onUpPressed: panel.selectedRow = Math.max(0, panel.selectedRow - 1)
                Keys.onDownPressed: panel.selectedRow = Math.min(count - 1, panel.selectedRow + 1)
                Keys.onReturnPressed: panel.chooseCurrent()
                Keys.onEnterPressed: panel.chooseCurrent()
                onCurrentIndexChanged: if (currentIndex >= 0 && currentIndex < count)
                    positionViewAtIndex(currentIndex, ListView.Contain)
                delegate: ItemDelegate {
                    id: row
                    objectName: "viewerCollectionRow"
                    required property var modelData
                    required property int index
                    width: Math.max(0, results.width - 9)
                    highlighted: index === panel.selectedRow
                    activeFocusOnTab: false
                    leftPadding: 8; rightPadding: 7
                    topPadding: 5; bottomPadding: 5
                    Accessible.name: (row.modelData.index + 1) + ". " + row.modelData.name
                    Accessible.description: row.modelData.status === "match" ? qsTr("有匹配，可以核对并跳转") :
                        row.modelData.status === "skipped" ? qsTr("未搜索此文档") : qsTr("已查范围内无匹配")
                    onClicked: {
                        panel.selectedRow = index
                        results.forceActiveFocus()
                    }
                    onDoubleClicked: panel.chooseCurrent()
                    background: Rectangle {
                        color: row.highlighted ? Theme.selection : row.hovered ? Theme.hover : "transparent"
                        radius: Theme.radius
                        border.width: row.highlighted && results.activeFocus ? 1 : 0
                        border.color: Theme.focusRim
                    }
                    contentItem: ColumnLayout {
                        spacing: 2
                        Label {
                            Layout.fillWidth: true
                            text: (row.modelData.index + 1) + ". " + row.modelData.name
                            textFormat: Text.PlainText
                            elide: Text.ElideMiddle
                            color: Theme.ink
                            font.weight: Font.DemiBold
                        }
                        Label {
                            Layout.fillWidth: true
                            text: (row.modelData.status === "match" ? qsTr("匹配") :
                                row.modelData.status === "miss" ? qsTr("已查范围未找到") : qsTr("跳过")) +
                                (row.modelData.scope === "preview" ? qsTr(" · 默认预览") :
                                 row.modelData.scope === "stream" ? qsTr(" · 原文扫描") : "") +
                                (row.modelData.limited ? qsTr(" · 查找范围受限") : "") +
                                (row.modelData.hit?.title ? " · " + row.modelData.hit.title : "")
                            textFormat: Text.PlainText
                            elide: Text.ElideRight
                            color: row.modelData.status === "skipped" ? Theme.warning :
                                   row.modelData.status === "match" ? Theme.emphasis : Theme.muted
                            font.pixelSize: 11
                        }
                        Label {
                            Layout.fillWidth: true
                            visible: !!text
                            text: row.modelData.hit?.snippet || row.modelData.message || ""
                            textFormat: Text.PlainText
                            wrapMode: Text.Wrap
                            maximumLineCount: 2
                            elide: Text.ElideRight
                            color: Theme.secondary
                        }
                    }
                }
            }
            Label {
                anchors.centerIn: parent
                width: Math.max(0, parent.width - 32)
                visible: !panel.rows.length && !panel.searching
                text: qsTr("输入关键词开始。PDF、十六进制、超限或无法读取的文档会明确标为跳过。")
                textFormat: Text.PlainText
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.Wrap
                color: Theme.muted
            }
        }
        Label {
            Layout.fillWidth: true
            visible: !!panel.report
            text: panel.report?.limited || panel.report?.skipCount ?
                qsTr("部分文件未查完或未查，不代表不存在匹配。跳转时会重新读取并核对位置。") :
                qsTr("预览查找不等于原文全文查找。跳转时会重新读取并核对位置。")
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            color: Theme.secondary
        }
    }
    footer: RowLayout {
        spacing: 6
        Item { Layout.fillWidth: true }
        GlowButton {
            id: summarize
            objectName: "viewerCollectionSummaryButton"
            text: qsTr("整理摘要…")
            compact: true
            visible: panel.summaryAvailable
            enabled: !!panel.summaryRequestId && panel.hits.length > 0
            Accessible.description: qsTr("仅选择本次匹配的文档，先预览再复制或另存")
            Layout.bottomMargin: 9
            onClicked: panel.openSummary()
        }
        GlowButton {
            objectName: "viewerCollectionClose"
            text: qsTr("关闭")
            compact: true
            quiet: true
            Layout.bottomMargin: 9
            onClicked: panel.close()
        }
        GlowButton {
            objectName: "viewerCollectionChoose"
            text: qsTr("核对并跳转")
            compact: true
            primary: true
            enabled: panel.canJump && !panel.searching && !!panel.rows[panel.selectedRow]?.hit
            Accessible.description: qsTr("重新读取对应的已打开文档，仅在位置仍能核对时跳转")
            Layout.rightMargin: 12; Layout.bottomMargin: 9
            onClicked: panel.chooseCurrent()
        }
    }
}
