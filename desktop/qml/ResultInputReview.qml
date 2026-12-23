pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "WorkspaceIntakeBatch.js" as Inputs

// Transient choice shared by both result surfaces. The controller has already
// admitted the initial selection in recorded output order. Recheck the
// complete selection at the actual click, not just when opening this dialog.
SurfaceDialog {
    id: review
    objectName: "resultInputReview"
    required property var controller
    required property var workspaceInputs
    required property string projectKey
    required property string revision
    required property bool temporaryBatch
    required property int selectionRevision
    required property var visibleSelection

    signal transferred(string mode, var paths, bool fromResults, string nextTool)
    signal projectAbandoned(bool fromResults)

    property var proposal: null
    property string failure: ""
    readonly property var sourceJob: proposal ? controller.jobs[proposal.index] : null
    readonly property bool stale: !proposal || proposal.project !== projectKey ||
        proposal.revision !== revision || proposal.batch !== temporaryBatch ||
        !sourceJob || (sourceJob.taskId || "") !== proposal.task || sourceJob.directory !== proposal.directory ||
        (!proposal.task && legacyIdentity(sourceJob) !== proposal.legacy) ||
        sourceJob.state !== proposal.state ||
        (proposal.fromResults ? (selectionRevision !== proposal.selectionRevision ||
            !Inputs.equal(proposal.paths, visibleSelection)) :
            sourceJob.outputs?.length !== proposal.paths.length)
    readonly property bool actionable: visible && !stale && !failure

    title: qsTr("把任务结果带到文件工作台")
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(616, Math.max(0, (parent?.width || 0) - 28))
    height: Math.min(408, Math.max(0, (parent?.height || 0) - 28))
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape

    // Older history can lack a task id. An output directory is usable as a
    // fallback only if unique in this project, and the full recorded output
    // snapshot is still identical. A modern id never falls back to this path.
    function legacyIdentity(job) {
        if (!job?.directory || !job.outputs?.length || job.taskId) return ""
        let matches = 0
        for (const row of controller.jobs)
            if (row.directory === job.directory && ++matches > 1) return ""
        if (matches !== 1) return ""
        const snapshot = []
        for (const row of job.outputs) {
            if (typeof row?.path !== "string" || !row.path) return ""
            snapshot.push([row.path, row.bytes ?? null, row.modifiedMs ?? null, row.folder ?? null])
        }
        return JSON.stringify([job.toolId || "", snapshot])
    }

    function offer(index, checked, fromResults, nextTool = "") {
        if (visible || proposal || !checked?.length) return false
        checked = Array.from(checked) // QVariantList at a native/QML boundary need not be a JS Array.
        const job = controller.jobs[index]
        const legacy = job?.taskId ? "" : legacyIdentity(job)
        if (!job?.directory || (!job.taskId && !legacy) || (fromResults
                ? (selectionRevision < 0 || !Inputs.equal(checked, visibleSelection))
                : checked.length !== job.outputs?.length)) return false
        if (!workspaceInputs.length && !temporaryBatch) {
            transferred("replace", checked, fromResults, nextTool)
            return true
        }
        const current = Array.from(workspaceInputs)
        failure = ""
        proposal = { index, nextTool, task: job.taskId || "", legacy, directory: job.directory, state: job.state,
            project: projectKey, revision: review.revision, batch: temporaryBatch,
            selectionRevision: review.selectionRevision,
            fromResults, paths: checked.slice(), originalCount: current.length,
            additions: Inputs.novelPaths(current, checked) }
        open()
        return true
    }

    function applyChoice(mode) {
        if (!actionable || (mode !== "append" && mode !== "replace")) return false
        const p = proposal
        const fresh = Array.from(controller.useResults(p.index, p.paths))
        if (!Inputs.equal(fresh, p.paths)) {
            failure = qsTr("所选结果已变化或不可用，未带入任何一项。请取消后重新检查任务结果。")
            return false
        }
        const paths = mode === "append" ? Array.from(workspaceInputs).concat(p.additions) : fresh
        proposal = null // A second click cannot commit the same review.
        close()
        transferred(mode, paths, p.fromResults, p.nextTool)
        return true
    }

    function resultLabel(path) {
        // Display record-relative paths, not the absolute output root. Preserve
        // literal backslashes in POSIX filenames.
        const display = s => Qt.platform.os === "windows" ? String(s).replace(/\\/g, "/") : String(s)
        const base = display(proposal?.directory || "").replace(/\/+$/, "") + "/"
        const file = display(path)
        return file.startsWith(base) ? file.slice(base.length) : file.slice(file.lastIndexOf("/") + 1)
    }

    onOpened: cancelButton.forceActiveFocus()
    onClosed: { proposal = null; failure = "" }
    onProjectKeyChanged: {
        if (!proposal || proposal.project === projectKey) return
        const fromResults = proposal.fromResults
        close()
        projectAbandoned(fromResults)
    }

    contentItem: ColumnLayout {
        spacing: 8
        Label {
            Layout.fillWidth: true
            text: qsTr("当前输入 %1 项 · 所选结果 %2 项 · 可追加 %3 项")
                .arg(review.proposal?.originalCount || 0).arg(review.proposal?.paths.length || 0)
                .arg(review.proposal?.additions.length || 0)
            wrapMode: Text.Wrap
            color: Theme.ink
            font.weight: Font.DemiBold
        }
        Label {
            Layout.fillWidth: true
            text: qsTr("追加保留现有顺序，同一路径只追加一次。替换只保留所选结果，不会删除磁盘文件或运行工具。")
            color: Theme.secondary; wrapMode: Text.Wrap
        }
        Label {
            Layout.fillWidth: true
            visible: !!review.proposal?.batch
            text: qsTr("当前是临时批次。追加后仍可返回原队列；替换会结束批次并释放原队列记录。")
            color: Theme.warning; wrapMode: Text.Wrap
        }
        ListView {
            Layout.fillWidth: true; Layout.fillHeight: true
            model: review.proposal?.paths || []
            clip: true; reuseItems: true
            Accessible.name: qsTr("将要带入的任务结果，按产物顺序")
            ScrollBar.vertical: ScrollBar {}
            delegate: Label {
                required property int index
                required property var modelData
                width: ListView.view.width - 12; height: Math.max(25, implicitHeight + 4)
                text: (index + 1) + ". " + review.resultLabel(modelData)
                textFormat: Text.PlainText; elide: Text.ElideMiddle
                verticalAlignment: Text.AlignVCenter; color: Theme.ink
            }
        }
        Label {
            Layout.fillWidth: true
            text: review.failure || (review.stale ? qsTr("工作区或来源任务已有变化。请取消并重新核对，当前输入未修改。") : "")
            visible: !!text; wrapMode: Text.Wrap; color: Theme.warning
        }
    }
    footer: RowLayout {
        spacing: 6
        Item { Layout.fillWidth: true }
        GlowButton {
            id: cancelButton
            objectName: "cancelResultInputs"
            text: qsTr("取消"); quiet: true
            Layout.bottomMargin: 10
            onClicked: review.close()
        }
        GlowButton {
            objectName: "replaceWithResultInputs"
            text: qsTr("替换现有输入")
            Accessible.description: qsTr("保留所选结果，不保留原工作区清单。不会删除文件。")
            enabled: review.actionable
            Layout.bottomMargin: 10
            onClicked: review.applyChoice("replace")
        }
        GlowButton {
            objectName: "appendResultInputs"
            text: review.proposal?.additions.length ? qsTr("追加 %1 项").arg(review.proposal.additions.length) : qsTr("保留现有输入")
            Accessible.description: qsTr("保持原有输入和顺序，再追加尚未列入的结果。")
            enabled: review.actionable; primary: true
            Layout.rightMargin: 12; Layout.bottomMargin: 10
            onClicked: review.applyChoice("append")
        }
    }
}
