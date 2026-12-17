.pragma library

const maxNodes = 32
const maxInputs = 1000
const maxNodeInputs = 4096
const maxIssues = 64
const states = ["all", "blocked", "warning", "empty"]

function boundedCount(value, maximum) {
    return Number.isSafeInteger(value) && value >= 0 && value <= maximum
}

function flags(row) {
    const issues = row?.issues
    if (!row || !["tool", "filter", "approval"].includes(row.kind) ||
            !boundedCount(row.incoming, maxNodeInputs) || !boundedCount(row.matched, maxNodeInputs) ||
            row.matched > row.incoming ||
            !boundedCount(issues?.length, maxIssues))
        return null
    let blocked = false, advisory = false
    for (const issue of Array.from(issues)) {
        if (typeof issue?.blocking !== "boolean") return null
        blocked = blocked || issue.blocking
        advisory = advisory || !issue.blocking
    }
    return {blocked, warning: advisory && !blocked,
            empty: row.incoming === 0 || (row.kind === "filter" && row.matched === 0)}
}

function typeLabel(kind) {
    if (kind === "filter") return "筛选分支"
    if (kind === "approval") return "人工确认"
    if (kind === "tool") return "处理工具"
    return "节点"
}

function label(raw) {
    return typeof raw === "string" ? raw.slice(0, 120)
        .replace(/[\x00-\x1f\x7f-\x9f\u2028-\u202e\u2066-\u2069]/g, " ").trim() : ""
}

function project(rows, workflow, tools) {
    // UI-only lookup. Never index sampled paths, raw diagnostics, rule
    // conditions, approval prompts, parameters, or other hidden text.
    const definitions = new Map()
    if (boundedCount(workflow?.nodes?.length, maxNodes))
        for (const node of Array.from(workflow.nodes))
            if (node && typeof node.id === "string") definitions.set(node.id, node)
    const titles = new Map()
    if (boundedCount(tools?.length, 2048))
        for (const tool of Array.from(tools))
            if (tool && typeof tool.id === "string") titles.set(tool.id, label(tool.label))
    if (!boundedCount(rows?.length, maxNodes)) return []
    return Array.from(rows).filter(row => row && typeof row.id === "string").map(row => {
        const node = definitions.get(row?.id)
        const type = typeLabel(row?.kind)
        const title = row?.kind === "tool" ? titles.get(node?.tool) || "" :
                      row?.kind === "filter" && node?.match === "exclude" ? "排除筛选" : ""
        const key = [label(row?.id), type, title].join(" ").toLowerCase()
        return {row, type, title, searchKey: key, state: flags(row)}
    })
}

function filter(entries, query, state) {
    const terms = String(query ?? "").slice(0, 128).trim().toLowerCase().split(/\s+/).filter(Boolean)
    const category = states.includes(state) ? state : "all"
    return entries.filter(entry => (category === "all" || entry.state?.[category] === true) &&
                          terms.every(term => entry.searchKey.includes(term)))
}

function stateCounts(entries) {
    const counts = {all: entries.length, blocked: 0, warning: 0, empty: 0}
    for (const entry of entries)
        for (const state of ["blocked", "warning", "empty"])
            if (entry.state?.[state]) ++counts[state]
    return counts
}

function anonymousText(summary, rows, inputs) {
    // Positive projection: only bounded counts and fixed copy, never any
    // name, ID, file sample, parameter, issue message/code or snapshot stamp.
    if (!boundedCount(inputs, maxInputs) || !boundedCount(summary?.routed, maxInputs) ||
            !boundedCount(summary?.no_tool_route, maxInputs) || !boundedCount(summary?.uncertain, maxInputs) ||
            inputs !== summary.routed + summary.no_tool_route + summary.uncertain ||
            !boundedCount(rows?.length, maxNodes) || !rows.length)
        return ""
    const entries = Array.from(rows, row => ({state: flags(row)}))
    if (entries.some(entry => !entry.state)) return ""
    const total = stateCounts(entries)
    return [
        "万象 · 匿名预演摘要",
        "这是运行前的预演快照，不是任务结果，不代表已执行或已审批。",
        "已检查 " + inputs + " 个源文件",
        "工具路径明确：" + summary.routed + " 个",
        "未进入工具节点：" + summary.no_tool_route + " 个",
        "路径待确认：" + summary.uncertain + " 个",
        "共 " + total.all + " 个节点",
        "需修正：" + total.blocked + " 个",
        "仅提示：" + total.warning + " 个",
        "无输入或筛选未匹配：" + total.empty + " 个",
        "节点状态可能重叠；统计基于整份预演，不受列表筛选影响。",
        ""
    ].join("\n")
}
