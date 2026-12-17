.pragma library

// Only paths and per-document position/preferences live here. Parsed documents
// are held by the active view, not retained as a cache for other tabs.
const capacity = 32

function key(path, windows) {
    const value = windows ? path.replace(/\\/g, "/") : path
    if (/^\/\//.test(value) || /[\u0000-\u001f]/.test(value)
            || (windows ? !/^[A-Za-z]:\//.test(value) : !value.startsWith("/"))) return ""
    const parts = []
    for (const part of value.split("/").slice(1)) {
        if (part === "..") parts.pop()
        else if (part && part !== ".") parts.push(part)
    }
    // Windows supports case-sensitive directories. Fold the drive letter,
    // not the filename/components, so distinct entries stay independently readable.
    return (windows ? value.slice(0, 2).toUpperCase() : "") + "/" + parts.join("/")
}

function add(entries, paths, windows) {
    const files = entries.slice()
    const known = new Set(entries.map(file => file.key))
    let invalid = false, capped = false
    for (const path of paths) {
        const id = typeof path === "string" ? key(path, windows) : ""
        if (!id) { invalid = true; continue }
        if (known.has(id)) continue
        if (files.length === capacity) { capped = true; break }
        files.push({path, key: id})
        known.add(id)
    }
    return {files, invalid, capped, added: files.length - entries.length}
}

function basename(path, windows) {
    return (windows ? path.replace(/\\/g, "/") : path).split("/").pop()
}

function labels(files, windows) {
    const names = files.map(file => basename(file.path, windows))
    const counts = new Map()
    for (const name of names) counts.set(name, (counts.get(name) || 0) + 1)
    return files.map((file, i) => (i + 1) + ". " + (counts.get(names[i]) > 1 ? file.path : names[i]))
}

function nextIndex(current, count, delta) {
    if (count < 1) return -1
    if (current < 0) return delta > 0 ? 0 : count - 1
    return (current + delta + count) % count
}

function viewParams(document, encoding) {
    const stream = document.stream
    if (stream?.revision && (stream.mode === "text" || stream.mode === "hex"))
        return {mode: stream.mode, offset: stream.offset, revision: stream.revision,
                encoding: stream.mode === "hex" ? "auto" : encoding}
    return encoding === "auto" ? null : {mode: "auto", encoding, offset: 0, revision: ""}
}
