pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "AllToolsState.js" as AllToolsState

SurfaceDialog {
    id: dialog
    helpProvider: dialog.controller
    helpId: "page.draft"
    required property var controller
    required property var workspaceInputs
    property bool temporaryBatch: false
    property string contextToken: ""
    property string reviewedContext: ""
    signal draftChosen(var tool, var paths, var values)

    property var review: ({})
    property string sourceId: ""
    property bool originals: true
    property bool deferred: false
    property bool acceptedRevisions: false
    readonly property bool recovery: review.fromFailure === true ||
        (!!sourceId && !review.toolId && controller.jobs?.some(job => job.taskId === sourceId && job.state === "失败") === true)
    readonly property string previousError: {
        if (!visible || !recovery) return ""
        const job = controller.jobs?.find(item => item.taskId === sourceId)
        return job ? String(job.message || job.errorCode || "").slice(0, 240).replace(/[\r\n]+/g, " ") : ""
    }
    readonly property bool revised: !deferred && !originals && rows.some(row => row.revisedInput === true)
    property var picked: []
    property string notice: ""
    readonly property var tool: review.toolId ? controller.tools.find(t => t.id === review.toolId) : null
    readonly property var rows: deferred ? [] : (originals ? review.originals : review.workspace) || []
    readonly property var selected: originals ? rows.filter(row => picked.includes(row.path)) : rows
    readonly property bool replacingBatch: temporaryBatch && (selected.length !== workspaceInputs.length ||
        selected.some((row, i) => row.path !== workspaceInputs[i]))
    readonly property bool stillAvailable: !!sourceId && controller.draftTaskIds.includes(sourceId)
    readonly property string problem: {
        if (!stillAvailable || !tool) return "这份任务记录已清除、已重试或不再可用，未更改工作区。"
        if (contextToken !== reviewedContext) return "工作区或临时批次已变化，未更改输入。请重新检查。"
        if (revised && !acceptedRevisions) return "同一路径已有更新版本。确认后才会带入当前文件。"
        if (!originals && !deferred && !review.workspaceValid) return "当前输入过多、路径过长或有重复项，请先在工作区调整。"
        if (originals && !selected.length) return "请勾选要带入的原件，也可切换到当前工作区。"
        if (selected.some(row => !!row.issue)) return "部分所选文件已变化或不可用。请重新核对输入。"
        if (tool.missing_engines?.length) return "缺少引擎：" + tool.missing_engines.join("、")
        if (!selected.length) return ""
        const result = AllToolsState.compatibility(tool, selected)
        return result.reason === "count" ? "所选数量不符合工具要求，请调整选择。" :
               AllToolsState.conflictMessage(result)
    }

    title: (recovery ? "调整后再试" : "再做一份") + (tool ? " · " + tool.label : "")
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape
    anchors.centerIn: Overlay.overlay
    width: Math.min(parent.width - 28, 660)
    height: Math.min(parent.height - 28, 510)

    function showTask(id) {
        reviewedContext = contextToken
        sourceId = id
        deferred = false
        acceptedRevisions = false
        review = controller.reviewTaskDraft(id, workspaceInputs)
        picked = (review.originals || []).map(row => row.path)
        originals = !workspaceInputs.length || JSON.stringify(workspaceInputs) === JSON.stringify(picked)
        notice = ""
        open()
    }

    function refresh() {
        reviewedContext = contextToken
        acceptedRevisions = false
        review = controller.reviewTaskDraft(sourceId, workspaceInputs)
        notice = ""
    }

    function selectSource(useOriginals, later) {
        originals = useOriginals
        deferred = later
        acceptedRevisions = false
        // A stale-content warning must not be cleared by changing tabs;
        // only a fresh explicit review can replace the old snapshots.
    }

    function pick(path, checked) {
        if (!originals || !rows.some(row => row.path === path)) return
        picked = checked ? Array.from(new Set(picked.concat([path]))) : picked.filter(value => value !== path)
    }

    function applyReviewed() {
        if (problem || notice || !visible) return false
        // Re-read by ID, never by row number. A stale preview must not silently
        // narrow the selection or replace the file list with another batch.
        const fresh = controller.reviewTaskDraft(sourceId, workspaceInputs)
        if (JSON.stringify(fresh) !== JSON.stringify(review)) {
            notice = fresh.toolId ? "文件或任务已变化，未更改工作区。请重新检查。"
                                 : "失败记录已清除或已再次处理，未更改工作区。请关闭预览并查看最新记录。"
            return false
        }
        const values = AllToolsState.restoreDraft({[tool.id]: fresh.params}, tool)
        if (Object.keys(fresh.params).some(key => values[key] !== fresh.params[key])) {
            notice = "工具参数已变化，无法安全带入。请重新选择工具。"
            return false
        }
        draftChosen(tool, selected.map(row => row.path), values)
        close()
        return true
    }

    onStillAvailableChanged: {
        if (visible && !stillAvailable) {
            review = ({})
            picked = []
            notice = ""
        }
    }

    onClosed: {
        review = ({})
        sourceId = ""
        picked = []
        notice = ""
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 8
        Label {
            Layout.fillWidth: true
            color: Theme.secondary
            text: dialog.recovery ? "这是新任务的草稿：保留原失败记录。可先换输入，也可带回工作区改参数。不会自动重试。"
                                  : "只取回本次启动内的参数，不自动执行。输出目录沿用当前设置。"
            wrapMode: Text.Wrap
        }
        Label {
            objectName: "draftFailureReason"
            visible: !!dialog.previousError
            Layout.fillWidth: true
            text: "上次失败：" + dialog.previousError
            textFormat: Text.PlainText; wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight
            color: Theme.warning
        }
        ListView {
            id: values
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(76, Math.max(22, count * 24))
            clip: true
            model: (dialog.tool?.params || []).filter(field => field.kind !== "internal")
            ScrollBar.vertical: ScrollBar {}
            delegate: RowLayout {
                required property var modelData
                width: values.width - 18
                height: 24
                Label {
                    Layout.fillWidth: true
                    text: modelData.label
                    textFormat: Text.PlainText; elide: Text.ElideRight
                    color: Theme.muted
                }
                Label {
                    Layout.maximumWidth: values.width / 2
                    readonly property string value: String(dialog.review.params?.[modelData.key] ?? "")
                    text: modelData.kind === "bool" ? (value === "true" ? "是" : "否") : (value || "（留空）")
                    textFormat: Text.PlainText; elide: Text.ElideMiddle
                    color: value !== String(modelData.default) ? Theme.emphasis : Theme.ink
                    ToolTip.visible: hover.hovered && truncated
                    ToolTip.text: text
                    HoverHandler { id: hover }
                }
            }
            Label { visible: !values.count; color: Theme.muted; text: "此工具无需额外参数" }
        }
        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.border }
        RowLayout {
            Layout.fillWidth: true
            GlowButton {
                objectName: "draftOriginals"
                text: "上次原件 (" + (dialog.review.originals?.length || 0) + ")"
                selected: dialog.originals; compact: true
                onClicked: dialog.selectSource(true, false)
            }
            GlowButton {
                objectName: "draftWorkspace"
                text: dialog.workspaceInputs.length ? "当前工作区 (" + dialog.workspaceInputs.length + ")" : "稍后添加文件"
                selected: !dialog.originals && !dialog.deferred; compact: true
                onClicked: dialog.selectSource(false, false)
            }
            GlowButton {
                objectName: "draftLater"
                visible: dialog.recovery && dialog.workspaceInputs.length > 0
                text: "稍后选文件"; compact: true; selected: dialog.deferred
                onClicked: dialog.selectSource(false, true)
            }
            Item { Layout.fillWidth: true }
            GlowButton {
                objectName: "draftToggleAll"
                visible: dialog.originals
                text: dialog.picked.length ? "取消全选" : "全选可用"
                quiet: true; compact: true
                onClicked: dialog.picked = dialog.picked.length ? [] : dialog.rows.filter(row => !row.issue).map(row => row.path)
            }
            GlowButton {
                objectName: "recheckTaskDraft"
                text: "重新检查"; quiet: true; compact: true
                onClicked: dialog.refresh()
            }
        }
        ListView {
            id: files
            Layout.fillWidth: true; Layout.fillHeight: true
            clip: true
            model: dialog.rows
            ScrollBar.vertical: ScrollBar {}
            delegate: RowLayout {
                id: row
                required property var modelData
                width: files.width - 18
                height: 44
                CheckBox {
                    visible: dialog.originals
                    checked: dialog.picked.includes(row.modelData.path)
                    enabled: !row.modelData.issue || checked
                    Accessible.name: row.modelData.path
                    onToggled: dialog.pick(row.modelData.path, checked)
                }
                ColumnLayout {
                    Layout.fillWidth: true; spacing: 0
                    Label {
                        Layout.fillWidth: true
                        text: row.modelData.name || row.modelData.path
                        textFormat: Text.PlainText; elide: Text.ElideMiddle
                    }
                    Label {
                        Layout.fillWidth: true
                        text: row.modelData.path
                        textFormat: Text.PlainText; elide: Text.ElideMiddle
                        color: Theme.muted; font.pixelSize: 11
                    }
                }
                Label {
                    visible: !!row.modelData.issue || !!row.modelData.revisedInput
                    text: row.modelData.issue || "当前版本"; color: Theme.warning
                }
            }
            Label {
                anchors.centerIn: parent
                visible: !files.count && !dialog.originals && (dialog.deferred || !dialog.workspaceInputs.length)
                text: "先取回参数，到工作区再添加文件。"
                color: Theme.muted
            }
        }
        CheckBox {
            objectName: "acceptRevisedInputs"
            Layout.fillWidth: true
            visible: dialog.revised
            checked: dialog.acceptedRevisions
            text: "使用当前工作区里已修改的文件，不当作原件"
            onToggled: dialog.acceptedRevisions = checked
        }
        Label {
            objectName: "draftHandoffNotice"
            Layout.fillWidth: true
            text: dialog.notice || dialog.problem || (dialog.replacingBatch
                  ? "带入将结束临时批次，不能通过该批次返回原队列。不删除磁盘文件。"
                  : dialog.temporaryBatch
                  ? "保留当前临时批次和返回原队列的入口，只取回此工具的参数。"
                  : dialog.deferred
                  ? "带入后会清空工作区输入，只取回参数；不删除磁盘文件。"
                  : dialog.originals && dialog.workspaceInputs.length
                  ? "将替换工作区的输入和此工具参数，不修改磁盘文件。"
                  : "将替换此工具的参数，可在工作区继续修改。")
            color: dialog.notice || dialog.problem ? Theme.warning : Theme.secondary
            wrapMode: Text.Wrap; textFormat: Text.PlainText
        }
    }

    footer: RowLayout {
        Label {
            Layout.leftMargin: 14; Layout.fillWidth: true
            text: "已选 " + dialog.selected.length + " 项 · 仅核对大小和修改时间，不比对正文"
            color: Theme.muted; font.pixelSize: 11; elide: Text.ElideRight
        }
        GlowButton { text: "取消"; quiet: true; onClicked: dialog.close() }
        GlowButton {
            Layout.margins: 8
            objectName: "applyTaskDraft"
            primary: true; text: "带入工作区"
            enabled: !dialog.problem && !dialog.notice
            onClicked: dialog.applyReviewed()
        }
    }
}
