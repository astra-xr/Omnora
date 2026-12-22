pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

SurfaceDialog {
    id: pane
    helpProvider: pane.controller
    helpId: "page.comparison"
    objectName: "taskComparison"
    required property var controller
    property string firstId: ""
    property string secondId: ""
    property bool documentPreviewAvailable: true
    property string selectedRelative: ""
    property string pairNotice: ""
    property var pendingDocumentPair: null
    property var suspendedDocumentPair: null
    property int comparisonRevision: 0
    readonly property var documentPairs: {
        if (!(visible || pendingDocumentPair || suspendedDocumentPair) || !sourceIdentity() ||
                typeof controller.taskDocumentPairs !== "function")
            return ({ available: false, pairs: [], total: 0, truncated: false })
        return controller.taskDocumentPairs(firstId, secondId)
    }
    readonly property var pairRows: documentPairs?.pairs || []
    readonly property var selectedPair: pairRows.find(row => row.relativeName === selectedRelative) || null
    readonly property bool canReadPair: documentPreviewAvailable && !!selectedPair
    signal documentsRequested(var paths, string oldId, string newId, string relative)

    onFirstIdChanged: invalidateDocumentPair()
    onSecondIdChanged: invalidateDocumentPair()
    onClosed: finishPairRequest()
    readonly property var eligible: controller.jobs.slice().reverse()
        .filter(job => !!job.taskId && ["完成", "部分成功", "失败", "已取消", "已中断"].includes(job.state))
        .map(job => ({
            id: job.taskId,
            text: job.title + " · " + job.state + " · " + job.taskId.slice(0, 8)
                + (job.completedMs ? " · " + Qt.formatDateTime(new Date(job.completedMs), "yyyy-MM-dd HH:mm") : "")
        }))
    readonly property var comparison: {
        if (!firstId || !secondId || firstId === secondId)
            return ({})
        if (!eligible.some(row => row.id === firstId) || !eligible.some(row => row.id === secondId))
            return ({error: "所选任务已不在历史记录中"})
        return controller.compareTaskResults(firstId, secondId)
    }
    title: "对比两批任务结果"
    modal: true
    anchors.centerIn: Overlay.overlay
    width: Math.min(parent.width - 32, 760)
    height: Math.min(parent.height - 32, 520)

    function showComparison(taskId) {
        invalidateDocumentPair()
        secondId = taskId
        const index = eligible.findIndex(row => row.id === taskId)
        firstId = index >= 0 && index + 1 < eligible.length ? eligible[index + 1].id : ""
        open()
    }

    function invalidateDocumentPair() {
        comparisonRevision++
        pendingDocumentPair = null
        suspendedDocumentPair = null
        selectedRelative = ""
        pairNotice = ""
    }

    function sourceIdentity() {
        if (!firstId || !secondId || firstId === secondId) return ""
        const sources = [null, null]
        for (const job of controller.jobs) {
            const side = job.taskId === firstId ? 0 : job.taskId === secondId ? 1 : -1
            if (side < 0) continue
            if (sources[side] || job.state !== "完成" || !job.directory) return ""
            sources[side] = [job.directory, job.completedMs || 0]
        }
        return sources.every(row => !!row) ? JSON.stringify(sources) : ""
    }

    function selectDocumentPair(relative) {
        if (!pairRows.some(row => row.relativeName === relative)) {
            selectedRelative = ""
            pairNotice = qsTr("请选择当前列表中的一对文档。")
            return false
        }
        selectedRelative = relative
        pairNotice = ""
        return true
    }

    function readSelectedPair() {
        if (!opened || pendingDocumentPair) return false
        if (!documentPreviewAvailable) {
            pairNotice = qsTr("请先返回或关闭已有的阅读会话。")
            return false
        }
        if (!selectedPair) {
            pairNotice = qsTr("请先选择要阅读的同名文档。")
            return false
        }
        const identity = sourceIdentity()
        if (!identity) return false
        pendingDocumentPair = {oldId: firstId, newId: secondId, relative: selectedRelative,
            revision: comparisonRevision, identity, beforeBytes: selectedPair.beforeBytes,
            afterBytes: selectedPair.afterBytes}
        close()
        return true
    }

    function samePairScope(scope) {
        return !!scope && scope.revision === comparisonRevision && scope.oldId === firstId &&
            scope.newId === secondId && scope.relative === selectedRelative &&
            scope.identity === sourceIdentity() && !!selectedPair &&
            scope.beforeBytes === selectedPair.beforeBytes && scope.afterBytes === selectedPair.afterBytes
    }

    function finishPairRequest() {
        const scope = pendingDocumentPair
        if (!samePairScope(scope)) {
            pendingDocumentPair = null
            return
        }
        const paths = documentPreviewAvailable
            ? Array.from(controller.readableTaskPair(scope.oldId, scope.newId, scope.relative) || []) : []
        const stillCurrent = samePairScope(scope)
        pendingDocumentPair = null
        if (!stillCurrent) return
        if (paths.length !== 2 || typeof paths[0] !== "string" || typeof paths[1] !== "string" ||
                !paths[0] || !paths[1] || paths[0] === paths[1] || !documentPreviewAvailable) {
            pairNotice = !documentPreviewAvailable ? qsTr("请先返回或关闭已有的阅读会话。") :
                qsTr("两份文件没有全部通过核对，可能已移动、改动或不再属于原任务。未打开任何文档。")
            open()
            return
        }
        suspendedDocumentPair = scope
        documentsRequested(paths, scope.oldId, scope.newId, scope.relative)
    }

    function releaseDocuments(oldId, newId, relative) {
        const scope = suspendedDocumentPair
        if (!scope || scope.oldId !== oldId || scope.newId !== newId || scope.relative !== relative) return false
        suspendedDocumentPair = null
        return true
    }

    function resumeDocuments(oldId, newId, relative) {
        const scope = suspendedDocumentPair
        if (opened || !scope || scope.oldId !== oldId || scope.newId !== newId || scope.relative !== relative)
            return false
        const current = samePairScope(scope)
        suspendedDocumentPair = null
        if (!current) return false
        open()
        return true
    }

    function rowText(row) {
        if (row.kind === "size")
            return "大小变化：" + row.beforeBytes + " B → " + row.afterBytes + " B"
        if (row.kind === "added") return "新增"
        if (row.kind === "removed") return "移除"
        return "类型变化（文件 / 文件夹）"
    }

    contentItem: ColumnLayout {
        Label {
            Layout.fillWidth: true
            text: "历史对比只看记录中的相对路径和文件大小，不读取文件内容。大小相同不代表内容相同。"
            wrapMode: Text.WordWrap
            color: Theme.muted
        }
        GridLayout {
            Layout.fillWidth: true
            columns: 2
            Label { text: "旧任务" }
            ComboBox {
                Layout.fillWidth: true
                Accessible.name: "旧任务"
                model: pane.eligible
                textRole: "text"
                valueRole: "id"
                currentIndex: pane.eligible.findIndex(row => row.id === pane.firstId)
                onActivated: pane.firstId = currentValue
            }
            Label { text: "新任务" }
            ComboBox {
                Layout.fillWidth: true
                Accessible.name: "新任务"
                model: pane.eligible
                textRole: "text"
                valueRole: "id"
                currentIndex: pane.eligible.findIndex(row => row.id === pane.secondId)
                onActivated: pane.secondId = currentValue
            }
        }
        Label {
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            textFormat: Text.PlainText
            text: {
                const result = pane.comparison
                if (result.error) return result.error
                if (!result.beforeState) return "请选择两条不同的已结束任务。"
                const states = result.beforeState + " → " + result.afterState
                if (!result.comparable) return states + " · 产物记录不完整，仅比较任务状态。"
                return states + "\n新增 " + result.added + " · 移除 " + result.removed + " · 大小变化 " + result.resized
                    + " · 类型变化 " + result.typeChanged + " · 大小未知 " + result.sizeUnknown
            }
        }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 4
            visible: !!pane.firstId && !!pane.secondId && pane.firstId !== pane.secondId
            Label {
                Layout.fillWidth: true
                objectName: "taskComparisonPairSummary"
                text: !pane.documentPairs.available
                    ? qsTr("当前记录不具备配对条件。两批均须完成、有有效结果，且记录未超限。")
                    : pane.documentPairs.truncated
                        ? qsTr("找到 %1 对同相对路径的文档，仅显示前 %2 对。").arg(pane.documentPairs.total).arg(pane.pairRows.length)
                        : pane.pairRows.length
                            ? qsTr("同相对路径文档 %1 对；选择后按旧、新顺序只读打开。").arg(pane.pairRows.length)
                            : qsTr("记录中没有找到可配对的同相对路径文档。")
                textFormat: Text.PlainText
                wrapMode: Text.WordWrap
                color: Theme.muted
            }
            RowLayout {
                Layout.fillWidth: true
                visible: pane.pairRows.length > 0
                ComboBox {
                    id: pairPicker
                    objectName: "taskComparisonPairPicker"
                    Layout.fillWidth: true
                    Layout.minimumWidth: 110
                    Accessible.name: qsTr("选择相同相对路径的两份文档")
                    model: pane.pairRows
                    textRole: "relativeName"
                    valueRole: "relativeName"
                    currentIndex: pane.pairRows.findIndex(row => row.relativeName === pane.selectedRelative)
                    displayText: pane.selectedRelative || qsTr("选择一对同名文档")
                    onActivated: pane.selectDocumentPair(currentValue)
                    contentItem: Label {
                        leftPadding: 9
                        rightPadding: pairPicker.indicator ? pairPicker.indicator.width + 8 : 8
                        text: pairPicker.displayText
                        textFormat: Text.PlainText
                        verticalAlignment: Text.AlignVCenter
                        elide: Text.ElideMiddle
                        color: Theme.ink
                    }
                    delegate: ItemDelegate {
                        id: pairEntry
                        required property var modelData
                        required property int index
                        width: pairPicker.width
                        text: modelData.relativeName
                        highlighted: pairPicker.highlightedIndex === index
                        contentItem: Label {
                            text: pairEntry.text
                            textFormat: Text.PlainText
                            elide: Text.ElideMiddle
                            color: Theme.ink
                        }
                    }
                }
                GlowButton {
                    objectName: "taskComparisonReadPair"
                    text: qsTr("阅读这对文档")
                    enabled: pane.canReadPair
                    Accessible.description: !pane.documentPreviewAvailable
                        ? qsTr("请先返回或关闭已有的阅读会话。")
                        : qsTr("先再次核对两份文件，然后按旧任务、新任务的顺序只读打开。")
                    ToolTip.visible: hovered
                    ToolTip.text: Accessible.description
                    onClicked: pane.readSelectedPair()
                }
            }
            Label {
                Layout.fillWidth: true
                visible: !!pane.selectedPair || !!pane.pairNotice
                objectName: "taskComparisonPairNote"
                text: pane.pairNotice || (pane.selectedPair
                    ? qsTr("历史大小：旧 %1 B · 新 %2 B。").arg(pane.selectedPair.beforeBytes).arg(pane.selectedPair.afterBytes)
                    : "")
                textFormat: Text.PlainText
                wrapMode: Text.WordWrap
                color: pane.pairNotice ? Theme.warning : Theme.muted
            }
        }
        ListView {
            id: rows
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 5
            model: pane.comparison.changes || []
            delegate: Column {
                id: item
                required property var modelData
                width: rows.width - 12
                spacing: 2
                Label {
                    width: parent.width
                    text: item.modelData.path
                    textFormat: Text.PlainText
                    elide: Text.ElideMiddle
                }
                Label {
                    text: pane.rowText(item.modelData)
                    color: Theme.muted
                }
            }
            ScrollBar.vertical: ScrollBar {}
        }
    }
    footer: RowLayout {
        GlowButton {
            objectName: "swapComparedTasks"
            text: "交换旧任务与新任务"
            enabled: !!pane.firstId && !!pane.secondId && pane.firstId !== pane.secondId
            onClicked: {
                const previous = pane.firstId
                pane.firstId = pane.secondId
                pane.secondId = previous
            }
        }
        Item { Layout.fillWidth: true }
        GlowButton { text: "关闭"; onClicked: pane.close() }
    }
}
