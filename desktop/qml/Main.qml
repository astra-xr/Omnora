import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs
import QtQuick.Shapes
import QtCore
import "TaskFeedback.js" as Feedback
import "ToolSearch.js" as ToolSearch
import "ToolNavigation.js" as ToolNavigation
import "ToolHelpData.js" as HelpData
import "AllToolsState.js" as AllToolsState
import "WorkspaceIntakeBatch.js" as IntakeBatch
import "visual" as Visual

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
    readonly property var visualUi: productionVisuals
    property string category: "常用"
    property string page: "home"
    property string toolViewMode: "grid"
    property string motionMode: "system"
    property bool hoverLight: true
    property string preferredOutput: ""
    property string historyScope: "all"
    property bool navigationCollapsed: false
    property bool navigationAutomaticallySized: true
    property bool inspectorHidden: false
    property bool advancedExpanded: false
    readonly property bool effectiveCollapsed: navigationAutomaticallySized ? width < 805 : navigationCollapsed
    readonly property bool fileWorkspaceVisible: page === "catalog" || page === "tool"
    readonly property bool inspectorVisible: fileWorkspaceVisible && !inspectorHidden
    property real workspacePanelWidth: 340
    readonly property real panelMaximumWidth: Math.max(242, Math.min(480, width - (effectiveCollapsed ? 52 : 164) - 280))
    property var parameterDrafts: ({})
    property string workspaceMarkdownDraft: ""
    property string workspaceJobId: ""
    // Bind only to the task explicitly started from this workspace, never the
    // newest job in the queue. An unrelated automation must not steal the alert.
    property string dismissedWorkspaceIssue: ""
    onWorkspaceJobIdChanged: dismissedWorkspaceIssue = ""
    readonly property var workspaceRunIssue: dismissedWorkspaceIssue === workspaceJobId ? null
                                            : Feedback.forJob(workspaceTask?.task)
    function dismissObsoleteIssue() {
        if (workspaceRunIssue && workspaceTask?.task?.state !== "部分成功")
            dismissedWorkspaceIssue = workspaceJobId
    }
    function showIssueParameter(field) {
        if (!field || !selected) return
        inspectorHidden = false
        if (field === "output") { output.forceActiveFocus(); return }
        if (advancedParameters.some(p => p.key === field)) advancedExpanded = true
        Qt.callLater(function() {
            const editors = basicEditors.count + advancedEditors.count
            for (let i = 0; i < editors; ++i) {
                const editor = i < basicEditors.count ? basicEditors.itemAt(i)
                                                      : advancedEditors.itemAt(i - basicEditors.count)
                if (editor?.parameter?.key !== field || !editor.control) continue
                editor.control.forceActiveFocus()
                const y = editor.mapToItem(details.contentItem.contentItem, 0, 0).y
                details.contentItem.contentY = Math.max(0, Math.min(y, details.contentItem.contentHeight - details.availableHeight))
                return
            }
        })
    }
    // Source context for one explicit trip from the task result dialog.
    // This is not a persistent session or a new task/input selection.
    property double documentRouteSerial: 0
    property var resultDocumentOrigin: null
    // Only an explicit transfer from this viewer owns the return trip. A
    // direct menu launch has no surfaceRoute, but still owns its tab set.
    property var viewerPdfReturn: null
    readonly property var workspaceTask: {
        const list = backend.jobs
        const index = workspaceJobId ? list.findIndex(row => row.taskId === workspaceJobId) : -1
        return index >= 0 ? {task: list[index], index: index} : null
    }
    // One metadata snapshot per selection, also shared by Ctrl+K presets on other pages.
    readonly property var workspaceSelection: AllToolsState.inputProfile(inputs, path => backend.inputMetadata(path))
    readonly property var workspaceCompatibility: {
        if (!fileWorkspaceVisible) return ({})
        const result = {}
        for (const tool of backend.tools)
            result[tool.id] = AllToolsState.compatibility(tool, workspaceSelection)
        return result
    }
    readonly property var currentCompatibility: selected && AllToolsState.directCompatibility(selected, workspaceSelection, workspaceCompatibility[selected.id]) || null
    readonly property bool incompatibleSelection: currentCompatibility?.state === "conflict"
    readonly property var workspacePresentation: selected ? AllToolsState.presentation(selected, inputs.length) : null
    readonly property bool sourceFreeEditor: page === "tool" && !inputs.length && workspacePresentation?.mode === "non-file"
    readonly property bool inlineMarkdown: sourceFreeEditor && selected?.id === "doc.markdown"
    property bool workflowExpanded: false
    property bool taskCenterExpanded: backend.jobs.some(job => job.canResume === true)
    readonly property string searchQuery: page === "tasks" || page === "settings" || page === "automation" || page === "tool" ?
                                          "" : search.text.trim().toLowerCase()
    readonly property var visibleTools: filterTools(category, searchQuery)
    readonly property var toolSections: [
        {title: "PDF", icon: "file"},
        {title: "图片", icon: "image"},
        {title: "办公文档", icon: "file"},
        {title: "视频", icon: "video"},
        {title: "音频", icon: "audio"},
        {title: "文件管理", icon: "folder"},
        {title: "文本与数据", icon: "code"},
        {title: "隐私与安全", icon: "shield"},
        {title: "其他工具", icon: "grid"}
    ]
    readonly property var availableSections: toolSections.filter(section =>
        backend.tools.some(tool => sectionFor(tool) === section.title))
    readonly property var workWindows: Array.from(workspaceHost.entries)
    readonly property var currentWindowEntry: workWindows.find(item => item.title === category) || null
    readonly property var workspaceCategoryEntries: [{title: "全部工具", icon: "grid"}].concat(availableSections, [{title: "网络媒体", icon: "video"}], workWindows)
    readonly property var defaultFavorites: [
        "doc.pdf", "pdf.merge", "pdf.split", "pdf.compress_target", "pdf.ocr", "image.compress",
        "image.convert", "image.ocr", "video.convert", "video.frames", "audio.convert", "file.rename"
    ]
    readonly property var featuredTools: backend.hasFavoriteOrder ? backend.favorites : defaultFavorites
    readonly property var recentToolIds: Array.from(new Set(backend.jobs.slice().reverse().map(job => job.toolId).filter(Boolean)))
    readonly property var workspaceCommands: ToolNavigation.workspaceCommands()
    readonly property var commands: workspaceCommands.concat(workWindows, [
        {id: "network", label: qsTr("拾光 · 视频采集"), keywords: qsTr("网络媒体 Shiguang BiliGlow B站 哔哩哔哩 抖音视频下载 BV 批量下载 分 P 分P 字幕 断点续传"), category: "操作", glyph: "video", kind: "navigation"},
        {id: "tasks", label: "任务中心", category: "操作", glyph: "tasks", kind: "navigation"},
        {id: "flow", label: "文件自动化工作流", category: "操作", glyph: "grid", kind: "navigation"},
        {id: "rules", label: "自动触发规则", category: "自动化", glyph: "clock", kind: "navigation"},
        {id: "favorites", label: "我的收藏", category: "操作", glyph: "star", kind: "navigation"},
        {id: "recent", label: "最近使用的工具", category: "操作", glyph: "clock", kind: "navigation"},
        {id: "presets", label: "常用预设", category: "操作", glyph: "star", kind: "navigation"},
        {id: "extensions", label: "本地插件", category: "操作", glyph: "grid", kind: "navigation"},
        {id: "helpCenter", label: "离线帮助中心", category: "操作", glyph: "help", kind: "navigation"},
        {id: "settings", label: "设置", category: "操作", glyph: "settings", kind: "navigation"}
    ], backend.tools.map(tool => ({
        id: tool.id, label: tool.label, category: tool.category, glyph: iconFor(tool.id), kind: "tool", tool
    })))
    readonly property var previewTools: ToolNavigation.previewToolIds()
    readonly property bool hasStudioPreview: selected !== null &&
                                            ToolNavigation.toolOperation(selected.id, params) === "studio"
    property var selected: null
    property var inputs: Array.from(launchFiles)
    // The current input list remains the sole source for processing. The
    // original list is only kept in this temporary, project-scoped UI state.
    property var intakeBatch: null
    property var intakeReview: null
    property double intakeEpoch: 0
    readonly property string intakeProject: backend.activeProject
    readonly property string intakeRevision: String(intakeEpoch) + ":" +
        String(workspaceCanvasLoader.item?.inputFilterRevision ?? 0)
    onInputsChanged: { ++intakeEpoch; dismissObsoleteIssue() }
    onCategoryChanged: ++intakeEpoch
    onSelectedChanged: ++intakeEpoch
    onIntakeProjectChanged: {
        ++intakeEpoch
        workspaceJobId = ""
        if (resultDocumentOrigin && resultDocumentOrigin.project !== intakeProject) {
            const origin = resultDocumentOrigin
            resultDocumentOrigin = null
            root.releaseDocumentOrigin(origin)
        }
        if (viewerPdfReturn && viewerPdfReturn.project !== intakeProject) {
            viewerPdfReturn = null
            if (documentViewer.suspended) {
                // Do not carry an old project's hidden tabs into the next one.
                // Leave any live PDF annotations to the reader's normal exit guard.
                documentViewer.surfaceRoute = ""
                documentViewer.newSession()
            }
        }
        if (intakeBatch && intakeBatch.project !== intakeProject) {
            // Never carry the prior project's temporary inputs or original
            // backup through a project change. The normal chooser will
            // provide the replacement selection independently.
            intakeBatch = null
            inputs = []
        }
    }
    property var params: ({})
    property var steps: []
    property string workflowNotice: ""
    readonly property var workbenchImages: ToolNavigation.imageSuffixes()
    readonly property var suggestions: recommendationsFor()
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
    readonly property var matchingPresets: matchingInputPresets()
    readonly property bool canSavePreset: selected !== null && !params.terms && !selected.params.some(p => p.kind === "password")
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
    readonly property bool canAddStep: selected !== null && !params.terms && !previewTools.includes(selected.id) && steps.length < 32
                                       && !selected.params.some(p => p.kind === "password")
    readonly property var workflowTools: steps.map(step => backend.tools.find(tool => tool.id === step.tool))
    readonly property var workflowAdmission: AllToolsState.sequenceCompatibility(workflowTools, workspaceSelection)
    readonly property bool workflowReady: workflowAdmission.state !== "conflict"
    color: canvas
    background: Visual.ProductionVisuals {
        id: productionVisuals
        anchors.fill: parent
        dark: root.dark
        accent: Theme.brand
        reduceMotion: Theme.reduceMotion
        hoverLight: root.hoverLight
        effectsEnabled: root.visible && root.visibility !== Window.Minimized
        Rectangle {
            anchors.fill: parent
            visible: root.immersiveFrame && root.visibility === Window.Windowed
            color: "transparent"
            border.color: root.rim
        }
    }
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
        property alias wallpaper: productionVisuals.wallpaperSource
        property alias wallpaperStrength: productionVisuals.wallpaperStrength
    }
    Settings { category: "Output"; property alias directory: root.preferredOutput }
    Binding { target: Theme; property: "reduceMotion"; value: root.motionMode === "reduce" || (root.motionMode === "system" && systemReducesMotion) }
    Binding { target: Theme; property: "hoverLight"; value: root.hoverLight }
    Binding { target: Theme; property: "wallpaperActive"; value: productionVisuals.wallpaperActive }
    onDarkChanged: Theme.dark = dark
    onPageChanged: {
        ++intakeEpoch
        if (page !== "tool" && selected) saveToolDraft()
    }
    Component.onCompleted: Theme.dark = dark

    function sectionFor(tool) {
        return ToolNavigation.toolSection(tool)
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
        return sectionName === "全部工具" ? tools : tools.filter(tool => sectionFor(tool) === sectionName)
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
        if (page === "tool")
            saveToolDraft()
        category = name
        page = currentWindowEntry ? "workWindow" : name === "网络媒体" ? "network" : name === "常用" ? "home" : "catalog"
        if (page === "network") networkPage.enter()
        if (page === "catalog") inspectorHidden = false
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
        return ToolNavigation.toolIcon(id)
    }

    function openWorkspace(id) {
        const spec = ToolNavigation.workspace(id)
        if (!spec)
            return
        if (spec.route === "image") openImageWorkbench()
        else if (spec.route === "viewer") documentViewer.show(inputs)
        else if (spec.route === "reader") openPdfReader()
        else if (spec.route === "pages") openWorkbench()
        else if (spec.route === "projects") projectWorkbench.show(inputs)
        else openToolWorkspace(id)
    }

    function runCommand(entry) {
        if (entry.kind === "workflowFavorite") localLibrary.showFavoriteCommand(entry.libraryId, entry.path)
        else if (entry.kind === "workWindow") showCategory(entry.title)
        else if (entry.kind === "workspace") openWorkspace(entry.id)
        else if (entry.kind === "tool") {
            chooseTool(entry.tool)
        } else if (entry.id === "tasks") showTasks()
        else if (entry.id === "network") showCategory("网络媒体")
        else if (entry.id === "flow") flowEditor.show(inputs, output.text)
        else if (entry.id === "rules") flowEditor.showRules(inputs, output.text)
        else if (entry.id === "favorites") showCategory("收藏")
        else if (entry.id === "recent") showCategory("最近使用")
        else if (entry.id === "presets") presetManager.open()
        else if (entry.id === "extensions") extensionManager.show(inputs, output.text)
        else if (entry.id === "helpCenter") showHelpCenter("")
        else showSettings("general")
    }

    function showTasks() {
        search.clear()
        page = "tasks"
        historyScope = "all"
        historyList.clearFilters()
        taskCenterExpanded = true
    }

    function reopenTool(id) {
        const tool = backend.tools.find(entry => entry.id === id)
        if (tool)
            chooseTool(tool)
    }

    function showHelpCenter(query = "") {
        helpCenterLoader.active = true
        helpCenterLoader.item?.show(query)
    }

    function openHelpTool(id) {
        const tool = backend.tools.find(entry => entry.id === id)
        if (!tool)
            return
        // An explicit Help Center jump opens the editor, but must not feed it
        // unrelated files from the current workbench or start a job.
        const route = ToolNavigation.toolEntry(tool)
        if (route === "imagePrivacy") imagePrivacy.show([], output.text)
        else if (route === "pages") pdfWorkbench.open()
        else chooseTool(tool)
    }

    function shortcutFromMainWindow() {
        // Do not intercept shortcut input in a modal editor or native picker.
        let item = root.activeFocusItem
        while (item) {
            if (item === Overlay.overlay) return false
            item = item.parent
        }
        return !helpCenterLoader.item?.visible && !commandPalette.visible && !localLibrary.inputReviewVisible && !inputBatchReview.visible && !manualPickerLoader.item?.visible && !folderContentsLoader.item?.visible &&
            !workspaceCanvasLoader.item?.inputOrderVisible && !toolInputGuide.popupVisible
    }

    function workspacesFor(section) {
        return ToolNavigation.sectionWorkspaces(section)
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

    MediaHandoff {
        id: mediaHandoff
        controller: backend
        onOrdinary: urls => root.addPlainUrls(urls)
        onAppendFiles: files => {
            const paths = Array.from(root.inputs)
            const key = path => Qt.platform.os === "windows" ? path.replace(/\\/g, "/").toLowerCase() : path
            const known = new Set(paths.map(key))
            for (const path of files) {
                if (!known.has(key(path))) {
                    known.add(key(path))
                    paths.push(path)
                }
            }
            if (paths.length !== root.inputs.length) root.inputs = paths
            root.showCategory("全部工具")
        }
    }

    function addUrls(urls) {
        const manifests = Array.from(urls, url => backend.localPath(url)).filter(p => p.toLowerCase().endsWith(".omnora.json"))
        if (!manifests.length) return addPlainUrls(urls)
        mediaHandoff.begin(manifests[0], Array.from(urls), manifests.slice(1))
        return true
    }

    function addPlainUrls(urls) {
        const paths = inputs.slice()
        // QV4's Set membership gets expensive on large string selections.
        // Keep exact, case-sensitive path identity and original order.
        const known = Object.create(null)
        for (const path of paths) known[path] = true
        let accepted = false
        for (let url of urls) {
            const path = backend.localPath(url)
            if (!path)
                continue
            accepted = true
            if (!known[path]) {
                known[path] = true
                paths.push(path)
            }
        }
        if (paths.length !== inputs.length)
            inputs = paths
        return accepted
    }

    function replaceWorkspaceInputs(paths) {
        // User initiated an unrelated whole-list handoff. It is not an
        // addition to the batch currently being processed.
        ++intakeEpoch
        intakeBatch = null
        inputs = Array.from(paths)
    }

    function beginInputBatchReview(manualIndices, pickStamp, pickView) {
        const manual = manualIndices !== undefined
        const canvas = workspaceCanvasLoader.item
        if (intakeBatch || !canvas || !fileWorkspaceVisible || inputBatchReview.visible)
            return false
        // Values crossing the Qt/C++ bridge may be sequence wrappers;
        // snapshot into plain arrays for the exact membership checks.
        if (manual && (pickStamp !== intakeRevision || !canvas.manualBatchAvailable))
            return false
        const indices = manual ? manualIndices : canvas.currentFilteredSourceIndices()
        const proposal = IntakeBatch.prepareActivation(Array.from(inputs), Array.from(workspaceSelection.displayRows), indices)
        if (!proposal)
            return false
        intakeReview = {mode: manual ? "pick" : "start", proposal, token: intakeRevision,
                        project: intakeProject, pickView: manual ? pickView : null}
        inputBatchReview.show(Object.assign({}, proposal.summary, {
            revision: intakeReview.token, manual: manual, toolTitle: page === "tool" ? selected?.label || "" : ""
        }))
        return true
    }

    function editReviewedInputBatch(stamp) {
        const draft = intakeReview, canvas = workspaceCanvasLoader.item
        intakeReview = null
        if (draft?.mode !== "pick" || draft.token !== stamp || stamp !== intakeRevision ||
            draft.project !== intakeProject || !fileWorkspaceVisible || !canvas?.manualBatchAvailable ||
            !IntakeBatch.matchesActivation(draft.proposal, Array.from(inputs), draft.proposal.indices))
            return false
        manualPickerLoader.active = true
        return manualPickerLoader.item.offer(canvas.inputIndex, {stamp, original: draft.proposal.original,
                    indices: draft.proposal.indices, view: draft.pickView})
    }

    function beginInputBatchExit(kind) {
        if (!intakeBatch || intakeBatch.project !== intakeProject || inputBatchReview.visible)
            return false
        const proposal = IntakeBatch.prepareExit(kind, intakeBatch.original, Array.from(inputs))
        if (!proposal)
            return false
        intakeReview = {mode: kind, proposal, token: intakeRevision, project: intakeProject}
        inputBatchReview.show(Object.assign({}, proposal.summary, {revision: intakeReview.token}))
        return true
    }

    function applyReviewedInputBatch(revision) {
        const pendingReview = intakeReview
        intakeReview = null
        if (!pendingReview || revision !== pendingReview.token ||
            revision !== intakeRevision || pendingReview.project !== intakeProject) {
            workflowNotice = qsTr("文件、筛选或项目已有变化，未切换输入。")
            return false
        }
        const proposal = pendingReview.proposal
        if (pendingReview.mode === "start" || pendingReview.mode === "pick") {
            const canvas = workspaceCanvasLoader.item
            const manual = pendingReview.mode === "pick"
            if (intakeBatch || !canvas || !fileWorkspaceVisible || (manual && !canvas.manualBatchAvailable) ||
                !IntakeBatch.matchesActivation(proposal, Array.from(inputs),
                    manual ? proposal.indices : canvas.currentFilteredSourceIndices()))
                return false
            intakeBatch = {project: intakeProject, original: proposal.original.slice()}
            inputs = proposal.paths.slice()
            canvas.clearInputFilters()
            jobPreflightFingerprint = ""
            workflowNotice = qsTr("已切换到临时批次，未开始处理。请重新核对工具和参数。")
            return true
        }
        if (!intakeBatch || intakeBatch.project !== intakeProject ||
            !IntakeBatch.matchesExit(proposal, intakeBatch.original, Array.from(inputs)))
            return false
        intakeBatch = null
        inputs = proposal.paths.slice()
        workspaceCanvasLoader.item?.clearInputFilters()
        jobPreflightFingerprint = ""
        workflowNotice = pendingReview.mode === "keep"
            ? qsTr("已把当前临时批次留作普通队列，未开始处理。")
            : qsTr("已恢复原队列，并保留临时批次中后来加入且未移除的输入。未开始处理。")
        return true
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
        if (typeof path !== "string" || !Array.from(inputs).includes(path))
            return false
        const fileName = (Qt.platform.os === "windows" ? path.replace(/\\/g, "/") : path).split("/").pop()
        if (backend.isDocumentFormat(fileName)) {
            if (pdfReader.visible || !documentViewer.openFromSurface([path], "workspace:" + (++documentRouteSerial))) {
                workflowNotice = qsTr("请先结束当前的查看器会话，再打开此文件。")
                return false
            }
            return true
        }
        const spec = backend.tools.find(tool => tool.id === "file.inspect_asset")
        if (!spec || backend.inspecting)
            return false
        studioPreview.show(spec, [path], {}, output.text)
        return true
    }

    function readTaskDocuments(paths, taskId, directory) {
        const route = "result:" + (++documentRouteSerial)
        if (!pdfReader.visible && documentViewer.openFromSurface(paths, route)) {
            resultDocumentOrigin = {route, taskId, directory, project: intakeProject}
            return true
        }
        if (taskResults.resumeDocuments(taskId, directory))
            taskResults.notice = qsTr("请先结束当前的查看器会话，再阅读这些结果。")
        return false
    }

    function readTaskPair(paths, oldId, newId, relative) {
        const route = "pair:" + (++documentRouteSerial)
        if (!taskResults.visible || pdfReader.visible || !documentViewer.openFromSurface(paths, route)) {
            taskResults.resumePairedDocuments(oldId, newId, relative, true)
            return false
        }
        resultDocumentOrigin = {route, kind: "pair", oldId, newId, relative, project: intakeProject,
            taskId: taskResults.taskId, directory: taskResults.directory}
        return true
    }

    function releaseDocumentOrigin(origin) {
        if (origin.kind === "pair")
            taskResults.releasePairedDocuments(origin.oldId, origin.newId, origin.relative)
        else
            taskResults.releaseDocuments(origin.taskId, origin.directory)
    }

    function finishDocumentRoute(route) {
        const origin = resultDocumentOrigin
        if (!origin || route !== origin.route)
            return
        resultDocumentOrigin = null
        if (origin.project !== intakeProject) {
            releaseDocumentOrigin(origin)
            return
        }
        if (origin.kind === "pair") {
            if (taskResults.taskId !== origin.taskId || taskResults.directory !== origin.directory ||
                !taskResults.resumePairedDocuments(origin.oldId, origin.newId, origin.relative))
                releaseDocumentOrigin(origin)
        } else {
            taskResults.resumeDocuments(origin.taskId, origin.directory)
        }
    }

    property var jobPreflightResult: null
    property string jobPreflightFingerprint: ""
    property double admissionSerial: 0
    property double optionsRevision: 0
    property double outputRevision: 0
    property double stepsRevision: 0
    property var admissionPending: null
    // Revisions, not serialized parameter values: passwords never enter a cache key.
    // A→B→A edits still invalidate a pending admission and require a fresh click.
    onParamsChanged: ++optionsRevision
    onWorkspaceMarkdownDraftChanged: ++optionsRevision
    onStepsChanged: ++stepsRevision
    readonly property string jobPreflightKey: intakeEpoch + ":" + optionsRevision + ":" + outputRevision + ":" + stepsRevision
    readonly property var currentJobPreflight: jobPreflightKey === jobPreflightFingerprint ? jobPreflightResult : null
    onJobPreflightKeyChanged: abandonChangedCheck()
    function abandonChangedCheck() {
        if (admissionPending && !admissionPending.current()) {
            admissionPending = null
            backend.cancelToolPreflight()
        }
    }
    function beginAdmission(operations, paths, destination, independent, current, done) {
        if (admissionPending && admissionPending.current()) return
        const token = String(++admissionSerial)
        admissionPending = {token, current, done}
        backend.startToolPreflight(token, operations, paths, destination, independent)
    }
    function finishAdmission(token, result) {
        const request = admissionPending
        if (!request || request.token !== token) return
        admissionPending = null
        if (request.current()) request.done(result)
    }
    Connections {
        target: backend
        function onToolPreflightReady(ticket, result) { root.finishAdmission(ticket, result) }
    }
    Connections {
        target: toolWorkspace
        function onAdmissionRevisionChanged() { root.abandonChangedCheck() }
    }
    function checkSelectedJob(execute = false) {
        if (!selected) return
        const key = jobPreflightKey, tool = selected
        const paths = Array.from(inputs), destination = output.text
        const values = inlineMarkdown ? Object.assign({}, params, {draft: workspaceMarkdownDraft}) : Object.assign({}, params)
        jobPreflightFingerprint = ""
        beginAdmission([{tool:tool.id, params:values}], paths, destination, !!tool.independentBatch && paths.length > 1,
            () => jobPreflightKey === key, result => {
                jobPreflightResult = result
                jobPreflightFingerprint = key
                if (!execute || result.error) return
                const id = backend.submit(tool.id, paths, values, destination)
                if (!id) { workflowNotice = backend.status || qsTr("未能创建任务，请核对工具和输入。"); return }
                workspaceJobId = id
                for (const parameter of tool.params)
                    if (parameter.kind === "password" || parameter.key === "terms") setParam(parameter.key, "")
            })
    }
    function submitLinearSteps() {
        if (!workflowReady || !steps.length) return
        const key = jobPreflightKey, operations = steps.slice(), paths = inputs.slice(), destination = output.text
        beginAdmission(operations, paths, destination, false, () => jobPreflightKey === key, result => {
            jobPreflightResult = result
            jobPreflightFingerprint = key
            if (result.error) { workflowNotice = result.error; return }
            const before = backend.jobs.length
            backend.submitWorkflow(operations, paths, destination)
            const rows = backend.jobs
            if (rows.length > before) workspaceJobId = rows[rows.length - 1].taskId
            else workflowNotice = backend.status || qsTr("未能创建工作流任务，请核对步骤。")
        })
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
        checks.push("预检不锁定文件；实际读取、编码和写出仍须在执行时复核")
        return checks.join("；")
    }

    function submitSelected() {
        if (!selectedReady || !inputCountValid || incompatibleSelection)
            return
        workflowNotice = ""
        if (selected.id === "file.rename") {
            openRenamePreview()
        } else if (hasStudioPreview && !inlineMarkdown) {
            openStudioPreview()
        } else {
            if (inlineMarkdown && !workspaceMarkdownDraft.trim()) {
                workflowNotice = "请先在中央编辑区输入 Markdown 正文"
                return
            }
            checkSelectedJob(true)
        }
    }

    function actionLabel(tool) {
        if (!tool) return "开始处理"
        if (tool.id === "file.rename") return "预览重命名"
        if (inlineMarkdown) return "导出文档"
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

    function compatibilityMessage(result) {
        if (result?.reason === "partial-input") return qsTr("部分输入可能不兼容。将逐项处理并列出失败原因，不会丢弃文件。")
        return result?.state === "unknown" && inputs.length
             ? "格式或依赖暂无法确认，实际以处理引擎校验为准。" : AllToolsState.conflictMessage(result)
    }

    function recommendationsFor(paths) {
        const profile = paths ? AllToolsState.inputProfile(paths, path => backend.inputMetadata(path)) : workspaceSelection
        if (!profile.length || profile.unchecked.length) return []
        const suffixes = profile.recommendationSuffixes
        // No suffix is not evidence of a folder. A curated suggestion must
        // not contradict a known path kind or a registered format constraint.
        if (profile.length === 1 && profile.files.length && !suffixes[0]) return []
        return ToolNavigation.recommendations(suffixes, profile.length, backend.tools)
            .filter(tool => AllToolsState.compatibility(tool, profile).state !== "conflict")
    }

    function openWorkbench() {
        const suffixes = backend.inputSuffixes(inputs)
        const accepted = inputs.filter((path, i) => suffixes[i] === "pdf" || workbenchImages.includes(suffixes[i]))
        pdfWorkbench.open()
        pdfWorkbench.importPaths(accepted)
        if (accepted.length < inputs.length)
            workflowNotice = "页面工作台只导入 PDF 和支持的图片；其他文件仍留在文件区"
    }

    function openPresets() {
        presetManager.open()
    }

    function openToolWorkspace(kind) {
        const spec = ToolNavigation.workspace(kind)
        if (spec && spec.tools)
            toolWorkspace.show(spec.label, spec.tools, inputs, spec.id)
    }

    function openImageWorkbench() {
        imageWorkbench.open()
        const suffixes = backend.inputSuffixes(inputs)
        const index = suffixes.findIndex(suffix => workbenchImages.includes(suffix) || ["gif", "heic", "heif"].includes(suffix))
        if (index >= 0)
            imageWorkbench.openImage(inputs[index])
        if (inputs.length > (index >= 0 ? 1 : 0))
            workflowNotice = "图片工作台一次打开一张支持的图片，其余输入仍保留"
    }

    function openPdfReader() {
        pdfReader.open()
        const index = backend.inputSuffixes(inputs).indexOf("pdf")
        if (index >= 0)
            pdfReader.openDocument(inputs[index])
        if (inputs.length > (index >= 0 ? 1 : 0))
            workflowNotice = "PDF 阅读器一次打开一份 PDF，其余输入仍保留"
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

    function presetFits(preset, tools) {
        return AllToolsState.sequenceCompatibility(tools, workspaceSelection, preset).state !== "conflict"
    }

    function matchingInputPresets() {
        if (!workspaceSelection.length || workspaceSelection.unknown.length) return []
        return presetCatalog.filter(preset => (preset.suffixes || []).length > 0 &&
            presetFits(preset, presetTools(preset)))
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

    function presetFailure(message) {
        if (presetManager.visible)
            presetManager.notice = message
        else
            workflowNotice = message
    }

    function runPreset(preset) {
        workflowNotice = ""
        presetManager.notice = ""
        const tools = presetTools(preset)
        if (!presetFits(preset, tools)) {
            presetFailure(AllToolsState.conflictMessage(AllToolsState.sequenceCompatibility(tools, workspaceSelection, preset)))
            return
        }
        const identity = presetIdentity(preset), key = jobPreflightKey, manager = presetManager.visible
        const destination = output.text, paths = Array.from(inputs), tool = tools[0]
        const values = {}
        if (!preset.steps)
            for (const parameter of tool.params)
                values[parameter.key] = (preset.params || {})[parameter.key] ?? parameter.default
        const operations = preset.steps || [{tool: tool.id, params: values}]
        beginAdmission(operations, paths, destination, !preset.steps && !!tool.independentBatch && paths.length > 1,
            () => key === jobPreflightKey && manager === presetManager.visible, result => {
                if (result.error) { presetFailure(result.error); return }
                if (!preset.steps) { useSuggestion(tool); params = values }
                if (!preset.steps && tool.id === "file.rename") {
                    presetManager.close(); openRenamePreview(identity); return
                }
                const before = backend.jobs.length
                if (!backend.submitPreset(identity, preset.steps ? "" : tool.id, preset.steps || [], paths,
                                          preset.steps ? {} : values, destination)) {
                    presetFailure(backend.status || "未能启动所选预设"); return
                }
                const rows = backend.jobs
                if (rows.length > before) workspaceJobId = rows[rows.length - 1].taskId
                presetManager.close()
            })
    }

    function chooseTool(tool) {
        if (!tool)
            return
        const route = AllToolsState.presentation(tool, inputs.length).route
        if (route === "imagePrivacy") {
            openPrivacy()
            return
        }
        if (route === "pagesUnavailable") {
            workflowNotice = "页面工作台需要 " + tool.missing_engines.join("、")
            return
        }
        if (route === "pages") {
            openWorkbench()
            return
        }
        if (page !== "tool" && page !== "catalog")
            category = "全部工具"
        if (selected?.id !== tool.id) {
            saveToolDraft()
            selected = tool
            advancedExpanded = false
            params = AllToolsState.restoreDraft(parameterDrafts, tool)
        }
        page = "tool"
        inspectorHidden = false
    }

    function saveToolDraft() {
        if (!selected) return
        parameterDrafts = AllToolsState.saveDraft(parameterDrafts, selected, params)
        const safe = Object.assign({}, params)
        for (const parameter of selected.params || [])
            if (parameter.kind === "password" || parameter.kind === "internal" || parameter.key === "terms")
                safe[parameter.key] = parameter.default
        params = safe
    }

    function closeTool() {
        saveToolDraft()
        selected = null
        params = ({})
        page = "catalog"
        inspectorHidden = false
    }

    function useWorkspaceOutputs(index, paths, nextTool = "") {
        const job = backend.jobs[index]
        if (!job || !job.directory) {
            workflowNotice = "来源任务已不可用，保留当前输入"
            return
        }
        const valid = Array.from(backend.useResults(index, paths))
        if (!valid.length || valid.length !== paths.length || valid.length !== job.outputs?.length) {
            taskResults.showJob(index, job.directory)
            taskResults.notice = "有结果不可用或已变化，当前输入未替换。请检查后勾选要继续处理的项目。"
            return
        }
        if (!resultInputReview.offer(index, valid, false, nextTool))
            workflowNotice = qsTr("无法核实来源任务，当前输入未替换。请重新打开任务结果。")
    }

    function setParam(k,v){if(params[k] !== v) dismissObsoleteIssue(); let p=Object.assign({},params);p[k]=v;params=p}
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
                if (step.params?.terms)
                    throw Error("自定义遮盖词仅限本次处理，请从工作流移除后重新导入")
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
    FileDialog { id: filesDialog; fileMode: FileDialog.OpenFiles; onAccepted: root.addUrls(selectedFiles) }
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
        onTaskSubmitted: id => root.workspaceJobId = id
    }
    ImageWorkbench {
        id: imageWorkbench
        objectName: "imageWorkbench"
        controller: backend
        outputDirectory: output.text
        onOutputDirectorySelected: directory => output.text = directory
    }
    DocumentViewer {
        id: documentViewer
        controller: backend
        service: backend.documentViewer
        onPdfRequested: path => {
            root.viewerPdfReturn = {project: root.intakeProject, route: documentViewer.surfaceRoute}
            pdfReader.open()
            pdfReader.openDocument(path)
        }
        onSurfaceFinished: route => root.finishDocumentRoute(route)
    }
    Connections {
        target: pdfReader
        function onClosed() {
            const trip = root.viewerPdfReturn
            if (!trip) return
            Qt.callLater(() => {
                if (root.viewerPdfReturn !== trip) return
                root.viewerPdfReturn = null
                if (!pdfReader.visible && documentViewer.suspended &&
                        root.intakeProject === trip.project && documentViewer.surfaceRoute === trip.route)
                    documentViewer.show([])
            })
        }
    }
    PdfReader {
        id: pdfReader
        objectName: "pdfReader"
        returnsToViewer: root.viewerPdfReturn !== null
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
    RenamePreview {
        id: renamePreview
        objectName: "renamePreview"; controller: backend
        onTaskSubmitted: id => { if (root.fileWorkspaceVisible) root.workspaceJobId = id }
    }
    StudioPreview {
        id: studioPreview
        controller: backend
        onTaskSubmitted: id => { if (root.fileWorkspaceVisible) root.workspaceJobId = id }
        onIndexedPdfRequested: (path, page) => {
            pdfReader.open()
            pdfReader.openDocumentAt(path, page)
        }
    }
    InputAssistance {
        id: toolInputGuide
        service: backend.inputAssist
        tool: toolWorkspace.visible ? toolWorkspace.selected : root.selected
        paths: toolWorkspace.visible ? toolWorkspace.paths : root.inputs
        parameters: toolWorkspace.visible ? toolWorkspace.parameters : root.params
        active: toolWorkspace.visible || root.inspectorVisible
        admissible: toolWorkspace.visible ? toolWorkspace.admissible :
            root.selectedReady && root.inputCountValid && !root.incompatibleSelection
        scope: JSON.stringify([backend.activeProject, toolWorkspace.visible ? toolWorkspace.workspaceId :
                               root.page + ":" + root.category, toolWorkspace.visible])
        onParameterAccepted: (key, value) => {
            if (toolWorkspace.visible) toolWorkspace.setParameter(key, value)
            else root.setParam(key, value)
        }
    }
    ToolWorkspace {
        id: toolWorkspace
        objectName: "toolWorkspace"
        controller: backend
        inputAssistance: toolInputGuide
        outputDirectory: output.text
        onOutputDirectorySelected: directory => output.text = directory
        onOperationRequested: (spec, paths, parameters) => {
            const route = ToolNavigation.toolOperation(spec.id, parameters)
            if (route === "imagePrivacy") { close(); imagePrivacy.show(paths, output.text) }
            else if (route === "rename") { close(); renamePreview.showPreview(paths, parameters, output.text) }
            else if (route === "studio") { close(); studioPreview.show(spec, paths, parameters, output.text) }
            else {
                const revision = admissionRevision, project = root.intakeProject, destination = output.text
                root.beginAdmission([{tool:spec.id, params:parameters}], paths, destination,
                    !!spec.independentBatch && paths.length > 1,
                    () => toolWorkspace.visible && toolWorkspace.admissionRevision === revision && root.intakeProject === project,
                    result => {
                        toolWorkspace.admissionFeedback = result.error ? result : null
                        if (result.error) return
                        const id = backend.submit(spec.id, paths, parameters, destination)
                        if (id) { toolWorkspace.submittedJobId = id; root.workspaceJobId = id }
                    })
            }
        }
    }
    ProjectWorkbench {
        id: projectWorkbench
        objectName: "projectWorkbench"
        controller: backend
        libraryView: localLibrary
        onInputsActivated: paths => root.replaceWorkspaceInputs(paths)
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
        archiveDestination: output.text
        workspaceInputs: root.inputs
        workspaceRevision: JSON.stringify([root.intakeProject, root.intakeRevision])
        temporaryBatch: !!root.intakeBatch
        onInputsChosen: (mode, paths) => {
            // Preserve the active tool and parameters, manual duplicates, and
            // an identical temporary batch (including its original order).
            if (!IntakeBatch.equal(Array.from(root.inputs), Array.from(paths))) {
                if (mode === "replace") root.replaceWorkspaceInputs(paths)
                else root.inputs = paths
                root.jobPreflightFingerprint = ""
            }
            projectWorkbench.close()
            root.workflowNotice = qsTr("当前输入 %1 项，未运行任务。").arg(paths.length)
        }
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
        documentPreviewAvailable: documentViewer.canOpenFromSurface && !pdfReader.visible
        onDocumentsRequested: (paths, taskId, directory) => root.readTaskDocuments(paths, taskId, directory)
        onPairedDocumentsRequested: (paths, oldId, newId, relative) => root.readTaskPair(paths, oldId, newId, relative)
        onResultFilesChosen: paths => {
            if (!resultInputReview.offer(taskResults.jobIndex, paths, true))
                taskResults.notice = qsTr("来源任务或所选结果不可核实，未更改输入。请重新检查或手动选择文件。")
        }
        onLibraryRequested: (taskId, paths) => localLibrary.showTaskResults(taskId, paths)
        onScanSearchRequested: path => studioPreview.show({id: "file.index_search", label: "搜索扫描资料"},
            [path], {query: "", scope: "content", suffix: "pdf", limit: 100}, output.text)
        onPrivacyReportRequested: (index, path) => imagePrivacy.showReport(index, path)
        onScanQualityPageRequested: (path, page) => {
            pdfReader.open()
            pdfReader.openDocumentAt(path, page)
        }
    }
    ResultInputReview {
        id: resultInputReview
        controller: backend
        workspaceInputs: root.inputs
        projectKey: root.intakeProject
        revision: root.intakeRevision
        temporaryBatch: !!root.intakeBatch
        selectionRevision: taskResults.visible ? taskResults.resultRevision : -1
        visibleSelection: taskResults.ready ? taskResults.matchedSelection : []
        onProjectAbandoned: fromResults => { if (fromResults) taskResults.close() }
        onTransferred: (mode, paths, fromResults, nextTool) => {
            if (fromResults) taskResults.close()
            if (mode === "replace") root.replaceWorkspaceInputs(paths)
            else root.inputs = paths   // preserve the temporary batch's return point
            root.closeTool()
            root.showCategory("全部工具")
            workspaceCanvasLoader.item?.clearInputFilters()
            root.jobPreflightFingerprint = ""
            root.workflowNotice = nextTool ? "" : qsTr("当前有 %1 项输入，请选择下一步工具。未启动任务。").arg(paths.length)
            if (nextTool) root.reopenTool(nextTool)
        }
    }
    ImagePrivacy {
        id: imagePrivacy
        objectName: "imagePrivacy"
        controller: backend
        onSubmitted: root.showTasks()
    }
    TaskDraftDialog {
        id: taskDraft
        objectName: "taskDraftDialog"
        controller: backend
        workspaceInputs: root.inputs
        temporaryBatch: !!root.intakeBatch
        contextToken: JSON.stringify([root.intakeProject, root.intakeEpoch, !!root.intakeBatch])
        onDraftChosen: (tool, paths, values) => {
            // Choosing the existing list is a parameter handoff, not an
            // unrelated new batch. Keep its return-to-original-queue state.
            const unchanged = paths.length === root.inputs.length && paths.every((path, i) => path === root.inputs[i])
            root.chooseTool(tool)
            if (!unchanged) root.replaceWorkspaceInputs(paths)
            root.params = values
            root.workspaceJobId = ""
            root.jobPreflightFingerprint = ""
            root.workflowNotice = "已取回参数，尚未执行。请核对输入和输出目录。"
        }
    }
    TaskHistory {
        id: taskHistory; objectName: "taskHistory"; controller: backend
        onApplicationLogSaved: root.workflowNotice = "脱敏应用日志已保存到所选位置"
    }
    SurfaceDialog {
        id: presetManager
        helpProvider: backend
        helpId: "page.presets"
        visualUi: root.visualUi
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
                    readonly property var admission: AllToolsState.sequenceCompatibility(tools, root.workspaceSelection, modelData)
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
                        Label {
                            Layout.fillWidth: true
                            visible: admission.state === "conflict"
                            text: AllToolsState.conflictMessage(admission)
                            textFormat: Text.PlainText; wrapMode: Text.Wrap
                            color: Theme.muted; font.pixelSize: 11
                        }
                    }
                    GlowButton {
                        text: "运行"
                        enabled: admission.state !== "conflict" && output.text.trim() !== ""
                        onClicked: root.runPreset(modelData)
                    }
                    GlowButton {
                        text: "配置引擎"
                        visible: !backend.hasBundledEngines && admission.reason === "missing-engines"
                        onClicked: { presetManager.close(); root.showMissingEngines() }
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

    FlowEditor { id: flowEditor; controller: backend; onTaskSubmitted: id => root.workspaceJobId = id }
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
        updateService: appUpdater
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
        onReviewDiagnostics: taskHistory.showBatchSelector()
        onClearHistory: clearHistoryPrompt.open()
        onOpenHelpCenter: root.showHelpCenter("")
    }
    Loader {
        id: helpCenterLoader
        active: false
        sourceComponent: HelpCenter {
            controller: backend
            onToolRequested: id => root.openHelpTool(id)
        }
    }
    // No scanning or review controls until a folder row is explicitly opened.
    Loader {
        id: folderContentsLoader
        active: false
        sourceComponent: FolderContentsReview {
            service: backend.folderIntake
            inputs: root.inputs
            revision: root.intakeRevision
            temporaryBatch: !!root.intakeBatch
            // A display-only search does not edit the queue or expire Undo.
            undoContext: JSON.stringify([root.intakeEpoch, root.intakeProject, !!root.intakeBatch])
            onRestorationRequested: (paths, stamp) => {
                if (stamp !== undoContext || !root.fileWorkspaceVisible) return
                root.inputs = paths
                root.jobPreflightFingerprint = ""
                root.workflowNotice = qsTr("已恢复原文件夹和原输入顺序；任务与磁盘文件未变。")
            }
            onReplacementRequested: (paths, stamp, count) => {
                if (stamp !== root.intakeRevision || !root.fileWorkspaceVisible) return
                // Edit this queue, not the saved original in a temporary batch.
                const previous = root.inputs.slice()
                root.inputs = paths
                rememberUndo(previous, paths)
                root.jobPreflightFingerprint = ""
                root.workflowNotice = qsTr("本行文件夹已替换为 %1 个文件，未开始处理。").arg(count)
            }
        }
    }
    Loader {
        id: manualPickerLoader
        active: false
        sourceComponent: ManualInputPicker {
            queue: root.inputs
            revision: root.intakeRevision
            available: !!workspaceCanvasLoader.item?.manualBatchAvailable && root.fileWorkspaceVisible
            onReviewed: (indices, stamp, view) => root.beginInputBatchReview(indices, stamp, view)
        }
    }
    InputBatchReview {
        id: inputBatchReview
        revision: root.intakeRevision
        onConfirmed: stamp => root.applyReviewedInputBatch(stamp)
        onEditRequested: stamp => root.editReviewedInputBatch(stamp)
        onCancelled: root.intakeReview = null
    }
    CommandPalette {
        id: commandPalette
        helpProvider: backend
        objectName: "commandPalette"
        visualUi: root.visualUi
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
        enabled: !commandPalette.visible && !localLibrary.inputReviewVisible && !documentViewer.visible && !helpCenterLoader.item?.visible &&
                 !inputBatchReview.visible && !manualPickerLoader.item?.visible && !folderContentsLoader.item?.visible && !workspaceCanvasLoader.item?.inputOrderVisible && !toolInputGuide.popupVisible
        onActivated: commandPalette.show(search.text)
    }
    Shortcut {
        sequence: "F1"
        enabled: root.shortcutFromMainWindow()
        onActivated: root.showHelpCenter(root.page === "tool" && root.selected ? root.selected.id : "")
    }
    SurfaceDialog {
        id: clearHistoryPrompt
        visualUi: root.visualUi
        title: "清除任务历史"
        width: Math.min(360, parent.width - 32)
        anchors.centerIn: Overlay.overlay
        modal: true
        contentItem: Label { text: "将清除全部任务记录，不仅是当前筛选结果。源文件和导出的结果仍会保留。"; wrapMode: Text.Wrap }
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
        Visual.ProductionSurface {
            visuals: root.visualUi
            kind: "chrome"
            anchors.fill: parent
            anchors.margins: root.visibility === Window.Windowed ? 1 : 0
            anchors.bottomMargin: 0
            fillColor: Theme.sidebar
            radius: 0
            Rectangle {
                anchors { bottom: parent.bottom; left: parent.left; right: parent.right }
                height: 1
                color: Theme.border
            }
        }
        // Keep the existing titlebar pointer response, but let the shared
        // material carry the resting color and translucency.
        HoverHandler { id: chromePointer; enabled: Theme.hoverLight; blocking: false }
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
                    GradientStop { position: 0; color: Qt.rgba(Theme.brand.r, Theme.brand.g, Theme.brand.b, Theme.dark ? .075 : .052) }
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
                         !documentViewer.visible && !pdfReader.visible && !pdfWorkbench.visible && !presetManager.visible && !renamePreview.visible &&
                         !studioPreview.visible && !favorites.visible && !taskResults.visible && !taskHistory.visible &&
                         !commandPalette.visible && !clearHistoryPrompt.visible && !flowEditor.visible &&
                         !toolInputGuide.popupVisible &&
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
            ShellSearch {
                visible: root.page !== "home"
                Layout.preferredWidth: Math.min(355, root.width * 0.34)
                Layout.preferredHeight: 33
                hasFocus: search.activeFocus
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
                                root.saveToolDraft()
                                root.category = "全部工具"
                                root.page = "catalog"
                                root.inspectorHidden = false
                            }
                        }
                        Keys.enabled: !search.inputMethodComposing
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
                objectName: "workspaceMenuButton"
                text: "工作台"
                glyph: "grid"
                centered: false
                quiet: true
                onClicked: workbenchMenu.open()
                SurfaceMenu {
                    id: workbenchMenu
                    objectName: "workspaceMenu"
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
                objectName: "workspaceInputBatchActions"
                visible: !!root.intakeBatch
                text: root.width < 850 ? qsTr("本批 %1").arg(root.inputs.length)
                                      : qsTr("临时批次 · %1 项").arg(root.inputs.length)
                glyph: "folder"; compact: true; quiet: true
                Accessible.name: qsTr("当前实际输入 %1 项，返回原队列").arg(root.inputs.length)
                ToolTip.text: qsTr("点击管理临时批次。换项目或替换整组输入会结束本次批次")
                ToolTip.visible: hovered
                onClicked: inputBatchMenu.open()
                SurfaceMenu {
                    id: inputBatchMenu
                    objectName: "workspaceInputBatchMenu"
                    y: parent.height + 3
                    MenuItem {
                        objectName: "workspaceReviewRestoreBatch"
                        text: qsTr("返回原队列…")
                        onTriggered: root.beginInputBatchExit("restore")
                    }
                    MenuItem {
                        objectName: "workspaceReviewKeepBatch"
                        text: qsTr("留用当前队列…")
                        onTriggered: root.beginInputBatchExit("keep")
                    }
                }
            }
            GlowButton {
                visible: root.fileWorkspaceVisible
                glyph: "panels"; compact: true; quiet: true
                selected: root.inspectorVisible
                Accessible.name: "显示或收起属性面板"
                ToolTip.text: Accessible.name; ToolTip.visible: hovered
                onClicked: {
                    root.inspectorHidden = root.inspectorVisible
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

    footer: Visual.ProductionSurface {
        height: 28
        visuals: root.visualUi
        kind: "chrome"
        radius: 0
        fillColor: Theme.sidebar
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

    // Search keeps the existing native field and shortcut; only its substrate
    // changes. A paint-only focus ring remains visible over any material.
    component ShellSearch: Item {
        id: searchShell
        property bool hasFocus: false
        HoverHandler { id: searchPointer; enabled: Theme.hoverLight; blocking: false }
        Visual.ProductionSurface {
            anchors.fill: parent
            visuals: root.visualUi
            kind: "search"
            fillColor: Theme.surface
            borderColor: Theme.border
            hovered: searchPointer.hovered
        }
        Rectangle {
            anchors.fill: parent
            radius: Theme.radius
            border.color: Theme.emphasis
            border.width: 1
            color: "transparent"
            visible: searchShell.hasFocus
        }
    }

    component Navigator: GlowButton {
        property string label: ""
        materialRole: selected ? "navigationSelection" : "control"
        grouped: true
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
        Visual.ProductionSurface {
            objectName: "primaryNavigation"
            Layout.preferredWidth: root.effectiveCollapsed ? 52 : 164
            Layout.fillHeight: true
            clip: true
            visuals: root.visualUi
            kind: "rail"
            fillColor: Theme.sidebar
            radius: 0
            Behavior on Layout.preferredWidth {
                enabled: !Theme.reduceMotion
                NumberAnimation { duration: 145; easing.type: Easing.OutCubic }
            }
            Rectangle { anchors.right: parent.right; height: parent.height; width: 1; color: Theme.border }
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: root.effectiveCollapsed ? 6 : 9
                spacing: 4
                Item {
                    Layout.fillWidth: true
                    implicitHeight: navButtons.implicitHeight + 6
                    Visual.GlassSurface {
                        objectName: "navigationGlass"
                        anchors.fill: parent
                        group: navButtons
                    }
                    ColumnLayout {
                        id: navButtons
                        anchors.fill: parent
                        anchors.margins: 3
                        spacing: 4
                        Navigator { label: "首页"; glyph: "home"; selected: root.page === "home"; onClicked: root.showCategory("常用") }
                        Navigator {
                            label: "全部工具"; glyph: "grid"
                            selected: root.fileWorkspaceVisible && root.category !== "收藏"
                            onClicked: root.showCategory("全部工具")
                        }
                        Navigator {
                            objectName: "openNetworkMedia"
                            label: qsTr("拾光 · 视频采集"); glyph: "video"; selected: root.page === "network"
                            onClicked: root.showCategory("网络媒体")
                        }
                        Repeater {
                            model: root.workWindows
                            delegate: Navigator {
                                required property var modelData
                                objectName: "open" + modelData.name
                                label: modelData.title
                                glyph: modelData.icon
                                selected: root.page === "workWindow" && root.category === modelData.title
                                onClicked: root.showCategory(modelData.title)
                            }
                        }
                        Navigator { label: "我的收藏"; glyph: "star"; selected: root.fileWorkspaceVisible && root.category === "收藏"; onClicked: root.showCategory("收藏") }
                        Navigator { label: "自动化"; glyph: "code"; selected: root.page === "automation"; onClicked: root.showAutomation() }
                        Navigator { label: "历史记录"; glyph: "clock"; selected: root.page === "tasks"; onClicked: root.showTasks() }
                    }
                }
                Item { Layout.fillHeight: true }
                Navigator {
                    objectName: "openHelpCenter"
                    grouped: false; label: "帮助中心"; glyph: "help"
                    onClicked: root.showHelpCenter("")
                }
                Navigator { grouped: false; label: "设置"; glyph: "settings"; selected: root.page === "settings"; onClicked: root.showSettings("general") }
            }
        }

        StackLayout {
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.fillHeight: true
            clip: true
            currentIndex: ({home: 0, catalog: 1, tool: 1, automation: 2, tasks: 3, settings: 4, network: 5, workWindow: 6})[root.page] ?? 0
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
                    PageGuideTitle {
                        Layout.fillWidth: true
                        visible: root.page === "home"
                        title: qsTr("工作台"); titleSize: 29; guideId: "page.home"
                    }
                    ShellSearch {
                        visible: root.page === "home"
                        Layout.fillWidth: true
                        Layout.preferredHeight: 48
                        hasFocus: homeSearch.activeFocus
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
                                Keys.enabled: !homeSearch.inputMethodComposing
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
                        onFilesRequested: filesDialog.open()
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
                            text: visible ? "这组文件没有可直接推荐的操作" + root.unsupportedFormats()
                                  + "。可按分类选择适用的工具。" : ""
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
                                SurfaceMenu {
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
                    }
                    GridLayout {
                        id: toolsView
                        Layout.fillWidth: true
                        columns: width >= 890 ? (root.page === "home" && !root.searchQuery ? 3 : 4) :
                                 width >= 650 ? 3 : width >= 390 ? 2 : 1
                        columnSpacing: 6
                        rowSpacing: 3
                        Repeater {
                            // Do not build a second, invisible grid of every tool
                            // when the file workspace or another page is active.
                            model: root.page === "home" && root.category === "常用" ? root.visibleTools : []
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
                        Layout.fillWidth: true; Layout.preferredHeight: Math.max(32, Math.min(280, compactContentHeight + 1))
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
                spacing: 5
                RowLayout {
                    Layout.fillWidth: true
                    Layout.leftMargin: 16; Layout.rightMargin: 12; Layout.topMargin: 12
                    PageGuideTitle {
                        Layout.fillWidth: true
                        title: qsTr("文件工作台"); titleSize: 24
                        guideId: root.category === "收藏" ? "page.favorites" : "page.catalog"
                    }
                    GlowButton {
                        visible: !root.inspectorVisible
                        text: "工具面板"; glyph: "panels"; compact: true
                        onClicked: root.inspectorHidden = false
                    }
                    GlowButton {
                        text: "编辑收藏"; glyph: "star"; quiet: true; compact: true
                        onClicked: favorites.open()
                    }
                }
                Visual.ProductionTabTray {
                    objectName: "workspaceCategories"
                    Layout.fillWidth: true; Layout.minimumWidth: 0; Layout.maximumWidth: implicitWidth
                    Layout.leftMargin: 12; Layout.rightMargin: 12
                    ui: root.visualUi.ui
                    labels: root.workspaceCategoryEntries.map(entry => entry.title)
                    icons: root.workspaceCategoryEntries.map(entry => entry.icon)
                    buttonNamePrefix: "workspaceCategory-"
                    currentIndex: root.workspaceCategoryEntries.findIndex(entry => entry.title === root.category)
                    onChosen: index => root.showCategory(root.workspaceCategoryEntries[index].title)
                }
                Flow {
                    Layout.fillWidth: true
                    Layout.leftMargin: 16; Layout.rightMargin: 12
                    visible: root.workspacesFor(root.category).length > 0
                    spacing: 4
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
                ErrorFeedback {
                    id: workspaceError
                    objectName: "workspaceErrorFeedback"
                    Layout.fillWidth: true; Layout.leftMargin: 10; Layout.rightMargin: 8
                    controller: backend
                    readonly property bool beforeRun: !!root.currentJobPreflight?.error && root.page === "tool"
                    readonly property var row: root.workspaceTask?.task
                    readonly property string fixField: feedback?.field || ""
                    readonly property bool canFix: root.selected && (beforeRun || row?.toolId === root.selected?.id)
                        && !!fixField && (fixField === "output" || (root.selected?.params || []).some(p => p.key === fixField))
                    feedback: beforeRun ? root.currentJobPreflight : root.workspaceRunIssue
                    batch: !beforeRun && row?.batch ? row.batch : null
                    heading: beforeRun ? qsTr("尚未提交") : (row ? row.title + " · " + row.state : "")
                    identity: beforeRun ? "preflight:" + root.jobPreflightFingerprint : root.workspaceJobId
                    fixLabel: canFix ? qsTr("定位参数") : (!beforeRun && row?.feedback && !row?.batch ? qsTr("执行记录") : "")
                    onFixRequested: if (canFix) root.showIssueParameter(fixField)
                        else if (row) taskHistory.showTask(row.taskId, row.title)
                    retryFailed: !beforeRun && !!row?.canRetryFailed
                    retryStarted: !beforeRun && !!row?.batchRetriedAs
                    onRetryRequested: {
                        const error = backend.retryTask(row.taskId)
                        if (error) root.workflowNotice = error
                    }
                }
                Loader {
                    id: workspaceCanvasLoader
                    Layout.fillWidth: true; Layout.fillHeight: true
                    active: root.fileWorkspaceVisible
                    sourceComponent: AllToolsCanvas {
                        visualUi: root.visualUi
                        controller: backend
                        files: root.inputs
                        inputProfile: root.workspaceSelection
                        intakeBatchActive: !!root.intakeBatch
                        onIntakeBatchRequested: root.beginInputBatchReview()
                        onManualBatchRequested: {
                            if (!manualBatchAvailable || inputBatchReview.visible) return
                            manualPickerLoader.active = true
                            manualPickerLoader.item?.offer(inputIndex)
                        }
                        inputContext: root.intakeEpoch
                        onOrderRequested: paths => {
                            root.inputs = paths
                            root.jobPreflightFingerprint = ""
                        }
                        conflictRows: root.page === "tool" && root.incompatibleSelection
                                      ? root.currentCompatibility.indices : []
                        recommendations: root.category === "全部工具" || ["收藏", "最近使用"].includes(root.category)
                                         ? root.suggestions : root.suggestions.filter(tool => root.sectionFor(tool) === root.category)
                        favoriteTools: root.featuredTools
                        recentTools: root.recentToolIds
                        matchingPresets: root.matchingPresets
                        notice: root.incompatibleSelection && root.page === "tool"
                                ? root.compatibilityMessage(root.currentCompatibility) : root.workflowNotice
                        resultTask: root.workspaceTask
                        nonFileMode: root.sourceFreeEditor ? root.selected.id : ""
                        markdownDraft: root.workspaceMarkdownDraft
                        onMarkdownEdited: draft => root.workspaceMarkdownDraft = draft
                        onResultFileRequested: (index, path) => backend.openResult(index, path)
                        onFilesRequested: filesDialog.open()
                        onFolderRequested: folder.open()
                        onClipboardRequested: root.pasteClipboardInput()
                        onImported: urls => root.addUrls(urls)
                        canUndoFolderContents: folderContentsLoader.item?.canUndo ?? false
                        onUndoFolderContentsRequested: folderContentsLoader.item?.undoSelection()
                        onFolderContentsRequested: index => {
                            if (root.fileWorkspaceVisible && root.workspaceSelection.displayRows[index]?.kind === "folder") {
                                folderContentsLoader.active = true
                                folderContentsLoader.item?.show(index)
                            }
                        }
                        onPreviewRequested: path => root.previewInput(path)
                        onRemoveRequested: index => root.removeInput(index)
                        onMoveRequested: (from, to) => root.moveInput(from, to)
                        onClearRequested: root.inputs = []
                        onToolChosen: tool => root.chooseTool(tool)
                        onPresetChosen: preset => root.runPreset(preset)
                        onResultRequested: (index, directory) => taskResults.showJob(index, directory)
                        onResultDirectoryRequested: directory => backend.openFolder(directory)
                        onContinueRequested: id => root.reopenTool(id)
                        onUseOutputsRequested: (index, paths) => root.useWorkspaceOutputs(index, paths)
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
                    PageGuideTitle {
                        Layout.fillWidth: true
                        title: qsTr("自动化"); titleSize: 27; guideId: "page.automation"
                    }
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
                        Layout.fillWidth: true; Layout.preferredHeight: Math.max(49, Math.min(280, compactContentHeight + 1))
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
                    PageGuideTitle {
                        Layout.fillWidth: true
                        title: qsTr("历史记录"); guideId: "page.history"
                    }
                    GlowButton { text: "最近用过的工具"; quiet: true; onClicked: root.showCategory("最近使用") }
                    GlowButton {
                        objectName: "previewApplicationLog"
                        text: "导出应用日志"; quiet: true
                        onClicked: taskHistory.showApplicationLog()
                    }
                    GlowButton {
                        objectName: "clearAllTaskHistory"
                        text: "清除全部历史"; quiet: true; destructive: true
                        enabled: !backend.busy && backend.jobs.length > 0 && !historyList.narrowed
                        onClicked: clearHistoryPrompt.open()
                    }
                }
                RowLayout {
                    Layout.fillWidth: true; Layout.leftMargin: 17; Layout.rightMargin: 17
                    GlowButton { text: "全部任务"; quiet: true; selected: root.historyScope === "all"; onClicked: root.historyScope = "all" }
                    GlowButton { text: "进行中"; quiet: true; selected: root.historyScope === "active"; onClicked: root.historyScope = "active" }
                    GlowButton { text: "自动化"; quiet: true; selected: root.historyScope === "automation"; onClicked: root.historyScope = "automation" }
                    Item { Layout.fillWidth: true }
                    GlowButton {
                        objectName: "previewFilteredDiagnostics"
                        visible: historyList.narrowed
                        enabled: historyList.entries.length > 0 && historyList.entries.length <= 50
                        text: historyList.entries.length > 50 ? "请筛至 50 项以内" : "预览筛选项脱敏诊断"
                        quiet: true; compact: true
                        onClicked: historyList.previewMatches()
                    }
                }
                TaskList {
                    id: historyList
                    objectName: "historyList"
                    Layout.fillWidth: true; Layout.fillHeight: true
                    Layout.leftMargin: 17; Layout.rightMargin: 17
                    controller: backend; scope: root.historyScope
                    onDiagnosticsRequested: ids => taskHistory.showFilteredDiagnostics(ids)
                    onDraftRequested: id => taskDraft.showTask(id)
                    onRecordsRequested: task => taskHistory.showTask(task.taskId, task.title)
                    onResultRequested: (index, directory) => taskResults.showJob(index, directory)
                }
            }
            Item { id: settingsHost; objectName: "settingsPage"; Layout.fillWidth: true; Layout.fillHeight: true }
            NetworkMediaPage {
                id: networkPage
                manager: workspaceHost
                onChooseManifest: mediaHandoff.choose()
                onDroppedFiles: urls => root.addUrls(urls)
                objectName: "networkPage"
                Layout.fillWidth: true; Layout.fillHeight: true
                controller: backend
                visuals: root.visualUi
                defaultOutput: root.preferredOutput || backend.outputDefault
                onDiagnosticsRequested: ids => taskHistory.showFilteredDiagnostics(ids)
                onRecordsRequested: task => taskHistory.showTask(task.taskId, task.title)
                onResultRequested: (index, directory) => taskResults.showJob(index, directory)
                onContinueRequested: (index, tool) => {
                    const job = backend.jobs[index]
                    if (job?.mediaKey && job.outputs?.length)
                        root.useWorkspaceOutputs(index, Array.from(job.outputs, item => item.path), tool)
                }
            }
            WorkWindowPage {
                objectName: "workWindowPage"
                Layout.fillWidth: true; Layout.fillHeight: true
                manager: workspaceHost
                controller: backend
                visuals: root.visualUi
                entry: root.currentWindowEntry
            }
        }
        Visual.ProductionSurface {
            id: workspaceSide
            objectName: "workspaceSidePanel"
            visible: root.inspectorVisible
            Layout.preferredWidth: Math.min(root.workspacePanelWidth, root.panelMaximumWidth)
            Layout.maximumWidth: root.panelMaximumWidth
            Layout.fillHeight: true
            clip: true
            visuals: root.visualUi
            kind: "rail"
            radius: 0
            fillColor: Theme.sidebar
            AllToolsCatalogPane {
                id: sideCatalog
                objectName: "allToolsCatalog"
                visualUi: root.visualUi
                anchors.fill: parent
                anchors.margins: 10
                visible: root.page === "catalog"
                tools: backend.tools
                category: root.category
                externalQuery: search.text
                compatibleIds: root.inputs.length ? Object.keys(root.workspaceCompatibility)
                                                       .filter(id => root.workspaceCompatibility[id].state === "confirmed") : []
                recommendedIds: root.suggestions.map(tool => tool.id)
                favoriteIds: root.featuredTools
                recentIds: root.recentToolIds
                hasInputs: root.inputs.length > 0
                selectedToolId: root.selected?.id || ""
                onToolChosen: tool => root.reopenTool(tool.id)
                onFavoriteToggled: tool => root.toggleFavorite(tool.id)
            }
            Rectangle {
                anchors.left: parent.left; width: 5; height: parent.height
                z: 4
                color: panelResize.containsMouse || panelResize.pressed ? Theme.emphasis : "transparent"
                MouseArea {
                    id: panelResize
                    objectName: "workspacePanelResize"
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.SplitHCursor
                    property real originX
                    property real originWidth
                    onPressed: mouse => {
                        originX = mapToItem(root.contentItem, mouse.x, mouse.y).x
                        originWidth = workspaceSide.width
                    }
                    onPositionChanged: mouse => {
                        if (pressed)
                            root.workspacePanelWidth = Math.max(242, Math.min(root.panelMaximumWidth,
                                originWidth + originX - mapToItem(root.contentItem, mouse.x, mouse.y).x))
                    }
                }
            }
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 13
                visible: root.page === "tool"
                spacing: 8
                GlowButton {
                    objectName: "backToAllTools"; text: "返回全部功能"; glyph: "back"; quiet: true
                    onClicked: root.closeTool()
                }
                Label {
                    text: root.selected?.label || "处理选项"; color: Theme.ink
                    font.pixelSize: 19; font.weight: Font.DemiBold
                    Layout.fillWidth: true; wrapMode: Text.Wrap
                }
                Label {
                    objectName: "selectedToolSummary"
                    text: selectedGuide.guideSummary
                    visible: !!text
                    color: Theme.secondary
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    textFormat: Text.PlainText
                    maximumLineCount: 3
                    elide: Text.ElideRight
                }
                ScrollView {
                    id: details
                    Layout.fillWidth: true; Layout.fillHeight: true
                    contentWidth: availableWidth
                    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                    clip: true
                    ColumnLayout {
                        width: details.availableWidth
                        spacing: 8
                        ToolHelp {
                            id: selectedGuide
                            objectName: "activeToolHelp"
                            Layout.fillWidth: true
                            provider: backend
                            tool: root.selected
                            showSummary: false
                        }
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
                        Repeater { id: basicEditors; model: root.basicParameters; delegate: ParameterEditor {} }
                        GlowButton {
                            objectName: "advancedOptions"
                            visible: root.advancedParameters.length > 0
                            text: "高级选项"; glyph: root.advancedExpanded ? "down" : "chevron"
                            quiet: true; compact: true; centered: false; Layout.fillWidth: true
                            onClicked: root.advancedExpanded = !root.advancedExpanded
                        }
                        Repeater { id: advancedEditors; model: root.advancedExpanded ? root.advancedParameters : []; delegate: ParameterEditor {} }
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
                            visible: root.steps.length > 0 && root.workflowAdmission.state === "conflict"
                            text: AllToolsState.conflictMessage(root.workflowAdmission)
                            textFormat: Text.PlainText
                            color: root.muted; wrapMode: Text.Wrap; Layout.fillWidth: true
                        }
                        GlowButton { objectName: "runLinearSteps"; text:"执行工作流"; Layout.fillWidth: true; enabled: !root.admissionPending && root.workflowReady && output.text.trim().length > 0; onClicked: root.submitLinearSteps() }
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
                        onTextChanged: ++root.outputRevision
                        text: root.preferredOutput || backend.outputDefault
                        Layout.fillWidth: true
                        Accessible.name: "输出目录"
                        onTextEdited: root.dismissObsoleteIssue()
                    }
                    GlowButton { compact: true; glyph: "folder"; Accessible.name: "选择输出目录"; onClicked: outputFolder.open() }
                }
                Label {
                    Layout.fillWidth: true
                    visible: !!root.selected && (!root.inputCountValid || root.incompatibleSelection)
                    text: root.incompatibleSelection ? root.compatibilityMessage(root.currentCompatibility) : root.selected ? (root.selected.minimum === root.selected.maximum ?
                          "需要 " + root.selected.minimum + " 项输入" :
                          root.selected.maximum ? "支持 " + root.selected.minimum + "–" + root.selected.maximum + " 项输入" :
                                                  "至少需要 " + root.selected.minimum + " 项输入") : ""
                    wrapMode: Text.WordWrap; color: Theme.muted; font.pixelSize: 11
                }
                GlowButton {
                    objectName: "jobPreflightButton"
                    text: root.admissionPending ? "正在检查…" : "提交前检查"
                    quiet: true; compact: true; Layout.fillWidth: true
                    enabled: !root.admissionPending && !!root.selected && root.inputCountValid && output.text.trim().length > 0
                    onClicked: root.checkSelectedJob()
                }
                Label {
                    objectName: "jobPreflightSummary"
                    visible: !!root.currentJobPreflight && !root.currentJobPreflight.error
                    Layout.fillWidth: true
                    textFormat: Text.PlainText
                    wrapMode: Text.Wrap
                    text: root.jobPreflightText(root.currentJobPreflight)
                    color: root.currentJobPreflight && root.currentJobPreflight.error ? Theme.ink : Theme.muted
                }
                Label {
                    Layout.fillWidth: true
                    visible: root.currentCompatibility?.state === "unknown" && root.inputs.length > 0
                    text: root.compatibilityMessage(root.currentCompatibility)
                    color: Theme.muted; wrapMode: Text.Wrap; font.pixelSize: 11
                }
                Label {
                    Layout.fillWidth: true
                    visible: !!root.workspaceTask && !Feedback.isIssue(root.workspaceTask.task.state)
                    text: root.workspaceTask ? root.workspaceTask.task.state + " · " + root.workspaceTask.task.title : ""
                    color: Theme.muted; elide: Text.ElideRight; textFormat: Text.PlainText
                }
                ProgressBar {
                    Layout.fillWidth: true
                    visible: root.workspaceTask?.task.state === "运行中"
                    indeterminate: root.workspaceTask?.task.progress < 0
                    value: visible ? Math.max(0, root.workspaceTask.task.progress) : 0
                }
                GlowButton {
                    objectName: "runSelectedTool"
                    text: root.actionLabel(root.selected)
                    primary: true; Layout.fillWidth: true
                    enabled: !root.admissionPending && root.selectedReady && root.inputCountValid && !root.incompatibleSelection &&
                             (!root.inlineMarkdown || !!root.workspaceMarkdownDraft.trim()) && output.text.trim().length > 0
                    onClicked: root.submitSelected()
                }
            }
        }
    }

    component ParameterEditor: ToolParameterEditor {
        id: editor
        required property var modelData
        parameter: modelData
        Layout.fillWidth: true
        value: root.params[modelData.key]
        hint: HelpData.tip(backend, root.selected, modelData, selectedGuide.guideEntry)
        choiceLabels: modelData.key === "mode" && root.selected?.id === "file.rename" ?
                      ["编号", "替换文字", "按拍摄日期", "正则替换"] : modelData.choices || []
        assistanceLabel: toolWorkspace.visible ? "" : toolInputGuide.actionLabel(modelData.key)
        assistanceReady: !toolWorkspace.visible && toolInputGuide.canOpen(modelData.key)
        onAssistanceRequested: toolInputGuide.openFor(modelData.key)
        onEdited: value => root.setParam(modelData.key, value)
    }

    component PageGuideTitle: RowLayout {
        id: heading
        required property string title
        required property string guideId
        property int titleSize: 26
        readonly property var entry: HelpData.entry(backend, guideId)
        spacing: 6
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 2
            Label {
                Layout.fillWidth: true
                text: heading.title
                textFormat: Text.PlainText
                color: Theme.ink
                font.pixelSize: heading.titleSize
                font.weight: Font.DemiBold
                elide: Text.ElideRight
            }
            Label {
                objectName: "pageHelpSummary"
                Layout.fillWidth: true
                visible: !!text
                text: heading.entry?.summary || ""
                textFormat: Text.PlainText
                color: Theme.secondary
                elide: Text.ElideRight
            }
        }
        ToolHelpButton {
            provider: backend
            guideId: heading.guideId
            guideEntry: heading.entry
            toolTitle: heading.title
            text: qsTr("说明")
        }
    }
}
