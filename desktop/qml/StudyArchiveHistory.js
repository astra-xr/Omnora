.pragma library

// No storage: task IDs and deselected row numbers live in the dialog session.
// After restart, derive candidates from the intersection of task history and
// this library's artifact references, never from file names or project alone.
const limit = 8

function remember(ids, id) {
    return [id].concat(ids.filter(old => old !== id)).slice(0, limit)
}

function isScan(job) {
    if (!job.taskId || job.graph || job.automated) return false
    // Completed jobs deliberately drop their request (including toolId).
    // Require the diagnostic tool AND a matching report, not a translated title.
    if (job.toolId) return job.toolId === "pdf.scan_library"
    return job.state === "完成" && job.diagnosticTools?.length === 1 &&
        job.diagnosticTools[0] === "pdf.scan_library"
}

// Index only when the selected library changes, not on every progress tick.
function references(members, key) {
    const artifacts = new Map()
    for (const member of members) {
        if (member.kind !== "artifact" || !member.assetId || !member.taskId || !/\.pdf$/i.test(member.path))
            continue
        if (!artifacts.has(member.taskId)) artifacts.set(member.taskId, new Map())
        artifacts.get(member.taskId).set(key(member.path), member)
    }
    return artifacts
}

function batches(jobs, artifacts, session, key) {
    const rows = []
    for (let i = jobs.length - 1; i >= 0 && rows.length < limit; --i) {
        const job = jobs[i]
        const id = job.taskId
        const linked = artifacts.get(id)
        const tracked = session.includes(id)
        if ((!tracked && !linked) || !isScan(job)) continue
        const outputs = job.state === "完成" ? job.outputs || [] : []
        const copies = outputs.filter(row => !row.folder && /\.pdf$/i.test(row.path))
        const reports = outputs.filter(row => !row.folder && /\.omnora-scan\.json$/i.test(row.path) &&
            row.scanSucceeded !== undefined)
        const report = reports.length === 1 ? reports[0] : null
        const valid = report && copies.length <= 12 && copies.length === report.scanSucceeded &&
            (report.scanFailures || []).length + copies.length <= 12 &&
            new Set(copies.map(copy => key(copy.path))).size === copies.length
        const selection = {}
        if (valid && linked) {
            for (const copy of copies) {
                const ref = linked.get(key(copy.path))
                if (ref && Number.isFinite(copy.bytes) && Number.isFinite(copy.modifiedMs) &&
                    ref.bytes === copy.bytes && ref.modifiedMs === copy.modifiedMs)
                    selection[ref.assetId] = ref.path
            }
        }
        const joined = Object.keys(selection).length
        if (!tracked && !joined) continue
        rows.push({id, index: i, state: job.state, time: job.completedMs,
            report: valid ? report : null, copies: valid ? copies : [], selection, joined})
    }
    return rows
}

// One manually selected, verified record may predate the recent eight.
// Never take a replacement task at the same index or trust another revision.
function resumed(jobs, artifacts, ticket, key) {
    const job = jobs[ticket.index]
    if (!job || job.taskId !== ticket.task || !ticket.digest) return null
    const row = batches([job], artifacts, [ticket.task], key)[0]
    if (!row || row.report?.scanReportSha256 !== ticket.digest) return null
    row.index = ticket.index
    row.resumed = true
    return row
}
