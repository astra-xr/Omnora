import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs
import QtQuick.Shapes
import QtCore
import "ToolSearch.js" as ToolSearch

ApplicationWindow {
    id: root
    width: 1180; height: 790; minimumWidth: 684; minimumHeight: 510
    title: Qt.application.displayName
    property bool immersiveFrame: windowsFrameSupported
    property string themeMode: "system"
    readonly property bool dark: themeMode === "system" ? backend.systemDark : themeMode === "dark"
    readonly property color panel: Theme.surface
    readonly property color canvas: Theme.canvas
    readonly property color ink: Theme.ink
    readonly property color muted: Theme.muted
    readonly property color accent: Theme.brand
    readonly property color rim: Theme.border
    property string category: "常用"
    property string page: "home"
    property string returnPage: "home"
    property string returnCategory: "常用"
    property string toolViewMode: "grid"
    property string motionMode: "system"
    property bool hoverLight: true
    property string preferredOutput: ""
    property string historyScope: "all"
    property bool navigationCollapsed: false
    property bool navigationAutomaticallySized: true
    property bool inspectorRequested: false
    property bool inspectorHidden: false
    property bool advancedExpanded: false
    readonly property bool effectiveCollapsed: navigationAutomaticallySized ? width < 805 : navigationCollapsed
    readonly property bool inspectorVisible: page === "tool" && !inspectorHidden &&
                                            (inspectorRequested || selected !== null || steps.length > 0)
    property bool workflowExpanded: false
    property bool taskCenterExpanded: backend.jobs.some(job => job.canResume === true)
    readonly property string searchQuery: page === "tasks" || page === "settings" || page === "automation" || page === "tool" ?
                                          "" : search.text.trim().toLowerCase()
    readonly property var visibleTools: filterTools(category, searchQuery)
    readonly property var toolSections: [
        {title: "PDF", icon: "file", test: tool => tool.category === "PDF"},
        {title: "图片", icon: "image", test: tool => tool.category === "图片"},
        {title: "办公文档", icon: "file", test: tool => tool.id.startsWith("doc.")},
        {title: "视频", icon: "video", test: tool => tool.category === "视频"},
        {title: "音频", icon: "audio", test: tool => tool.category === "音频"},
        {title: "文件管理", icon: "folder", test: tool => tool.category === "文件"},
        {title: "文本与数据", icon: "code", test: tool => /^(text|data)\./.test(tool.id)},
        {title: "隐私与安全", icon: "shield", test: tool => tool.category === "隐私"},
        {title: "其他工具", icon: "grid", test: tool => true}
    ]
    readonly property var availableSections: toolSections.filter(section =>
        backend.tools.some(tool => sectionFor(tool) === section.title))
    readonly property var defaultFavorites: [
        "doc.pdf", "pdf.merge", "pdf.split", "pdf.compress_target", "pdf.ocr", "image.compress",
        "image.convert", "image.ocr", "video.convert", "video.frames", "audio.convert", "file.rename"
    ]
    readonly property var featuredTools: backend.hasFavoriteOrder ? backend.favorites : defaultFavorites
    readonly property var recentToolIds: Array.from(new Set(backend.jobs.slice().reverse().map(job => job.toolId).filter(Boolean)))
    readonly property var workspaceCommands: {
        const items = [
            {id: "image", label: "图片工作台", glyph: "image"},
            {id: "reader", label: "PDF 阅读与批注", glyph: "file"},
            {id: "pages", label: "PDF 页面工作台", glyph: "file"}
        ]
        for (const id of Object.keys(workspaces))
            items.push({id, label: workspaces[id].name, glyph: iconFor(workspaces[id].tools[0])})
        items.push({id: "projects", label: "本地项目管理", glyph: "folder"})
        return items.map(item => Object.assign(item, {category: "工作台", kind: "workspace"}))
    }
    readonly property var commands: workspaceCommands.concat([
        {id: "tasks", label: "任务中心", category: "操作", glyph: "tasks", kind: "navigation"},
        {id: "flow", label: "文件自动化工作流", category: "操作", glyph: "grid", kind: "navigation"},
        {id: "rules", label: "自动触发规则", category: "自动化", glyph: "clock", kind: "navigation"},
        {id: "favorites", label: "我的收藏", category: "操作", glyph: "star", kind: "navigation"},
        {id: "recent", label: "最近使用的工具", category: "操作", glyph: "clock", kind: "navigation"},
        {id: "presets", label: "常用预设", category: "操作", glyph: "star", kind: "navigation"},
        {id: "extensions", label: "本地插件", category: "操作", glyph: "grid", kind: "navigation"},
        {id: "settings", label: "设置", category: "操作", glyph: "settings", kind: "navigation"}
    ], backend.tools.map(tool => ({
        id: tool.id, label: tool.label, category: tool.category, glyph: iconFor(tool.id), kind: "tool", tool
    })))
    readonly property var previewTools: ["image.id_photo", "image.region_ocr", "pdf.redact", "pdf.clean_scan",
                                        "pdf.table_xlsx", "video.timeline", "audio.silence", "file.archive", "folder.batch",
                                        "audio.timeline", "subtitle.edit", "doc.markdown", "doc.epub",
                                        "file.dedupe_collection", "file.inspect_asset", "privacy.assist",
                                        "file.index_search", "file.organize", "file.compare_versions"]
    readonly property var workspaces: ({
        pdf: {name: "PDF 转换与 OCR", tools: ["pdf.docx", "pdf.scan_library", "pdf.table_xlsx", "pdf.ocr", "pdf.ocr_layout", "pdf.clean_scan",
            "pdf.visual_docx", "pdf.text_compare", "pdf.compare", "pdf.render", "pdf.text", "pdf.from_images"]},
        video: {name: "视频工作台", tools: ["video.timeline", "video.convert", "video.target_size", "video.trim",
            "video.frames", "video.contact_sheet", "video.gif", "video.remux", "subtitle.extract", "subtitle.embed",
            "subtitle.image_ocr"]},
        audio: {name: "音频与字幕", tools: ["audio.timeline", "subtitle.edit", "audio.transcribe",
            "audio.silence", "audio.convert", "audio.volume", "audio.denoise", "audio.concat", "audio.split",
            "audio.mix", "audio.tags", "audio.center_cut",
            "subtitle.extract", "subtitle.embed", "subtitle.convert", "subtitle.shift"]},
        documents: {name: "文档工作台", tools: ["doc.markdown", "doc.pdf", "doc.office_convert", "doc.epub",
            "doc.sheet_to_word", "doc.epub_pdf",
            "doc.template", "text.encoding", "text.diff", "text.clean"]},
        data: {name: "数据与开发者工具", tools: ["data.convert", "data.table", "text.detect_encoding", "text.regex",
            "text.diff", "text.encoding", "data.json", "data.csv_json", "data.json_csv", "file.hash"]},
        files: {name: "文件与归档", tools: ["file.dedupe_collection", "file.similar_images", "file.rename",
            "file.archive", "file.inspect_asset", "file.duplicates", "file.compare", "file.large", "file.empty_dirs",
            "file.zip", "file.unzip", "file.index", "file.index_search", "file.identify",
            "file.organize", "file.organize_undo", "file.compare_versions"]},
        privacy: {name: "隐私工具", tools: ["privacy.doc_metadata", "image.privacy_clean", "privacy.assist", "privacy.docx_text", "pdf.redact", "privacy.image_clean",
            "privacy.image_redact", "privacy.encrypt", "privacy.decrypt", "privacy.image_info"]}
    })
    readonly property bool hasStudioPreview: selected !== null && previewTools.includes(selected.id) &&
                                            (selected.id !== "file.archive" || !String(params.operation).startsWith("创建"))
    property var selected: null
    property var inputs: Array.from(launchFiles)
    property var params: ({})
    property var steps: []
    property string workflowNotice: ""
    readonly property var workbenchImages: ["png", "jpg", "jpeg", "webp", "bmp", "tif", "tiff", "avif", "ico"]
    readonly property var suggestions: recommendationsFor(inputs)
    readonly property var builtInPresets: [
        {name: "报名照压到 100 KB", tool: "image.compress", suffixes: workbenchImages,
         params: {format: "jpg", target_kib: "97"}, builtIn: true},
        {name: "Word 转 PDF", tool: "doc.pdf", suffixes: ["doc", "docx"], params: {}, builtIn: true},
        {name: "扫描件转可搜索 PDF", tool: "pdf.ocr", suffixes: ["pdf"], params: {language: "chi_sim+eng"}, builtIn: true},
        {name: "图片缩放、压缩并合成 PDF", suffixes: workbenchImages, builtIn: true, steps: [
            {tool: "image.resize", params: {width: "1600", height: "1600"}},
            {tool: "image.compress", params: {format: "jpg", quality: "85"}},
            {tool: "pdf.from_images", params: {}}
        ]}
    ]
    readonly property var presetCatalog: builtInPresets.concat(Array.from(backend.presets))
    readonly property var matchingPresets: presetsFor(inputs)
    readonly property bool canSavePreset: selected !== null && !selected.params.some(p => p.kind === "password")
    readonly property var editableParameters: selected ? selected.params.filter(parameter => {
        if (parameter.kind === "internal")
            return false
        if (selected.id !== "file.rename")
            return true
        if (parameter.key === "mode")
            return true
        const mode = params.mode || "number"
        const isReplacement = ["find", "replacement"].includes(parameter.key)
        return isReplacement ? mode === "replace" || mode === "regex" : mode === "number"
    }) : []
    readonly property bool selectedReady: selected !== null && !(selected.missing_engines || []).length
    readonly property var basicParameters: editableParameters.filter((param, index) =>
        index === 0 || param.kind === "password" || (index < 4 && ["format", "mode", "quality", "language", "target_kib", "pages"].includes(param.key)))
    readonly property var advancedParameters: editableParameters.filter(param => !basicParameters.includes(param))
    readonly property bool inputCountValid: countFits(selected)
    readonly property bool canAddStep: selected !== null && !previewTools.includes(selected.id) && steps.length < 32
                                       && !selected.params.some(p => p.kind === "password")
    readonly property var workflowTools: steps.map(step => backend.tools.find(tool => tool.id === step.tool))
    readonly property var workflowMissing: workflowTools.reduce((missing, tool) => {
        for (let engine of (tool ? tool.missing_engines || [] : [])) {
            if (!missing.includes(engine))
                missing.push(engine)
        }
        return missing
    }, [])
    readonly property bool workflowReady: workflowTools.length > 0 && workflowTools.every(tool => !!tool)
                                          && workflowMissing.length === 0 && countFits(workflowTools[0])
    color: canvas
    font.family: desktopFontFamily
    font.pixelSize: 13
    palette.window: canvas
    palette.base: panel
    palette.text: ink
    palette.windowText: ink
    palette.buttonText: ink
    palette.button: panel
    palette.highlight: accent
    palette.mid: rim
    palette.dark: rim
    palette.light: Theme.hover
    palette.alternateBase: Theme.sidebar
    palette.placeholderText: muted
    palette.highlightedText: dark ? "#111217" : "#ffffff"
    Settings {
        category: "Appearance"
        property alias mode: root.themeMode
        property alias collapsed: root.navigationCollapsed
        property alias automaticSizing: root.navigationAutomaticallySized
        property alias catalogue: root.toolViewMode
        property alias motion: root.motionMode
        property alias light: root.hoverLight
    }
    Settings { category: "Output"; property alias directory: root.preferredOutput }
    Binding { target: Theme; property: "reduceMotion"; value: root.motionMode === "reduce" || (root.motionMode === "system" && systemReducesMotion) }
    Binding { target: Theme; property: "hoverLight"; value: root.hoverLight }
    onDarkChanged: Theme.dark = dark
    Component.onCompleted: Theme.dark = dark
    background: Rectangle {
        color: root.canvas
        Rectangle {
            anchors.fill: parent
            visible: root.immersiveFrame && root.visibility === Window.Windowed
            color: "transparent"
            border.color: root.rim
        }
    }

    function sectionFor(tool) {
        return toolSections.find(section => section.test(tool)).title
    }

    function filterTools(sectionName, query) {
        const tools = Array.from(backend.tools)
        if (query)
            return ToolSearch.rank(tools, query)
        if (sectionName === "常用" || sectionName === "收藏")
            return (sectionName === "常用" ? featuredTools.slice(0, 6) : featuredTools)
                .map(id => tools.find(tool => tool.id === id)).filter(Boolean)
        if (sectionName === "最近使用")
            return recentToolIds.map(id => tools.find(tool => tool.id === id)).filter(Boolean)
        return tools.filter(tool => sectionFor(tool) === sectionName)
    }

    function commandSuggestions() {
        const byId = new Map(commands.filter(entry => entry.kind === "tool").map(entry => [entry.id, entry]))
        const recent = recentToolIds.slice(0, 4).map(id => byId.get(id)).filter(Boolean)
            .map(entry => Object.assign({}, entry, {category: "最近使用"}))
        const used = new Set(recent.map(entry => entry.id))
        const saved = featuredTools.slice(0, 6).filter(id => !used.has(id)).map(id => byId.get(id)).filter(Boolean)
            .map(entry => Object.assign({}, entry, {category: "收藏"}))
        return recent.concat(saved, commands.filter(entry => entry.kind !== "tool"))
    }

    function activateSearch(text) {
        if (!text.trim()) {
            commandPalette.show("")
            return
        }
        const entries = ToolSearch.rank(commands, text)
        if (entries.length)
            runCommand(entries[0])
        else
            commandPalette.show(text)
    }

    function showCategory(name) {
        category = name === "全部工具" ? (availableSections[0]?.title || "PDF") : name
        page = name === "常用" ? "home" : "catalog"
        search.clear()
    }

    function showAutomation() {
        search.clear()
        page = "automation"
    }

    function openPrivacy() {
        imagePrivacy.show(inputs, output.text)
    }

    function iconFor(id) {
        const group = id.split(".")[0]
        return ({image: "image", pdf: "file", doc: "file", video: "video", subtitle: "audio", audio: "audio",
                 file: "folder", folder: "folder", privacy: "shield", data: "code", text: "code"})[group] || "file"
    }

    function openWorkspace(id) {
        if (id === "image") openImageWorkbench()
        else if (id === "reader") openPdfReader()
        else if (id === "pages") openWorkbench()
        else if (id === "projects") projectWorkbench.show(inputs)
        else openToolWorkspace(id)
    }

    function runCommand(entry) {
        if (entry.kind === "workflowFavorite") localLibrary.showFavoriteCommand(entry.libraryId, entry.path)
        else if (entry.kind === "workspace") openWorkspace(entry.id)
        else if (entry.kind === "tool") {
            chooseTool(entry.tool)
        } else if (entry.id === "tasks") showTasks()
        else if (entry.id === "flow") flowEditor.show(inputs, output.text)
        else if (entry.id === "rules") flowEditor.showRules(inputs, output.text)
        else if (entry.id === "favorites") showCategory("收藏")
        else if (entry.id === "recent") showCategory("最近使用")
        else if (entry.id === "presets") presetManager.open()
        else if (entry.id === "extensions") extensionManager.show(inputs, output.text)
        else showSettings("general")
    }

    function showTasks() {
        search.clear()
        page = "tasks"
        historyScope = "all"
        taskCenterExpanded = true
    }

    function reopenTool(id) {
        const tool = backend.tools.find(entry => entry.id === id)
        if (tool)
            chooseTool(tool)
    }

    function workspacesFor(section) {
        const chosen = ({
            "PDF": ["pages", "reader", "pdf"],
            "图片": ["image"],
            "办公文档": ["documents"],
            "视频": ["video"],
            "音频": ["audio"],
            "文件管理": ["files", "projects"],
            "文本与数据": ["data"],
            "隐私与安全": ["privacy"]
        })[section] || []
        return chosen.map(id => workspaceCommands.find(entry => entry.id === id)).filter(Boolean)
    }

    function sizeLabel(bytes) {
        if (bytes === undefined || bytes < 0) return ""
        if (bytes < 1024) return bytes + " B"
        if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + " KiB"
        return (bytes / (1024 * 1024)).toFixed(1) + " MiB"
    }

    function unsupportedFormats() {
        const types = Array.from(new Set(backend.inputSuffixes(inputs))).filter(Boolean).slice(0, 6)
        return types.length ? "（" + types.map(type => "." + type).join("、") + "）" : ""
    }

    function showSettings(section) {
        search.clear()
        page = "settings"
        appearanceSettings.section = section
    }

    function toggleFavorite(id) {
        const current = featuredTools.slice()
        const index = current.indexOf(id)
        if (index >= 0)
            current.splice(index, 1)
        else if (index < 0 && current.length < 12)
            current.push(id)
        else {
            workflowNotice = "最多收藏 12 项，可在「编辑收藏」调整顺序或移除。"
            return
        }
        if (!backend.setFavorites(current))
            workflowNotice = "无法保存常用工具"
    }

    function countFits(tool) {
        return !!tool && inputs.length >= tool.minimum && (!tool.maximum || inputs.length <= tool.maximum)
    }

    function addUrls(urls) {
        const paths = inputs.slice()
        const known = new Set(paths)
        let accepted = false
        for (let url of urls) {
            const path = backend.localPath(url)
            if (!path)
                continue
            accepted = true
            if (!known.has(path)) {
                known.add(path)
                paths.push(path)
            }
        }
        if (paths.length !== inputs.length)
            inputs = paths
        return accepted
    }

    function pasteClipboardInput() {
        const result = backend.pasteClipboardInput()
        if (result.error || !result.path) {
            workflowNotice = result.error || "无法导入剪贴板"
            return false
        }
        inputs = inputs.concat([result.path])
        workflowNotice = "已添加剪贴板临时副本，退出万象后不能复用"
        return true
    }

    function moveInput(from, to) {
        if (from < 0 || from >= inputs.length || to < 0 || to >= inputs.length)
            return
        const reordered = inputs.slice()
        reordered.splice(to, 0, reordered.splice(from, 1)[0])
        inputs = reordered
    }

    function removeInput(index) {
        inputs = inputs.filter((_, at) => at !== index)
    }

    function previewInput(path) {
        const spec = backend.tools.find(tool => tool.id === "file.inspect_asset")
        if (spec && !backend.inspecting)
            studioPreview.show(spec, [path], {}, output.text)
    }

    property var jobPreflightResult: null
    property string jobPreflightFingerprint: ""
    readonly property string jobPreflightKey: JSON.stringify([selected ? selected.id : "", inputs, output.text])
    readonly property var currentJobPreflight: jobPreflightKey === jobPreflightFingerprint ? jobPreflightResult : null

    function checkSelectedJob() {
        if (!selected)
            return null
        jobPreflightFingerprint = jobPreflightKey
        jobPreflightResult = backend.jobPreflight([selected.id], inputs, output.text)
        return jobPreflightResult
    }

    function jobPreflightText(result) {
        if (!result)
            return ""
        const checks = []
        if (result.error)
            checks.push(result.error)
        else {
            checks.push(!result.directoryKnown ? "输出目录状态未知" :
                        result.directoryExists ? "输出目录初步检查通过" : "输出目录尚未创建，将使用现有父目录")
            checks.push(result.enginesKnown ? "所需引擎已检测" : "引擎状态尚未确认")
        }
        checks.push(result.freeKnown ? "可用空间约 " + (result.freeBytes / 1048576).toFixed(1) + " MiB" : "可用空间未知")
        if (result.estimateKnown)
            checks.push("输入约 " + (result.inputBytes / 1048576).toFixed(1) + " MiB，实际输出大小未知")
        else
            checks.push("无法估算输入总大小")
        if (result.warning)
            checks.push(result.warning)
        return checks.join("；")
    }

    function submitSelected() {
        workflowNotice = ""
        if (selected.id === "file.rename") {
            openRenamePreview()
        } else if (hasStudioPreview) {
            openStudioPreview()
        } else {
            const preflight = checkSelectedJob()
            if (preflight && preflight.error)
                return
            backend.submit(selected.id, inputs, params, output.text)
            for (const parameter of selected.params)
                if (parameter.kind === "password")
                    setParam(parameter.key, "")
            showTasks()
        }
    }

    function actionLabel(tool) {
        if (!tool) return "开始处理"
        if (tool.id === "file.rename") return "预览重命名"
        if (hasStudioPreview) return "打开预览"
        if (tool.id.endsWith(".convert") || tool.id === "doc.pdf") return "开始转换"
        if (tool.id.includes("compress")) return "开始压缩"
        if (tool.id.endsWith(".merge") || tool.id === "audio.concat") return "合并文件"
        return "开始处理"
    }

    function openRenamePreview(presetIdentity) {
        if (backend.inspecting) {
            workflowNotice = "请等待当前预览或检查结束"
            return
        }
        renamePreview.showPreview(inputs, params, output.text, presetIdentity || "")
    }

    function openStudioPreview() {
        if (!selected || backend.inspecting)
            return
        studioPreview.show(selected, inputs, params, output.text)
    }

    function recommendationsFor(paths) {
        if (!paths.length)
            return []
        const suffixes = Array.from(backend.inputSuffixes(paths))
        const office = ["docx", "doc", "xlsx", "xls", "pptx", "ppt", "odt", "ods", "odp", "rtf"]
        const video = ["mp4", "mkv", "webm", "mov", "avi", "m4v"]
        const audio = ["mp3", "wav", "flac", "aac", "ogg", "opus", "m4a"]
        let ids = []
        if (suffixes.every(suffix => office.includes(suffix))) {
            ids = ["doc.pdf"]
            if (suffixes.every(suffix => suffix === "xlsx"))
                ids.push("doc.sheet_to_word")
            if (suffixes.every(suffix => suffix === "docx"))
                ids.push("privacy.docx_text")
        }
        else if (suffixes.every(suffix => suffix === "gif"))
            ids = ["image.animation", "image.privacy_clean"]
        else if (suffixes.every(suffix => workbenchImages.includes(suffix)))
            ids = ["image.compress", "image.convert", "pdf.from_images"]
                .concat(suffixes.every(suffix => suffix !== "ico") ? ["image.privacy_clean"] : [])
                .concat(suffixes.every(suffix => suffix === "tif" || suffix === "tiff") ? ["image.tiff_pages"] : [])
                .concat(["image.ocr", "image.id_photo", "image.region_ocr", "image.denoise"])
        else if (suffixes.every(suffix => suffix === "pdf"))
            ids = (paths.length > 1 ? ["pdf.merge"] : []).concat(["pdf.scan_library", "pdf.compose", "pdf.compress_target", "pdf.text", "pdf.number", "pdf.watermark", "pdf.crop", "pdf.clean_scan", "pdf.compare",
                   "pdf.docx", "pdf.ocr_layout", "pdf.text_compare"])
        else if (suffixes.every(suffix => suffix === "pdf" || workbenchImages.includes(suffix)))
            ids = ["pdf.compose"]
        else if (suffixes.every(suffix => video.includes(suffix)))
            ids = ["video.convert", "video.target_size", "video.frames", "audio.convert", "video.timeline", "subtitle.extract", "video.remux"]
        else if (suffixes.every(suffix => suffix === "srt" || suffix === "vtt"))
            ids = ["subtitle.convert", "subtitle.shift", "subtitle.transcript", "subtitle.edit"]
        else if (suffixes.every(suffix => audio.includes(suffix))) {
            ids = ["audio.convert", "audio.concat", "audio.silence", "audio.transcribe", "audio.timeline", "audio.mix"]
            if (paths.length === 1 && ["mp3", "m4a", "flac"].includes(suffixes[0]))
                ids.push("audio.tags")
        }
        else if (suffixes.every(suffix => ["md", "markdown"].includes(suffix)))
            ids = ["doc.markdown"]
        else if (suffixes.every(suffix => suffix === "epub"))
            ids = ["doc.epub", "doc.epub_pdf"]
        else if (suffixes.every(suffix => suffix === "sqlite"))
            ids = ["file.index_search"]
        else if (suffixes.every(suffix => ["zip", "7z", "tar", "tgz", "gz"].includes(suffix)))
            ids = ["file.archive", "file.unzip"].filter(id => id !== "file.unzip" || suffixes.every(suffix => suffix === "zip"))
        else if (suffixes.every(suffix => ["csv", "tsv", "json", "xml", "yaml", "yml"].includes(suffix)))
            ids = ["data.convert"]
        else if (suffixes.length === 1 && suffixes[0] === "")
            ids = ["folder.batch", "file.index"]
        else if (suffixes.every(suffix => suffix === "txt"))
            ids = ["text.clean", "text.encoding"]

        return ids.map(id => backend.tools.find(tool => tool.id === id)).filter(tool =>
            tool && !(tool.missing_engines || []).length && paths.length >= tool.minimum &&
            (!tool.maximum || paths.length <= tool.maximum))
    }

    function openWorkbench() {
        pdfWorkbench.open()
        const suffixes = backend.inputSuffixes(inputs)
        pdfWorkbench.importPaths(inputs.filter((path, i) => suffixes[i] === "pdf" || workbenchImages.includes(suffixes[i])))
    }

    function openPresets() {
        presetManager.open()
    }

    function openToolWorkspace(kind) {
        const spec = workspaces[kind]
        if (spec)
            toolWorkspace.show(spec.name, spec.tools, inputs)
    }

    function openImageWorkbench() {
        imageWorkbench.open()
        const suffixes = backend.inputSuffixes(inputs)
        const index = suffixes.findIndex(suffix => workbenchImages.includes(suffix) || ["gif", "heic", "heif"].includes(suffix))
        if (index >= 0)
            imageWorkbench.openImage(inputs[index])
    }

    function openPdfReader() {
        pdfReader.open()
        const index = backend.inputSuffixes(inputs).indexOf("pdf")
        if (index >= 0)
            pdfReader.openDocument(inputs[index])
    }

    function showMissingEngines() {
        if (engineSettings.item)
            engineSettings.item.open()
        else
            workflowNotice = "内置引擎不可用，请重新安装万象"
    }

    function useSuggestion(tool) {
        chooseTool(tool)
    }

    function presetTools(preset) {
        const ids = preset.steps ? Array.from(preset.steps).map(step => step.tool) : [preset.tool]
        return ids.map(id => backend.tools.find(tool => tool.id === id))
    }

    function presetMissing(tools) {
        const missing = []
        for (const tool of tools)
            for (const engine of (tool ? tool.missing_engines || [] : []))
                if (!missing.includes(engine))
                    missing.push(engine)
        return missing
    }

    function presetFits(preset, tools, paths, suffixes) {
        const expected = Array.from(preset.suffixes || [])
        const first = tools[0]
        return !!first && tools.every(tool => !!tool) && paths.length >= first.minimum &&
               (!first.maximum || paths.length <= first.maximum) &&
               (!expected.length || suffixes.every(suffix => expected.includes(suffix)))
    }

    function presetsFor(paths) {
        const suffixes = Array.from(backend.inputSuffixes(paths))
        return presetCatalog.filter(preset => preset.suffixes.length > 0 &&
            presetFits(preset, presetTools(preset), paths, suffixes))
    }

    function presetIdentity(preset) {
        function canonical(value) {
            if (Array.isArray(value)) return value.map(canonical)
            if (value !== null && typeof value === "object")
                return Object.keys(value).sort().map(key => [key, canonical(value[key])])
            return value
        }
        return JSON.stringify(canonical({
            name: preset.name,
            builtIn: !!preset.builtIn,
            tool: preset.tool || "",
            steps: preset.steps || [],
            params: preset.params || {},
            suffixes: Array.from(preset.suffixes || [])
        }))
    }

    function runPreset(preset) {
        const tools = presetTools(preset)
        if (!presetFits(preset, tools, inputs, Array.from(backend.inputSuffixes(inputs)))) {
            workflowNotice = "当前输入与预设不匹配"
            return
        }
        if (!output.text.trim()) {
            workflowNotice = "请选择输出目录"
            return
        }
        if (presetMissing(tools).length) {
            presetManager.close()
            showMissingEngines()
            return
        }
        const identity = presetIdentity(preset)
        if (preset.steps) {
            if (!backend.submitPreset(identity, "", preset.steps, inputs, {}, output.text))
                workflowNotice = "未能启动所选工作流预设"
            presetManager.close()
            return
        }
        const tool = tools[0]
        useSuggestion(tool)
        const values = {}
        for (const parameter of tool.params)
            values[parameter.key] = preset.params[parameter.key] ?? parameter.default
        params = values
        presetManager.close()
        if (tool.id === "file.rename")
            openRenamePreview(identity)
        else if (!backend.submitPreset(identity, tool.id, [], inputs, values, output.text))
            workflowNotice = "未能启动所选预设"
    }

    function chooseTool(tool) {
        if (tool.id === "image.privacy_clean" && !(tool.missing_engines || []).length) {
            openPrivacy()
            return
        }
        if (tool.id === "pdf.compose") {
            if ((tool.missing_engines || []).length)
                workflowNotice = "页面工作台需要 " + tool.missing_engines.join("、")
            else
                openWorkbench()
            return
        }
        if (page !== "tool") {
            returnPage = page
            returnCategory = category
        }
        page = "tool"
        inspectorHidden = false
        if (selected && selected.id === tool.id)
            return
        selected = tool
        advancedExpanded = false
        const defaults = {}
        for (let parameter of tool.params)
            defaults[parameter.key] = parameter.default
        params = defaults
    }

    function closeTool() {
        page = returnPage
        category = returnCategory
        inspectorRequested = false
    }

    function setParam(k,v){let p=Object.assign({},params);p[k]=v;params=p}
    function addStep() {
        if (!canAddStep) return
        steps = steps.concat([{tool: selected.id, params: Object.assign({}, params)}])
        workflowExpanded = true
        workflowNotice = "已添加工作流步骤"
    }
    function loadWorkflow(text) {
        try {
            let value = JSON.parse(text)
            if (!Array.isArray(value) || value.length < 1 || value.length > 32)
                throw Error("工作流需要 1–32 个步骤")
            for (let step of value) {
                let tool = step && backend.tools.find(t => t.id === step.tool)
                if (!tool || tool.params.some(p => p.kind === "password"))
                    throw Error("工作流包含未知工具或密码工具")
                if (step.params !== undefined && (step.params === null || typeof step.params !== "object"
                        || Array.isArray(step.params) || Object.keys(step.params).some(k => !tool.params.some(p => p.key === k))))
                    throw Error("工作流包含无效参数")
            }
            steps = value.map(step => ({tool: step.tool, params: step.params || {}}))
            workflowExpanded = true
            workflowNotice = "已载入工作流"
        } catch (error) {
            workflowNotice = String(error)
        }
    }
    Connections {
        target: backend
        function onStatusChanged() { root.workflowNotice = "" }
        function onBusyChanged() { if (backend.busy) root.taskCenterExpanded = true }
        function onToolsChanged() {
            if (root.selected) root.selected = backend.tools.find(t => t.id === root.selected.id) || null
        }
    }
    FileDialog { id: files; fileMode: FileDialog.OpenFiles; onAccepted: root.addUrls(selectedFiles) }
    FolderDialog { id: folder; onAccepted: root.addUrls([selectedFolder]) }
    FolderDialog { id: outputFolder; onAccepted: output.text=backend.localPath(selectedFolder) }
    FileDialog {
        id: openWorkflowFile
        title: "打开工作流"
        nameFilters: ["工作流 JSON (*.json)"]
        onAccepted: {
            let text = backend.readWorkflow(selectedFile)
            if (text.length) {
                workflowText.text = text
                root.loadWorkflow(text)
            }
        }
    }
    FileDialog {
        id: saveWorkflowFile
        title: "保存工作流"
        fileMode: FileDialog.SaveFile
        defaultSuffix: "json"
        nameFilters: ["工作流 JSON (*.json)"]
        onAccepted: {
            if (backend.writeWorkflow(selectedFile, JSON.stringify(root.steps, null, 2)))
                root.workflowNotice = "已保存工作流"
        }
    }
    PdfWorkbench {
        id: pdfWorkbench
        objectName: "pdfWorkbench"
        controller: backend
        outputDirectory: output.text
        onOutputDirectorySelected: function(directory) { output.text = directory }
    }
    ImageWorkbench {
        id: imageWorkbench
        objectName: "imageWorkbench"
        controller: backend
        outputDirectory: output.text
        onOutputDirectorySelected: directory => output.text = directory
    }
    PdfReader {
        id: pdfReader
        objectName: "pdfReader"
        controller: backend
        outputDirectory: output.text
        onOutputDirectorySelected: directory => output.text = directory
    }
    Loader {
        id: engineSettings
        active: !backend.hasBundledEngines
        sourceComponent: EngineSettings {
            objectName: "engineSettings"
            parent: root.contentItem
            controller: backend
        }
    }
    RenamePreview { id: renamePreview; objectName: "renamePreview"; controller: backend }
    StudioPreview {
        id: studioPreview
        controller: backend
        onIndexedPdfRequested: (path, page) => {
            pdfReader.open()
            pdfReader.openDocumentAt(path, page)
        }
    }
    ToolWorkspace {
        id: toolWorkspace
        objectName: "toolWorkspace"
        controller: backend
        outputDirectory: output.text
        onOutputDirectorySelected: directory => output.text = directory
        onOperationRequested: (spec, paths, parameters) => {
            close()
            if (spec.id === "image.privacy_clean")
                imagePrivacy.show(paths, output.text)
            else if (spec.id === "file.rename")
                renamePreview.showPreview(paths, parameters, output.text)
            else if (root.previewTools.includes(spec.id) &&
                     !(spec.id === "file.archive" && String(parameters.operation).startsWith("创建")))
                studioPreview.show(spec, paths, parameters, output.text)
            else
                backend.submit(spec.id, paths, parameters, output.text)
        }
    }
    ProjectWorkbench {
        id: projectWorkbench
        objectName: "projectWorkbench"
        controller: backend
        libraryView: localLibrary
        onInputsActivated: paths => root.inputs = paths
        onPdfPageRequested: (path, page) => {
            pdfReader.open()
            pdfReader.openDocumentAt(path, page)
        }
        onAudioRangeRequested: (path, start, end, track) => {
            studioPreview.show({id: "audio.timeline", label: "转写命中原音"}, [path],
                               {start: start, end: end, track: track}, output.text, true)
        }
        onPreviewRequested: path => {
            projectWorkbench.close()
            studioPreview.show({id: "file.inspect_asset", label: "项目文件预览"}, [path], {}, output.text)
        }
    }
    LibraryWorkbench {
        id: localLibrary
        objectName: "libraryWorkbench"
        controller: backend
        onInputsChosen: paths => { projectWorkbench.close(); projectWorkbench.inputsActivated(paths) }
        onWorkflowRequested: (scope, workflowFile) => libraryFlowPreview.showLibraryPlan(scope, workflowFile, output.text)
        onPreviewRequested: path => projectWorkbench.previewRequested(path)
        onPdfPageRequested: (path, page) => { projectWorkbench.close(); projectWorkbench.pdfPageRequested(path, page) }
        onAudioRangeRequested: (path, start, end, track) => {
            projectWorkbench.close()
            projectWorkbench.audioRangeRequested(path, start, end, track)
        }
    }
    Favorites { id: favorites; objectName: "favoriteEditor"; controller: backend; defaults: root.defaultFavorites }
    TaskResults {
        id: taskResults
        objectName: "taskResults"
        controller: backend
        outputPath: output.text
        onResultFilesChosen: function(paths) { root.inputs = paths; root.showCategory("常用") }
        onLibraryRequested: (taskId, paths) => localLibrary.showTaskResults(taskId, paths)
        onScanSearchRequested: path => studioPreview.show({id: "file.index_search", label: "搜索扫描资料"},
            [path], {query: "", scope: "content", suffix: "pdf", limit: 100}, output.text)
        onPrivacyReportRequested: (index, path) => imagePrivacy.showReport(index, path)
        onScanQualityPageRequested: (path, page) => {
            pdfReader.open()
            pdfReader.openDocumentAt(path, page)
        }
    }
    ImagePrivacy {
        id: imagePrivacy
        objectName: "imagePrivacy"
        controller: backend
        onSubmitted: root.showTasks()
    }
    TaskHistory { id: taskHistory; objectName: "taskHistory"; controller: backend }
    SurfaceDialog {
        id: presetManager
        objectName: "presetManager"
        title: "常用预设"
        anchors.centerIn: Overlay.overlay
        width: Math.min(parent.width - 36, 650)
        height: Math.min(parent.height - 36, 465)
        modal: true
        footer: RowLayout {
            Item { Layout.fillWidth: true }
            GlowButton { text: "关闭"; Layout.margins: 8; onClicked: presetManager.close() }
        }
        property string notice: ""
        onOpened: {
            notice = ""
            presetName.clear()
        }

        contentItem: ColumnLayout {
            spacing: 8
            Label {
                Layout.fillWidth: true
                text: "仅统计当前保留的完成记录。更新前没有预设来源记录。"
                color: Theme.muted
                wrapMode: Text.WordWrap
            }
            ListView {
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                model: root.presetCatalog
                delegate: RowLayout {
                    required property var modelData
                    readonly property var tools: root.presetTools(modelData)
                    width: ListView.view.width
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 0
                        Label { text: modelData.name + (modelData.steps ? " · " + modelData.steps.length + " 步" : ""); textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight }
                        Label {
                            text: favorites.usageLabel("presetUsageKey", backend.presetUsageKey(root.presetIdentity(modelData)))
                            Layout.fillWidth: true
                            color: Theme.muted
                            font.pixelSize: 11
                            elide: Text.ElideRight
                        }
                    }
                    GlowButton {
                        text: !root.presetMissing(tools).length ? "运行" :
                              backend.hasBundledEngines ? "引擎不可用" : "配置引擎"
                        enabled: root.presetFits(modelData, tools, root.inputs,
                                                Array.from(backend.inputSuffixes(root.inputs))) && output.text.trim() !== ""
                        onClicked: root.runPreset(modelData)
                    }
                    GlowButton {
                        text: "移除"
                        visible: !modelData.builtIn
                        onClicked: presetManager.notice = backend.removePreset(modelData.name)
                    }
                }
                ScrollBar.vertical: ScrollBar {}
            }
            RowLayout {
                Layout.fillWidth: true
                TextField {
                    id: presetName
                    Layout.fillWidth: true
                    enabled: root.canSavePreset || root.steps.length > 0
                    placeholderText: "预设名称"
                    maximumLength: 40
                }
                GlowButton {
                    text: "保存当前参数"
                    enabled: root.canSavePreset && presetName.text.trim() !== ""
                    onClicked: {
                        const error = backend.savePreset(presetName.text, root.selected.id, root.params, root.inputs)
                        presetManager.notice = error || "已保存预设"
                        if (!error)
                            presetName.clear()
                    }
                }
                GlowButton {
                    text: "保存当前工作流"
                    enabled: root.steps.length > 0 && presetName.text.trim() !== ""
                    onClicked: {
                        const error = backend.saveWorkflowPreset(presetName.text, root.steps, root.inputs)
                        presetManager.notice = error || "已保存工作流预设"
                        if (!error)
                            presetName.clear()
                    }
                }
            }
            Label { Layout.fillWidth: true; text: presetManager.notice; visible: text !== ""; wrapMode: Text.Wrap }
        }
    }

    FlowEditor { id: flowEditor; controller: backend }
    FlowPreview {
        id: libraryFlowPreview
        objectName: "libraryFlowPreview"
        onFavoritesChanged: localLibrary.refresh()
        controller: backend
        onSubmitted: { localLibrary.close(); projectWorkbench.close(); root.showTasks() }
    }
    ExtensionManager {
        id: extensionManager
        objectName: "extensionManager"
        controller: backend
        onSubmitted: root.showTasks()
    }
    AppearanceSettings {
        id: appearanceSettings
        parent: settingsHost
        anchors.fill: parent
        controller: backend
        themeMode: root.themeMode
        motionMode: root.motionMode
        hoverLight: root.hoverLight
        preferredOutput: root.preferredOutput
        canUseTray: trayAvailable
        onThemeSelected: mode => root.themeMode = mode
        onMotionSelected: mode => root.motionMode = mode
        onHoverSelected: enabled => root.hoverLight = enabled
        onOutputSelected: directory => { root.preferredOutput = directory; output.text = directory || backend.outputDefault }
        onOpenEngines: root.showMissingEngines()
        onManagePlugins: extensionManager.show(root.inputs, output.text)
        onClearHistory: clearHistoryPrompt.open()
    }
    CommandPalette {
        id: commandPalette
        objectName: "commandPalette"
        entries: query.trim() ? root.commands : root.commandSuggestions()
        onOpeningPalette: {
            const catalog = backend.libraryView()
            favoriteEntries = ToolSearch.workflowFavoriteCommands(catalog.libraries)
        }
        onClosed: favoriteEntries = []
        onChosen: entry => root.runCommand(entry)
    }
    Shortcut {
        sequence: "Ctrl+K"
        enabled: !commandPalette.visible
        onActivated: commandPalette.show(search.text)
    }
    SurfaceDialog {
        id: clearHistoryPrompt
        title: "清除任务历史"
        width: Math.min(360, parent.width - 32)
        anchors.centerIn: Overlay.overlay
        modal: true
        contentItem: Label { text: "清除任务记录后，源文件和导出的结果仍会保留。"; wrapMode: Text.Wrap }
        footer: RowLayout {
            Item { Layout.fillWidth: true }
            GlowButton { text: "取消"; quiet: true; onClicked: clearHistoryPrompt.close() }
            GlowButton {
                text: "清除记录"; destructive: true; Layout.margins: 8
                enabled: !backend.busy
                onClicked: { backend.clearHistory(); clearHistoryPrompt.close() }
            }
        }
    }

    property bool closingFromTray: false
    onClosing: function(close) {
        if (pdfReader.visible && pdfReader.dirty) {
            close.accepted = false
            pdfReader.leave()
        } else if (trayAvailable && backend.keepInTray && !closingFromTray && backend.flowRule().writable) {
            close.accepted = false
            root.hide()
        } else if (backend.busy || backend.inspecting) {
            close.accepted = false
            root.workflowNotice = "请先取消或等待当前任务结束再关闭"
        }
    }
    header: Item {
        height: 53
        Rectangle {
            anchors.fill: parent
            anchors.margins: root.visibility === Window.Windowed ? 1 : 0
            anchors.bottomMargin: 0
            color: Theme.sidebar
            Rectangle {
                anchors { bottom: parent.bottom; left: parent.left; right: parent.right }
                height: 1
                color: Theme.border
            }
        }
        HoverHandler { id: chromePointer; enabled: Theme.hoverLight }
        Shape {
            anchors.fill: parent
            visible: Theme.hoverLight && chromePointer.hovered
            ShapePath {
                strokeWidth: -1
                fillGradient: RadialGradient {
                    centerX: chromePointer.point.position.x
                    centerY: chromePointer.point.position.y
                    centerRadius: 124
                    focalX: centerX
                    focalY: centerY
                    GradientStop { position: 0; color: Qt.rgba(Theme.brand.r, Theme.brand.g, Theme.brand.b, Theme.dark ? 0.09 : 0.065) }
                    GradientStop { position: 1; color: "transparent" }
                }
                startX: 0; startY: 0
                PathLine { x: root.width; y: 0 }
                PathLine { x: root.width; y: 53 }
                PathLine { x: 0; y: 53 }
                PathLine { x: 0; y: 0 }
            }
        }
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 13
            anchors.rightMargin: 9
            spacing: 9
            GlowButton {
                glyph: "panels"; compact: true; quiet: true
                Accessible.name: root.effectiveCollapsed ? "展开导航栏" : "收起导航栏"
                ToolTip.text: Accessible.name; ToolTip.visible: hovered
                onClicked: {
                    root.navigationCollapsed = !root.effectiveCollapsed
                    root.navigationAutomaticallySized = false
                }
            }
            Item {
                objectName: "windowDragArea"
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumWidth: brand.implicitWidth + 20
                enabled: !projectWorkbench.visible && !localLibrary.visible && !toolWorkspace.visible && !imageWorkbench.visible &&
                         !pdfReader.visible && !pdfWorkbench.visible && !presetManager.visible && !renamePreview.visible &&
                         !studioPreview.visible && !favorites.visible && !taskResults.visible && !taskHistory.visible &&
                         !commandPalette.visible && !clearHistoryPrompt.visible && !flowEditor.visible &&
                         !extensionManager.visible && !imagePrivacy.visible &&
                         !(engineSettings.item && engineSettings.item.visible)
                RowLayout {
                    id: brand
                    anchors.left: parent.left
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 8
                    Image {
                        Layout.preferredWidth: 25
                        Layout.preferredHeight: 25
                        source: "qrc:/branding/formabox.png"
                        fillMode: Image.PreserveAspectFit
                        mipmap: true
                    }
                    Label { text: "万象"; font.pixelSize: 16; font.weight: Font.DemiBold }
                    Label { text: "Omnora"; color: Theme.muted; font.pixelSize: 11 }
                }
            }
            Rectangle {
                visible: root.page !== "home"
                Layout.preferredWidth: Math.min(355, root.width * 0.34)
                Layout.preferredHeight: 33
                radius: 7
                color: Theme.canvas
                border.color: search.activeFocus ? Theme.emphasis : Theme.border
                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 9
                    anchors.rightMargin: 4
                    spacing: 4
                    LineIcon { name: "search" }
                    TextField {
                        id: search
                        objectName: "toolSearch"
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        padding: 3
                        background: null
                        placeholderText: "搜索工具"
                        Accessible.name: "搜索全部工具"
                        selectByMouse: true
                        onTextEdited: {
                            if (root.page !== "catalog") {
                                root.category = root.availableSections[0]?.title || "PDF"
                                root.page = "catalog"
                            }
                        }
                        Keys.onDownPressed: commandPalette.show(text)
                        Keys.onEscapePressed: clear()
                        Keys.onReturnPressed: root.activateSearch(text)
                        Keys.onEnterPressed: root.activateSearch(text)
                    }
                    GlowButton {
                        quiet: true; compact: true
                        text: "Ctrl K"
                        font.pixelSize: 11
                        Accessible.name: "打开命令面板 Ctrl+K"
                        onClicked: commandPalette.show(search.text)
                    }
                }
            }
            GlowButton {
                text: "工作台"
                glyph: "grid"
                centered: false
                quiet: true
                onClicked: workbenchMenu.open()
                Menu {
                    id: workbenchMenu
                    y: parent.height + 3
                    Repeater {
                        model: root.workspaceCommands
                        delegate: MenuItem {
                            required property var modelData
                            text: modelData.label
                            onTriggered: root.openWorkspace(modelData.id)
                        }
                    }
                }
            }
            GlowButton {
                visible: root.page === "tool"
                glyph: "panels"; compact: true; quiet: true
                selected: root.inspectorVisible
                Accessible.name: "显示或收起属性面板"
                ToolTip.text: Accessible.name; ToolTip.visible: hovered
                onClicked: {
                    root.inspectorRequested = !root.inspectorVisible
                    if (!root.inspectorRequested) root.inspectorHidden = true
                    else root.inspectorHidden = false
                }
            }
            RowLayout {
                visible: root.immersiveFrame
                spacing: 2
                GlowButton {
                    objectName: "minimizeWindowButton"
                    glyph: "minimize"; quiet: true; compact: true
                    Accessible.name: "最小化窗口"
                    ToolTip.text: Accessible.name; ToolTip.visible: hovered
                    onClicked: root.showMinimized()
                }
                GlowButton {
                    objectName: "maximizeWindowButton"
                    glyph: root.visibility === Window.Maximized ? "restore" : "maximize"
                    quiet: true; compact: true
                    Accessible.name: root.visibility === Window.Maximized ? "还原窗口" : "最大化窗口"
                    ToolTip.text: Accessible.name; ToolTip.visible: hovered
                    onClicked: backend.toggleWindowMaximized(root)
                }
                GlowButton {
                    objectName: "closeWindowButton"
                    glyph: "close"; quiet: true; compact: true; destructive: true
                    Accessible.name: "关闭窗口"
                    ToolTip.text: Accessible.name; ToolTip.visible: hovered
                    onClicked: root.close()
                }
            }
        }
    }

    footer: Rectangle {
        height: 28
        color: Theme.sidebar
        Rectangle { anchors.top: parent.top; width: parent.width; height: 1; color: Theme.border }
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 12
            anchors.rightMargin: 12
            spacing: 7
            LineIcon { name: backend.busy ? "clock" : "shield"; Layout.preferredWidth: 13; Layout.preferredHeight: 13 }
            Label { text: backend.busy ? "正在处理" : "本机处理"; color: Theme.muted; font.pixelSize: 11 }
            Label {
                Layout.fillWidth: true
                text: backend.historyWarning || root.workflowNotice || backend.status
                textFormat: Text.PlainText
                color: backend.historyWarning ? Theme.warning : Theme.secondary
                font.pixelSize: 11
                elide: Text.ElideRight
                ToolTip.text: text; ToolTip.visible: truncated && statusHover.hovered
                HoverHandler { id: statusHover }
            }
        }
    }

    component Navigator: GlowButton {
        property string label: ""
        quiet: true
        compact: true
        centered: root.effectiveCollapsed
        text: root.effectiveCollapsed ? "" : label
        Layout.fillWidth: true
        Layout.preferredHeight: 33
        Accessible.name: label
        ToolTip.text: label
        ToolTip.visible: hovered && root.effectiveCollapsed
    }

    RowLayout {
        anchors.fill: parent
        anchors.margins: root.immersiveFrame ? 1 : 0
        spacing: 0
        Rectangle {
            objectName: "primaryNavigation"
            Layout.preferredWidth: root.effectiveCollapsed ? 52 : 164
            Layout.fillHeight: true
            clip: true
            color: Theme.sidebar
            Behavior on Layout.preferredWidth {
                enabled: !Theme.reduceMotion
                NumberAnimation { duration: 145; easing.type: Easing.OutCubic }
            }
            Rectangle { anchors.right: parent.right; height: parent.height; width: 1; color: Theme.border }
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 9
                spacing: 4
                Navigator { label: "首页"; glyph: "home"; selected: root.page === "home"; onClicked: root.showCategory("常用") }
                Navigator {
                    label: "全部工具"; glyph: "grid"
                    selected: root.page === "catalog" && root.category !== "收藏"
                    onClicked: root.showCategory("全部工具")
                }
                Navigator { label: "我的收藏"; glyph: "star"; selected: root.page === "catalog" && root.category === "收藏"; onClicked: root.showCategory("收藏") }
                Navigator { label: "自动化"; glyph: "code"; selected: root.page === "automation"; onClicked: root.showAutomation() }
                Navigator { label: "历史记录"; glyph: "clock"; selected: root.page === "tasks"; onClicked: root.showTasks() }
                Item { Layout.fillHeight: true }
                Navigator { label: "设置"; glyph: "settings"; selected: root.page === "settings"; onClicked: root.showSettings("general") }
            }
        }

        StackLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            currentIndex: ({home: 0, catalog: 0, tool: 1, automation: 2, tasks: 3, settings: 4})[root.page] ?? 0
            ScrollView {
                id: catalog
                objectName: "cataloguePage"
                clip: true
                contentWidth: availableWidth
                ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                ColumnLayout {
                    width: Math.max(0, Math.min(1024, catalog.availableWidth - Theme.gutter * 2))
                    x: Math.max(0, (catalog.availableWidth - width) / 2)
                    spacing: 12
                    Item { Layout.preferredHeight: root.page === "home" ? 19 : 11 }
                    Label {
                        visible: root.page === "home"
                        text: "工作台"; color: Theme.ink; font.pixelSize: 29; font.weight: Font.DemiBold
                    }
                    Rectangle {
                        visible: root.page === "home"
                        Layout.fillWidth: true
                        Layout.preferredHeight: 48
                        radius: Theme.radius
                        color: Theme.surface
                        border.color: homeSearch.activeFocus ? Theme.emphasis : Theme.border
                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 13
                            anchors.rightMargin: 7
                            spacing: 9
                            LineIcon { name: "search" }
                            TextField {
                                id: homeSearch
                                objectName: "homeToolSearch"
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                background: null
                                text: search.text
                                selectByMouse: true
                                placeholderText: "搜索工具、格式或处理需求"
                                Accessible.name: placeholderText
                                onTextEdited: search.text = text
                                Keys.onDownPressed: commandPalette.show(text)
                                Keys.onReturnPressed: root.activateSearch(text)
                                Keys.onEnterPressed: root.activateSearch(text)
                                Keys.onEscapePressed: { search.clear(); text = "" }
                            }
                            GlowButton { text: "Ctrl K"; quiet: true; compact: true; onClicked: commandPalette.show(homeSearch.text) }
                        }
                    }
                    FileDrop {
                        objectName: "homeFileDrop"
                        visible: root.page === "home" && !root.searchQuery
                        Layout.topMargin: 3
                        Layout.fillWidth: true
                        Layout.preferredHeight: Math.max(155, Math.min(208, catalog.height * 0.34))
                        controller: backend
                        count: root.inputs.length
                        prominent: true
                        onFilesRequested: files.open()
                        onFolderRequested: folder.open()
                        onClipboardRequested: root.pasteClipboardInput()
                        allowClipboard: true
                        onImported: urls => root.addUrls(urls)
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        visible: root.page === "home" && !root.searchQuery && root.inputs.length > 0
                        spacing: 5
                        RowLayout {
                            Layout.fillWidth: true
                            Label { text: "推荐操作"; font.weight: Font.DemiBold }
                            Item { Layout.fillWidth: true }
                            GlowButton { text: "清空输入"; quiet: true; compact: true; onClicked: root.inputs = [] }
                        }
                        Label {
                            Layout.fillWidth: true
                            text: "这组文件没有可直接推荐的操作" + root.unsupportedFormats()
                                  + "。可按分类选择适用的工具。"
                            visible: root.suggestions.length === 0
                            wrapMode: Text.WordWrap
                            color: Theme.secondary
                        }
                        Flow {
                            Layout.fillWidth: true
                            spacing: 5
                            Repeater {
                                model: root.suggestions.slice(0, 5)
                                delegate: GlowButton {
                                    required property var modelData
                                    compact: true; quiet: true
                                    glyph: root.iconFor(modelData.id)
                                    text: modelData.label
                                    onClicked: root.useSuggestion(modelData)
                                }
                            }
                            GlowButton {
                                text: "更多适用工具"; compact: true; quiet: true
                                visible: root.suggestions.length > 5
                                onClicked: suggestedMenu.open()
                                Menu {
                                    id: suggestedMenu
                                    Repeater {
                                        model: root.suggestions.slice(5)
                                        delegate: MenuItem {
                                            required property var modelData
                                            text: modelData.label
                                            onTriggered: root.useSuggestion(modelData)
                                        }
                                    }
                                }
                            }
                            Repeater {
                                model: root.matchingPresets.slice(0, 2)
                                delegate: GlowButton {
                                    required property var modelData
                                    compact: true; quiet: true; glyph: "star"; text: modelData.name
                                    onClicked: root.runPreset(modelData)
                                }
                            }
                        }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        Layout.topMargin: 4
                        Label {
                            text: root.searchQuery ? "搜索结果" : root.page === "home" ? "常用工具"
                                  : root.category === "收藏" ? "我的收藏"
                                  : root.category === "最近使用" ? "最近使用的工具" : "全部工具"
                            font.pixelSize: root.page === "home" ? 17 : 27
                            font.weight: Font.DemiBold
                        }
                        Item { Layout.fillWidth: true }
                        GlowButton {
                            visible: !root.searchQuery && ["常用", "收藏"].includes(root.category)
                            quiet: true; compact: true; text: "编辑收藏"
                            onClicked: favorites.open()
                        }
                        GlowButton {
                            visible: root.page === "catalog"
                            quiet: true; compact: true
                            glyph: root.toolViewMode === "list" ? "grid" : "tasks"
                            text: root.toolViewMode === "list" ? "网格" : "列表"
                            onClicked: root.toolViewMode = root.toolViewMode === "list" ? "grid" : "list"
                        }
                    }
                    Flow {
                        Layout.fillWidth: true
                        visible: root.page === "catalog" && !root.searchQuery && !["收藏", "最近使用"].includes(root.category)
                        spacing: 4
                        Repeater {
                            model: root.availableSections
                            delegate: GlowButton {
                                required property var modelData
                                text: modelData.title
                                glyph: modelData.icon
                                compact: true; quiet: true
                                selected: root.category === modelData.title
                                onClicked: root.showCategory(modelData.title)
                            }
                        }
                    }
                    Flow {
                        Layout.fillWidth: true
                        visible: root.page === "catalog" && !root.searchQuery
                        spacing: 5
                        Repeater {
                            model: root.workspacesFor(root.category)
                            delegate: GlowButton {
                                required property var modelData
                                compact: true; quiet: true
                                glyph: modelData.glyph
                                text: modelData.label
                                onClicked: root.openWorkspace(modelData.id)
                            }
                        }
                    }
                    GridLayout {
                        id: toolsView
                        Layout.fillWidth: true
                        columns: root.page === "catalog" && root.toolViewMode === "list" ? 1 :
                                 width >= 890 ? (root.page === "home" && !root.searchQuery ? 3 : 4) :
                                 width >= 650 ? 3 : width >= 390 ? 2 : 1
                        columnSpacing: 6
                        rowSpacing: 3
                        Repeater {
                            model: root.visibleTools
                            delegate: Item {
                                required property var modelData
                                Layout.fillWidth: true
                                Layout.preferredWidth: 150
                                Layout.preferredHeight: root.page === "home" && !root.searchQuery ? 37 : 53
                                readonly property bool saved: root.featuredTools.includes(modelData.id)
                                GlowButton {
                                    id: card
                                    anchors.fill: parent
                                    objectName: "toolCard-" + modelData.id
                                    glyph: root.iconFor(modelData.id)
                                    glyphSize: 17
                                    text: modelData.label
                                    caption: root.page === "home" && !root.searchQuery ? "" : modelData.description || modelData.category
                                    centered: false; quiet: true
                                    rightPadding: 35
                                    onClicked: root.chooseTool(modelData)
                                    ToolTip.visible: hovered && !!modelData.description && (text.length > 12 || !!caption)
                                    ToolTip.text: modelData.description || ""
                                }
                                GlowButton {
                                    anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                                    width: 29; height: 29
                                    glyph: "star"; quiet: true; compact: true
                                    opacity: (saved && root.page !== "home") || card.hovered || hovered || activeFocus ? 1 : 0
                                    focusPolicy: Qt.StrongFocus
                                    Accessible.name: saved ? "取消收藏 " + modelData.label : "收藏 " + modelData.label
                                    ToolTip.text: Accessible.name; ToolTip.visible: hovered
                                    onClicked: root.toggleFavorite(modelData.id)
                                }
                            }
                        }
                    }
                    Label {
                        visible: root.visibleTools.length === 0
                        Layout.fillWidth: true; Layout.preferredHeight: 62
                        horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
                        text: !backend.tools.length ? "正在加载工具…" :
                              root.category === "最近使用" && !root.searchQuery ? "暂无使用记录" :
                              ["常用", "收藏"].includes(root.category) && !root.searchQuery ? "暂无收藏" : "没有匹配的工具"
                        color: Theme.muted
                    }
                    Rectangle {
                        visible: root.page === "home" && !root.searchQuery
                        Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border
                    }
                    RowLayout {
                        visible: root.page === "home" && !root.searchQuery
                        Layout.fillWidth: true
                        Label { text: "最近处理"; font.pixelSize: 17; font.weight: Font.DemiBold }
                        Item { Layout.fillWidth: true }
                        GlowButton { quiet: true; compact: true; text: "查看历史"; onClicked: root.showTasks() }
                    }
                    TaskList {
                        visible: root.page === "home" && !root.searchQuery
                        Layout.fillWidth: true; Layout.preferredHeight: Math.max(32, Math.min(3, backend.jobs.length) * 46)
                        controller: backend
                        compact: true
                        onToolRequested: id => root.reopenTool(id)
                        onRecordsRequested: task => taskHistory.showTask(task.taskId, task.title)
                        onResultRequested: (index, directory) => taskResults.showJob(index, directory)
                    }
                    Item { Layout.preferredHeight: 13 }
                }
            }

            ColumnLayout {
                objectName: "toolPage"
                Layout.fillWidth: true; Layout.fillHeight: true
                spacing: 11
                RowLayout {
                    Layout.fillWidth: true
                    Layout.topMargin: 13; Layout.leftMargin: 17; Layout.rightMargin: 17
                    GlowButton { text: "返回"; glyph: "back"; quiet: true; onClicked: root.closeTool() }
                    Label {
                        Layout.fillWidth: true
                        text: root.selected ? root.selected.label : "工具"
                        wrapMode: Text.WordWrap; font.pixelSize: 22; font.weight: Font.DemiBold
                    }
                    GlowButton {
                        glyph: "star"; quiet: true; compact: true
                        enabled: !!root.selected
                        selected: !!root.selected && root.featuredTools.includes(root.selected.id)
                        Accessible.name: selected ? "取消收藏" : "收藏"
                        ToolTip.text: Accessible.name; ToolTip.visible: hovered
                        onClicked: root.toggleFavorite(root.selected.id)
                    }
                }
                Label {
                    Layout.fillWidth: true; Layout.leftMargin: 19; Layout.rightMargin: 19
                    text: root.selected?.description || ""
                    visible: !!text
                    wrapMode: Text.WordWrap; color: Theme.secondary
                }
                FileDrop {
                    Layout.fillWidth: true; Layout.leftMargin: 17; Layout.rightMargin: 17
                    controller: backend
                    count: root.inputs.length
                    onFilesRequested: files.open()
                    onFolderRequested: folder.open()
                    onClipboardRequested: root.pasteClipboardInput()
                    allowClipboard: true
                    onImported: urls => root.addUrls(urls)
                }
                RowLayout {
                    Layout.fillWidth: true; Layout.leftMargin: 17; Layout.rightMargin: 17
                    Label { text: "输入文件"; font.weight: Font.DemiBold }
                    Label { text: root.inputs.length; color: Theme.muted }
                    Item { Layout.fillWidth: true }
                    GlowButton { text: "清空"; compact: true; quiet: true; enabled: root.inputs.length > 0; onClicked: root.inputs = [] }
                }
                ListView {
                    id: toolInputs
                    objectName: "toolInputList"
                    Layout.fillWidth: true; Layout.fillHeight: true
                    Layout.leftMargin: 17; Layout.rightMargin: 17; Layout.bottomMargin: 12
                    clip: true; model: root.inputs
                    ScrollBar.vertical: ScrollBar {}
                    delegate: Rectangle {
                        id: inputRow
                        required property string modelData
                        required property int index
                        readonly property var info: backend.inputMetadata(modelData)
                        width: toolInputs.width - 5
                        height: 46; radius: Theme.radius; color: inputHover.hovered ? Theme.hover : "transparent"
                        HoverHandler { id: inputHover }
                        RowLayout {
                            anchors.fill: parent; anchors.leftMargin: 7; anchors.rightMargin: 5
                            LineIcon { name: inputRow.info.directory ? "folder" : "file" }
                            ColumnLayout {
                                Layout.fillWidth: true; spacing: 0
                                Label {
                                    Layout.fillWidth: true; elide: Text.ElideMiddle; textFormat: Text.PlainText
                                    text: inputRow.info.name || inputRow.modelData
                                    ToolTip.text: inputRow.modelData; ToolTip.visible: truncated && inputHover.hovered
                                }
                                Label {
                                    visible: !!text; Layout.fillWidth: true; elide: Text.ElideRight
                                    text: inputRow.info.directory ? "文件夹" :
                                          [inputRow.info.suffix, root.sizeLabel(inputRow.info.bytes)].filter(Boolean).join(" · ")
                                    color: Theme.muted; font.pixelSize: 11
                                }
                            }
                            GlowButton { text: "预览"; compact: true; quiet: true; visible: !!inputRow.info.file; enabled: !backend.inspecting; onClicked: root.previewInput(inputRow.modelData) }
                            GlowButton { text: "↑"; compact: true; quiet: true; enabled: inputRow.index > 0; Accessible.name: "上移文件"; onClicked: root.moveInput(inputRow.index, inputRow.index - 1) }
                            GlowButton { text: "↓"; compact: true; quiet: true; enabled: inputRow.index < root.inputs.length - 1; Accessible.name: "下移文件"; onClicked: root.moveInput(inputRow.index, inputRow.index + 1) }
                            GlowButton { glyph: "close"; compact: true; quiet: true; Accessible.name: "移除文件"; onClicked: root.removeInput(inputRow.index) }
                        }
                    }
                }
            }

            ScrollView {
                id: automationPage
                objectName: "automationPage"
                Layout.fillWidth: true; Layout.fillHeight: true
                contentWidth: availableWidth; clip: true
                ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                ColumnLayout {
                    width: Math.min(930, automationPage.availableWidth - 44)
                    x: (automationPage.availableWidth - width) / 2
                    spacing: 12
                    Item { Layout.preferredHeight: 14 }
                    Label { text: "自动化"; font.pixelSize: 27; font.weight: Font.DemiBold }
                    Flow {
                        Layout.fillWidth: true
                        spacing: 7
                        GlowButton { text: "打开工作流编辑器"; glyph: "code"; primary: true; onClicked: flowEditor.show(root.inputs, output.text) }
                        GlowButton { text: "自动触发规则"; glyph: "clock"; onClicked: flowEditor.showRules(root.inputs, output.text) }
                        GlowButton { text: "批量处理文件夹"; glyph: "folder"; onClicked: root.reopenTool("folder.batch") }
                        GlowButton { text: "常用预设"; glyph: "star"; quiet: true; onClicked: presetManager.open() }
                    }
                    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border }
                    Label { text: "工作流模板"; font.pixelSize: 17; font.weight: Font.DemiBold }
                    Flow {
                        Layout.fillWidth: true; spacing: 6
                        Repeater {
                            model: [
                                {name: "学习资料归档", id: "study"},
                                {name: "课程录音转写", id: "lecture"},
                                {name: "办公元数据清理", id: "metadata"},
                                {name: "办公正文脱敏与审阅", id: "redaction"},
                                {name: "PDF 与照片示例", id: "sample"}
                            ]
                            delegate: GlowButton {
                                required property var modelData
                                text: modelData.name; glyph: "file"; quiet: true
                                onClicked: flowEditor.showTemplate(root.inputs, output.text, modelData.id)
                            }
                        }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        Label { text: "自动化运行记录"; font.pixelSize: 17; font.weight: Font.DemiBold }
                        Item { Layout.fillWidth: true }
                        GlowButton { text: "查看全部"; quiet: true; compact: true; onClicked: { root.showTasks(); root.historyScope = "automation" } }
                    }
                    TaskList {
                        Layout.fillWidth: true; Layout.preferredHeight: Math.max(49, entries.length * 46)
                        controller: backend; compact: true; scope: "automation"
                        onToolRequested: id => root.reopenTool(id)
                        onRecordsRequested: task => taskHistory.showTask(task.taskId, task.title)
                        onResultRequested: (index, directory) => taskResults.showJob(index, directory)
                    }
                }
            }
            ColumnLayout {
                objectName: "historyPage"
                Layout.fillWidth: true; Layout.fillHeight: true
                spacing: 7
                RowLayout {
                    Layout.fillWidth: true; Layout.margins: 17
                    Label { text: "历史记录"; font.pixelSize: 26; font.weight: Font.DemiBold }
                    Item { Layout.fillWidth: true }
                    GlowButton { text: "最近用过的工具"; quiet: true; onClicked: root.showCategory("最近使用") }
                    GlowButton {
                        text: "清除历史"; quiet: true; destructive: true
                        enabled: !backend.busy && backend.jobs.length > 0
                        onClicked: clearHistoryPrompt.open()
                    }
                }
                RowLayout {
                    Layout.fillWidth: true; Layout.leftMargin: 17; Layout.rightMargin: 17
                    GlowButton { text: "全部任务"; quiet: true; selected: root.historyScope === "all"; onClicked: root.historyScope = "all" }
                    GlowButton { text: "进行中"; quiet: true; selected: root.historyScope === "active"; onClicked: root.historyScope = "active" }
                    GlowButton { text: "自动化"; quiet: true; selected: root.historyScope === "automation"; onClicked: root.historyScope = "automation" }
                }
                TaskList {
                    Layout.fillWidth: true; Layout.fillHeight: true
                    Layout.leftMargin: 17; Layout.rightMargin: 17
                    controller: backend; scope: root.historyScope
                    onRecordsRequested: task => taskHistory.showTask(task.taskId, task.title)
                    onResultRequested: (index, directory) => taskResults.showJob(index, directory)
                }
            }
            Item { id: settingsHost; objectName: "settingsPage"; Layout.fillWidth: true; Layout.fillHeight: true }
        }
        Rectangle {
            visible: root.inspectorVisible
            Layout.preferredWidth: root.width >= 1100 ? 294 : 246
            Layout.fillHeight: true
            color: Theme.surface
            Rectangle { anchors.left: parent.left; width: 1; height: parent.height; color: Theme.border }
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 13
                spacing: 8
                Label { text: "处理选项"; color: Theme.ink; font.pixelSize: 16; font.weight: Font.DemiBold }
                ScrollView {
                    id: details
                    Layout.fillWidth: true; Layout.fillHeight: true
                    contentWidth: availableWidth
                    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                    clip: true
                    ColumnLayout {
                        width: details.availableWidth
                        spacing: 8
                        Label {
                            visible: !!root.selected && !root.selectedReady
                            text: backend.hasBundledEngines ? "内置引擎不可用，请重新安装万象" :
                                  "缺少 " + (root.selected?.missing_engines || []).join("、")
                            color: Theme.warning; wrapMode: Text.WordWrap; Layout.fillWidth: true
                        }
                        GlowButton {
                            visible: !!root.selected && !root.selectedReady && !backend.hasBundledEngines
                            text: "打开引擎设置"; quiet: true; onClicked: root.showMissingEngines()
                        }
                        Label {
                            visible: root.basicParameters.length > 0
                            text: "基础选项"; color: Theme.secondary; font.weight: Font.DemiBold
                        }
                        Repeater { model: root.basicParameters; delegate: ParameterEditor {} }
                        GlowButton {
                            objectName: "advancedOptions"
                            visible: root.advancedParameters.length > 0
                            text: "高级选项"; glyph: root.advancedExpanded ? "down" : "chevron"
                            quiet: true; compact: true; centered: false; Layout.fillWidth: true
                            onClicked: root.advancedExpanded = !root.advancedExpanded
                        }
                        Repeater { model: root.advancedExpanded ? root.advancedParameters : []; delegate: ParameterEditor {} }
                        GlowButton {
                            text: "添加到工作流"; Layout.fillWidth: true
                            enabled: root.canAddStep; quiet: true; centered: false; onClicked: root.addStep()
                            ToolTip.visible: hovered && root.selected !== null && !root.canAddStep && root.steps.length < 32
                            ToolTip.text: root.selected && root.previewTools.includes(root.selected.id) ?
                                          "此工具需要单独确认预览" : "密码工具无法保存到工作流"
                        }
                    GlowButton {
                        objectName: "workflowToggle"
                        Layout.fillWidth: true
                        centered: false
                        compact: true
                        text: "工作流" + (root.steps.length ? " · " + root.steps.length + " 步" : "")
                              + (root.workflowExpanded ? "  ▾" : "  ▸")
                        onClicked: root.workflowExpanded = !root.workflowExpanded
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        visible: root.workflowExpanded
                        spacing: 6
                        Repeater { model: root.steps; delegate: RowLayout { required property var modelData; required property int index; Layout.fillWidth: true; Label { text: (index+1)+". "+modelData.tool; color: root.muted; Layout.fillWidth: true; elide: Text.ElideRight } GlowButton { compact: true; text:"×"; Accessible.name: "移除工作流步骤"; onClicked:{let a=root.steps.slice();a.splice(index,1);root.steps=a} } } }
                        Label {
                            visible: root.workflowMissing.length > 0
                            text: "工作流需要 " + root.workflowMissing.join("、")
                            color: root.muted; wrapMode: Text.Wrap; Layout.fillWidth: true
                        }
                        Label {
                            visible: root.steps.length > 0 && root.inputs.length > 0
                                     && !!root.workflowTools[0] && !root.countFits(root.workflowTools[0])
                            text: "当前输入数量不符合工作流第一步的要求"
                            color: root.muted; wrapMode: Text.Wrap; Layout.fillWidth: true
                        }
                        GlowButton { text:"执行工作流"; Layout.fillWidth: true; enabled: root.workflowReady && output.text.trim().length > 0; onClicked: backend.submitWorkflow(root.steps,root.inputs,output.text) }
                        TextArea { id:workflowText; Layout.fillWidth:true; Layout.preferredHeight:75; placeholderText:"工作流 JSON（可复制保存）"; wrapMode:TextEdit.Wrap }
                        RowLayout { GlowButton { text:"查看 JSON"; enabled: root.steps.length > 0; onClicked:workflowText.text=JSON.stringify(root.steps,null,2) } GlowButton { text:"载入文本"; enabled: workflowText.text.trim().length > 0; onClicked:root.loadWorkflow(workflowText.text) } }
                        RowLayout { GlowButton { text:"保存文件"; enabled: root.steps.length > 0; onClicked:saveWorkflowFile.open() } GlowButton { text:"打开文件"; onClicked:openWorkflowFile.open() } }
                    }
                    }
                }
                Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border }
                Label { text: "输出目录"; color: Theme.ink; font.weight: Font.DemiBold }
                RowLayout {
                    Layout.fillWidth: true
                    TextField {
                        id: output
                        objectName: "outputDirectory"
                        text: root.preferredOutput || backend.outputDefault
                        Layout.fillWidth: true
                        Accessible.name: "输出目录"
                    }
                    GlowButton { compact: true; glyph: "folder"; Accessible.name: "选择输出目录"; onClicked: outputFolder.open() }
                }
                Label {
                    Layout.fillWidth: true
                    visible: !!root.selected && !root.inputCountValid
                    text: root.selected ? (root.selected.minimum === root.selected.maximum ?
                          "需要 " + root.selected.minimum + " 项输入" :
                          root.selected.maximum ? "支持 " + root.selected.minimum + "–" + root.selected.maximum + " 项输入" :
                                                  "至少需要 " + root.selected.minimum + " 项输入") : ""
                    wrapMode: Text.WordWrap; color: Theme.muted; font.pixelSize: 11
                }
                GlowButton {
                    objectName: "jobPreflightButton"
                    text: "提交前检查"
                    quiet: true; compact: true; Layout.fillWidth: true
                    enabled: !!root.selected && root.inputCountValid && output.text.trim().length > 0
                    onClicked: root.checkSelectedJob()
                }
                Label {
                    objectName: "jobPreflightSummary"
                    visible: !!root.currentJobPreflight
                    Layout.fillWidth: true
                    textFormat: Text.PlainText
                    wrapMode: Text.Wrap
                    text: root.jobPreflightText(root.currentJobPreflight)
                    color: root.currentJobPreflight && root.currentJobPreflight.error ? Theme.ink : Theme.muted
                }
                GlowButton {
                    objectName: "runSelectedTool"
                    text: root.actionLabel(root.selected)
                    primary: true; Layout.fillWidth: true
                    enabled: root.selectedReady && root.inputCountValid && output.text.trim().length > 0
                    onClicked: root.submitSelected()
                }
            }
        }
    }

    component ParameterEditor: ColumnLayout {
        id: fieldEditor
        required property var modelData
        Layout.fillWidth: true
        spacing: 3
        Label { text: fieldEditor.modelData.label; color: Theme.ink; Layout.fillWidth: true; wrapMode: Text.WordWrap }
        Loader {
            Layout.fillWidth: true
            sourceComponent: fieldEditor.modelData.kind === "choice" ? choices :
                             fieldEditor.modelData.kind === "bool" ? flag : field
        }
        Component {
            id: choices
            ComboBox {
                readonly property var values: fieldEditor.modelData.choices
                model: fieldEditor.modelData.key === "mode" && root.selected?.id === "file.rename" ?
                       ["编号", "替换文字", "按拍摄日期", "正则替换"] : values
                currentIndex: Math.max(0, values.indexOf(root.params[fieldEditor.modelData.key]))
                Accessible.name: fieldEditor.modelData.label
                onActivated: root.setParam(fieldEditor.modelData.key, values[currentIndex])
            }
        }
        Component {
            id: flag
            CheckBox {
                checked: String(root.params[fieldEditor.modelData.key]) === "true"
                Accessible.name: fieldEditor.modelData.label
                onToggled: root.setParam(fieldEditor.modelData.key, checked ? "true" : "false")
            }
        }
        Component {
            id: field
            TextField {
                text: String(root.params[fieldEditor.modelData.key] ?? "")
                echoMode: fieldEditor.modelData.kind === "password" ? TextInput.Password : TextInput.Normal
                Accessible.name: fieldEditor.modelData.label
                onTextEdited: root.setParam(fieldEditor.modelData.key, text)
            }
        }
    }
}
