.pragma library

// Frozen fallback for 3.0.6 workers without input_contract. New rules belong
// in formabox/input_contract.py, never inferred from a category or flow hints.
const fileRules = Object.create(null)
function allow(ids, suffixes, strict = true) {
    for (const id of ids.split(" "))
        fileRules[id] = {suffixes, strict}
}
allow("pdf.compose", ["pdf", "png", "jpg", "jpeg", "webp", "bmp", "tif", "tiff", "avif", "ico"])
allow("pdf.duplex_interleave pdf.split_parity pdf.reverse_pages pdf.insert_separators pdf.duplicate_page_report", ["pdf"])
allow("pdf.merge pdf.split pdf.split_groups pdf.select pdf.compress pdf.compress_target pdf.encrypt pdf.decrypt pdf.text pdf.render pdf.number pdf.watermark pdf.crop pdf.ocr",
      ["pdf"], false) // Readable PDFs may also have nonstandard extensions.
allow("doc.markdown", ["md", "markdown", "txt"])
allow("text.join_with_index text.extract_lines text.number_lines text.find_context", ["txt"])
allow("text.encoding text.clean text.replace text.diff text.stats", null)
allow("data.json_extract_pointer data.json_compare", ["json"])
allow("data.json data.json_csv", ["json"], false)
allow("data.csv_json", ["csv"], false)
allow("data.csv_compare", ["csv", "tsv"], false)
allow("data.csv_split_rows data.csv_append_rows data.csv_duplicate_keys data.csv_column_profile", ["csv", "tsv"])
allow("subtitle.convert subtitle.shift subtitle.transcript subtitle.audit_health subtitle.split_at subtitle.merge_duplicates subtitle.clip_range", ["srt", "vtt"])
allow("subtitle.join_segments", ["srt"])
allow("file.hash file.duplicates file.large file.identify file.split file.zip file.classify", null)
allow("image.privacy_clean", ["jpg", "jpeg", "png", "webp", "gif", "bmp", "tif", "tiff", "avif", "heic", "heif"])

const folderTools = ("folder.tree_inventory folder.extension_summary folder.file_hash_manifest " +
                     "file.hash file.duplicates file.large file.identify file.empty_dirs file.compare " +
                     "file.zip file.classify image.privacy_clean").split(" ")

function hasKey(object, key) {
    return !!object && Object.prototype.hasOwnProperty.call(object, key)
}

function knownList(value) {
    return value !== null && value !== undefined && typeof value !== "string" &&
           Number.isSafeInteger(value.length)
}

function inputKind(row) {
    // Controller.inputMetadata returns booleans for a verified choice and an
    // empty object for an inaccessible/nonexistent input. Paths/folders can
    // contain a dot, and regular files are not required to have a suffix.
    if (row && row.directory === true && row.file !== true) return "folder"
    if (row && row.file === true && row.directory !== true) return "file"
    return ""
}

function basename(value) {
    if (typeof value !== "string") return ""
    const clean = value.replace(/[\\/]+$/, "")
    return clean.slice(Math.max(clean.lastIndexOf("/"), clean.lastIndexOf("\\")) + 1)
}

function inputRules(tool) {
    const entry = tool.input_contract
    if (!entry)
        return {fileRule: fileRules[tool.id], allowsFolders: folderTools.includes(tool.id)}
    if (!["file", "folder", "either", "none"].includes(entry.kind) ||
            !knownList(entry.suffixes) || typeof entry.strict !== "boolean")
        return {} // A future schema must not become a false rejection.
    const suffixes = Array.from(entry.suffixes)
    if (!suffixes.every(value => typeof value === "string" && value.length > 0))
        return {}
    return {allowsFolders: entry.kind === "folder" || entry.kind === "either",
            noInputs: entry.kind === "none",
            oneFileOneFolder: entry.one_file_one_folder === true,
            fileRule: entry.kind === "file" || entry.kind === "either"
                      ? {suffixes: suffixes.length ? suffixes : null, strict: entry.strict} : null}
}

// One immutable-by-convention snapshot per selection, shared by the catalog,
// recommendations, presets, workflow and input views. Display-only metadata
// contains basenames, never paths or contents. Changing/reordering inputs
// creates a fresh snapshot; none of these rows persist across app launches.
let profileSerial = 0
function InputProfile(rows, readMetadata) {
    const snapshot = ++profileSerial
    this.length = rows.length
    this.files = []
    this.folders = []
    this.known = []
    this.unknown = []
    this.unchecked = [] // unknown kind OR a file without suffix metadata
    this.byRow = []
    this.displayRows = []
    this.recommendationSuffixes = []
    const formats = Object.create(null)
    for (let i = 0; i < rows.length; ++i) {
        const row = readMetadata ? readMetadata(rows[i]) : rows[i]
        const kind = inputKind(row)
        const knownSuffix = kind === "file" && typeof row.suffix === "string"
        const lower = knownSuffix ? row.suffix.toLowerCase() : null
        this.displayRows.push({
            source: i, snapshot,
            name: basename(row?.name) || basename(rows[i]) || "未命名输入",
            kind, suffix: lower === null ? null : lower.replace(/^\./, ""),
            bytes: Number.isFinite(row?.bytes) && row.bytes >= 0 ? row.bytes : -1
        })
        if (!kind) {
            this.unknown.push(i)
            this.unchecked.push(i)
            continue
        }
        this.known.push(i)
        if (kind === "folder") {
            this.folders.push(i)
            this.recommendationSuffixes.push("")
            continue
        }
        this.files.push(i)
        if (!knownSuffix) {
            this.unchecked.push(i)
            continue
        }
        this.recommendationSuffixes.push(lower)
        this.byRow[i] = lower.replace(/^\./, "")
        formats[this.byRow[i]] = true
    }
    this.formats = Object.keys(formats)
}

function inputProfile(rows, readMetadata = null) {
    return rows instanceof InputProfile ? rows : new InputProfile(rows, readMetadata)
}

function formatsFit(profile, allowed) {
    // A high-cardinality selection can fail without scanning every suffix.
    return profile.formats.length <= allowed.length &&
           profile.formats.every(value => allowed.includes(value))
}

function formatFailure(profile, rule, missingEngines) {
    // The catalog only asks for state. Materialize ordered, exact row numbers
    // on demand (selected tool/preset), not one N-element array per rule.
    let indices
    return {
        state: rule.strict ? "conflict" : "unknown",
        reason: rule.strict ? "suffix" : "rules-unknown",
        missingEngines,
        get indices() {
            if (!indices)
                indices = profile.files.filter(i => profile.byRow[i] !== undefined &&
                                                !rule.suffixes.includes(profile.byRow[i]))
            return indices
        }
    }
}

function compatibility(tool, inputs) {
    const enginesKnown = !!tool && (knownList(tool.missing_engines) ||
                                     (knownList(tool.engines) && !tool.engines.length))
    const missingEngines = tool && knownList(tool.missing_engines) ?
        Array.from(tool.missing_engines) : []
    const result = (state, reason, indices = []) => ({state, reason, indices, missingEngines})
    if (!tool || typeof tool.id !== "string" || !tool.id)
        return result("unknown", "tool-unknown")
    if (missingEngines.length)
        return result("conflict", "missing-engines")
    if (!knownList(inputs))
        return result("unknown", "input-unknown")
    const rules = inputRules(tool)
    if ((rules.noInputs || tool.id === "doc.template") && inputs.length)
        return result("conflict", "count")
    const countKnown = Number.isSafeInteger(tool.minimum) && tool.minimum >= 0 &&
        Number.isSafeInteger(tool.maximum) && (tool.maximum === 0 || tool.maximum >= tool.minimum)
    if (countKnown && (inputs.length < tool.minimum || (tool.maximum && inputs.length > tool.maximum)))
        return result("conflict", "count")

    const profile = inputProfile(inputs)
    if (rules.oneFileOneFolder && profile.length === 2 &&
            (profile.files.length === 2 || profile.folders.length === 2))
        return result("conflict", "file-and-folder")

    // Preserve the original priority: known kind errors, strict suffix errors,
    // uncheckable inputs, unknown rules, unknown engines.
    const {fileRule, allowsFolders} = rules
    if (fileRule && !allowsFolders && profile.folders.length)
        return result("conflict", "kind", profile.folders)
    if (allowsFolders && !fileRule && profile.files.length)
        return result("conflict", "kind", profile.files)
    const formats = fileRule && fileRule.suffixes
    const mismatch = formats && !formatsFit(profile, formats)
    if (mismatch && fileRule.strict)
        return formatFailure(profile, fileRule, missingEngines)
    const unknown = formats ? profile.unchecked : profile.unknown
    if (unknown.length) return result("unknown", "input-unknown", unknown)
    if (mismatch)
        return formatFailure(profile, fileRule, missingEngines)
    if (!allowsFolders && !fileRule && profile.known.length)
        return result("unknown", "rules-unknown", profile.known)
    if (!countKnown) return result("unknown", "rules-unknown")
    if (!enginesKnown)
        return result("unknown", "engines-unknown")
    return result("confirmed", "ready")
}

// Missing/unsupported *individual* inputs do not veto an explicitly independent batch.
function directCompatibility(tool, inputs, known = null) {
    const result = known || compatibility(tool, inputs)
    if (!tool?.independentBatch || !inputs || inputs.length < 2 || inputs.length > 2048 ||
            result.state !== "conflict" || !["kind", "suffix"].includes(result.reason) ||
            !result.indices.length || result.indices.length === inputs.length) return result
    return Object.assign({}, result, {state:"unknown", reason:"partial-input"})
}

// Linear workflows feed each step the previous step's actual outputs. Never
// apply later steps' format/count constraints to the original selection.
function sequenceCompatibility(tools, inputs, preset = null) {
    const reject = (reason, missingEngines = []) => ({state: "conflict", reason, indices: [], missingEngines})
    if (!tools.length || tools.some(tool => !tool || !tool.id))
        return reject("tool-unavailable")
    const missing = new Set()
    for (const tool of tools)
        for (const engine of (tool.missing_engines || []))
            missing.add(engine)
    if (missing.size)
        return reject("missing-engines", Array.from(missing))

    const selection = knownList(inputs) ? inputProfile(inputs) : null
    const first = compatibility(tools[0], selection)
    if (first.state === "conflict" || !selection)
        return first
    // A preset does not carry an editor's private draft. Only a single
    // source-free template can be launched with no inputs.
    if (!inputs.length && (!preset || preset.steps || tools[0].id !== "doc.template"))
        return reject("count")
    const expected = Array.from(preset && preset.suffixes || [])
    if (expected.length && (selection.folders.length || !formatsFit(selection, expected)))
        return reject("preset-format")
    if (first.state === "confirmed" && tools.some(tool =>
            !knownList(tool.missing_engines) && (!knownList(tool.engines) || tool.engines.length)))
        return Object.assign({}, first, {state: "unknown", reason: "engines-unknown"})
    return first
}

function conflictMessage(result) {
    if (!result || result.state !== "conflict") return ""
    if (result.reason === "missing-engines") return "缺少引擎：" + result.missingEngines.join("、")
    if (result.reason === "tool-unavailable") return "部分工具不可用，请检查工具清单"
    if (result.reason === "file-and-folder") return "需要一个目录和一份清单文件，已保留全部输入"
    if (result.reason === "count") return "当前输入数量不适用于此工具，已保留全部文件"
    if (result.reason === "preset-format") return "当前输入与预设的文件类型不匹配"
    if (result.indices && result.indices.length) {
        const rows = result.indices.slice(0, 5).map(i => i + 1).join("、")
        return "第 " + rows + (result.indices.length > 5 ? " 等" : "") + " 项" +
            (result.reason === "kind" ? "文件或目录类型不符" : "格式不兼容") + "，已保留全部文件"
    }
    return "当前输入与工具不兼容，已保留全部文件"
}

function presentation(tool, inputCount) {
    const id = tool ? tool.id : ""
    if (id === "pdf.compose") {
        const route = tool.missing_engines && tool.missing_engines.length ? "pagesUnavailable" : "pages"
        return {mode: "dedicated", route, action: "open"}
    }
    if (id === "image.privacy_clean")
        return {mode: "dedicated", route: "imagePrivacy", action: "open"}
    if (id === "doc.template")
        return {mode: "non-file", route: "tool", action: "create"}
    if (id === "doc.markdown" && inputCount === 0)
        return {mode: "non-file", route: "tool", action: "edit"}
    return {mode: "standard", route: "tool", action: "run"}
}

function parametersFor(tool) {
    return tool && knownList(tool.params) ? Array.from(tool.params) : []
}

function defaultParams(tool) {
    const values = {}
    for (const param of parametersFor(tool))
        values[param.key] = param.default
    return values
}

function canKeepDraft(param) {
    return param.kind !== "internal" && param.kind !== "password" && param.key !== "terms"
}

function saveDraft(drafts, tool, values) {
    if (!tool || !tool.id)
        return drafts || {}
    const draft = {}
    for (const param of parametersFor(tool))
        if (canKeepDraft(param) && hasKey(values, param.key))
            draft[param.key] = values[param.key]
    return Object.assign({}, drafts, {[tool.id]: draft})
}

function restoreDraft(drafts, tool) {
    const values = defaultParams(tool)
    const draft = tool && hasKey(drafts, tool.id) ? drafts[tool.id] : null
    for (const param of parametersFor(tool)) {
        if (canKeepDraft(param) && hasKey(draft, param.key) &&
                (!knownList(param.choices) || !param.choices.length ||
                 Array.from(param.choices).includes(draft[param.key])))
            values[param.key] = draft[param.key]
    }
    return values
}
