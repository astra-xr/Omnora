.pragma library
.import "ViewerTools.js" as Tools

const capacity = 32
const maxQuery = 256

function safeText(value, limit) {
    return typeof value === "string" ? value.slice(0, limit) : ""
}

function nonnegative(value) {
    return Number.isSafeInteger(value) && value >= 0
}

function unpackHit(value, scope) {
    if (!value || !["text", "table", "stream"].includes(value.kind) ||
            !nonnegative(value.part) || !nonnegative(value.start) ||
            typeof value.matchToken !== "string" || !/^[0-9a-f]{64}$/.test(value.matchToken))
        return null
    if (value.kind === "table" && (!nonnegative(value.row) || !nonnegative(value.column)))
        return null
    if (value.kind === "stream" && (scope !== "stream" || !nonnegative(value.byteOffset) ||
            typeof value.streamRevision !== "string" || !value.streamRevision || value.streamRevision.length > 512))
        return null
    if (value.kind !== "stream" && scope !== "preview") return null
    return {
        kind: value.kind, part: value.part, start: value.start, matchToken: value.matchToken,
        title: safeText(value.title, 180), snippet: safeText(value.snippet, 340),
        row: value.row, column: value.column, streamRevision: value.streamRevision, byteOffset: value.byteOffset
    }
}

function unpack(result, tabs, query) {
    // Do not accept filenames, file IDs, or paths from a result. Bind
    // result slots only to the exact ordered tab snapshot for this request.
    if (!result || result.query !== query || !Number.isSafeInteger(result.files?.length) ||
            result.files.length !== tabs.length || tabs.length > capacity)
        return null
    const rows = Array(tabs.length)
    for (const value of Array.from(result.files)) {
        if (!value || !nonnegative(value.index) || value.index >= tabs.length || rows[value.index] ||
                !["match", "miss", "skipped"].includes(value.status) ||
                !["preview", "stream", "none"].includes(value.scope) ||
                (value.status !== "skipped" && value.scope === "none"))
            return null
        const hit = value.status === "match" ? unpackHit(value.hit, value.scope) : null
        if (value.status === "match" && !hit) return null
        const tab = tabs[value.index]
        rows[value.index] = {
            index: value.index, key: tab.key, name: tab.name, status: value.status, scope: value.scope,
            limited: value.limited === true, hit,
            reason: safeText(value.reason, 60), message: safeText(value.message, 220)
        }
    }
    const matchCount = rows.filter(row => row.status === "match").length
    const skipCount = rows.filter(row => row.status === "skipped").length
    if (matchCount !== result.matchCount || skipCount !== result.skipCount) return null
    return {query, rows, matchCount, skipCount, missCount: rows.length - matchCount - skipCount,
            limited: result.limited === true || rows.some(row => row.limited)}
}

function jumpOptions(hit, query) {
    return hit.kind === "stream" ?
        {mode: "text", offset: 0, encoding: "auto", revision: hit.streamRevision,
         query, direction: 1, match_token: hit.matchToken} :
        {match_token: hit.matchToken}
}

function matchesFreshView(document, hit, query) {
    const section = document?.sections?.[hit.part]
    if (!section || !query) return false
    if (hit.kind === "table") {
        const cell = section.rows?.[hit.row]?.[hit.column]
        return document.kind === "table" && typeof cell === "string" &&
            Tools.normalizedText(cell).slice(hit.start, hit.start + query.length) === query
    }
    if (document.kind !== "text") return false
    if (hit.kind === "stream") {
        const stream = document.stream
        if (stream?.mode !== "text" || stream.hit !== hit.start || stream.hitOffset !== hit.byteOffset ||
                stream.revision !== hit.streamRevision) return false
    } else if (document.stream) return false
    return Tools.normalizedText(section.text).slice(hit.start, hit.start + query.length) === query
}
