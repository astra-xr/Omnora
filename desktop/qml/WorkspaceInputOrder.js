.pragma library

// Positions, not basenames or paths, identify queue entries. Equal names,
// aliases and even exact repeated paths must not coalesce during a sort.
const MAX_INPUTS = 4096

function safeDisplay(text) {
    // Paths may contain control characters (including bidi overrides).
    // Sanitize only their presentation, never the keyed inputs or sort.
    return text.replace(/[\x00-\x1f\x7f-\x9f\u061c\u200e\u200f\u2028-\u202e\u2066-\u2069]/g, " ")
}

function capture(paths, rows) {
    if (!Array.isArray(paths) || paths.length < 2 || paths.length > MAX_INPUTS ||
            !Array.isArray(rows) || rows.length !== paths.length)
        return null
    const stamp = rows[0]?.snapshot
    if (!Number.isSafeInteger(stamp)) return null
    const names = [], files = [], displayedKeys = [], counts = Object.create(null)
    for (let i = 0; i < paths.length; ++i) {
        const row = rows[i]
        if (typeof paths[i] !== "string" || !paths[i] || paths[i].includes("\0") ||
                row?.source !== i || row.snapshot !== stamp ||
                typeof row.name !== "string" || !row.name || /[\\/]/.test(row.name))
            return null
        names.push(row.name)
        if (row.kind === "file") files.push(i)
        const key = safeDisplay(row.name).normalize("NFC").toLowerCase()
        displayedKeys.push(key)
        counts[key] = (counts[key] || 0) + 1
    }
    return {paths: paths.slice(), names, files, sameName: displayedKeys.map(key => counts[key] > 1)}
}

// A gap can span hundreds of digits. Step by one in decimal instead of
// converting to Number, counting absent files or enumerating the interval.
function adjacent(value, up) {
    const carry = up ? "9" : "0"
    let i = value.length - 1
    while (i >= 0 && value[i] === carry) --i
    if (i < 0) return "1" + "0".repeat(value.length) // all nines, never decrement zero
    const digit = String.fromCharCode(value.charCodeAt(i) + (up ? 1 : -1))
    return (value.slice(0, i) + digit + (up ? "0" : "9").repeat(value.length - i - 1))
        .replace(/^0(?=[0-9])/, "")
}

// Advisory only. Keep the directory exactly as selected; never resolve aliases
// or fold distinct case-sensitive directories. Use the last ASCII number in
// the stem, so "第2讲.mp4" compares by 2 and "卷01-页3" stays in volume 01.
function sequence(source) {
    if (!source) return null
    const buckets = Object.create(null)
    for (const index of source.files) {
        const path = source.paths[index], name = source.names[index]
        const start = Math.max(path.lastIndexOf("/"), path.lastIndexOf("\\")) + 1
        if (path.slice(start) !== name) continue
        const key = name.normalize("NFC").toLowerCase()
        const dot = key.lastIndexOf(".")
        const stem = dot > 0 ? key.slice(0, dot) : key
        const runs = stem.match(/[0-9]+/g)
        if (!runs) continue
        const last = runs[runs.length - 1], at = stem.lastIndexOf(last)
        const group = JSON.stringify([path.slice(0, start), key.slice(0, at), key.slice(at + last.length)])
        if (!buckets[group]) buckets[group] = []
        buckets[group].push({index, number: last.replace(/^0+(?=[0-9])/, "")})
    }
    // Both issue count and total member references are bounded by queue size.
    // Only original row indices and exact digit strings leave the grouping pass.
    const report = {groups: 0, matched: 0, gaps: 0, duplicates: 0, issues: []}
    for (const group of Object.keys(buckets)) {
        const entries = buckets[group]
        if (entries.length < 2) continue
        ++report.groups
        report.matched += entries.length
        entries.sort((a, b) => a.number.length - b.number.length ||
            (a.number === b.number ? a.index - b.index : a.number < b.number ? -1 : 1))
        for (let i = 0; i < entries.length;) {
            const entry = entries[i]
            if (i) {
                const previous = entries[i - 1]
                const from = adjacent(previous.number, true)
                if (from !== entry.number) {
                    ++report.gaps
                    report.issues.push({kind: "gap", from, to: adjacent(entry.number, false),
                                        members: [previous.index, entry.index]})
                }
            }
            const members = [entry.index]
            while (++i < entries.length && entries[i].number === entry.number)
                members.push(entries[i].index)
            if (members.length > 1) {
                ++report.duplicates
                report.issues.push({kind: "duplicate", number: entry.number, members})
            }
        }
    }
    return report
}

function parts(name) {
    const tokens = name.normalize("NFC").toLowerCase().match(/[0-9]+|[^0-9]+/g)
    return tokens.map(token => token.replace(/^0+(?=[0-9])/, ""))
}

function compareParts(a, b) {
    for (let i = 0; i < Math.min(a.length, b.length); ++i) {
        const x = a[i], y = b[i]
        if (x === y) continue
        // Never coerce a digit run to Number: scans and exports can contain
        // identifiers longer than the safe-integer range.
        if (/^[0-9]/.test(x) && /^[0-9]/.test(y) && x.length !== y.length)
            return x.length - y.length
        return x < y ? -1 : 1
    }
    return a.length - b.length
}

function plan(source, mode) {
    if (!source || !["asc", "desc", "reverse"].includes(mode)) return null
    const indices = source.names.map((_, i) => i)
    if (mode === "reverse") {
        indices.reverse()
    } else {
        const keys = source.names.map(parts)
        const direction = mode === "desc" ? -1 : 1
        indices.sort((a, b) => direction * compareParts(keys[a], keys[b]) || a - b)
    }
    const changed = indices.some((from, to) => source.paths[from] !== source.paths[to])
    return {indices, changed}
}

// Both apply and undo accept only a full permutation of the exact live list.
function permute(current, expected, indices) {
    if (!Array.isArray(current) || !Array.isArray(expected) || !Array.isArray(indices) ||
            current.length < 2 || current.length > MAX_INPUTS ||
            current.length !== expected.length || current.length !== indices.length)
        return null
    const paths = [], inverse = []
    for (let to = 0; to < current.length; ++to) {
        const from = indices[to]
        if (current[to] !== expected[to] || !Number.isSafeInteger(from) ||
                from < 0 || from >= current.length || inverse[from] !== undefined)
            return null
        paths.push(current[from])
        inverse[from] = to
    }
    return {paths, inverse}
}
