import QtQuick
import "TaskFeedback.js" as Feedback

// Attach a receipt only to the task launched from this editor. Never follow
// the last index as newer jobs arrive in another tool or an automation.
ErrorFeedback {
    id: receipt
    property string taskId: ""
    property var row: taskId ? (controller?.jobs || []).find(item => item.taskId === taskId) : null
    identity: taskId
    heading: row ? [row.title, row.state].filter(Boolean).join(" · ") : ""
    feedback: Feedback.forJob(row)
    batch: row?.batch || null
    retryFailed: !!row?.canRetryFailed
    retryStarted: !!row?.batchRetriedAs
    signal retryNotice(string message)
    onRetryRequested: {
        if (!row || !row.canRetryFailed || row.taskId !== taskId) return
        const message = controller.retryTask(taskId)
        if (message) retryNotice(message)
    }
}
