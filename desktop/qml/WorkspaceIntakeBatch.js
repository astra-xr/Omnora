.pragma library

// An intake batch is a deliberate queue change, not another presentation
// filter. Keep paths for the original snapshot only in app memory. Nothing
// in this module opens files, calls a worker or stores a setting.
const MAX_ORIGINAL_INPUTS = 4096
const PREVIEW_ROWS = 16

function canActivate(total, visible) {
    return Number.isSafeInteger(total) && Number.isSafeInteger(visible) &&
           total <= MAX_ORIGINAL_INPUTS && visible > 0 && visible < total
}

function equal(a, b) {
    return Array.isArray(a) && Array.isArray(b) && a.length === b.length &&
           a.every((value, index) => value === b[index])
}

function validPaths(paths) {
    if (!Array.isArray(paths)) return false
    for (const path of paths)
        if (typeof path !== "string" || !path.length || path.includes("\0"))
            return false
    return true
}

function validIndices(indices, length) {
    if (!Array.isArray(indices) || !canActivate(length, indices.length))
        return false
    let previous = -1
    for (const index of indices) {
        if (!Number.isSafeInteger(index) || index <= previous || index >= length)
            return false
        previous = index
    }
    return true
}

function basename(path) {
    const value = path.replace(/[\\/]+$/, "")
    return value.slice(Math.max(value.lastIndexOf("/"), value.lastIndexOf("\\")) + 1) || "未命名输入"
}

function item(path, index) {
    return {name: basename(path), ordinal: index + 1}
}

function prepareActivation(paths, rows, indices) {
    if (!validPaths(paths) || !validIndices(indices, paths.length) ||
            !Array.isArray(rows) || rows.length !== paths.length)
        return null
    const original = paths.slice()
    const positions = indices.slice()
    const chosen = []
    const included = []
    const excluded = []
    const snapshot = rows[0]?.snapshot
    if (!Number.isSafeInteger(snapshot)) return null
    let read = 0
    for (let i = 0; i < original.length; ++i) {
        if (rows[i]?.source !== i || rows[i]?.snapshot !== snapshot)
            return null
        if (positions[read] === i) {
            chosen.push(original[i])
            if (included.length < PREVIEW_ROWS) included.push(item(original[i], i))
            ++read
        } else if (excluded.length < PREVIEW_ROWS) {
            excluded.push(item(original[i], i))
        }
    }
    return {
        original, indices: positions, paths: chosen,
        summary: {
            kind: "activate",
            originalCount: original.length,
            includedCount: chosen.length,
            excludedCount: original.length - chosen.length,
            addedCount: 0, included, excluded,
            notice: "确认仅切换当前输入；不会执行工具。完整原队列会暂存；筛选不代表文件兼容。"
        }
    }
}

function matchesActivation(draft, current, indices) {
    return !!draft && draft.summary?.kind === "activate" &&
           equal(draft.original, current) && equal(draft.indices, indices) &&
           validIndices(indices, current.length) &&
           equal(draft.paths, indices.map(index => current[index]))
}

function novelPaths(original, current) {
    // Exact string matching is deliberate. Do not fold case, strip suffixes
    // or merge hard links, aliases or repeated original queue rows.
    const known = Object.create(null)
    for (const path of original) known[path] = true
    const additions = []
    for (const path of current) {
        if (!known[path]) {
            known[path] = true
            additions.push(path)
        }
    }
    return additions
}

function prepareExit(kind, original, current) {
    if ((kind !== "restore" && kind !== "keep") || !validPaths(original) ||
            original.length < 2 || original.length > MAX_ORIGINAL_INPUTS || !validPaths(current))
        return null
    const restoring = kind === "restore"
    const additions = restoring ? novelPaths(original, current) : []
    // Do not cap restoration by the current list length. The user can add
    // more items in a batch and must still be able to recover the original.
    const paths = restoring ? original.concat(additions) : current.slice()
    return {
        original: original.slice(), current: current.slice(), paths,
        summary: {
            kind,
            originalCount: original.length,
            includedCount: paths.length,
            excludedCount: 0,
            addedCount: additions.length,
            included: paths.slice(0, PREVIEW_ROWS).map(item),
            excluded: [],
            added: additions.slice(0, PREVIEW_ROWS).map((path, i) => item(path, original.length + i)),
            notice: restoring
                ? "恢复原队列的文件和顺序。临时删除或调整顺序不会带回；仍在批次且原队列没有的新路径按现有顺序追加，同路径不重复。"
                : "结束临时批次并留用当前输入。暂存的原队列将释放；不会删除文件或执行工具。"
        }
    }
}

function matchesExit(draft, original, current) {
    if (!draft || !equal(draft.original, original) || !equal(draft.current, current))
        return false
    if (draft.summary?.kind === "restore")
        return equal(draft.paths, original.concat(novelPaths(original, current)))
    return draft.summary?.kind === "keep" && equal(draft.paths, current)
}
