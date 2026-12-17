pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "ViewerCompare.js" as Compare
import "ViewerSession.js" as Session

SurfaceDialog {
    id: compare
    objectName: "viewerTextCompare"
    required property var service
    required property var files
    required property bool windowsPaths
    required property var nextRequestId
    property int oldIndex: -1
    property int newIndex: -1
    property var activeRequest: null
    property var report: null
    property string notice: ""
    property bool failed: false
    property bool onlyChanges: false
    property int activeVisibleHunk: 0
    property int navigationRevision: 0
    readonly property bool waiting: activeRequest !== null
    readonly property string scopeKey: JSON.stringify(files.map(tab => [tab.key, tab.path]))
    readonly property var candidates: Compare.candidates(service, files, windowsPaths)
    readonly property var rows: report?.rows || []
    readonly property var projection: Compare.project(rows, onlyChanges)
    readonly property var visibleRows: projection.rows
    readonly property var visibleHunks: projection.hunks.map(hunk => hunk.number)
    readonly property int activeHunkIndex: visibleHunks.indexOf(activeVisibleHunk)
    readonly property int activeAnchorIndex: projection.hunks[activeHunkIndex]?.index ?? -1
    readonly property bool canFilter: !!report && projection.changes > 0 && (projection.context > 0 || projection.gaps > 0)
    readonly property bool canPrevHunk: !!report && activeHunkIndex > 0
    readonly property bool canNextHunk: !!report && activeHunkIndex >= 0 && activeHunkIndex + 1 < visibleHunks.length
    readonly property bool bothChosen: oldIndex >= 0 && newIndex >= 0 && oldIndex !== newIndex
    readonly property bool canStart: visible && !waiting && bothChosen &&
        candidates.some(tab => tab.index === oldIndex) && candidates.some(tab => tab.index === newIndex)

    title: qsTr("对比已打开文本")
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(1010, Math.max(0, (parent?.width || 0) - 38))
    height: Math.min(710, Math.max(0, (parent?.height || 0) - 38))
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape
    padding: 13
    spacing: 7

    function show() {
        if (visible || candidates.length < 2 || !Compare.available(service)) return false
        clearComparison()
        oldIndex = newIndex = -1
        open()
        return true
    }

    function clearComparison(message = "", error = false) {
        const running = waiting
        activeRequest = null
        ++navigationRevision
        onlyChanges = false
        activeVisibleHunk = 0
        report = null
        notice = message
        failed = error
        if (running) service.cancelTextCompare()
    }

    function resetSession() {
        clearComparison()
        oldIndex = newIndex = -1
        close()
    }

    function setSide(oldSide, slot) {
        if (!visible || (slot !== -1 && !candidates.some(tab => tab.index === slot))) return false
        if ((oldSide ? oldIndex : newIndex) === slot) return true
        clearComparison()
        if (oldSide) oldIndex = slot
        else newIndex = slot
        return true
    }

    function selectPair(oldSlot, newSlot) {
        if (!visible || oldSlot === newSlot ||
                !candidates.some(tab => tab.index === oldSlot) || !candidates.some(tab => tab.index === newSlot))
            return false
        if (oldSlot === oldIndex && newSlot === newIndex) return true
        clearComparison()
        oldIndex = oldSlot
        newIndex = newSlot
        return true
    }

    function swapSides() {
        if (!visible || !bothChosen) return false
        const previous = oldIndex
        if (!selectPair(newIndex, previous)) return false
        notice = qsTr("已交换旧版和新版。再次对比会按新顺序读取。")
        return true
    }

    function startComparison() {
        if (!canStart) return false
        const left = files[oldIndex], right = files[newIndex]
        if (!left || !right || left.key === right.key ||
                Session.key(left.path, windowsPaths) !== left.key || Session.key(right.path, windowsPaths) !== right.key ||
                !service.textCompareEligible(left.path) || !service.textCompareEligible(right.path))
            return false
        clearComparison()
        const id = nextRequestId()
        activeRequest = {id, scope:scopeKey, oldIndex, newIndex}
        service.compareText(left.path, right.path, id)
        return true
    }

    function cancelComparison() {
        if (!waiting) return false
        clearComparison(qsTr("已停止对比，没有改动文件。"))
        return true
    }

    function installReport(checked) {
        ++navigationRevision
        onlyChanges = false
        report = checked
        activeVisibleHunk = visibleHunks[0] ?? 0
        diffList.forceLayout()
        diffList.positionViewAtBeginning()
    }

    function revealHunk(number) {
        if (!visible || !report || !visibleHunks.includes(number)) return false
        activeVisibleHunk = number
        const localRevision = ++navigationRevision
        Qt.callLater(() => {
            // A late scroll from a prior result or toggle cannot move the new view.
            if (!visible || !report || navigationRevision !== localRevision || activeAnchorIndex < 0) return
            diffList.forceLayout()
            diffList.positionViewAtIndex(activeAnchorIndex, ListView.Beginning)
        })
        return true
    }

    function setOnlyChanges(enabled) {
        if (!visible || !report || !canFilter || typeof enabled !== "boolean") return false
        if (enabled === onlyChanges) return true
        onlyChanges = enabled
        revealHunk(activeVisibleHunk)
        return true
    }

    function stepHunk(step) {
        if ((step === -1 && canPrevHunk) || (step === 1 && canNextHunk))
            return revealHunk(visibleHunks[activeHunkIndex + step])
        return false
    }

    function hunkStatus() {
        if (!report) return ""
        if (!visibleHunks.length)
            return report.totalHunks ? qsTr("本次预览无可定位改动 · 全文 %1 组").arg(report.totalHunks) :
                                      qsTr("无可定位改动组")
        const position = qsTr("定位 %1 / %2 组").arg(activeHunkIndex + 1).arg(visibleHunks.length)
        return visibleHunks.length < report.totalHunks ?
            position + qsTr(" · 全文 %1 组").arg(report.totalHunks) : position
    }

    function displayStatus() {
        if (!report) return ""
        const fragments = [qsTr("显示 %1 / %2 条改动行")
            .arg(projection.changes).arg(report.added + report.removed)]
        if (projection.context)
            fragments.push((onlyChanges ? qsTr("已隐藏 %1 行相同上下文") :
                                         qsTr("另显示 %1 行相同上下文")).arg(projection.context))
        if (onlyChanges && projection.gaps)
            fragments.push(qsTr("已隐藏 %1 条间隔提示").arg(projection.gaps))
        if (report.omittedRows)
            fragments.push(qsTr("预览上限另省略 %1 条行记录").arg(report.omittedRows))
        if (projection.clipped)
            fragments.push(qsTr("%1 个可见长行仅显示前段").arg(projection.clipped))
        if (projection.hiddenClipped)
            fragments.push(qsTr("隐藏的上下文中有 %1 个截断长行").arg(projection.hiddenClipped))
        return fragments.join(" · ")
    }

    function slotLabel(tab) {
        return qsTr("%1. %2").arg(tab.index + 1).arg(tab.name || qsTr("未命名文本"))
    }

    function newlineStatus(side) {
        if (!side) return ""
        const eols = side.newlineCounts
        const endings = []
        if (eols.lf) endings.push("LF " + eols.lf)
        if (eols.crlf) endings.push("CRLF " + eols.crlf)
        if (eols.cr) endings.push("CR " + eols.cr)
        return qsTr("%1 · %2 行 · %3 · %4")
            .arg(side.encodingLabel).arg(side.lineCount)
            .arg(endings.join(" / ") || qsTr("无换行符"))
            .arg(side.finalNewline ? qsTr("有末尾换行") : qsTr("无末尾换行"))
    }

    function safeFailure(error) {
        const message = String(error || "")
        if (message.length <= 200 && !/[/\\\x00-\x1f\x7f-\x9f\u2028-\u202e\u2066-\u2069]/.test(message) &&
                /^(左侧文件|右侧文件|旧版文件|新版文件|文件在比较期间|文字比较超时|比较超时|对比超时|比较数据不完整|请选择两份不同)/.test(message))
            return message.replace(/^左侧文件/, qsTr("旧版文件")).replace(/^右侧文件/, qsTr("新版文件"))
        return qsTr("未能比较这两份文本。请核对格式、编码和大小后重试。")
    }

    onScopeKeyChanged: {
        if (!visible) return
        clearComparison(qsTr("打开的文档已变更。请重新选择旧版和新版。"))
        oldIndex = newIndex = -1
    }
    onOpened: oldPicker.focusChoice()
    onClosed: {
        clearComparison()
        oldIndex = newIndex = -1
    }

    Connections {
        target: compare.service
        ignoreUnknownSignals: true
        function onCompareReady(result, error, requestId) {
            const request = compare.activeRequest
            if (!compare.visible || !request || request.id !== requestId ||
                    request.scope !== compare.scopeKey || request.oldIndex !== compare.oldIndex ||
                    request.newIndex !== compare.newIndex) return
            compare.activeRequest = null
            if (error) {
                compare.failed = true
                compare.notice = compare.safeFailure(error)
                return
            }
            const checked = Compare.unpack(result)
            if (!checked) {
                compare.failed = true
                compare.notice = qsTr("对比结果不完整或与当前请求不符。请重新对比。")
                return
            }
            compare.installReport(checked)
        }
    }

    contentItem: ColumnLayout {
        spacing: 7
        Label {
            Layout.fillWidth: true
            text: compare.report ?
                qsTr("这是本次读取的快照。文件有变化时请再对比，不会修改源文件。") :
                qsTr("从当前标签选两份文本。按原文逐行比较，不解释网页、Markdown 或表格，不修改文件。")
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            color: Theme.secondary
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            SidePicker {
                id: oldPicker
                Layout.fillWidth: true
                Layout.preferredWidth: 1
                oldSide: true
                side: compare.report?.left || null
            }
            SidePicker {
                Layout.fillWidth: true
                Layout.preferredWidth: 1
                oldSide: false
                side: compare.report?.right || null
            }
        }
        Label {
            objectName: "viewerTextCompareStatus"
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            textFormat: Text.PlainText
            color: compare.failed ? Theme.warning : Theme.ink
            font.weight: Font.DemiBold
            visible: !!text
            text: {
                if (compare.waiting) return qsTr("正在读取并比较这两份文本…")
                if (compare.notice) return compare.notice
                if (compare.oldIndex >= 0 && compare.oldIndex === compare.newIndex)
                    return qsTr("请选择两个不同的文档。")
                const report = compare.report
                if (!report) return ""
                if (report.added || report.removed)
                    return qsTr("新增 %1 行 · 删除 %2 行 · %3 组改动")
                        .arg(report.added).arg(report.removed).arg(report.totalHunks)
                if (report.sameDecodedText) return qsTr("解码后的文本一致；不比较文件字节。")
                if (!report.sameNormalizedText) return qsTr("逐行文字相同，但文件末尾换行不同。")
                return qsTr("逐行文字相同，但原文件的换行符不同。")
            }
        }
        ColumnLayout {
            Layout.fillWidth: true
            visible: !!compare.report && (compare.report.added + compare.report.removed > 0 ||
                                          compare.report.totalHunks > 0 || compare.report.omittedRows > 0)
            spacing: 4
            RowLayout {
                Layout.fillWidth: true
                spacing: 5
                GlowButton {
                    objectName: "viewerTextCompareChangesOnly"
                    text: compare.onlyChanges ? qsTr("✓ 只看改动") : qsTr("只看改动")
                    compact: true
                    quiet: !compare.onlyChanges
                    checkable: true
                    checked: compare.onlyChanges
                    selected: compare.onlyChanges
                    enabled: compare.canFilter
                    Layout.minimumWidth: 82
                    Accessible.name: qsTr("只看改动")
                    Accessible.description: qsTr("隐藏相同上下文及间隔提示，不改变比较结果")
                    onClicked: compare.setOnlyChanges(!compare.onlyChanges)
                }
                Item { Layout.fillWidth: true }
                GlowButton {
                    objectName: "viewerTextComparePrevHunk"
                    text: qsTr("上一组")
                    compact: true
                    quiet: true
                    enabled: compare.canPrevHunk
                    Accessible.description: qsTr("定位上一组已显示的改动；列表内也可按 Alt 加上方向键")
                    onClicked: compare.stepHunk(-1)
                }
                GlowButton {
                    objectName: "viewerTextCompareNextHunk"
                    text: qsTr("下一组")
                    compact: true
                    quiet: true
                    enabled: compare.canNextHunk
                    Accessible.description: qsTr("定位下一组已显示的改动；列表内也可按 Alt 加下方向键")
                    onClicked: compare.stepHunk(1)
                }
                Label {
                    objectName: "viewerTextCompareHunkStatus"
                    text: compare.hunkStatus()
                    textFormat: Text.PlainText
                    wrapMode: Text.Wrap
                    color: Theme.ink
                }
            }
            Label {
                objectName: "viewerTextCompareDisplayStatus"
                Layout.fillWidth: true
                text: compare.displayStatus()
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                color: Theme.secondary
                font.pixelSize: 12
            }
        }
        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 80
            color: Theme.canvas
            border.color: Theme.border
            radius: Theme.radius
            clip: true

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 5
                spacing: 2
                RowLayout {
                    Layout.fillWidth: true
                    Layout.rightMargin: 8
                    spacing: 5
                    Label {
                        Layout.preferredWidth: 37
                        horizontalAlignment: Text.AlignRight
                        text: qsTr("旧行")
                        textFormat: Text.PlainText
                        color: Theme.muted
                    }
                    Label {
                        Layout.preferredWidth: 37
                        horizontalAlignment: Text.AlignRight
                        text: qsTr("新行")
                        textFormat: Text.PlainText
                        color: Theme.muted
                    }
                    Label {
                        Layout.fillWidth: true
                        leftPadding: 23
                        text: qsTr("原文差异")
                        textFormat: Text.PlainText
                        color: Theme.muted
                    }
                }
                Rectangle { color: Theme.border; Layout.fillWidth: true; Layout.preferredHeight: 1 }
                ListView {
                    id: diffList
                    objectName: "viewerTextCompareRows"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    spacing: 2
                    model: compare.visibleRows
                    reuseItems: true
                    activeFocusOnTab: true
                    Accessible.name: qsTr("逐行文本差异")
                    Accessible.description: qsTr("列表获得焦点时，按 Alt 加上或下方向键定位相邻改动组")
                    Keys.onPressed: event => {
                        if (event.modifiers === Qt.AltModifier && (event.key === Qt.Key_Up || event.key === Qt.Key_Down)) {
                            compare.stepHunk(event.key === Qt.Key_Up ? -1 : 1)
                            event.accepted = true
                        }
                    }
                    ScrollBar.vertical: ScrollBar {}
                    delegate: Rectangle {
                        id: row
                        required property var modelData
                        required property int index
                        objectName: "viewerTextCompareRow"
                        width: Math.max(0, diffList.width - 8)
                        height: row.modelData.kind === "gap" ? gapMessage.implicitHeight + 5 : values.implicitHeight + 6
                        readonly property color tone: modelData.kind === "delete" ? Theme.error :
                            modelData.kind === "insert" ? Theme.success : Theme.muted
                        color: modelData.kind === "delete" || modelData.kind === "insert" ?
                            Qt.rgba(tone.r, tone.g, tone.b, Theme.dark ? 0.13 : 0.10) : "transparent"
                        radius: 4
                        border.width: index === compare.activeAnchorIndex ? 1 : 0
                        border.color: Theme.focusRim

                        Label {
                            id: gapMessage
                            anchors.verticalCenter: parent.verticalCenter
                            width: parent.width
                            visible: row.modelData.kind === "gap"
                            text: qsTr("… 省略旧版 %1 行、新版 %2 行的上下文 …")
                                .arg(row.modelData.skippedOld).arg(row.modelData.skippedNew)
                            textFormat: Text.PlainText
                            wrapMode: Text.Wrap
                            horizontalAlignment: Text.AlignHCenter
                            color: Theme.muted
                        }
                        RowLayout {
                            id: values
                            anchors.fill: parent
                            anchors.topMargin: 3
                            anchors.bottomMargin: 3
                            spacing: 5
                            visible: row.modelData.kind !== "gap"
                            Label {
                                Layout.preferredWidth: 37
                                Layout.alignment: Qt.AlignTop
                                horizontalAlignment: Text.AlignRight
                                text: row.modelData.oldLine || ""
                                textFormat: Text.PlainText
                                color: Theme.muted
                            }
                            Label {
                                Layout.preferredWidth: 37
                                Layout.alignment: Qt.AlignTop
                                horizontalAlignment: Text.AlignRight
                                text: row.modelData.newLine || ""
                                textFormat: Text.PlainText
                                color: Theme.muted
                            }
                            Label {
                                Layout.preferredWidth: 16
                                Layout.alignment: Qt.AlignTop
                                horizontalAlignment: Text.AlignHCenter
                                text: row.modelData.kind === "delete" ? "−" :
                                      row.modelData.kind === "insert" ? "+" : ""
                                textFormat: Text.PlainText
                                Accessible.name: row.modelData.kind === "delete" ? qsTr("删除") :
                                                 row.modelData.kind === "insert" ? qsTr("新增") : ""
                                color: row.tone
                                font.weight: Font.DemiBold
                            }
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 1
                                Label {
                                    objectName: "viewerTextCompareLine"
                                    Layout.fillWidth: true
                                    text: Compare.literal(row.modelData.text)
                                    textFormat: Text.PlainText
                                    wrapMode: Text.WrapAnywhere
                                    font.family: "monospace"
                                    color: Theme.ink
                                }
                                Label {
                                    Layout.fillWidth: true
                                    visible: row.modelData.clipped
                                    text: qsTr("此行只显示前段")
                                    textFormat: Text.PlainText
                                    color: Theme.muted
                                    font.pixelSize: 11
                                }
                            }
                        }
                    }
                }
            }
            Label {
                anchors.centerIn: parent
                width: Math.max(0, parent.width - 28)
                visible: !compare.visibleRows.length && !compare.waiting
                text: compare.report ? ((compare.report.added || compare.report.removed) ?
                    qsTr("本次预览没有可定位的改动行。全文增删以统计为准。") :
                    qsTr("没有新增或删除的文本行。")) :
                    qsTr("仅比较已识别的文本原文。PDF、办公文档和未知格式不会列在选项中。\n每份文件上限 512 KiB、4000 行。")
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                horizontalAlignment: Text.AlignHCenter
                color: Theme.muted
            }
        }
    }

    footer: RowLayout {
        spacing: 6
        Item { Layout.fillWidth: true }
        GlowButton {
            objectName: "viewerTextCompareClose"
            text: qsTr("返回查看")
            compact: true
            quiet: true
            Layout.bottomMargin: 9
            onClicked: compare.close()
        }
        GlowButton {
            objectName: "viewerTextCompareSwap"
            text: qsTr("交换顺序")
            compact: true
            enabled: compare.bothChosen
            Layout.bottomMargin: 9
            onClicked: compare.swapSides()
        }
        GlowButton {
            objectName: "viewerTextCompareCancel"
            text: qsTr("停止")
            compact: true
            visible: compare.waiting
            Layout.bottomMargin: 9
            onClicked: compare.cancelComparison()
        }
        GlowButton {
            objectName: "viewerTextCompareStart"
            text: qsTr("开始对比")
            compact: true
            primary: true
            enabled: compare.canStart
            Layout.rightMargin: 12; Layout.bottomMargin: 9
            onClicked: compare.startComparison()
        }
    }

    component SidePicker: ColumnLayout {
        id: sidePicker
        required property bool oldSide
        property var side: null
        spacing: 3
        function focusChoice() { sideChoice.forceActiveFocus() }
        Label {
            text: sidePicker.oldSide ? qsTr("旧版（−）") : qsTr("新版（+）")
            textFormat: Text.PlainText
            color: Theme.ink
            font.weight: Font.DemiBold
        }
        ViewerChoice {
            id: sideChoice
            objectName: sidePicker.oldSide ? "viewerTextCompareOld" : "viewerTextCompareNew"
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            model: [sidePicker.oldSide ? qsTr("选择旧版…") : qsTr("选择新版…")]
                .concat(compare.candidates.map(compare.slotLabel))
            currentIndex: 1 + compare.candidates.findIndex(tab =>
                tab.index === (sidePicker.oldSide ? compare.oldIndex : compare.newIndex))
            Accessible.name: sidePicker.oldSide ? qsTr("选择旧版文本") : qsTr("选择新版文本")
            onActivated: index => compare.setSide(sidePicker.oldSide, compare.candidates[index - 1]?.index ?? -1)
        }
        Label {
            Layout.fillWidth: true
            visible: !!text
            text: compare.newlineStatus(sidePicker.side)
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            color: Theme.secondary
            font.pixelSize: 11
        }
    }
}
