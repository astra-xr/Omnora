.pragma library

const columnLimit = 512
const headerLimit = 256
const arrayTextLimit = 131072

function pointWidth(text, i) {
    const unit = text.charCodeAt(i)
    const next = text.charCodeAt(i + 1)
    return unit >= 0xd800 && unit <= 0xdbff && next >= 0xdc00 && next <= 0xdfff ? 2 : 1
}

function fits(text, limit) {
    if (text.length <= limit) return true
    if (text.length > 2 * limit) return false
    // QV4 can turn Array.from(string) into UTF-16 units; backend limits
    // are Unicode code points and permit 256 genuine non-BMP characters.
    let count = 0
    for (let i = 0; i < text.length; i += pointWidth(text, i))
        if (++count > limit) return false
    return true
}

function validHeader(name) {
    // The worker has already decided whether a decoded name is whitespace-only;
    // JS and Python have different trim sets. Never normalize or trim a name.
    return typeof name === "string" && !!name.length && fits(name, headerLimit) && !name.includes("\u0000")
}

function spec(raw) {
    if (!raw || !["single", "array"].includes(raw.mode) ||
            !Number.isSafeInteger(raw.min) || !Number.isSafeInteger(raw.max) ||
            raw.min < 0 || raw.max < 1 || raw.min > raw.max || raw.max > columnLimit ||
            (raw.mode === "single" && raw.max !== 1) ||
            (raw.emptyValue !== undefined && (raw.mode !== "array" || raw.emptyValue !== "")))
        return null
    const fallbackLimit = raw.max <= 16 ? 32768 : arrayTextLimit
    const limit = raw.maxValueChars ?? fallbackLimit
    if (!Number.isSafeInteger(limit) || limit < 1 || limit > arrayTextLimit) return null
    return {
        mode: raw.mode, min: raw.min, max: raw.max,
        inheritEmpty: raw.emptyValue === "",
        maxValueChars: limit,
        title: typeof raw.title === "string" ? raw.title.slice(0, 120) : "",
        followHint: typeof raw.followHint === "string" ? raw.followHint.slice(0, 180) : ""
    }
}

function existing(value, spec) {
    if (typeof value !== "string") return null
    if (spec.mode === "single") return value === "" ? [] : (validHeader(value) ? [value] : null)
    // The right join field alone treats an explicitly blank string as inherit.
    // An explicit [] in that field is malformed; don't quietly turn it into "".
    const blank = /^[\u0009-\u000d\u001c-\u0020\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]*$/
    if ((spec.inheritEmpty && blank.test(value)) || (value === "" && spec.min > 0)) return []
    if (!fits(value, arrayTextLimit)) return null
    try {
        const names = JSON.parse(value)
        if (!Array.isArray(names) || names.length > columnLimit ||
                (spec.inheritEmpty && !names.length) || !names.every(validHeader) ||
                new Set(names).size !== names.length)
            return null
        return names
    } catch (_) {
        return null
    }
}

function unpack(reply) {
    if (!reply || typeof reply.revision !== "string" || !/^[0-9a-f]{64}$/.test(reply.revision) ||
            !Number.isSafeInteger(reply.headers?.length) || reply.headers.length < 1 ||
            reply.headers.length > columnLimit)
        return null
    // QVariantList/QStringList sequences need not satisfy Array.isArray().
    const names = Array.from(reply.headers)
    if (!names.every(validHeader) || new Set(names).size !== names.length) return null
    return {names, revision: reply.revision,
            encoding: ["UTF-8", "GB18030"].includes(reply.encoding) ? reply.encoding : "",
            delimiter: ["逗号", "分号", "制表符"].includes(reply.delimiter) ? reply.delimiter : ""}
}

function sameNames(a, b) {
    return a.length === b.length && a.every((name, index) => name === b[index])
}

function valueFor(names, spec) {
    if (!names.length && spec.inheritEmpty) return ""
    if (names.length < spec.min || names.length > spec.max ||
            !names.every(validHeader) || new Set(names).size !== names.length) return null
    const serialized = spec.mode === "single" ? (names[0] ?? "") : JSON.stringify(names)
    return fits(serialized, spec.maxValueChars) ? serialized : null
}

function label(name) {
    // Escapes are display-only. PlainText controls receive these labels;
    // the original case, spaces and newlines go back to the one parameter.
    let shown = ""
    for (let i = 0; i < name.length;) {
        const width = pointWidth(name, i)
        const unit = name.slice(i, i + width)
        const ch = width === 2 ?
            0x10000 + (name.charCodeAt(i) - 0xd800) * 1024 + name.charCodeAt(i + 1) - 0xdc00 :
            name.charCodeAt(i)
        i += width
        if (unit === " ") shown += "␠"
        else if (unit === "\t") shown += "⇥"
        else if (unit === "\n") shown += "␊"
        else if (unit === "\r") shown += "␍"
        else if (ch <= 31 || (ch >= 0x7f && ch <= 0x9f) || ch === 0x00ad || ch === 0x061c ||
                ch === 0x180e || (ch >= 0x200b && ch <= 0x200f) ||
                (ch >= 0x2028 && ch <= 0x202e) || (ch >= 0x2060 && ch <= 0x206f) ||
                (ch >= 0xd800 && ch <= 0xdfff) || ch === 0xfeff ||
                (ch >= 0xe0000 && ch <= 0xe007f))
            shown += "\\u{" + ch.toString(16).toUpperCase() + "}"
        else shown += unit
    }
    return shown
}

function sourceRows(names) {
    return names.map((name, index) => ({name, label: label(name), index}))
}
