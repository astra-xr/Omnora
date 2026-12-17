.pragma library

// Keep each selectable text document small, even for single-line JSON and
// files made entirely of line breaks. Do not split a UTF-16 surrogate pair.
function pageStarts(text) {
    const starts = [0], size = 12000
    let p = 0
    while (p + size < text.length) {
        const end = p + size, next = text.lastIndexOf("\n", end - 1) + 1
        p = next >= end - 2000 ? next : end
        const lead = text.charCodeAt(p - 1)
        if (lead >= 0xd800 && lead <= 0xdbff) --p
        starts.push(p)
    }
    return starts
}

function columnLabel(index) {
    let label = ""
    for (let n = index + 1; n > 0; n = Math.floor((n - 1) / 26))
        label = String.fromCharCode(65 + (n - 1) % 26) + label
    return label
}

function filename(path) { return path.replace(/^.*[\\/]/, "") }

function localFiles(controller, urls) {
    const paths = []
    for (const url of urls) {
        // Do not convert remote file URLs, network shares or non-file URLs.
        if (!/^file:\/\/\/(?![\\/])/i.test(String(url))) return []
        const path = controller.localPath(url)
        if (!path || /^[\\/]{2}/.test(path)) return []
        paths.push(path)
    }
    return paths
}

// QTextDocument indices use UTF-16 and treat CRLF as one break.
function normalizedText(text) { return (text || "").replace(/\r\n?/g, "\n") }

function outline(sections) {
    const items = []
    for (let i = 0; i < sections.length; ++i) {
        const section = sections[i], source = normalizedText(section.text)
        items.push({part: i, offset: -1, title: section.title, level: 0})
        const points = section.outline || []
        for (let j = 0; j < Math.min(points.length, 300); ++j) {
            const point = points[j]
            if (!point.title || !Number.isInteger(point.offset)
                    || point.offset < 0 || point.offset >= source.length) continue
            items.push({part: i, offset: point.offset, title: point.title,
                        level: Math.max(1, Math.min(point.level || 1, 4))})
        }
    }
    return items
}

// Fold only the directory labels. In particular, do not derive the source
// position from a match: NFKC and lowercasing can change UTF-16 lengths.
function outlineKey(value) {
    return String(value || "").normalize("NFKC").toLowerCase().trim()
}

function indexOutline(entries) {
    const parents = []
    return entries.map((entry, index) => {
        while (parents.length && parents[parents.length - 1].level >= entry.level)
            parents.pop()
        const path = parents.map(parent => parent.title).join(" › ")
        parents.push(entry)
        return Object.assign({}, entry, {number: index + 1, path, key: outlineKey(entry.title)})
    })
}

function filterOutline(index, query) {
    const needle = outlineKey(query)
    if (!needle) return index
    const words = needle.split(/\s+/)
    return index.filter(row => words.every(word => row.key.includes(word)))
}

function searchDocument(sections, kind, part, allSections, term) {
    const hits = [], limit = 5000
    if (!term) return {hits, extra: false}
    for (let i = allSections ? 0 : part; i < (allSections ? sections.length : part + 1); ++i) {
        const section = sections[i]
        if (!section) continue
        if (kind === "table") {
            const rows = section.rows || []
            for (let r = 0; r < rows.length; ++r)
                for (let c = 0; c < rows[r].length; ++c)
                    if (rows[r][c].includes(term)) {
                        if (hits.length === limit) return {hits, extra: true}
                        hits.push({part: i, row: r, column: c})
                    }
        } else {
            const text = normalizedText(section.text)
            for (let p = text.indexOf(term); p >= 0; p = text.indexOf(term, p + term.length)) {
                if (hits.length === limit) return {hits, extra: true}
                hits.push({part: i, offset: p})
            }
        }
    }
    return {hits, extra: false}
}

function encodingName(key) {
    switch (key) {
    case "auto": return "自动识别"
    case "utf-8": return "UTF-8"
    case "utf-16-le": return "UTF-16 LE"
    case "utf-16-be": return "UTF-16 BE"
    case "gb18030": return "GB18030"
    case "big5": return "Big5"
    case "windows-1252": return "Windows-1252"
    default: return key
    }
}

function byteSize(value) {
    if (value < 1024) return value + " B"
    if (value < 1048576) return (value / 1024).toFixed(1) + " KiB"
    return (value / 1048576).toFixed(1) + " MiB"
}

function nameFilters(patterns, extensions, groups) {
    const all = ["支持的文档 (" + (patterns || extensions.map(ext => "*" + ext)).join(" ") + ")"]
    for (const group of groups) {
        const filters = (group.extensions || []).map(ext => "*" + ext).concat(group.filenames || [])
        if (filters.length && group.label) all.push(group.label + " (" + filters.join(" ") + ")")
    }
    all.push("所有文件 (*)")
    return all
}

// Semantic formatting consumes only trusted block kinds and offsets. All
// source text stays text, including markup, URI strings, and table cells.
function visualBlocks(section) {
    const text = normalizedText(section?.text), blocks = section?.blocks || [], out = []
    let end = 0
    const add = (from, to, kind, level) => {
        const slice = text.slice(from, to)
        if (!slice.trim()) return
        if (kind === "table") {
            const lines = slice.split("\n")
            const rows = lines.map(line => line.split("\t"))
            const columns = rows.reduce((max, row) => Math.max(max, row.length), 0)
            if (rows.length <= 150 && columns >= 1 && columns <= 8) {
                let start = from
                for (let i = 0; i < rows.length; ++i) {
                    out.push({kind: "tableRow", start, end: start + lines[i].length,
                              cells: rows[i], columns, first: i === 0, last: i === rows.length - 1})
                    start += lines[i].length + 1
                }
                return
            }
            kind = "pre"
        }
        const split = pageStarts(slice)
        for (let p = 0; p < split.length; ++p)
            out.push({kind, level, start: from + split[p],
                      end: from + (split[p + 1] ?? slice.length), text: slice.slice(split[p], split[p + 1])})
    }
    for (const block of blocks) {
        if (!Number.isInteger(block.start) || !Number.isInteger(block.end)
                || block.start < end || block.end <= block.start || block.end > text.length) continue
        if (block.start > end) add(end, block.start, "paragraph", 0)
        const kind = ["heading", "listItem", "quote", "pre", "table"].includes(block.kind) ? block.kind : "paragraph"
        add(block.start, block.end, kind, Math.min(6, Math.max(block.level || 1, 1)))
        end = block.end
    }
    if (end < text.length) add(end, text.length, "paragraph", 0)
    return out
}
