import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs
import QtQuick.Shapes
import QtCore

ApplicationWindow {
    id: root
    width: 1240; height: 820; minimumWidth: 860; minimumHeight: 600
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
    property bool navigationCollapsed: false
    property bool inspectorRequested: false
    property bool inspectorHidden: false
    property bool parametersExpanded: true
    readonly property bool inspectorVisible: page !== "tasks" && !inspectorHidden &&
                                            (inspectorRequested || selected !== null || inputs.length > 0 || steps.length > 0)
    property bool workflowExpanded: false
    property bool taskCenterExpanded: backend.jobs.some(job => job.canResume === true)
    readonly property string searchQuery: search.text.trim().toLowerCase()
    readonly property var visibleTools: filterTools(category, searchQuery)
    readonly property var toolSections: [
        {title: "全部工具", icon: "grid"},
        {title: "图片", categories: ["图片"], icon: "image"},
        {title: "PDF", categories: ["PDF"], icon: "file"},
        {title: "视频", categories: ["视频"], icon: "video"},
        {title: "音频", categories: ["音频"], icon: "audio"},
        {title: "文档与数据", categories: ["文档"], icon: "code"},
        {title: "文件与隐私", categories: ["文件", "隐私"], icon: "shield"}
    ]
    readonly property var defaultFavorites: [
        "doc.pdf", "pdf.merge", "pdf.split", "pdf.compress_target", "pdf.ocr", "image.compress",
        "image.convert", "image.ocr", "video.convert", "video.frames", "audio.convert", "file.rename"
    ]
    readonly property var featuredTools: backend.favorites.length ? backend.favorites : defaultFavorites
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
        privacy: {name: "隐私工具", tools: ["privacy.doc_metadata", "privacy.assist", "privacy.docx_text", "pdf.redact", "privacy.image_clean",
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
    font.family: Qt.platform.os === "windows" ? "Segoe UI" : "sans-serif"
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
    Settings { category: "Appearance"; property alias mode: root.themeMode }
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

    component Panel: Rectangle {
        property bool accentBorder: false
        radius: 9
        color: root.panel
        border.color: accentBorder ? root.accent : root.rim
    }

    function filterTools(sectionName, query) {
        const tools = Array.from(backend.tools)
        if (query)
            return tools.filter(tool => (tool.label + " " + tool.id + " " + tool.category).toLowerCase().includes(query))
        if (sectionName === "常用" || sectionName === "收藏")
            return featuredTools.map(id => tools.find(tool => tool.id === id)).filter(tool => !!tool)
        if (sectionName === "全部工具")
            return tools
        if (sectionName === "最近使用") {
            const ids = new Set(backend.jobs.slice().reverse().map(task =>
                task.toolId || tools.find(tool => tool.label === task.title)?.id))
            return Array.from(ids, id => tools.find(tool => tool.id === id)).filter(Boolean)
        }
        const section = toolSections.find(item => item.title === sectionName)
        return section ? tools.filter(tool => section.categories.includes(tool.category)) : []
    }

    function showCategory(name) {
        category = name
        page = name === "常用" ? "home" : "catalog"
        search.clear()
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
        if (entry.kind === "workspace") openWorkspace(entry.id)
        else if (entry.kind === "tool") {
            if (page === "tasks") showCategory("全部工具")
            chooseTool(entry.tool)
        } else if (entry.id === "tasks") showTasks()
        else if (entry.id === "flow") flowEditor.show(inputs, output.text)
        else if (entry.id === "presets") presetManager.open()
        else if (entry.id === "extensions") extensionManager.show(inputs, output.text)
        else showSettings("appearance")
    }

    function showTasks() {
        search.clear()
        page = "tasks"
        taskCenterExpanded = true
    }

    function showSettings(section) {
        appearanceSettings.section = section
        appearanceSettings.open()
    }

    function toggleFavorite(id) {
        const current = featuredTools.slice()
        const index = current.indexOf(id)
        if (index >= 0 && current.length > 1)
            current.splice(index, 1)
        else if (index < 0 && current.length < 12)
            current.push(id)
        else {
            workflowNotice = index < 0 ? "常用工具最多 12 个，可在「编辑常用」调整顺序或移除。"
                                       : "至少保留一个常用工具，或在「编辑常用」恢复默认。"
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

    function moveInput(from, to) {
        if (from < 0 || from >= inputs.length || to < 0 || to >= inputs.length)
            return
        const reordered = inputs.slice()
        reordered.splice(to, 0, reordered.splice(from, 1)[0])
        inputs = reordered
    }

    function openRenamePreview() {
        if (backend.inspecting) {
            workflowNotice = "请等待当前预览或检查结束"
            return
        }
        renamePreview.showPreview(inputs, params, output.text)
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
            ids = ["image.animation"]
        else if (suffixes.every(suffix => workbenchImages.includes(suffix)))
            ids = ["image.compress", "pdf.from_images", "image.ocr", "image.id_photo", "image.region_ocr", "image.denoise", "image.tiff_pages"]
        else if (suffixes.every(suffix => suffix === "pdf"))
            ids = ["pdf.scan_library", "pdf.compose", "pdf.compress_target", "pdf.text", "pdf.number", "pdf.watermark", "pdf.crop", "pdf.clean_scan", "pdf.compare",
                   "pdf.docx", "pdf.ocr_layout", "pdf.text_compare"]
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
        else if (suffixes.length === 1 && suffixes[0] === "")
            ids = ["folder.batch", "file.index"]
        else if (suffixes.every(suffix => suffix === "txt"))
            ids = ["text.clean", "text.encoding"]

        return ids.map(id => backend.tools.find(tool => tool.id === id)).filter(tool =>
            tool && paths.length >= tool.minimum && (!tool.maximum || paths.length <= tool.maximum))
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
        if ((tool.missing_engines || []).length) {
            showMissingEngines()
            return
        }
        if (tool.id !== "pdf.compose") {
            const section = toolSections.find(item => item.categories && item.categories.includes(tool.category))
            showCategory(section ? section.title : "全部工具")
        }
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
        if (preset.steps) {
            backend.submitWorkflow(preset.steps, inputs, output.text)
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
            openRenamePreview()
        else
            backend.submit(tool.id, inputs, values, output.text)
    }

    function chooseTool(tool) {
        if (tool.id === "pdf.compose") {
            if ((tool.missing_engines || []).length)
                workflowNotice = "页面工作台需要 " + tool.missing_engines.join("、")
            else
                openWorkbench()
            return
        }
        inspectorHidden = false
        parametersExpanded = true
        if (selected && selected.id === tool.id)
            return
        selected = tool
        const defaults = {}
        for (let parameter of tool.params)
            defaults[parameter.key] = parameter.default
        params = defaults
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
            if (spec.id === "file.rename")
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
    Favorites { id: favorites; controller: backend; defaults: root.defaultFavorites }
    TaskResults {
        id: taskResults
        objectName: "taskResults"
        controller: backend
        onResultFilesChosen: function(paths) { root.inputs = paths }
        onScanSearchRequested: path => studioPreview.show({id: "file.index_search", label: "搜索扫描资料"},
            [path], {query: "", scope: "content", suffix: "pdf", limit: 100}, output.text)
        onScanRetryRequested: (report, paths) => backend.submit("pdf.scan_library", [report],
            {retry_paths: JSON.stringify(paths)}, output.text)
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
            ListView {
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                model: root.presetCatalog
                delegate: RowLayout {
                    required property var modelData
                    readonly property var tools: root.presetTools(modelData)
                    width: ListView.view.width
                    Label { text: modelData.name + (modelData.steps ? " · " + modelData.steps.length + " 步" : ""); textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight }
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
    ExtensionManager {
        id: extensionManager
        objectName: "extensionManager"
        controller: backend
        onSubmitted: root.showTasks()
    }
    AppearanceSettings {
        id: appearanceSettings
        objectName: "appearanceSettings"
        themeMode: root.themeMode
        bundledEngines: backend.hasBundledEngines
        onThemeSelected: mode => root.themeMode = mode
        onOpenEngines: root.showMissingEngines()
    }
    CommandPalette {
        id: commandPalette
        objectName: "commandPalette"
        entries: root.commands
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
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 13
            anchors.rightMargin: 9
            spacing: 9
            GlowButton {
                glyph: "panels"; compact: true; quiet: true
                Accessible.name: root.navigationCollapsed ? "展开导航栏" : "收起导航栏"
                ToolTip.text: Accessible.name; ToolTip.visible: hovered
                onClicked: root.navigationCollapsed = !root.navigationCollapsed
            }
            Item {
                objectName: "windowDragArea"
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumWidth: brand.implicitWidth + 20
                enabled: !projectWorkbench.visible && !toolWorkspace.visible && !imageWorkbench.visible &&
                         !pdfReader.visible && !pdfWorkbench.visible && !presetManager.visible && !renamePreview.visible &&
                         !studioPreview.visible && !favorites.visible && !taskResults.visible && !taskHistory.visible &&
                         !commandPalette.visible && !appearanceSettings.visible && !clearHistoryPrompt.visible && !flowEditor.visible &&
                         !extensionManager.visible &&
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
                        onTextEdited: { if (root.page === "tasks") root.page = "catalog" }
                        Keys.onEscapePressed: clear()
                        Keys.onReturnPressed: commandPalette.show(text)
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
                glyph: "panels"; compact: true; quiet: true
                selected: root.inspectorVisible
                Accessible.name: "显示或收起属性面板"
                ToolTip.text: Accessible.name; ToolTip.visible: hovered
                onClicked: {
                    if (root.page === "tasks") root.showCategory("常用")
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
            Label { text: Qt.application.version; color: Theme.muted; font.pixelSize: 11 }
        }
    }

    component Navigator: GlowButton {
        property string label: ""
        quiet: true
        compact: true
        centered: root.navigationCollapsed
        text: root.navigationCollapsed ? "" : label
        Layout.fillWidth: true
        Layout.preferredHeight: 33
        Accessible.name: label
        ToolTip.text: label
        ToolTip.visible: hovered && root.navigationCollapsed
    }

    RowLayout {
        anchors.fill: parent
        anchors.margins: root.immersiveFrame ? 1 : 0
        spacing: 0
        Rectangle {
            Layout.preferredWidth: root.navigationCollapsed ? 55 : 174
            Layout.fillHeight: true
            clip: true
            color: Theme.sidebar
            Behavior on Layout.preferredWidth { NumberAnimation { duration: 185; easing.type: Easing.OutCubic } }
            Rectangle { anchors.right: parent.right; height: parent.height; width: 1; color: Theme.border }
            ScrollView {
                id: sidebarScroll
                anchors.fill: parent
                anchors.margins: 8
                clip: true
                contentWidth: availableWidth
                ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                ColumnLayout {
                    width: sidebarScroll.availableWidth
                    height: Math.max(implicitHeight, sidebarScroll.availableHeight)
                    spacing: 3
                    Navigator { glyph: "home"; label: "工作台首页"; selected: root.page === "home" && !root.searchQuery; onClicked: root.showCategory("常用") }
                    Navigator { glyph: "star"; label: "收藏"; selected: root.page === "catalog" && root.category === "收藏" && !root.searchQuery; onClicked: root.showCategory("收藏") }
                    Navigator { glyph: "clock"; label: "最近使用"; selected: root.page === "catalog" && root.category === label && !root.searchQuery; onClicked: root.showCategory(label) }
                    Navigator { glyph: "tasks"; label: "任务中心"; selected: root.page === "tasks"; onClicked: root.showTasks() }
                    Navigator { glyph: "grid"; label: "文件自动化"; onClicked: flowEditor.show(root.inputs, output.text) }
                    Label {
                        visible: !root.navigationCollapsed
                        text: "工具分类"; color: Theme.muted; font.pixelSize: 11
                        Layout.topMargin: 15; Layout.bottomMargin: 4; Layout.leftMargin: 9
                    }
                    Rectangle { visible: root.navigationCollapsed; Layout.fillWidth: true; Layout.topMargin: 7; Layout.bottomMargin: 6; Layout.preferredHeight: 1; color: Theme.border }
                    Repeater {
                        model: root.toolSections
                        delegate: Navigator {
                            required property var modelData
                            label: modelData.title
                            glyph: modelData.icon
                            selected: !root.searchQuery && root.page === "catalog" && root.category === label
                            onClicked: root.showCategory(label)
                        }
                    }
                    Item { Layout.fillHeight: true; Layout.minimumHeight: 12 }
                    Navigator { glyph: "folder"; label: "项目管理"; onClicked: projectWorkbench.show(root.inputs) }
                    Navigator { glyph: "star"; label: "常用预设"; onClicked: presetManager.open() }
                    Navigator {
                        objectName: "engineSettingsButton"
                        glyph: "settings"; label: "引擎管理"
                        visible: !backend.hasBundledEngines
                        onClicked: root.showMissingEngines()
                    }
                    Navigator { glyph: "grid"; label: "本地插件"; onClicked: extensionManager.show(root.inputs, output.text) }
                    Navigator { glyph: "settings"; label: "设置"; onClicked: root.showSettings("appearance") }
                }
            }
        }

        StackLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            currentIndex: root.page === "tasks" ? 1 : 0
            ScrollView {
                id: catalog
                clip: true
                contentWidth: availableWidth
                ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                ColumnLayout {
                    width: catalog.availableWidth - 42
                    x: 21
                    spacing: 13
                    Item { Layout.preferredHeight: root.page === "home" && !root.searchQuery ? 10 : 2 }
                    ColumnLayout {
                        visible: root.page === "home" && !root.searchQuery
                        spacing: 4
                        Label { text: "万象工作台"; color: Theme.ink; font.pixelSize: 25; font.weight: Font.DemiBold }
                        Label { text: "一切文件，尽在万象。"; color: Theme.secondary }
                    }
                    Rectangle {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 106
                        radius: 10
                        color: drop.containsDrag ? Theme.selection : Theme.surface
                        Behavior on color { ColorAnimation { duration: 150 } }
                        Shape {
                            id: dropOutline
                            anchors.fill: parent
                            ShapePath {
                                fillColor: "transparent"; strokeColor: drop.containsDrag ? Theme.emphasis : Theme.muted
                                strokeWidth: 1; strokeStyle: ShapePath.DashLine
                                dashPattern: [3, 4]
                                PathSvg {
                                    readonly property real right: dropOutline.width - 1
                                    readonly property real bottom: dropOutline.height - 1
                                    path: "M11 1H" + (right - 10) + "Q" + right + " 1 " + right + " 11V" + (bottom - 10)
                                        + "Q" + right + " " + bottom + " " + (right - 10) + " " + bottom + "H11Q1 "
                                        + bottom + " 1 " + (bottom - 10) + "V11Q1 1 11 1Z"
                                }
                            }
                            opacity: drop.containsDrag ? 0.95 : 0.5
                            Behavior on opacity { NumberAnimation { duration: 140 } }
                        }
                        DropArea {
                            id: drop
                            anchors.fill: parent
                            onEntered: event => { event.accepted = event.hasUrls && event.urls.some(url => !!backend.localPath(url)) }
                            onDropped: event => { if (event.hasUrls && root.addUrls(event.urls)) event.acceptProposedAction() }
                        }
                        RowLayout {
                            anchors.fill: parent
                            anchors.margins: 13
                            spacing: 10
                            Rectangle {
                                Layout.preferredWidth: 40; Layout.preferredHeight: 40
                                radius: 8; color: Theme.drop
                                LineIcon { anchors.centerIn: parent; width: 21; height: 21; name: "upload"; tint: Theme.emphasis }
                            }
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 3
                                Label {
                                    Layout.fillWidth: true
                                    text: "拖入文件或文件夹"; color: Theme.ink; font.weight: Font.DemiBold; elide: Text.ElideRight
                                }
                                Label {
                                    Layout.fillWidth: true
                                    text: root.inputs.length ? "已添加 " + root.inputs.length + " 项" : "按文件类型推荐操作"
                                    color: Theme.muted; font.pixelSize: 12; elide: Text.ElideRight
                                }
                            }
                            GlowButton { text: "选择文件"; compact: true; primary: true; onClicked: files.open() }
                            GlowButton {
                                compact: true; quiet: true; glyph: "folder"
                                Accessible.name: "选择文件夹"; ToolTip.text: Accessible.name; ToolTip.visible: hovered
                                onClicked: folder.open()
                            }
                        }
                    }
            Flow {
                Layout.fillWidth: true
                visible: root.suggestions.length > 0
                spacing: 6
                Label { text: "推荐操作"; color: root.muted; height: 34; verticalAlignment: Text.AlignVCenter }
                Repeater {
                    model: root.suggestions
                    delegate: GlowButton {
                        required property var modelData
                        compact: true
                        text: !backend.hasBundledEngines && (modelData.missing_engines || []).length ?
                              "配置 · " + modelData.label : modelData.label
                        onClicked: root.useSuggestion(modelData)
                    }
                }
            }
            Flow {
                Layout.fillWidth: true
                visible: root.matchingPresets.length > 0
                spacing: 6
                Label { text: "快捷预设"; color: root.muted; height: 34; verticalAlignment: Text.AlignVCenter }
                Repeater {
                    model: root.matchingPresets.slice(0, 3)
                    delegate: GlowButton {
                        required property var modelData
                        compact: true
                        text: modelData.name
                        onClicked: root.runPreset(modelData)
                    }
                }
                GlowButton {
                    visible: root.matchingPresets.length > 3
                    compact: true
                    text: "更多"
                    onClicked: presetManager.open()
                }
            }
                    RowLayout {
                        Layout.fillWidth: true
                        Label {
                            text: root.searchQuery ? "搜索结果" : root.page === "home" ? "常用工具" : root.category
                            font.pixelSize: 17; font.weight: Font.DemiBold
                        }
                        Label { text: root.visibleTools.length + " 项"; color: Theme.muted; font.pixelSize: 11 }
                        Item { Layout.fillWidth: true }
                        GlowButton {
                            visible: !root.searchQuery && ["常用", "收藏"].includes(root.category)
                            quiet: true; compact: true; text: "编辑常用"
                            onClicked: favorites.open()
                        }
                    }
                    GridLayout {
                        id: toolsView
                        Layout.fillWidth: true
                        columns: width >= 865 ? 4 : width >= 604 ? 3 : width >= 365 ? 2 : 1
                        columnSpacing: 9
                        rowSpacing: 8
                        Repeater {
                            model: root.visibleTools
                            delegate: Item {
                                required property var modelData
                                Layout.fillWidth: true
                                Layout.preferredWidth: 185
                                Layout.preferredHeight: 75
                                readonly property bool saved: root.featuredTools.includes(modelData.id)
                                GlowButton {
                                    id: card
                                    anchors.fill: parent
                                    objectName: "toolCard-" + modelData.id
                                    glyph: root.iconFor(modelData.id)
                                    glyphSize: 23
                                    text: modelData.label
                                    caption: (modelData.missing_engines || []).length ? "需要 " + modelData.missing_engines.join("、")
                                             : modelData.description || modelData.category
                                    centered: false
                                    rightPadding: 46
                                    selected: root.selected !== null && root.selected.id === modelData.id
                                    onClicked: root.chooseTool(modelData)
                                    ToolTip.visible: hovered && !!modelData.description
                                    ToolTip.text: modelData.description || ""
                                }
                                GlowButton {
                                    anchors.right: parent.right; anchors.top: parent.top
                                    anchors.rightMargin: 5; anchors.topMargin: 5
                                    implicitWidth: 27; implicitHeight: 27
                                    glyph: "star"; quiet: true; compact: true; selected: saved
                                    Accessible.name: saved ? "取消收藏 " + modelData.label : "收藏 " + modelData.label
                                    ToolTip.text: Accessible.name; ToolTip.visible: hovered
                                    onClicked: root.toggleFavorite(modelData.id)
                                }
                            }
                        }
                    }
                    Label {
                        visible: root.visibleTools.length === 0
                        Layout.fillWidth: true; Layout.preferredHeight: 85
                        horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
                        text: !backend.tools.length ? "正在加载工具…"
                              : root.category === "最近使用" && !root.searchQuery ? "暂无使用记录" : "没有匹配的工具"
                        color: Theme.muted
                    }
                    RowLayout {
                        visible: root.page === "home" && !root.searchQuery
                        Layout.fillWidth: true
                        Layout.topMargin: 5
                        Label { text: "最近任务"; font.pixelSize: 17; font.weight: Font.DemiBold }
                        Item { Layout.fillWidth: true }
                        GlowButton { quiet: true; compact: true; text: "任务中心"; onClicked: root.showTasks() }
                    }
                    TaskList {
                        visible: root.page === "home" && !root.searchQuery
                        Layout.fillWidth: true; Layout.preferredHeight: Math.max(48, Math.min(3, backend.jobs.length) * 46)
                        controller: backend
                        compact: true
                        onRecordsRequested: task => taskHistory.showTask(task.taskId, task.title)
                        onResultRequested: (index, directory) => taskResults.showJob(index, directory)
                    }
                    Item { Layout.preferredHeight: 14 }
                }
            }
            ColumnLayout {
                Layout.fillWidth: true; Layout.fillHeight: true
                spacing: 8
                RowLayout {
                    Layout.fillWidth: true; Layout.margins: 17
                    Label { text: "任务中心"; font.pixelSize: 23; font.weight: Font.DemiBold }
                    Label { text: backend.jobs.length + " 项"; color: Theme.muted }
                    Item { Layout.fillWidth: true }
                    GlowButton {
                        text: "清除历史"; destructive: true
                        enabled: !backend.busy && backend.jobs.length > 0
                        onClicked: clearHistoryPrompt.open()
                    }
                }
                TaskList {
                    Layout.fillWidth: true; Layout.fillHeight: true
                    Layout.leftMargin: 17; Layout.rightMargin: 17
                    controller: backend
                    onRecordsRequested: task => taskHistory.showTask(task.taskId, task.title)
                    onResultRequested: (index, directory) => taskResults.showJob(index, directory)
                }
            }
        }
        Rectangle {
            visible: root.inspectorVisible
            Layout.preferredWidth: root.width >= 1100 ? 300 : 253
            Layout.fillHeight: true
            color: Theme.surface
            Rectangle { anchors.left: parent.left; width: 1; height: parent.height; color: Theme.border }
            ScrollView { id: details; anchors.fill: parent; anchors.margins: 12; contentWidth: availableWidth; clip: true
                ColumnLayout { width: details.availableWidth; spacing: 9
                    Label { text: root.selected?root.selected.label:"选择一个工具"; color: root.ink; font.pixelSize: 19; font.bold: true; wrapMode: Text.Wrap; Layout.fillWidth: true }
                    Label { text: root.selected ? root.selected.description : ""; color: root.muted; wrapMode: Text.Wrap; Layout.fillWidth: true; visible: text.length > 0 }
                    Label {
                        visible: root.selected !== null && !root.selectedReady
                        text: !visible ? "" : backend.hasBundledEngines ?
                              "内置引擎不可用，请重新安装万象" :
                              "需要安装 " + (root.selected.missing_engines || []).join("、")
                        color: root.muted; wrapMode: Text.Wrap; Layout.fillWidth: true
                    }
                    RowLayout { Label { text: "输入文件 ("+root.inputs.length+")"; color: root.ink; font.bold: true } Item { Layout.fillWidth: true } GlowButton { text: "清空"; onClicked: root.inputs=[] } }
                    ListView { Layout.fillWidth: true; Layout.preferredHeight: Math.min(100,root.inputs.length*30); clip: true; model: root.inputs
                        delegate: RowLayout {
                            required property string modelData
                            required property int index
                            width: ListView.view.width
                            readonly property bool manualOrder: root.selected !== null && root.selected.id === "file.rename"
                            LineIcon { name: "file" }
                            Label { text: modelData; textFormat: Text.PlainText; Layout.fillWidth: true; color: root.muted; elide: Text.ElideMiddle; ToolTip.visible: h.hovered; ToolTip.text: modelData; HoverHandler{id:h} }
                            GlowButton { compact: true; text: "↑"; Accessible.name: "上移文件"; visible: manualOrder; enabled: index > 0; onClicked: root.moveInput(index, index - 1) }
                            GlowButton { compact: true; text: "↓"; Accessible.name: "下移文件"; visible: manualOrder; enabled: index + 1 < root.inputs.length; onClicked: root.moveInput(index, index + 1) }
                            GlowButton { compact: true; text:"×"; Accessible.name: "移除输入文件"; onClicked:{let a=root.inputs.slice();a.splice(index,1);root.inputs=a} }
                        }
                    }
                    Rectangle { Layout.fillWidth: true; visible: root.editableParameters.length > 0; Layout.preferredHeight: 1; color: Theme.border }
                    GlowButton {
                        visible: root.editableParameters.length > 0
                        text: "处理参数"; glyph: root.parametersExpanded ? "down" : "chevron"
                        quiet: true; compact: true; centered: false; Layout.fillWidth: true
                        onClicked: root.parametersExpanded = !root.parametersExpanded
                    }
                    Repeater { model: root.parametersExpanded ? root.editableParameters : []; delegate: ColumnLayout { required property var modelData; Layout.fillWidth: true
                        Label { text: modelData.label; color: root.ink; Layout.fillWidth: true; wrapMode: Text.Wrap }
                        Loader { Layout.fillWidth: true; sourceComponent: modelData.kind==="choice"?combo:modelData.kind==="bool"?check:field
                            Component { id: combo; ComboBox {
                                readonly property var values: modelData.choices
                                model: modelData.key === "mode" && root.selected.id === "file.rename" ?
                                       ["编号", "替换文字", "按拍摄日期", "正则替换"] : values
                                currentIndex: Math.max(0, values.indexOf(root.params[modelData.key]))
                                onActivated: root.setParam(modelData.key, values[currentIndex])
                            } }
                            Component { id: check; CheckBox { checked: String(root.params[modelData.key])==="true"; onToggled: root.setParam(modelData.key,checked?"true":"false") } }
                            Component { id: field; TextField { text: String(root.params[modelData.key]??""); echoMode: modelData.kind==="password"?TextInput.Password:TextInput.Normal; onTextEdited: root.setParam(modelData.key,text) } }
                        }
                    }}
                    Label { text: "输出目录"; color: root.ink; font.bold: true }
                    RowLayout { Layout.fillWidth: true; TextField { id: output; objectName: "outputDirectory"; text: backend.outputDefault; Layout.fillWidth: true } GlowButton { compact: true; text:"…"; Accessible.name: "选择输出目录"; onClicked: outputFolder.open() } }
                    GlowButton {
                        text: root.selected && root.selected.id === "file.rename" ? "预览重命名" :
                              root.hasStudioPreview ? "打开预览" : "加入任务队列"
                        primary: true; centered: true; Layout.fillWidth: true
                        enabled: root.selectedReady && root.inputCountValid && output.text.trim().length > 0
                        onClicked: {
                            root.workflowNotice = ""
                            if (root.selected.id === "file.rename") {
                                root.openRenamePreview()
                                return
                            }
                            if (root.hasStudioPreview) {
                                root.openStudioPreview()
                                return
                            }
                            backend.submit(root.selected.id, root.inputs, root.params, output.text)
                            for (const parameter of root.selected.params)
                                if (parameter.kind === "password")
                                    root.setParam(parameter.key, "")
                        }
                    }
                    GlowButton { text: "添加到工作流"; Layout.fillWidth: true; enabled: root.canAddStep; onClicked: root.addStep()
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
                    Label { text:"任务输出在独立目录；原始文件不会被覆盖。"; wrapMode:Text.Wrap; color:root.muted; Layout.fillWidth:true }
                }
            }
        }
    }
}
