.pragma library

// Known contracts only. No inference from a category, command name, search
// aliases, or missing extension: some tools accept dirs, some only files.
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
    if (tool.id === "doc.template" && inputs.length)
        return result("conflict", "count")
    const countKnown = Number.isSafeInteger(tool.minimum) && tool.minimum >= 0 &&
        Number.isSafeInteger(tool.maximum) && (tool.maximum === 0 || tool.maximum >= tool.minimum)
    if (countKnown && (inputs.length < tool.minimum || (tool.maximum && inputs.length > tool.maximum)))
        return result("conflict", "count")

    const fileRule = fileRules[tool.id]
    const allowsFolders = folderTools.includes(tool.id)
    const kindErrors = [], suffixErrors = [], unknownInputs = [], unknownRules = []
    Array.from(inputs).forEach((row, index) => {
        const kind = inputKind(row)
        if (!kind)
            unknownInputs.push(index)
        else if ((kind === "folder" && allowsFolders) || (kind === "file" && fileRule && !fileRule.suffixes))
            return
        else if (kind === "file" && fileRule) {
            if (typeof row.suffix !== "string")
                unknownInputs.push(index)
            else if (!fileRule.suffixes.includes(row.suffix.toLowerCase().replace(/^\./, "")))
                (fileRule.strict ? suffixErrors : unknownRules).push(index)
        } else
            (allowsFolders || fileRule ? kindErrors : unknownRules).push(index)
    })
    // A definite rejection wins even if another row can't be checked.
    if (kindErrors.length) return result("conflict", "kind", kindErrors)
    if (suffixErrors.length) return result("conflict", "suffix", suffixErrors)
    if (unknownInputs.length) return result("unknown", "input-unknown", unknownInputs)
    if (!countKnown || unknownRules.length)
        return result("unknown", "rules-unknown", unknownRules)
    if (!enginesKnown)
        return result("unknown", "engines-unknown")
    return result("confirmed", "ready")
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
    return param.kind !== "internal" && param.kind !== "password"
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
