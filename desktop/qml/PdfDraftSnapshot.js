.pragma library

const maxChars = 524288
const colors = {yellow: "#ffc857", green: "#5bd6a3", blue: "#66acff", pink: "#ff87a7"}

function clean(state, count) {
    if (!state || !Number.isSafeInteger(count) || count < 1)
        return null
    const page = p => Number.isSafeInteger(p) && p >= 0 && p < count
    const str = (t, limit) => typeof t === "string" && t.length <= limit && !/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/.test(t)
    const array = (value, limit) => Array.isArray(value) && value.length <= limit
    const a = state.annotations
    const b = state.bookmarks
    const e = state.originalEdits
    if (!array(a, 400) || !array(b, 200) || !array(e, 400) || !(a.length || b.length || e.length))
        return null
    const annotations = [], bookmarks = [], originalEdits = [], seen = new Set()
    for (const x of a) {
        if (!x || !page(x.page) || !["highlight", "underline", "strike", "box", "note"].includes(x.kind) ||
            !Object.prototype.hasOwnProperty.call(colors, x.color) || !str(x.text, 1000) || (x.kind === "note" && !x.text.trim()))
            return null
        const r = x.rect
        if (!Array.isArray(r) || r.length !== 4 || !r.every(i => Number.isInteger(i) && i >= 0 && i <= 10000) ||
                r[0] >= r[2] || r[1] >= r[3])
            return null
        annotations.push({page: x.page, kind: x.kind, color: x.color, ink: colors[x.color], rect: r.slice(), text: x.text})
    }
    for (const x of b) {
        if (!x || !page(x.page) || !str(x.title, 100) || !x.title.trim())
            return null
        bookmarks.push({page: x.page, title: x.title})
    }
    for (const x of e) {
        if (!x || !page(x.page) || !Number.isSafeInteger(x.index) || x.index < 0 ||
            !["text", "remove"].includes(x.operation) || (x.operation === "text" && !str(x.text, 1000)))
            return null
        const key = x.page + ":" + x.index
        if (seen.has(key))
            return null
        seen.add(key)
        originalEdits.push({page: x.page, index: x.index, operation: x.operation, text: x.operation === "text" ? x.text : ""})
    }
    return {annotations: annotations, bookmarks: bookmarks, originalEdits: originalEdits}
}

function envelope(raw) {
    if (typeof raw !== "string" || !raw || raw.length > maxChars)
        return null
    try {
        const a = JSON.parse(raw)
        return a && a.version === 1 && typeof a.identity === "string" && typeof a.signature === "string" ? a : null
    } catch (_) {
        return null
    }
}

function read(raw, identity, signature, count) {
    const a = envelope(raw)
    return a && identity && signature && a.identity === identity && a.signature === signature ? clean(a.state, count) : null
}

function write(identity, signature, state, count) {
    if (!identity || !signature)
        return ""
    const valid = clean(state, count)
    if (!valid)
        return ""
    const raw = JSON.stringify({version: 1, identity: identity, signature: signature, state: valid})
    return raw.length <= maxChars ? raw : ""
}
