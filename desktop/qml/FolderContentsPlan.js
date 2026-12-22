.pragma library

// The queue contains native paths, not URLs. Never decode percent escapes,
// fold case, normalize Unicode, or merge equal basenames/aliases.
const limit = 4096
function key(path, windows) {
    return windows ? path.replace(/\\/g, "/") : path
}
function join(folder, relative, windows) {
    const root = key(folder, windows)
    return root + (root.endsWith("/") ? "" : "/") + relative
}
function equal(a, b) {
    return a.length === b.length && a.every((x, i) => x === b[i])
}
function safeLabel(path) {
    return String(path).replace(/[\x00-\x1f\x7f-\x9f\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069\u2028\u2029]/g, "�")
}
function folded(path) {
    return safeLabel(path).normalize("NFC").toLowerCase()
}
function validRelative(path, windows) {
    return typeof path === "string" && path.length > 0 && !path.includes("\x00") &&
        !(windows && (path.includes("\\") || /^[A-Za-z]:/.test(path))) &&
        path.split("/").every(part => !!part && part !== "." && part !== "..")
}
function prepare(queue, at, result, windows) {
    if (!Number.isInteger(at) || at < 0 || at >= queue.length ||
            !queue[at] || queue.some(path => typeof path !== "string") || result?.ok !== true)
        return null
    // Copy the Qt sequence once. It is sorted by the scanner, not by search.
    if (!result.files || typeof result.files !== "object" || !Number.isInteger(result.files.length) ||
            result.files.length < 0 || result.files.length > limit) return null
    const fields = ["skippedHidden", "skippedLinks", "skippedFolders", "skippedOther"]
    if (fields.some(field => !Number.isSafeInteger(result[field]) || result[field] < 0)) return null
    const counts = fields.map(field => result[field])
    const files = Array.from(result.files)
    const known = Object.create(null), seen = Object.create(null)
    for (let i = 0; i < queue.length; ++i)
        if (i !== at) known[key(queue[i], windows)] = true
    let existing = 0
    const rows = []
    for (const rel of files) {
        if (!validRelative(rel, windows) || seen[rel]) return null
        seen[rel] = true
        const path = join(queue[at], rel, windows)
        const duplicate = !!known[key(path, windows)]
        if (duplicate) ++existing
        rows.push({relative: rel, name: safeLabel(rel), folded: folded(rel), path, duplicate})
    }
    return {files, rows, counts, existing}
}
function shown(plan, query, windows) {
    if (!plan) return []
    const target = folded(key(query.trim(), windows))
    const out = []
    for (let i = 0; i < plan.rows.length; ++i)
        if (!target || plan.rows[i].folded.includes(target)) out.push(i)
    return out
}
function choose(plan, previous, priorSelection, all) {
    const retained = Object.create(null)
    if (!all && previous)
        for (let i = 0; i < previous.files.length; ++i)
            if (priorSelection[i]) retained[previous.files[i]] = true
    return plan.rows.map(row => !row.duplicate && (all || !!retained[row.relative]))
}
function adjust(plan, selected, indices, value) {
    if (!plan || selected.length !== plan.rows.length) return selected
    const next = selected.slice()
    for (const i of indices)
        if (Number.isInteger(i) && i >= 0 && i < next.length && !plan.rows[i].duplicate)
            next[i] = value
    return next
}
function same(a, b) {
    return !!a && !!b && equal(a.files, b.files) && equal(a.counts, b.counts)
}
function replacement(queue, index, plan, picked) {
    if (!plan || !Number.isInteger(index) || index < 0 || index >= queue.length ||
            plan.rows.length !== picked.length) return null
    const chosen = []
    for (let i = 0; i < picked.length; ++i)
        if (picked[i] && !plan.rows[i].duplicate) chosen.push(plan.rows[i].path)
    if (!chosen.length || queue.length - 1 + chosen.length > limit) return null
    return queue.slice(0, index).concat(chosen, queue.slice(index + 1))
}
