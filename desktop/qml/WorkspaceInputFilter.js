.pragma library

// The indexed records are display-only. In particular, no path is used as
// a search field or an identity: identical basenames remain separate rows.
function folded(value) {
    return value.normalize("NFC").toLowerCase()
}

function prepare(displayRows) {
    const foldedNames = displayRows.map(row => folded(row.name))
    const nameCounts = Object.create(null)
    for (const name of foldedNames)
        nameCounts[name] = (nameCounts[name] || 0) + 1
    return {allRows: displayRows, foldedNames, nameCounts,
            foldedSuffixes: displayRows.map(row => row.suffix ? folded(row.suffix) : "")}
}

function duplicated(index, source) {
    return (index.nameCounts[index.foldedNames[source]] || 0) > 1
}

function filter(index, query, mode, extension) {
    const text = folded(query.trim())
    const suffix = mode === "suffix" ? folded(extension.trim()).replace(/^\./, "") : ""
    const active = !!text || mode !== "all"
    if (!active) return {matches: index.allRows, active: false}
    const matches = []
    for (let i = 0; i < index.allRows.length; ++i) {
        const row = index.allRows[i]
        let kindMatch
        switch (mode) {
        case "folder": kindMatch = row.kind === "folder"; break
        case "noSuffix": kindMatch = row.kind === "file" && row.suffix === ""; break
        case "unknown": kindMatch = row.kind === "" || (row.kind === "file" && row.suffix === null); break
        case "suffix": kindMatch = row.kind === "file" && !!row.suffix && (!suffix || index.foldedSuffixes[i] === suffix); break
        default: kindMatch = true
        }
        if (kindMatch && (!text || index.foldedNames[i].includes(text)))
            matches.push(row)
    }
    return {matches, active: true}
}

// Models remain sorted by source row, so no second path/position index is
// needed even when the absence of metadata makes several names identical.
function position(matches, source) {
    if (!Number.isInteger(source) || source < 0) return -1
    let start = 0
    let end = matches.length
    while (start < end) {
        const middle = Math.floor((start + end) / 2)
        if (matches[middle].source < source) start = middle + 1
        else end = middle
    }
    return matches[start]?.source === source ? start : -1
}

function hiddenConflicts(matches, conflicts) {
    return conflicts.reduce((total, source) => total + (position(matches, source) < 0 ? 1 : 0), 0)
}
