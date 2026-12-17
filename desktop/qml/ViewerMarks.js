.pragma library

// Metadata only; no file reads, persistent store, absolute paths in rows, or
// copied document text. An opaque session key still distinguishes equal names.
const limit = 48
const labelLimit = 64
const _controls = /[\u0000-\u001f\u007f\u202a-\u202e\u2066-\u2069]/g

function label(value, fallback) {
    if (typeof value !== "string") return fallback
    const text = value.replace(_controls, " ").trim()
    const out = text.slice(0, labelLimit)
    const last = out.charCodeAt(out.length - 1)
    return (last >= 0xd800 && last <= 0xdbff ? out.slice(0, -1) : out).trim() || fallback
}

function describe(part, kind, position, offset, coordinate) {
    if (kind === "hex" || kind === "text-stream")
        return (kind === "hex" ? "十六进制" : "纯文本分段") + " · 字节 " + offset
    const section = (kind === "table" ? "表 " : "第 ") + (part + 1) + (kind === "table" ? "" : " 节")
    if (kind === "table") return section + " · " + coordinate
    if (kind === "semantic") return section + " · 第 " + (position.block + 1) + " 段"
    return section + " · 第 " + (position.page + 1) + " 屏"
}

function display(marks, files) {
    const order = new Map(files.map((file, index) => [file.key, index + 1]))
    return marks.map(mark => ({
        id: mark.id,
        title: mark.title,
        subtitle: (order.has(mark.fileKey) ? "文件 " + order.get(mark.fileKey) : "文件已关闭") +
                  " · " + mark.basename + " · " + mark.where,
        open: order.has(mark.fileKey),
        stale: !!mark.stale,
    }))
}
