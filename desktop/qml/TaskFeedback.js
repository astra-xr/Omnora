.pragma library

function isIssue(state) {
    return ["失败", "已中断", "部分成功", "已取消"].includes(state)
}

// Keep old receipts readable; they have a message, but no reviewed copy payload.
// Only the backend may create the redacted text that the clipboard receives.
function forJob(task) {
    if (!task || !isIssue(task.state)) return null
    if (task.feedback && task.feedback.reason) return task.feedback
    return {reason: task.message || "此旧记录没有保存具体原因。", code: task.errorCode || ""}
}

function counts(batch) {
    return batch && Number(batch.total) > 0 ?
        "共 " + batch.total + " 项，成功 " + batch.succeeded + " 项，失败 " + batch.failed + " 项"
        + (batch.cancelled === true ? "，另有 " + batch.uncommitted + " 项未提交" : "") : ""
}
