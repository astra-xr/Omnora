import QtQuick
import QtQuick.Controls
import QtTest
import "../../desktop/qml" as C

// Only the controller is a fixture here; the list delegates, popup, filters and
// buttons are the production ones. --verify-runtime also drives the actual worker.
Item {
    width: 720; height: 540
    QtObject {
        id: backend
        signal taskEventsChanged(string id)
        property var jobs: []
        property var tools: []
        property var called: []
        property var events: []
        property int saves: 0
        property int copies: 0
        property bool failCopy: false
        function taskEvents(id) { return events }
        function flowNodes(id) { return [] }
        function retry(index) { called = ["retry", index] }
        function pauseQueued(index, value) { called = ["pause", index, value] }
        function cancel(index) { called = ["cancel", index] }
        function taskDiagnostic(id) { return jobs.find(task => task.taskId === id)?.state || "" }
        function taskDiagnosticBatch(ids) {
            const phases = ids.map(id => taskDiagnostic(id))
            return phases.length && phases.every(Boolean) ? JSON.stringify(phases) : ""
        }
        property int fullLogReads: 0
        property bool missingScope: false
        function taskLogPreview(id, limit, problems, brief, format) {
            called = [id, limit, problems, brief, format]
            if (missingScope || !jobs.some(t => t.taskId === id && ["失败", "已中断"].includes(t.state))) return {}
            const text = format === "txt" ? "仅本次所选任务 · 排查建议" :
                         JSON.stringify({report:"single_task_log", summary_only:brief, history_available:true,
                                         summary:{events:1, tasks:1, failed:1, interrupted:0}})
            return {text: text, revision: called.join(":")}
        }
        function exportTaskLog(id, selected, url, limit, problems, brief, format) {
            const result = taskLogPreview(id, limit, problems, brief, format)
            if (selected.text !== result.text || selected.revision !== result.revision) return "范围已变化"
            if (!url.toString().endsWith("." + format)) return "格式不一致"
            saves++
            return ""
        }
        function copyTaskLogSummary(id, selected, limit, problems) {
            const result = taskLogPreview(id, limit, problems, true, "txt")
            if (selected.text !== result.text || selected.revision !== result.revision) return "范围已变化"
            if (failCopy) return "无法确认剪贴板写入"
            copies++
            return ""
        }
        function applicationLogPreview(limit, problems, brief, format) {
            fullLogReads++
            called = [limit, problems, brief]
            if (format === "txt") return brief ? "纯文本 · " + limit + (problems ? " · 仅异常" : " · 全部") : ""
            return JSON.stringify({event_limit: limit, problems: problems, summary_only: brief,
                                  history_available: true, events_truncated: true,
                                  summary: {events: 3, tasks: 2, failed: 1, interrupted: 1}})
        }
        function exportApplicationLog(preview, url, limit, problems, brief, format) {
            if (preview !== applicationLogPreview(limit, problems, brief, format)) return "范围已变化"
            if (!url.toString().endsWith("." + format)) return "格式不一致"
            saves++
            return ""
        }
        function copyApplicationLogSummary(preview, limit, problems) {
            if (preview !== applicationLogPreview(limit, problems, true, "txt")) return "范围已变化"
            if (failCopy) return "无法确认剪贴板写入"
            copies++
            return ""
        }
        function exportTaskDiagnosticBatch(ids, url) { saves++; return "" }
        function exportTaskDiagnostic(id, url) { saves++; return "" }
    }
    ApplicationWindow {
        id: win
        width: 640; height: 520; visible: true
        C.TaskList {
            id: tasks
            anchors.fill: parent
            controller: backend
            onDiagnosticsRequested: ids => history.showFilteredDiagnostics(ids)
            onRecordsRequested: task => history.showTask(task.taskId, task.title)
            onResultRequested: (index, directory) => backend.called = ["result", index, directory]
        }
        C.TaskHistory { id: history; controller: backend }
    }
    TestCase {
        name: "TaskHistory"
        when: windowShown
        function init() {
            tasks.compact = false
            tasks.scope = "all"
            tasks.clearFilters()
            backend.called = []
            backend.saves = 0
            backend.copies = 0
            backend.failCopy = false
            backend.fullLogReads = 0
            backend.missingScope = false
            backend.events = []
            backend.jobs = [
                {taskId:"a100", title:"图片压缩", inputName:"复习[1].JPG", state:"完成", directory:"out"},
                {taskId:"a200", title:"工作流", state:"失败", graph:true, canRetry:true, message:"hidden-secret", errorCode:"io_error"},
                {taskId:"a300", title:"排队", state:"等待", paused:true, toolId:"folder.batch"},
                {taskId:"a400", title:"审批", state:"待人工确认", automated:true},
                {taskId:"a500", title:"已取消的任务", state:"已取消", canRetry:true, canResume:true},
                {taskId:"a600", title:"隐私清理", state:"已中断", toolId:"image.privacy_clean", directory:"hidden-secret"}
            ]
        }
        function cleanup() {
            findChild(win, "taskDiagnosticReview").close()
            findChild(win, "taskDiagnosticBatchSelector").close()
            history.close()
        }
        function ids() { return tasks.entries.map(entry => entry.task.taskId).join(",") }
        function test_projection() {
            compare(ids(), "a600,a500,a400,a300,a200,a100")
            tasks.stateFilter = 1
            compare(ids(), "a600,a200")
            tasks.query = "   工  IO_ErRoR A2   "
            compare(ids(), "a200")
            tasks.scope = "active"
            compare(ids(), "")
            verify(!tasks.previewMatches())
            tasks.clearFilters()
            compare(ids(), "a400,a300")
            tasks.scope = "automation"
            compare(ids(), "a400,a300,a200")
            tasks.scope = "all"
            const byState = ["a500", "a400", "a300", "a500,a200", "a100"]
            for (let i = 0; i < byState.length; ++i) {
                tasks.stateFilter = i + 2
                compare(ids(), byState[i])
            }
            tasks.clearFilters()
            tasks.query = "复习[1] jPg"
            compare(ids(), "a100")
            tasks.query = "hidden-secret"
            compare(ids(), "")
            tasks.query = "PRIVACY_clean"
            compare(ids(), "a600")
            tasks.compact = true
            compare(ids(), "a600,a500,a400")
            verify(!tasks.previewMatches())
            verify(!findChild(tasks, "taskHistorySearch").visible)
        }
        function clickAction(term, name) {
            tasks.query = term
            const list = findChild(tasks, "taskHistoryRows")
            list.forceLayout()
            tryVerify(() => !!list.itemAtIndex(0))
            const btn = findChild(list.itemAtIndex(0), name)
            verify(btn.visible)
            mouseClick(btn)
        }
        function test_actionsKeepQueueIndices() {
            clickAction("a200", "retryTask")
            compare(backend.called, ["retry", 1])
            clickAction("a300", "pauseQueuedTask")
            compare(backend.called, ["pause", 2, false])
            clickAction("a300", "taskResultOrCancel")
            compare(backend.called, ["cancel", 2])
            clickAction("a100", "taskResultOrCancel")
            compare(backend.called, ["result", 0, "out"])
            mouseClick(findChild(tasks, "resetTaskHistoryFilters"))
            verify(!tasks.filtered)
        }
        function test_exactSelectionAndStaleReport() {
            tasks.stateFilter = 1
            verify(tasks.previewMatches())
            const preview = findChild(win, "taskDiagnosticReview")
            tryCompare(preview, "visible", true)
            verify(!history.visible)
            compare(history.diagnosticIds, ["a600", "a200"])
            tasks.clearFilters()
            backend.jobs = backend.jobs.slice(0, 5)
            verify(!history.saveReviewedDiagnostic("file:///unused.json"))
            compare(backend.saves, 0)
            verify(history.diagnosticError.length > 0)
            preview.close()
            verify(!history.showFilteredDiagnostics(["a600"]))
            compare(history.selectedDiagnostics.length, 0)
            verify(findChild(win, "taskDiagnosticBatchSelector").visible)
        }
        function test_scopedLogClicksAndReset() {
            clickAction("a200", "showTaskRecords")
            tryCompare(history, "opened", true)
            const shortcut = findChild(win, "previewSelectedTaskLog")
            const preview = findChild(win, "taskDiagnosticReview")
            const copy = findChild(win, "copyApplicationLogSummary")
            const format = findChild(win, "applicationLogFormat")
            const brief = findChild(win, "applicationLogSummaryOnly")
            verify(shortcut.visible)
            mouseClick(shortcut)
            tryCompare(preview, "opened", true)
            compare(backend.called, ["a200", 25, true, true, "txt"])
            verify(copy.visible && !brief.enabled && brief.checked && history.logSummary.includes("仅当前任务"))
            verify(!preview.title.includes("a200") && !history.diagnosticText.includes("hidden-secret"))
            mouseClick(copy)
            verify(history.logCopied && backend.copies === 1)
            backend.taskEventsChanged("a600")
            verify(history.logCopied && !!history.diagnosticText)
            history.logRevision = "wrong-task"
            mouseClick(copy)
            verify(!history.logCopied && backend.copies === 1 && !!history.diagnosticError)
            verify(!history.saveReviewedDiagnostic("file:///unused.txt"))
            mouseClick(findChild(win, "refreshApplicationLog"))
            findChild(win, "applicationLogLimit").activated(1)
            mouseClick(findChild(win, "applicationLogProblems"))
            compare(backend.called, ["a200", 50, false, true, "txt"])
            format.activated(0)
            compare(backend.called, ["a200", 50, false, false, "json"])
            verify(!copy.visible && brief.enabled && !brief.checked && history.logSummary.includes("仅当前任务"))
            mouseClick(brief)
            compare(backend.called, ["a200", 50, false, true, "json"])
            verify(!history.saveReviewedDiagnostic("file:///unused.txt"))
            verify(history.saveReviewedDiagnostic("file:///unused.json"))
            compare(backend.saves, 1)
            compare(backend.fullLogReads, 0)
            compare(history.diagnosticText, "")
            compare(history.logRevision, "")
            verify(!history.reviewingTaskLog && history.visible && !!history.notice)
            history.close()
            history.showApplicationLog()
            compare(backend.fullLogReads, 1)
            compare(backend.called, [100, false, false])
            compare(history.logTaskId, "")
        }
        function test_scopedLogInvalidation() {
            history.showTask("a600", "隐私清理")
            tryCompare(history, "opened", true)
            const shortcut = findChild(win, "previewSelectedTaskLog")
            const preview = findChild(win, "taskDiagnosticReview")
            const save = findChild(win, "saveReviewedReport")
            const copy = findChild(win, "copyApplicationLogSummary")
            mouseClick(shortcut)
            tryCompare(preview, "opened", true)
            compare(backend.called, ["a600", 25, true, true, "txt"])
            backend.taskEventsChanged("a600")
            verify(!save.enabled && !copy.enabled && !history.diagnosticText)
            backend.missingScope = true
            mouseClick(findChild(win, "refreshApplicationLog"))
            verify(!save.enabled && !copy.enabled && history.logSummary.includes("不可用"))
            backend.missingScope = false
            mouseClick(findChild(win, "refreshApplicationLog"))
            verify(save.enabled && copy.enabled)
            history.taskId = "a200"
            verify(!save.enabled && !copy.enabled && !history.diagnosticText)
            mouseClick(findChild(win, "refreshApplicationLog"))
            verify(!history.diagnosticText && !history.copyReviewedSummary())
            verify(!history.saveReviewedDiagnostic("file:///unused.txt"))
            history.showTask("a200", "工作流")
            verify(!preview.visible && !history.logRevision && !history.diagnosticText)
            verify(history.showTaskLog())
            backend.jobs = backend.jobs.slice(2)
            verify(!history.diagnosticText && !save.enabled && !copy.enabled)
            preview.close()
            for (const id of ["a300", "a400", "a500", "", "absent"]) {
                history.showTask(id, "测试")
                verify(!shortcut.visible && !history.showTaskLog() && !preview.visible)
            }
            compare(backend.saves, 0)
            compare(backend.copies, 0)
            compare(backend.fullLogReads, 0)
        }
        function test_applicationLogScopeAndReset() {
            history.showApplicationLog()
            const preview = findChild(win, "taskDiagnosticReview")
            tryCompare(preview, "opened", true)
            const range = findChild(win, "applicationLogLimit")
            const failures = findChild(win, "applicationLogProblems")
            const brief = findChild(win, "applicationLogSummaryOnly")
            compare(backend.called, [100, false, false])
            verify(history.logSummary.includes("2 个任务"))
            range.activated(1)
            compare(range.currentIndex, 1)
            mouseClick(failures)
            mouseClick(brief)
            compare(backend.called, [50, true, true])
            verify(history.logSummary.includes("不含逐条事件"))
            history.diagnosticText = "{}"
            verify(!history.saveReviewedDiagnostic("file:///unused.json"))
            compare(backend.saves, 0)
            mouseClick(findChild(win, "refreshApplicationLog"))
            compare(backend.called, [50, true, true])
            verify(history.saveReviewedDiagnostic("file:///unused.json"))
            compare(backend.saves, 1)
            history.showApplicationLog()
            compare(range.currentIndex, 2)
            verify(!failures.checked && !brief.checked)
            compare(backend.called, [100, false, false])
        }
        function test_applicationLogTextAndCopy() {
            history.showApplicationLog()
            const preview = findChild(win, "taskDiagnosticReview")
            tryCompare(preview, "opened", true)
            const format = findChild(win, "applicationLogFormat")
            const problems = findChild(win, "applicationLogProblems")
            const brief = findChild(win, "applicationLogSummaryOnly")
            const save = findChild(win, "saveReviewedReport")
            const copy = findChild(win, "copyApplicationLogSummary")
            verify(!copy.visible && !history.copyReviewedSummary())
            compare(save.text, "保存 JSON")
            format.activated(1)
            verify(copy.visible && brief.checked && !brief.enabled)
            compare(history.diagnosticText, "纯文本 · 100 · 全部")
            compare(save.text, "保存 TXT")
            mouseClick(problems)
            findChild(win, "applicationLogLimit").activated(0)
            compare(history.diagnosticText, "纯文本 · 25 · 仅异常")
            compare(backend.copies, 0)
            waitForRendering(copy)
            compare(history.logLimit, 25)
            backend.failCopy = true
            mouseClick(copy)
            verify(!history.logCopied && history.diagnosticError.includes("剪贴板"))
            backend.failCopy = false
            history.diagnosticText = "过期摘要"
            mouseClick(copy)
            verify(!history.logCopied && backend.copies === 0 && preview.visible)
            mouseClick(findChild(win, "refreshApplicationLog"))
            mouseClick(copy)
            compare(history.diagnosticText, "纯文本 · 25 · 仅异常")
            compare(history.diagnosticError, "")
            compare(backend.copies, 1)
            verify(history.logCopied && preview.visible)
            format.activated(0)
            verify(!copy.visible && !history.logCopied && !brief.checked && brief.enabled)
            compare(backend.called, [25, true, false])
            mouseClick(brief)
            format.activated(1)
            format.activated(0)
            verify(brief.checked)
            format.activated(1)
            verify(!history.saveReviewedDiagnostic("file:///unused.json"))
            verify(backend.saves === 0 && preview.visible)
            verify(history.saveReviewedDiagnostic("file:///unused.txt"))
            verify(backend.saves === 1 && !history.copyReviewedSummary())
            history.showApplicationLog()
            compare(format.currentIndex, 0)
            verify(!history.textLog && !brief.checked && !copy.visible)
            compare(backend.copies, 1)
        }
        function test_batchLimit() {
            tasks.stateFilter = 1
            const rows = []
            for (let i = 0; i < 51; ++i) rows.push({taskId: String(i), title:"任务", state:"失败"})
            backend.jobs = rows
            verify(!tasks.previewMatches())
            verify(!findChild(win, "taskDiagnosticReview").visible)
            backend.jobs = rows.slice(0, 50)
            verify(tasks.previewMatches())
            compare(history.diagnosticIds.length, 50)
            compare(history.diagnosticIds[0], "49")
            compare(history.diagnosticIds[49], "0")
        }
        function test_currentCauseAndRetryPolicy() {
            backend.jobs = [
                {taskId:"x", title:"找不到文件", state:"失败", errorCode:"file_not_found", message:"not-a-hint"},
                {taskId:"y", title:"取消", state:"已取消", errorCode:"cancel_timeout", canRetry:true, canResume:true},
                {taskId:"z", title:"完成", state:"完成", errorCode:"file_not_found"}
            ]
            history.showTask("x", "找不到文件")
            verify(history.recoveryHint.includes("移动") && history.recoveryHint.includes("无法直接重试"))
            verify(!history.recoveryHint.includes("not-a-hint"))
            history.showTask("y", "取消")
            verify(history.recoveryHint.includes("超时") && history.recoveryHint.includes("继续此任务"))
            history.showTask("z", "完成")
            compare(history.recoveryHint, "")
        }
        function test_attemptsAndStaleSingleReport() {
            backend.events = [{attempt:2, state:"运行中"}, {attempt:2, state:"等待"},
                              {attempt:1, state:"失败"}, {attempt:1, state:"等待"}]
            history.showTask("a200", "工作流")
            tryVerify(() => history.opened)
            mouseClick(findChild(history, "latestTaskAttempt"))
            compare(history.visibleRecords.length, 2)
            mouseClick(findChild(history, "taskIssueEvents"))
            compare(history.visibleRecords.length, 0)
            backend.events = [{attempt:2, state:"已中断"}].concat(backend.events)
            backend.taskEventsChanged("a200")
            compare(history.visibleRecords.length, 1)
            compare(history.visibleRecords[0].state, "已中断")
            verify(history.showDiagnostic())
            backend.jobs = backend.jobs.slice(2)
            verify(!history.saveReviewedDiagnostic("file:///unused.json"))
            compare(backend.saves, 0)
            findChild(win, "taskDiagnosticReview").close()
            history.close()
            backend.events = [{attempt:0, state:"完成"}]
            history.showTask("a100", "图片压缩")
            verify(!history.issuesOnly && !history.latestAttemptOnly)
            compare(history.visibleRecords.length, 1)
        }
    }
}
