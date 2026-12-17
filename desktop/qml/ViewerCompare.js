.pragma library
.import "ViewerSession.js" as Session

const maxSourceLines = 4000
const maxRows = 600
const maxHunks = 64
const maxTextUnits = 1024  // Worker bounds 512 Unicode scalars; Qt strings use UTF-16.

function available(service) {
    return typeof service?.textCompareEligible === "function" &&
        typeof service?.compareText === "function" && typeof service?.cancelTextCompare === "function"
}

function candidates(service, files, windowsPaths) {
    if (!available(service) || !files || files.length > Session.capacity) return []
    return files.map((file, index) => {
        if (typeof file?.path !== "string" || !file.key ||
                Session.key(file.path, windowsPaths) !== file.key || !service.textCompareEligible(file.path))
            return null
        const basename = Session.basename(file.path, windowsPaths)
        // The ordinal also disambiguates duplicate basenames, without exposing parent paths.
        const name = basename.replace(/[\x00-\x1f\x7f-\x9f\u2028-\u202e\u2066-\u2069]/g, " ")
        return {index, key: file.key, name}
    }).filter(Boolean)
}

function boundedInt(value, limit) {
    return Number.isSafeInteger(value) && value >= 0 && value <= limit
}

function readSide(side) {
    if (!side || typeof side.encoding !== "string" || !side.encoding || side.encoding.length > 40 ||
            typeof side.encodingLabel !== "string" || !side.encodingLabel || side.encodingLabel.length > 80 ||
            !boundedInt(side.lineCount, maxSourceLines) || typeof side.finalNewline !== "boolean")
        return null
    const ends = side.newlineCounts
    if (!ends || !["lf", "crlf", "cr"].every(name => boundedInt(ends[name], side.lineCount)) ||
            ends.lf + ends.crlf + ends.cr > side.lineCount)
        return null
    return {
        encoding: side.encoding,
        encodingLabel: side.encodingLabel,
        lineCount: side.lineCount,
        finalNewline: side.finalNewline,
        newlineCounts: {lf: ends.lf, crlf: ends.crlf, cr: ends.cr}
    }
}

function unpack(result) {
    if (!result || result.kind !== "raw-text-lines" || result.schemaVersion !== 1 ||
            !boundedInt(result.rows?.length, maxRows) || !boundedInt(result.totalHunks, maxSourceLines * 2) ||
            !boundedInt(result.omittedRows, maxSourceLines * 3) || typeof result.limited !== "boolean" ||
            typeof result.sameNormalizedText !== "boolean" || typeof result.sameDecodedText !== "boolean")
        return null
    const left = readSide(result.left), right = readSide(result.right)
    if (!left || !right || !boundedInt(result.added, right.lineCount) || !boundedInt(result.removed, left.lineCount) ||
            left.lineCount - result.removed !== right.lineCount - result.added ||
            (result.sameDecodedText && !result.sameNormalizedText) ||
            (result.sameNormalizedText && (result.added || result.removed || result.rows.length)) ||
            (result.omittedRows && !result.limited))
        return null
    let oldLast = 0, newLast = 0, displayedAdded = 0, displayedRemoved = 0, priorHunk = 0
    const rows = []
    for (const row of Array.from(result.rows)) {
        if (!row || !["equal", "delete", "insert", "gap"].includes(row.kind) ||
                !boundedInt(row.hunk, Math.min(maxHunks, result.totalHunks)) || !row.hunk || row.hunk < priorHunk ||
                !boundedInt(row.oldLine, left.lineCount) || !boundedInt(row.newLine, right.lineCount) ||
                (row.oldLine && row.oldLine <= oldLast) || (row.newLine && row.newLine <= newLast) ||
                typeof row.clipped !== "boolean" || (row.clipped && !result.limited) ||
                typeof row.text !== "string" || row.text.length > maxTextUnits || /[\r\n]/.test(row.text))
            return null
        if (row.kind === "gap") {
            if (row.oldLine || row.newLine || row.text || row.clipped ||
                    !boundedInt(row.skippedOld, left.lineCount) || !boundedInt(row.skippedNew, right.lineCount) ||
                    !row.skippedOld || !row.skippedNew)
                return null
        } else if ((row.kind === "delete") !== !row.newLine || (row.kind === "insert") !== !row.oldLine) {
            return null
        }
        if (row.oldLine) oldLast = row.oldLine
        if (row.newLine) newLast = row.newLine
        priorHunk = row.hunk
        if (row.kind === "insert") displayedAdded += 1
        if (row.kind === "delete") displayedRemoved += 1
        rows.push({
            kind: row.kind, hunk: row.hunk, oldLine: row.oldLine, newLine: row.newLine,
            text: row.text, clipped: row.clipped, skippedOld: row.skippedOld || 0, skippedNew: row.skippedNew || 0
        })
    }
    if (displayedAdded > result.added || displayedRemoved > result.removed ||
            (!result.omittedRows && (displayedAdded !== result.added || displayedRemoved !== result.removed)))
        return null
    return {
        kind: "raw-text-lines", schemaVersion: 1,
        left, right, rows, added:result.added, removed:result.removed,
        sameDecodedText:result.sameDecodedText, sameNormalizedText:result.sameNormalizedText,
        totalHunks:result.totalHunks, omittedRows:result.omittedRows, limited:result.limited
    }
}

function literal(text) {
    // Paint explicit control characters visibly instead of giving them UI
    // layout or directional power. Keep ordinary spaces, tabs and writing systems.
    return text.replace(/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u061c\u200e\u200f\u2028-\u202e\u2060-\u2069\ufeff]/g,
        control => "\\u" + control.charCodeAt(0).toString(16).toUpperCase().padStart(4, "0"))
}

// Display-only projection over the worker's bounded rows. A hunk may have
// its initial context in the buffer but no visible edit after the row cap;
// such a hunk is deliberately not a navigation target.
function project(rows, onlyChanges) {
    const shown = onlyChanges ? [] : rows
    const hunks = []
    let changes = 0, context = 0, gaps = 0, clipped = 0, hiddenClipped = 0
    for (let i = 0; i < rows.length; ++i) {
        const row = rows[i]
        const changed = row.kind === "insert" || row.kind === "delete"
        if (!changed) {
            if (row.kind === "gap") gaps += 1
            else context += 1
            if (onlyChanges) {
                if (row.clipped) hiddenClipped += 1
                continue
            }
        } else {
            changes += 1
            if (hunks[hunks.length - 1]?.number !== row.hunk)
                hunks.push({number:row.hunk, index:onlyChanges ? shown.length : i})
        }
        if (row.clipped) clipped += 1
        if (onlyChanges) shown.push(row)
    }
    return {rows:shown, hunks, changes, context, gaps, clipped, hiddenClipped}
}
