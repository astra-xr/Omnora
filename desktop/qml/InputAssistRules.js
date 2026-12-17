.pragma library

// Match the current worker's parameter schema. No guessing from file
// names, generating a task, mutating the user's choices or contacting a service.
function leftCount(value) {
    try {
        const list = JSON.parse(String(value ?? ""))
        if (Array.isArray(list) && list.length >= 1 && list.length <= 16 &&
            list.every(name => typeof name === "string" && !!name.trim()) &&
            new Set(list).size === list.length) return list.length
    } catch (_) {}
    return 0
}

function definition(tool, key, parameters) {
    const id = tool?.id
    if (id === "pdf.split_spread")
        return key === "cut_percent" ? {kind: "pdf", count: 1, label: "预览切线"} : null
    if (id === "data.csv_join" && (key === "left_keys" || key === "right_keys")) {
        const right = key === "right_keys"
        const count = right ? leftCount(parameters?.left_keys) : 0
        const spec = {
            mode: "array", min: count || 1, max: count || 16, maxValueChars: 32768,
            title: right ? "按右表中的对应顺序选键列" : "从左表选择键列"
        }
        if (right) {
            spec.emptyValue = ""
            spec.followHint = count ?
                "选的右侧键列须与左侧 " + count + " 列一一对应。清空则沿用左表键名。" :
                "清空则沿用左表键名；请先核对左表的键列及顺序。"
        }
        return {kind: "csv", count: 2, index: right ? 1 : 0, label: "选列",
                optionPrefix: right ? "right_" : "left_", spec}
    }
    if (id === "data.csv_unpivot" && (key === "id_columns" || key === "value_columns")) {
        const fixed = key === "id_columns"
        return {kind: "csv", count: 1, index: 0, label: "选列", optionPrefix: "",
                spec: {mode: "array", min: fixed ? 0 : 1, max: 512, maxValueChars: 131072,
                       title: fixed ? "从表头选择固定列" : "按展开顺序选择转行列"}}
    }
    if (id === "data.csv_group" && (key === "key_columns" || key === "sum_column")) {
        const sum = key === "sum_column"
        return {kind: "csv", count: 1, index: 0, label: "选列", optionPrefix: "",
                spec: {mode: sum ? "single" : "array", min: sum ? 0 : 1, max: sum ? 1 : 16,
                       maxValueChars: sum ? 512 : 32768, title: sum ? "从表头选择求和列" : "从表头选择分组键列",
                       followHint: sum ? "清空后只统计条数，不对任何列求和。" : ""}}
    }
    return null
}

function plan(tool, key, paths, parameters, admissible) {
    const configuration = definition(tool, key, parameters)
    if (!configuration || !admissible || paths?.length !== configuration.count) return null
    const files = Array.from(paths)
    const suffix = configuration.kind === "pdf" ? /\.pdf$/i : /\.(csv|tsv)$/i
    if (!files.every(path => typeof path === "string" && suffix.test(path))) return null
    const values = parameters || {}
    if (configuration.kind === "pdf")
        return {kind: "pdf", path: files[0], cut: values.cut_percent ?? "50",
                order: values.order ?? "left_first", nonLandscape: values.non_landscape ?? "reject"}
    const prefix = configuration.optionPrefix
    return {kind: "csv", path: files[configuration.index], encoding: values[prefix + "encoding"] ?? "UTF-8",
            delimiter: values[prefix + "delimiter"] ?? "按扩展名", value: values[key] ?? "", spec: configuration.spec}
}
