.pragma library

function parse(text, pageCount, limit = 250) {
    const fail = error => ({pages: [], error: error})
    if (typeof text !== "string" || !text.trim())
        return fail("请输入页码，例如 1,3-5。")
    if (!Number.isSafeInteger(pageCount) || pageCount < 1)
        return fail("当前文档没有可导出的页面。")
    if (!Number.isSafeInteger(limit) || limit < 1)
        return fail("页数上限无效。")
    limit = Math.min(limit, 250)
    const pages = new Set()
    for (const token of text.trim().replace(/[，、]/g, ",").replace(/[－–—−]/g, "-").split(",")) {
        const match = /^([0-9]+)(?:\s*-\s*([0-9]+))?$/.exec(token.trim())
        if (!match)
            return fail("页码格式不正确，请用逗号分隔，例如 1,3-5。")
        const start = Number(match[1])
        const end = match[2] === undefined ? start : Number(match[2])
        if (!Number.isSafeInteger(start) || !Number.isSafeInteger(end) ||
                start < 1 || end < 1 || start > pageCount || end > pageCount)
            return fail("页码必须在 1 到 " + pageCount + " 之间。")
        if (start > end)
            return fail("页码范围的起始页不能大于结束页。")
        if (end - start + 1 > limit)
            return fail("最多可选择 " + limit + " 页。")
        for (let i = start - 1; i < end; ++i) {
            pages.add(i)
            if (pages.size > limit)
                return fail("最多可选择 " + limit + " 页。")
        }
    }
    return {pages: Array.from(pages).sort((a, b) => a - b), error: ""}
}

function format(pages) {
    if (!Array.isArray(pages) || !pages.length ||
            !pages.every(p => Number.isSafeInteger(p) && p >= 0 && p < Number.MAX_SAFE_INTEGER))
        return ""
    const sorted = Array.from(new Set(pages)).sort((a, b) => a - b)
    const ranges = []
    const token = (a, b) => a === b ? String(a + 1) : (a + 1) + "-" + (b + 1)
    let first = sorted[0]
    let last = first
    for (let i = 1; i < sorted.length; ++i) {
        const p = sorted[i]
        if (p === last + 1) {
            last = p
        } else {
            ranges.push(token(first, last))
            first = last = p
        }
    }
    ranges.push(token(first, last))
    return ranges.join(",")
}
