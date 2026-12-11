.pragma library

// Ordered for the workspace menu and command index. Section shortcut order
// is separate from the catalog's one-primary-category rule.
const workspaces = [
    {id: "image", label: "图片工作台", glyph: "image", section: "图片", shortcut: 0, route: "image"},
    {id: "reader", label: "PDF 阅读与批注", glyph: "file", section: "PDF", shortcut: 1, route: "reader"},
    {id: "pages", label: "PDF 页面工作台", glyph: "file", section: "PDF", shortcut: 0, route: "pages"},
    {id: "pdf", label: "PDF 转换与 OCR", section: "PDF", shortcut: 2, tools: [
        "pdf.docx", "pdf.scan_library", "pdf.table_xlsx", "pdf.ocr", "pdf.ocr_layout", "pdf.clean_scan",
        "pdf.visual_docx", "pdf.text_compare", "pdf.compare", "pdf.render", "pdf.text", "pdf.from_images"]},
    {id: "video", label: "视频工作台", section: "视频", shortcut: 0, tools: [
        "video.timeline", "video.convert", "video.target_size", "video.trim", "video.frames",
        "video.contact_sheet", "video.gif", "video.remux", "subtitle.extract", "subtitle.embed", "subtitle.image_ocr"]},
    {id: "audio", label: "音频与字幕", section: "音频", shortcut: 0, tools: [
        "audio.timeline", "subtitle.edit", "audio.transcribe", "audio.silence", "audio.convert", "audio.volume",
        "audio.denoise", "audio.concat", "audio.split", "audio.mix", "audio.tags", "audio.center_cut",
        "subtitle.extract", "subtitle.embed", "subtitle.convert", "subtitle.shift"]},
    {id: "documents", label: "文档工作台", section: "办公文档", shortcut: 0, tools: [
        "doc.markdown", "doc.pdf", "doc.office_convert", "doc.epub", "doc.sheet_to_word", "doc.epub_pdf",
        "doc.template", "text.encoding", "text.diff", "text.clean"]},
    {id: "data", label: "数据与开发者工具", section: "文本与数据", shortcut: 0, tools: [
        "data.convert", "data.table", "text.detect_encoding", "text.regex", "text.diff", "text.encoding",
        "data.json", "data.csv_json", "data.json_csv", "file.hash"]},
    {id: "files", label: "文件与归档", section: "文件管理", shortcut: 0, tools: [
        "file.dedupe_collection", "file.similar_images", "file.rename", "file.archive", "file.inspect_asset",
        "file.duplicates", "file.compare", "file.large", "file.empty_dirs", "file.zip", "file.unzip",
        "file.index", "file.index_search", "file.identify", "file.organize", "file.organize_undo", "file.compare_versions"]},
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
        .concat(suffixes.every(suffix => suffix === "docx") ? ["privacy.docx_text"] : [])},
    {formats: ["gif"], tools: ["image.animation", "image.privacy_clean"]},
    {formats: workbenchImages, tools: suffixes => ["image.compress", "image.convert", "pdf.from_images"]
        .concat(suffixes.every(suffix => suffix !== "ico") ? ["image.privacy_clean"] : [])
        .concat(suffixes.every(suffix => suffix === "tif" || suffix === "tiff") ? ["image.tiff_pages"] : [])
        .concat(["image.ocr", "image.id_photo", "image.region_ocr", "image.denoise"])},
    {formats: ["pdf"], tools: (_, count) => (count > 1 ? ["pdf.merge"] : []).concat([
        "pdf.scan_library", "pdf.compose", "pdf.compress_target", "pdf.text", "pdf.number", "pdf.watermark",
        "pdf.crop", "pdf.clean_scan", "pdf.compare", "pdf.docx", "pdf.ocr_layout", "pdf.text_compare"])},
    {formats: ["pdf"].concat(workbenchImages), tools: ["pdf.compose"]},
    {formats: video, tools: ["video.convert", "video.target_size", "video.frames", "audio.convert",
        "video.timeline", "subtitle.extract", "video.remux"]},
    {formats: ["srt", "vtt"], tools: ["subtitle.convert", "subtitle.shift", "subtitle.transcript", "subtitle.edit"]},
    {formats: audio, tools: (suffixes, count) => ["audio.convert", "audio.concat", "audio.silence",
        "audio.transcribe", "audio.timeline", "audio.mix"].concat(
        count === 1 && ["mp3", "m4a", "flac"].includes(suffixes[0]) ? ["audio.tags"] : [])},
    {formats: ["md", "markdown"], tools: ["doc.markdown"]},
    {formats: ["epub"], tools: ["doc.epub", "doc.epub_pdf"]},
    {formats: ["sqlite"], tools: ["file.index_search"]},
    {formats: ["zip", "7z", "tar", "tgz", "gz"], tools: suffixes =>
        suffixes.every(suffix => suffix === "zip") ? ["file.archive", "file.unzip"] : ["file.archive"]},
    {formats: ["csv", "tsv", "json", "xml", "yaml", "yml"], tools: ["data.convert"]},
    {formats: [""], suffixCount: 1, tools: ["folder.batch", "file.index"]},
    {formats: ["txt"], tools: ["text.clean", "text.encoding"]}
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
