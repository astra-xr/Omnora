.pragma library

// Pure transitions: the reader owns all session state and UI side effects.
const historyLimit = 50
const recentDocumentLimit = 20

function validPage(index, count) {
    return Number.isInteger(index) && index >= 0 && index < count
}

// Work only from the *visible* user rows. Directory entries remain visible
// beside filtered bookmarks but are never part of a personal review session.
function reviewQueue(rows, count) {
    const rowByPage = {}
    const items = []
    const pages = []
    rows.forEach((row, index) => {
        if (!Number.isInteger(row?.sourceIndex) || row.sourceIndex < 0 || !validPage(row.item?.page, count))
            return
        const page = row.item.page
        items.push(row.item)
        if (rowByPage[page] === undefined) {
            rowByPage[page] = index
            pages.push(page)
        }
    })
    return {pages: pages.sort((a, b) => a - b), rowByPage: rowByPage, items: items}
}

// Anchor to the page in view, not a stored cursor. This makes manual jumps,
// undo, re-filtering and revisiting a document deterministic.
function reviewTarget(pages, current, backward) {
    if (!pages.length || (pages.length === 1 && pages[0] === current))
        return -1
    if (backward) {
        for (let i = pages.length - 1; i >= 0; --i) {
            if (pages[i] < current)
                return pages[i]
        }
        return pages[pages.length - 1]
    }
    return pages.find(page => page > current) ?? pages[0]
}

function findJump(stack, current, count) {
    for (let i = stack.length - 1; i >= 0; --i) {
        if (validPage(stack[i], count) && stack[i] !== current)
            return i
    }
    return -1
}

function pushHistory(stack, current, count) {
    if (!validPage(current, count) || stack[stack.length - 1] === current)
        return stack
    return stack.slice(1 - historyLimit).concat(current)
}

function recordJump(past, future, current, destination, count) {
    if (!validPage(destination, count))
        return null
    if (destination === current)
        return {past: past, future: future, page: current}
    return {past: pushHistory(past, current, count), future: [], page: destination}
}

function travel(past, future, current, count, backward) {
    const stack = backward ? past : future
    const index = findJump(stack, current, count)
    if (index < 0)
        return null
    const page = stack[index]
    return backward
        ? {past: past.slice(0, index), future: pushHistory(future, current, count), page: page}
        : {past: pushHistory(past, current, count), future: future.slice(0, index), page: page}
}

function rememberPosition(positions, path, signature, page, count) {
    if (!path || !signature || !validPage(page, count))
        return positions
    return positions.filter(entry => entry.path !== path).slice(1 - recentDocumentLimit)
                    .concat({path: path, signature: signature, page: page})
}

function startPosition(positions, path, signature, requestedPage, count) {
    const saved = positions.find(entry => entry.path === path)
    const sameRevision = saved && saved.signature === signature
    const remaining = saved && !sameRevision ? positions.filter(entry => entry !== saved) : positions
    // An explicit page (including zero) always wins over an ordinary reopen.
    const page = requestedPage >= 0 ? Math.min(requestedPage, count - 1)
               : sameRevision && validPage(saved.page, count) ? saved.page : 0
    return {positions: remaining, page: page}
}

// A label is catalog metadata, not a printed footer and never a page index.
// Qt exposes a QVariantList as a JS sequence on some versions.
function checkedLabels(reply, signature, count) {
    if (!signature || reply?.signature !== signature || reply.page_count !== count ||
        !Number.isInteger(count) || count < 1 || count > 1500)
        return null
    const values = reply.labels
    if (!values || typeof values !== "object" || typeof values.map !== "function" ||
        (values.length !== 0 && values.length !== count))
        return null
    const labels = Array.from(values)
    return labels.every(label => typeof label === "string" && label.length <= 512 &&
        !/[\x00-\x1F\x7F-\x9F\u061C\u200E\u200F\u2028-\u202E\u2066-\u2069]/.test(label)) ? labels : null
}

function pageCandidates(labels, count, input, physical) {
    const query = input.trim()
    if (!query)
        return []
    if (physical) {
        const page = Number(query) - 1
        return /^[0-9]+$/.test(query) && validPage(page, count) ? [page] : []
    }
    // Exact and case-sensitive: a document may legitimately use "i" and "I".
    const matches = []
    if (labels?.length === count)
        labels.forEach((label, index) => { if (label.trim() === query) matches.push(index) })
    return matches
}
