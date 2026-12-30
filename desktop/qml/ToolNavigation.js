.pragma library

// Ordered for the workspace menu and command index. Section shortcut order
// is separate from the catalog's one-primary-category rule.
const workspaces = [
    {id: "image", label: "图片工作台", glyph: "image", section: "图片", shortcut: 0, route: "image"},
    {id: "reader", label: "PDF 阅读与批注", glyph: "file", section: "PDF", shortcut: 1, route: "reader"},
    {id: "pages", label: "PDF 页面工作台", glyph: "file", section: "PDF", shortcut: 0, route: "pages"},
    {id: "pdf", label: "PDF 转换与 OCR", section: "PDF", shortcut: 2, tools: [
        "pdf.docx", "pdf.scan_library", "pdf.table_xlsx", "pdf.ocr", "pdf.ocr_layout", "pdf.clean_scan",
        "pdf.visual_docx", "pdf.text_compare", "pdf.compare", "pdf.render", "pdf.text", "pdf.from_images", "pdf.duplex_interleave", "pdf.split_parity", "pdf.page_labels_index", "pdf.reverse_pages", "pdf.insert_separators", "pdf.duplicate_page_report", "pdf.booklet", "pdf.split_spread"]},
    {id: "video", label: "视频工作台", section: "视频", shortcut: 0, tools: [
        "video.timeline", "video.convert", "video.target_size", "video.trim", "video.frames",
        "video.contact_sheet", "video.gif", "video.remux", "subtitle.extract", "subtitle.embed", "subtitle.image_ocr"]},
    {id: "audio", label: "音频与字幕", section: "音频", shortcut: 0, tools: [
        "audio.timeline", "subtitle.edit", "audio.transcribe", "audio.silence", "audio.convert", "audio.volume",
        "audio.denoise", "audio.concat", "audio.split", "audio.mix", "audio.tags", "audio.center_cut",
        "subtitle.extract", "subtitle.embed", "subtitle.convert", "subtitle.shift", "subtitle.audit_health", "subtitle.split_at", "subtitle.merge_duplicates", "subtitle.clip_range", "subtitle.join_segments"]},
    {id: "viewer", label: "万能文档查看器", glyph: "file", section: "办公文档", shortcut: 1, route: "viewer"},
    {id: "documents", label: "文档工作台", section: "办公文档", shortcut: 0, tools: [
        "doc.markdown", "doc.split_markdown", "doc.join_markdown", "doc.pdf", "doc.office_convert", "doc.epub", "doc.sheet_to_word", "doc.epub_pdf",
        "doc.template", "text.encoding", "text.diff", "text.clean", "text.normalize_newlines", "text.join_with_index", "text.extract_lines", "text.number_lines", "text.find_context"]},
    {id: "data", label: "数据与开发者工具", section: "文本与数据", shortcut: 0, tools: [
        "data.convert", "data.table", "text.detect_encoding", "text.regex", "text.diff", "text.encoding", "text.normalize_newlines",
        "data.json", "data.csv_json", "data.json_csv", "data.csv_compare", "data.csv_join", "data.csv_unpivot", "data.csv_group", "data.csv_append_rows", "data.csv_split_rows", "data.csv_duplicate_keys", "data.csv_column_profile", "data.json_extract_pointer", "data.json_compare", "file.hash"]},
    {id: "files", label: "文件与归档", section: "文件管理", shortcut: 0, tools: [
        "file.dedupe_collection", "file.similar_images", "file.rename", "file.archive", "file.inspect_asset",
        "file.duplicates", "file.compare", "file.large", "file.empty_dirs", "file.zip", "file.unzip",
        "file.index", "file.index_search", "file.identify", "file.organize", "file.organize_undo", "file.compare_versions", "folder.tree_inventory", "folder.extension_summary", "folder.file_hash_manifest",
        "file.verify_zip_handoff", "folder.verify_hash_manifest",
        "folder.compare_hash_manifests", "file.collect_delivery_reports"]},
    {id: "privacy", label: "隐私工具", section: "隐私与安全", shortcut: 0, tools: [
        "privacy.doc_metadata", "image.privacy_clean", "privacy.assist", "privacy.docx_text", "pdf.redact",
        "privacy.image_clean", "privacy.image_redact", "privacy.encrypt", "privacy.decrypt", "privacy.image_info"]},
    {id: "projects", label: "本地项目管理", glyph: "folder", section: "文件管理", shortcut: 1, route: "projects"}
]

const workbenchImages = ["png", "jpg", "jpeg", "webp", "bmp", "tif", "tiff", "avif", "ico"]
const previewTools = ["image.id_photo", "image.region_ocr", "pdf.redact", "pdf.clean_scan", "pdf.table_xlsx",
    "video.timeline", "audio.silence", "file.archive", "folder.batch", "audio.timeline", "subtitle.edit",
    "doc.markdown", "doc.epub", "file.dedupe_collection", "file.inspect_asset", "privacy.assist",
    "file.index_search", "file.organize", "file.compare_versions"]
const specialTools = {
    "pdf.compose": {entry: "pages", missingEntry: "pagesUnavailable"},
    "image.privacy_clean": {entry: "imagePrivacy", operation: "imagePrivacy"},
    "file.rename": {operation: "rename"}
}

function imageSuffixes() {
    return workbenchImages.slice()
}

function previewToolIds() {
    return previewTools.slice()
}

function toolSection(tool) {
    if (tool.category === "PDF") return "PDF"
    if (tool.category === "图片") return "图片"
    if (tool.id.startsWith("doc.")) return "办公文档"
    if (tool.category === "视频") return "视频"
    if (tool.category === "音频") return "音频"
    if (tool.category === "文件") return "文件管理"
    if (/^(text|data)\./.test(tool.id)) return "文本与数据"
    if (tool.category === "隐私") return "隐私与安全"
    return "其他工具"
}

function toolIcon(id) {
    const group = id.split(".")[0]
    return ({image: "image", pdf: "file", doc: "file", video: "video", subtitle: "audio", audio: "audio",
             file: "folder", folder: "folder", privacy: "shield", data: "code", text: "code"})[group] || "file"
}

function workspace(id) {
    return workspaces.find(item => item.id === id)
}

function workspaceCommand(item) {
    return {id: item.id, label: item.label, glyph: item.glyph || toolIcon(item.tools[0]),
            category: "工作台", kind: "workspace"}
}

function workspaceCommands() {
    return workspaces.map(workspaceCommand)
}

function sectionWorkspaces(section) {
    return workspaces.filter(item => item.section === section)
        .sort((a, b) => a.shortcut - b.shortcut).map(workspaceCommand)
}

function toolEntry(tool) {
    const spec = specialTools[tool.id]
    if (!spec || !spec.entry)
        return "tool"
    return (tool.missing_engines || []).length ? (spec.missingEntry || "tool") : spec.entry
}

function toolOperation(id, parameters) {
    const spec = specialTools[id]
    if (spec && spec.operation)
        return spec.operation
    return previewTools.includes(id) &&
        (id !== "file.archive" || !String(parameters.operation).startsWith("创建")) ? "studio" : "submit"
}

// The first matching family wins; result lists are curated, never sorted by
// catalog order. A tool unavailable in the live catalog isn't suggested.
const office = ["docx", "doc", "xlsx", "xls", "pptx", "ppt", "odt", "ods", "odp", "rtf"]
const video = ["mp4", "mkv", "webm", "mov", "avi", "m4v"]
const audio = ["mp3", "wav", "flac", "aac", "ogg", "opus", "m4a"]
const recommendationRules = [
    {formats: office, tools: suffixes => ["doc.pdf"]
        .concat(suffixes.every(suffix => suffix === "xlsx") ? ["doc.sheet_to_word"] : [])
        .concat(suffixes.every(suffix => suffix === "docx") ? ["privacy.docx_text"] : [])
        .concat(suffixes.length === 1 && ["docx", "xlsx", "pptx"].includes(suffixes[0]) ? ["privacy.office_copy"] : [])},
    {formats: ["gif"], tools: ["image.animation", "image.privacy_clean"]},
    {formats: workbenchImages, tools: suffixes => ["image.compress", "image.convert", "pdf.from_images"]
        .concat(suffixes.every(suffix => suffix !== "ico") ? ["image.privacy_clean"] : [])
        .concat(suffixes.every(suffix => suffix === "tif" || suffix === "tiff") ? ["image.tiff_pages"] : [])
        .concat(["image.ocr", "image.id_photo", "image.region_ocr", "image.denoise", "image.contact_sheet", "image.trim_border", "image.palette", "image.resolution_audit", "image.pad_canvas", "image.tile_split"])
        .concat(suffixes.every(suffix => suffix === "png") ? ["image.tile_join"] : [])},
    {formats: ["pdf"], tools: (_, count) => (count > 1 ? ["pdf.merge"] : []).concat([
        "pdf.scan_library", "pdf.compose", "pdf.compress_target", "pdf.text", "pdf.number", "pdf.watermark",
        "pdf.crop", "pdf.clean_scan", "pdf.compare", "pdf.docx", "pdf.ocr_layout", "pdf.text_compare", "pdf.reverse_pages"])
        .concat(count === 2 ? ["pdf.duplex_interleave"] : count === 1 ? ["pdf.split_parity", "pdf.page_labels_index", "pdf.insert_separators", "pdf.duplicate_page_report", "pdf.booklet", "pdf.split_spread"] : [])},
    {formats: ["pdf"].concat(workbenchImages), tools: ["pdf.compose"]},
    {formats: video, tools: ["video.convert", "video.target_size", "video.frames", "audio.convert",
        "video.timeline", "subtitle.extract", "video.remux"]},
    {formats: ["srt", "vtt"], tools: (suffixes, count) => ["subtitle.convert", "subtitle.shift", "subtitle.transcript", "subtitle.edit", "subtitle.audit_health", "subtitle.split_at", "subtitle.merge_duplicates", "subtitle.clip_range"]
        .concat(count >= 2 && suffixes.every(suffix => suffix === "srt") ? ["subtitle.join_segments"] : [])},
    {formats: audio, tools: (suffixes, count) => ["audio.convert", "audio.concat", "audio.silence",
        "audio.transcribe", "audio.timeline", "audio.mix"].concat(
        count === 1 && ["mp3", "m4a", "flac"].includes(suffixes[0]) ? ["audio.tags"] : [])},
    {formats: ["md", "markdown", "mdown", "mkd"], tools: (suffixes, count) => {
        if (count > 1)
            return ["doc.join_markdown"]
        const editor = ["md", "markdown"].includes(suffixes[0]) ? ["doc.markdown"] : []
        return editor.concat(["doc.split_markdown", "text.normalize_newlines"])
    }},
    {formats: ["text", "log"], tools: (_, count) => count === 1 ? ["text.normalize_newlines"] : []},
    {formats: ["epub"], tools: ["doc.epub", "doc.epub_pdf"]},
    {formats: ["sqlite"], tools: ["file.index_search"]},
    {formats: ["zip", "7z", "tar", "tgz", "gz"], tools: (suffixes, count) =>
        suffixes.every(suffix => suffix === "zip") ? ["file.archive", "file.unzip"].concat(count === 1 ? ["file.verify_zip_handoff"] : []) : ["file.archive"]},
    {formats: ["csv", "tsv", "json", "xml", "yaml", "yml"], tools: (suffixes, count) => {
        if (count >= 2 && suffixes.every(suffix => suffix === "csv"))
            return (count === 2 ? ["data.csv_compare", "data.csv_join"] : []).concat(["data.csv_append_rows", "data.convert"])
        if (count === 2 && suffixes.every(suffix => suffix === "csv" || suffix === "tsv"))
            return ["data.csv_join", "data.convert"]
        if (count === 2 && suffixes.every(suffix => suffix === "json"))
            return ["data.json_compare", "data.convert"]
        if (count === 1 && (suffixes[0] === "csv" || suffixes[0] === "tsv"))
            return ["data.convert", "data.csv_split_rows", "data.csv_duplicate_keys", "data.csv_column_profile", "data.csv_unpivot", "data.csv_group"]
        if (count === 1 && suffixes[0] === "json")
            return ["data.convert", "data.json_extract_pointer"]
        return ["data.convert"]
    }},
    {formats: ["", "json"], suffixCount: 2, tools: suffixes =>
        suffixes.includes("") && suffixes.includes("json") ? ["folder.verify_hash_manifest"] : []},
    {formats: [""], suffixCount: 1, tools: ["folder.batch", "file.index", "folder.tree_inventory", "folder.extension_summary", "folder.file_hash_manifest"]},
    {formats: ["txt"], tools: (_, count) => ["text.clean", "text.encoding"].concat(count >= 2 ? ["text.join_with_index"] : ["text.normalize_newlines", "text.extract_lines", "text.number_lines", "text.find_context"])}
]

function recommendations(suffixes, count, tools) {
    if (!count)
        return []
    const rule = recommendationRules.find(entry =>
        (entry.suffixCount === undefined || entry.suffixCount === suffixes.length) &&
        suffixes.every(suffix => entry.formats.includes(suffix)))
    if (!rule)
        return []
    const ids = typeof rule.tools === "function" ? rule.tools(suffixes, count) : rule.tools
    return ids.map(id => tools.find(tool => tool.id === id)).filter(tool =>
        tool && !(tool.missing_engines || []).length && count >= tool.minimum &&
        (!tool.maximum || count <= tool.maximum))
}
