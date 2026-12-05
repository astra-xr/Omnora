pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts

SurfaceDialog {
    id: editor
    title: "文件自动化工作流"
    objectName: "flowEditor"
    anchors.centerIn: Overlay.overlay
    width: parent.width - 22
    height: parent.height - 22
    modal: true
    required property var controller
    property var files: []
    property string outputDirectory: ""
    property var nodes: []
    property string chosenId: ""
    property string notice: ""
    property string wireSource: ""
    property point wireEnd: Qt.point(0, 0)
    property var moving: null
    property var previewRows: []
    property string previewMessage: ""
    property bool showNodeProperties: true
    readonly property var selected: nodes.find(node => node.id === chosenId) || null
    readonly property var tools: Array.from(controller.tools).filter(item => item.id !== "folder.batch"
        && !item.params.some(param => param.kind === "password"))
    readonly property var spec: selected ? tools.find(item => item.id === selected.tool) : null
    readonly property var diagram: arrange(nodes)
    readonly property var groups: groupBounds()

    function show(paths, output) {
        files = Array.from(paths)
        outputDirectory = output
        notice = ""
        open()
    }

    function showRules(paths, output) {
        show(paths, output)
        trigger.open()
    }

    function showTemplate(paths, output, key) {
        show(paths, output)
        if (key === "sample")
            template()
        else
            load(controller.flowTemplate(key))
    }

    function template() {
        nodes = [
            {id: "pdf", kind: "filter", from: ["input"], extensions: ["pdf"]},
            {id: "images", kind: "filter", from: ["input"], extensions: ["jpg", "jpeg", "png", "webp", "bmp", "tif", "tiff"]},
            {id: "ocr", kind: "tool", from: ["pdf"], tool: "pdf.ocr", mode: "each", params: {}},
            {id: "compress", kind: "tool", from: ["images"], tool: "image.compress", mode: "each", params: {}}
        ]
        chosenId = "ocr"
        notice = ""
    }

    function arrange(flow) {
        const positions = Object.create(null)
        positions.input = {x: 20, y: 22, depth: 0}
        const rows = {0: 1}
        let remaining = flow.slice()
        while (remaining.length) {
            const ready = remaining.filter(node => node.from.every(parent => !!positions[parent]))
            if (!ready.length)
                break
            for (const node of ready) {
                const depth = 1 + Math.max(...node.from.map(parent => positions[parent].depth))
                const index = rows[depth] || 0
                positions[node.id] = {x: 20 + depth * 164, y: 22 + index * 66, depth}
                const point = moving && moving.id === node.id ? moving : node.position
                if (point && Number.isFinite(point.x) && Number.isFinite(point.y)) {
                    positions[node.id].x = Math.min(9000, Math.max(20, point.x))
                    positions[node.id].y = Math.min(9000, Math.max(22, point.y))
                }
                rows[depth] = index + 1
            }
            remaining = remaining.filter(node => !positions[node.id])
        }
        return positions
    }

    function add(kind) {
        if (nodes.length >= 32)
            return
        let suffix = 1
        while (nodes.some(node => node.id === "node" + suffix)) ++suffix
        const node = {id: "node" + suffix, kind, from: [selected ? selected.id : "input"]}
        if (kind === "filter") node.extensions = ["pdf"]
        else if (kind === "approval") node.prompt = ""
        else {
            node.tool = "file.hash"
            node.mode = "each"
            node.params = {}
        }
        nodes = nodes.concat([node])
        chosenId = node.id
    }

    function update(fields) {
        nodes = nodes.map(node => node.id === chosenId ? Object.assign({}, node, fields) : node)
    }

    function chooseTool(toolId) {
        const tool = tools.find(item => item.id === toolId)
        update({tool: toolId, params: {}, mode: tool && tool.minimum > 1 ? "batch" : selected.mode || "each"})
    }

    function editParam(key, value) {
        update({params: Object.assign({}, selected.params || {}, {[key]: value})})
    }

    function remove() {
        if (!selected || nodes.some(node => node.from.includes(chosenId)))
            return
        nodes = nodes.filter(node => node.id !== chosenId)
        chosenId = ""
    }

    function allowedParent(id, target) {
        const parents = [id]
        const seen = new Set()
        while (parents.length) {
            const name = parents.pop()
            if (name === target) return false
            if (seen.has(name)) continue
            seen.add(name)
            const parent = nodes.find(node => node.id === name)
            if (parent) parents.push(...parent.from)
        }
        return true
    }

    function connectParent(id, enabled) {
        const parents = selected.from.filter(parent => parent !== id)
        if (enabled) parents.push(id)
        if (parents.length) {
            if (enabled) wire(id, chosenId)
            else update({from: parents})
        }
    }

    function wire(source, target) {
        const next = nodes.find(node => node.id === target)
        if (!next || (source !== "input" && !nodes.some(node => node.id === source))) {
            notice = "请选择有效的源节点和目标节点"
            return false
        }
        if (!allowedParent(source, target)) {
            notice = "连接会形成环路"
            return false
        }
        if (next.from.includes(source)) return true
        nodes = nodes.map(node => node.id === target
                          ? Object.assign({}, node, {from: node.from.concat(source)}) : node)
        const previous = nodes.find(node => node.id === source)
        const out = previous && tools.find(tool => tool.id === previous.tool)
        const dest = tools.find(tool => tool.id === next.tool)
        const defaults = out && out.params.find(item => item.key === "format")
        const format = out && out.flow_produces && defaults
              ? (previous.params || {}).format || out.flow_produces : out && out.flow_produces
        const formats = format ? [format] : previous && previous.match !== "exclude" ? previous.extensions || [] : []
        notice = dest && dest.flow_accepts && dest.flow_accepts.length && formats.length
                && formats.every(ext => !dest.flow_accepts.includes(ext.toLowerCase()))
                 ? "格式可能不匹配，运行前可预演检查" : ""
        return true
    }

    function completeWire(point) {
        const from = wireSource
        wireSource = ""
        const target = nodes.find(node => {
            const at = diagram[node.id]
            return at && Math.abs(at.x - point.x) < 24 && Math.abs(at.y + 22 - point.y) < 22
        })
        if (target) wire(from, target.id)
    }

    function finishMove() {
        if (!moving) return
        const change = moving
        moving = null
        nodes = nodes.map(node => node.id === change.id
                          ? Object.assign({}, node, {position: {x: Math.round(change.x), y: Math.round(change.y)}}) : node)
    }

    function groupBounds() {
        const result = new Map()
        for (const node of nodes) {
            if (!node.group || !diagram[node.id]) continue
            const at = diagram[node.id]
            const bounds = result.get(node.group) || [at.x, at.y, at.x + 136, at.y + 44]
            result.set(node.group, [Math.min(bounds[0], at.x), Math.min(bounds[1], at.y),
                                    Math.max(bounds[2], at.x + 136), Math.max(bounds[3], at.y + 44)])
        }
        return Array.from(result, ([name, bounds]) => ({name, bounds}))
    }

    function editCondition(field, op, value) {
        const rest = (selected.conditions || []).filter(item => item.field !== field || item.op !== op)
        if (value !== null && value !== "") rest.push({field, op, value})
        update({conditions: rest})
    }

    function condition(field, op) {
        const found = selected && (selected.conditions || []).find(item => item.field === field && item.op === op)
        return found ? found.value : null
    }

    function model() {
        return {version: 1, nodes: nodes}
    }

    function runToSelected() {
        const required = new Set()
        const queue = [chosenId]
        while (queue.length) {
            const id = queue.pop()
            const node = nodes.find(entry => entry.id === id)
            if (!node || required.has(id)) continue
            required.add(id)
            queue.push(...node.from)
        }
        const plan = {version: 1, nodes: nodes.filter(node => required.has(node.id))}
        const error = controller.submitGraph(plan, files, outputDirectory)
        notice = error || "已提交所选节点及其上游，可在任务中心查看产物"
    }

    function unfinishedBranch() {
        return nodes.find(node => node.kind === "filter" && !nodes.some(next => next.from.includes(node.id)))
    }

    function load(text) {
        try {
            const plan = JSON.parse(text)
            const classes = ["filter", "tool", "approval"]
            if (plan.version !== 1 || !Array.isArray(plan.nodes) || !plan.nodes.length || plan.nodes.length > 32)
                throw Error("工作流需要版本 1 和 1–32 个节点")
            const ids = plan.nodes.map(node => node.id)
            if (new Set(ids).size !== ids.length || ids.some(id => typeof id !== "string"
                    || !/^[a-z][a-z0-9_-]{0,31}$/.test(id) || id === "input"))
                throw Error("节点 ID 无效或重复")
            for (const node of plan.nodes) {
                if (!classes.includes(node.kind) || !Array.isArray(node.from) || !node.from.length ||
                    node.from.some(parent => parent !== "input" && !ids.includes(parent)))
                    throw Error("节点类型或上游连接无效")
                if (node.kind === "filter" && !(Array.isArray(node.extensions) && node.extensions.length)
                        && !(Array.isArray(node.conditions) && node.conditions.length))
                    throw Error("条件节点至少需要一项匹配条件")
                if (node.kind === "tool" && (!tools.some(tool => tool.id === node.tool)
                        || Object.keys(node.params || {}).some(key => key.toLowerCase() === "password")))
                    throw Error("包含不可用或带密码的工具")
            }
            if (Object.keys(arrange(plan.nodes)).length !== plan.nodes.length + 1)
                throw Error("工作流包含循环连接")
            nodes = plan.nodes
            chosenId = nodes[0].id
            notice = ""
            return true
        } catch (error) {
            notice = String(error)
            return false
        }
    }

    function nodeLabel(node) {
        if (node.kind === "approval") return "人工确认"
        if (node.kind === "filter")
            return (node.match === "exclude" ? "排除 " : "筛选 ") + ((node.extensions || []).join(", ") || "文件属性")
        const item = tools.find(tool => tool.id === node.tool)
        return item ? item.label : node.tool
    }

    onDiagramChanged: if (wires) wires.requestPaint()
    onWireEndChanged: if (wires) wires.requestPaint()
    onWireSourceChanged: if (wires) wires.requestPaint()

    component Port: Rectangle {
        id: port
        required property string nodeId
        required property Item canvasItem
        property bool outputPort: false
        width: 16; height: 16; radius: 8
        color: outputPort ? Theme.brand : Theme.artboard
        border.color: Theme.brand
        border.width: 2
        z: 3
        MouseArea {
            id: wireDrag
            anchors.fill: parent
            anchors.margins: -3
            enabled: port.outputPort
            preventStealing: true
            cursorShape: Qt.CrossCursor
            onPressed: mouse => {
                editor.wireSource = port.nodeId
                editor.wireEnd = wireDrag.mapToItem(port.canvasItem, mouse.x, mouse.y)
            }
            onPositionChanged: mouse => {
                if (pressed) editor.wireEnd = wireDrag.mapToItem(port.canvasItem, mouse.x, mouse.y)
            }
            onReleased: mouse => editor.completeWire(wireDrag.mapToItem(port.canvasItem, mouse.x, mouse.y))
            onCanceled: editor.wireSource = ""
        }
    }

    Connections {
        target: editor.controller
        function onFlowPreviewReady(result, error) {
            if (!previewBox.visible) return
            editor.previewRows = result.nodes || []
            editor.previewMessage = error || ("检查了 " + result.inputs + " 个输入文件。转换后的数量和属性以实际运行为准。")
        }
    }
    SurfaceDialog {
        id: previewBox
        title: "运行前预演"
        anchors.centerIn: Overlay.overlay
        width: Math.min(720, parent.width - 42)
        height: Math.min(500, parent.height - 42)
        modal: true
        contentItem: ColumnLayout {
            Label {
                Layout.fillWidth: true; text: editor.previewMessage
                wrapMode: Text.WrapAnywhere; textFormat: Text.PlainText
            }
            ListView {
                id: previewList
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                spacing: 8
                model: editor.previewRows
                delegate: Column {
                    id: row
                    required property var modelData
                    width: previewList.width - 10
                    spacing: 3
                    Label {
                        text: row.modelData.id + " · 输入 " + row.modelData.incoming + (row.modelData.kind === "filter"
                              ? " · 进入分支 " + row.modelData.matched : " · 预计处理 " + row.modelData.matched)
                              + (row.modelData.pending ? " · " + row.modelData.pending + " 项为预估" : "")
                        font.bold: true
                    }
                    Label {
                        width: parent.width; text: (row.modelData.messages || []).join("\n")
                        visible: !!text; wrapMode: Text.WrapAnywhere; color: Theme.warning; textFormat: Text.PlainText
                    }
                    Label {
                        width: parent.width; text: (row.modelData.files || []).map(file => file.split(/[/\\]/).pop()).join("、")
                        visible: !!text; wrapMode: Text.WrapAnywhere; color: Theme.secondary; textFormat: Text.PlainText
                    }
                }
                ScrollBar.vertical: ScrollBar {}
            }
        }
        footer: RowLayout {
            Item { Layout.fillWidth: true }
            GlowButton { text: "关闭"; Layout.margins: 6; onClicked: previewBox.close() }
        }
    }

    FileDialog {
        id: pickFiles
        fileMode: FileDialog.OpenFiles
        onAccepted: editor.files = Array.from(new Set(editor.files.concat(Array.from(selectedFiles, url => editor.controller.localPath(url)).filter(Boolean))))
    }
    FolderDialog {
        id: pickFolder
        onAccepted: {
            const path = editor.controller.localPath(selectedFolder)
            if (path && !editor.files.includes(path)) editor.files = editor.files.concat([path])
        }
    }
    FolderDialog {
        id: pickOutput
        onAccepted: editor.outputDirectory = editor.controller.localPath(selectedFolder)
    }
    FileDialog {
        id: openGraph
        nameFilters: ["工作流 JSON (*.json)"]
        onAccepted: editor.load(editor.controller.readWorkflow(selectedFile))
    }
    FileDialog {
        id: saveGraph
        fileMode: FileDialog.SaveFile
        nameFilters: ["工作流 JSON (*.json)"]
        defaultSuffix: "json"
        onAccepted: {
            if (editor.controller.writeWorkflow(selectedFile, JSON.stringify(editor.model(), null, 2)))
                editor.notice = "工作流已保存"
        }
    }
    FlowRules { id: trigger; objectName: "flowRules"; controller: editor.controller; editor: editor }

    contentItem: ColumnLayout {
        spacing: 9
        Flow {
            objectName: "flowActionRow"
            Layout.fillWidth: true
            spacing: 5
            GlowButton { text: "模板"; onClicked: flowTemplates.open()
                Menu {
                    id: flowTemplates
                    MenuItem { text: "PDF 与照片示例"; onTriggered: editor.template() }
                    MenuItem { text: "学习资料归档"; onTriggered: editor.load(editor.controller.flowTemplate("study")) }
                    MenuItem { text: "课程录音转写"; onTriggered: editor.load(editor.controller.flowTemplate("lecture")) }
                    MenuItem { text: "办公元数据清理"; onTriggered: editor.load(editor.controller.flowTemplate("metadata")) }
                    MenuItem { text: "办公正文脱敏与审阅"; onTriggered: editor.load(editor.controller.flowTemplate("redaction")) }
                }
            }
            GlowButton {
                text: "添加节点"; enabled: editor.nodes.length < 32; onClicked: nodeKinds.open()
                Menu {
                    id: nodeKinds
                    MenuItem { text: "条件"; onTriggered: editor.add("filter") }
                    MenuItem { text: "处理工具"; onTriggered: editor.add("tool") }
                    MenuItem { text: "人工确认"; onTriggered: editor.add("approval") }
                }
            }
            GlowButton {
                compact: true
                text: "运行至此节点"
                enabled: editor.files.length > 0 && !!editor.outputDirectory && !!editor.selected && editor.selected.kind === "tool"
                onClicked: editor.runToSelected()
            }
            GlowButton { text: "打开"; compact: true; quiet: true; onClicked: openGraph.open() }
            GlowButton { text: "保存"; compact: true; quiet: true; enabled: !!editor.nodes.length; onClicked: saveGraph.open() }
            GlowButton { text: "自动触发"; compact: true; quiet: true; glyph: "clock"; onClicked: trigger.open() }
            GlowButton {
                text: "节点参数"; glyph: "panels"; quiet: true; compact: true
                enabled: !!editor.selected; selected: editor.showNodeProperties && !!editor.selected
                onClicked: editor.showNodeProperties = !editor.showNodeProperties
            }
            GlowButton {
                text: "预演"; glyph: "search"
                enabled: !!editor.nodes.length && !editor.controller.inspecting
                onClicked: {
                    if (editor.unfinishedBranch()) {
                        editor.notice = "每条分支都要连接到工具节点"
                        return
                    }
                    editor.previewRows = []
                    editor.previewMessage = "正在检查工作流…"
                    previewBox.open()
                    editor.controller.previewGraph(editor.model(), editor.files)
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            GlowButton { text: "添加文件"; glyph: "file"; quiet: true; onClicked: pickFiles.open() }
            GlowButton { text: "文件夹"; glyph: "folder"; quiet: true; onClicked: pickFolder.open() }
            Label { text: editor.files.length + " 项输入"; color: Theme.secondary }
            GlowButton { text: "清空"; quiet: true; enabled: editor.files.length > 0; onClicked: editor.files = [] }
            TextField {
                Layout.fillWidth: true
                placeholderText: "输出目录"
                text: editor.outputDirectory
                onTextEdited: editor.outputDirectory = text
            }
            GlowButton { text: "选目录"; compact: true; onClicked: pickOutput.open() }
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 10
            Rectangle {
                Layout.fillWidth: true
                Layout.fillHeight: true
                radius: 8
                color: Theme.artboard
                border.color: Theme.border
                ScrollView {
                    id: area
                    anchors.fill: parent
                    anchors.margins: 2
                    clip: true
                    contentWidth: Math.max(availableWidth, ...Object.values(editor.diagram).map(point => point.x + 155))
                    contentHeight: Math.max(availableHeight, ...Object.values(editor.diagram).map(point => point.y + 61))
                    Item {
                        id: flowCanvas
                        objectName: "automationCanvas"
                        width: area.contentWidth
                        height: area.contentHeight
                        Repeater {
                            model: editor.groups
                            delegate: Rectangle {
                                required property var modelData
                                x: modelData.bounds[0] - 12; y: Math.max(0, modelData.bounds[1] - 20)
                                width: modelData.bounds[2] - modelData.bounds[0] + 24
                                height: modelData.bounds[3] - modelData.bounds[1] + 28
                                radius: 8
                                color: Qt.rgba(Theme.brand.r, Theme.brand.g, Theme.brand.b, .09)
                                border.color: Theme.border
                                Label {
                                    x: 9; y: 2; width: parent.width - 18
                                    text: parent.modelData.name; elide: Text.ElideRight; textFormat: Text.PlainText
                                    color: Theme.secondary
                                }
                            }
                        }
                        Canvas {
                            id: wires
                            anchors.fill: parent
                            onWidthChanged: requestPaint()
                            onHeightChanged: requestPaint()
                            onPaint: {
                                const paint = getContext("2d")
                                paint.clearRect(0, 0, width, height)
                                paint.strokeStyle = Theme.brand
                                paint.lineWidth = 1.4
                                for (const node of editor.nodes) {
                                    const end = editor.diagram[node.id]
                                    if (!end) continue
                                    for (const id of node.from) {
                                        const start = editor.diagram[id]
                                        if (!start) continue
                                        const mid = (start.x + 136 + end.x) / 2
                                        paint.beginPath()
                                        paint.moveTo(start.x + 136, start.y + 22)
                                        paint.bezierCurveTo(mid, start.y + 22, mid, end.y + 22, end.x, end.y + 22)
                                        paint.stroke()
                                    }
                                }
                                const active = editor.diagram[editor.wireSource]
                                if (active) {
                                    paint.beginPath()
                                    paint.moveTo(active.x + 136, active.y + 22)
                                    paint.lineTo(editor.wireEnd.x, editor.wireEnd.y)
                                    paint.stroke()
                                }
                            }
                        }
                        GlowButton {
                            x: 20; y: 22; width: 136; height: 44; text: "输入文件"; glyph: "folder"
                            onClicked: pickFiles.open()
                            Port { nodeId: "input"; canvasItem: flowCanvas; outputPort: true; x: 125; y: 14 }
                        }
                        Repeater {
                            model: editor.nodes
                            delegate: GlowButton {
                                id: card
                                required property var modelData
                                readonly property var point: editor.diagram[modelData.id]
                                visible: !!point
                                x: point ? point.x : 0
                                y: point ? point.y : 0
                                width: 136; height: 44
                                centered: false
                                glyph: modelData.kind === "filter" ? "code" : "grid"
                                text: editor.nodeLabel(modelData)
                                caption: modelData.id
                                selected: editor.chosenId === modelData.id
                                onClicked: editor.chosenId = modelData.id
                                MouseArea {
                                    anchors.fill: parent
                                    anchors.leftMargin: 10; anchors.rightMargin: 10
                                    preventStealing: true
                                    cursorShape: Qt.SizeAllCursor
                                    property point origin
                                    property point start
                                    onPressed: mouse => {
                                        editor.chosenId = card.modelData.id
                                        origin = mapToItem(flowCanvas, mouse.x, mouse.y)
                                        start = Qt.point(card.x, card.y)
                                    }
                                    onPositionChanged: mouse => {
                                        if (!pressed) return
                                        const point = mapToItem(flowCanvas, mouse.x, mouse.y)
                                        if (editor.moving || Math.abs(point.x-origin.x)+Math.abs(point.y-origin.y) > 5)
                                            editor.moving = {id: card.modelData.id, x: start.x+point.x-origin.x, y: start.y+point.y-origin.y}
                                    }
                                    onReleased: editor.finishMove()
                                    onCanceled: editor.moving = null
                                }
                                Port { nodeId: card.modelData.id; canvasItem: flowCanvas; x: -8; y: 14 }
                                Port { nodeId: card.modelData.id; canvasItem: flowCanvas; outputPort: true; x: 125; y: 14 }
                            }
                        }
                    }
                }
            }
            ScrollView {
                id: properties
                visible: !!editor.selected && editor.showNodeProperties
                Layout.preferredWidth: Math.min(245, editor.width * .31)
                Layout.fillHeight: true
                contentWidth: availableWidth
                ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                clip: true
                ColumnLayout {
                    width: properties.availableWidth - 5
                    spacing: 7
                    Label { text: editor.selected ? editor.selected.id : "选择节点以编辑"; font.bold: true }
                    TextField {
                        visible: !!editor.selected
                        Layout.fillWidth: true
                        text: editor.selected ? editor.selected.group || "" : ""
                        placeholderText: "分组名称（选填）"
                        maximumLength: 40
                        onEditingFinished: if (editor.selected) editor.update({group: text.trim()})
                    }
                    Label { text: "上游连接"; visible: !!editor.selected; color: Theme.muted }
                    Repeater {
                        model: editor.selected ? [{id: "input"}].concat(editor.nodes.filter(node =>
                            editor.allowedParent(node.id, editor.chosenId))) : []
                        delegate: CheckBox {
                            required property var modelData
                            text: modelData.id === "input" ? "输入文件" : modelData.id
                            checked: !!editor.selected && editor.selected.from.includes(modelData.id)
                            enabled: !!editor.selected && (!checked || editor.selected.from.length > 1)
                            onToggled: editor.connectParent(modelData.id, checked)
                        }
                    }
                    Label { text: "后缀条件"; visible: !!editor.selected && editor.selected.kind === "filter"; color: Theme.muted }
                    TextField {
                        visible: !!editor.selected && editor.selected.kind === "filter"
                        Layout.fillWidth: true
                        text: visible ? (editor.selected.extensions || []).join(", ") : ""
                        placeholderText: "例如 pdf, png"
                        onEditingFinished: editor.update({extensions: text.split(/[,，\s]+/).filter(Boolean).map(ext => ext.replace(/^\./, ""))})
                    }
                    ComboBox {
                        visible: !!editor.selected && editor.selected.kind === "filter"
                        Layout.fillWidth: true
                        model: ["符合全部条件", "排除符合全部条件"]
                        currentIndex: visible && editor.selected.match === "exclude" ? 1 : 0
                        onActivated: editor.update({match: currentIndex ? "exclude" : "include"})
                    }
                    TextField {
                        visible: !!editor.selected && editor.selected.kind === "filter"
                        Layout.fillWidth: true
                        placeholderText: "文件名通配符，如 扫描*.pdf"
                        text: editor.condition("name", "glob") || ""
                        maximumLength: 128
                        onEditingFinished: if (editor.selected) editor.editCondition("name", "glob", text.trim())
                    }
                    Repeater {
                        model: editor.selected && editor.selected.kind === "filter" ? [
                            {field: "bytes", op: "gte", label: "最小文件大小（字节）"},
                            {field: "bytes", op: "lte", label: "最大文件大小（字节）"},
                            {field: "pages", op: "gte", label: "最少 PDF 页数"},
                            {field: "pages", op: "lte", label: "最多 PDF 页数"}
                        ] : []
                        delegate: TextField {
                            required property var modelData
                            Layout.fillWidth: true
                            placeholderText: modelData.label
                            text: String(editor.condition(modelData.field, modelData.op) ?? "")
                            validator: RegularExpressionValidator { regularExpression: /^\d{0,15}$/ }
                            onEditingFinished: editor.editCondition(modelData.field, modelData.op, text ? Number(text) : null)
                        }
                    }
                    ComboBox {
                        visible: !!editor.selected && editor.selected.kind === "filter"
                        Layout.fillWidth: true
                        model: ["不限 PDF 文字层", "PDF 有文字层", "PDF 没有文字层"]
                        currentIndex: editor.condition("pdf_text", "eq") === null ? 0 : editor.condition("pdf_text", "eq") ? 1 : 2
                        onActivated: editor.editCondition("pdf_text", "eq", currentIndex ? currentIndex === 1 : null)
                    }
                    TextField {
                        visible: !!editor.selected && editor.selected.kind === "approval"
                        Layout.fillWidth: true
                        placeholderText: "给审阅者的检查说明"
                        maximumLength: 240
                        text: visible ? editor.selected.prompt || "" : ""
                        onEditingFinished: if (visible) editor.update({prompt: text})
                    }
                    ComboBox {
                        visible: !!editor.spec
                        Layout.fillWidth: true
                        model: editor.tools
                        textRole: "label"; valueRole: "id"
                        currentIndex: editor.selected ? editor.tools.findIndex(item => item.id === editor.selected.tool) : -1
                        onActivated: editor.chooseTool(currentValue)
                    }
                    ComboBox {
                        visible: !!editor.spec
                        Layout.fillWidth: true
                        enabled: !!editor.spec && editor.spec.minimum <= 1
                        model: ["逐文件处理", "整批处理"]
                        currentIndex: editor.selected && editor.selected.mode === "batch" ? 1 : 0
                        onActivated: editor.update({mode: currentIndex ? "batch" : "each"})
                    }
                    Repeater {
                        model: editor.spec ? editor.spec.params.filter(param => param.kind !== "internal") : []
                        delegate: ColumnLayout {
                            id: option
                            required property var modelData
                            readonly property var value: editor.selected && editor.selected.params
                                ? editor.selected.params[modelData.key] ?? modelData.default : modelData.default
                            Layout.fillWidth: true
                            Label { text: option.modelData.label; wrapMode: Text.Wrap; Layout.fillWidth: true }
                            ComboBox {
                                Layout.fillWidth: true
                                visible: option.modelData.kind === "choice"
                                model: option.modelData.choices
                                currentIndex: model.indexOf(option.value)
                                onActivated: editor.editParam(option.modelData.key, currentText)
                            }
                            CheckBox {
                                visible: option.modelData.kind === "bool"
                                checked: String(option.value) === "true"
                                onToggled: editor.editParam(option.modelData.key, checked ? "true" : "false")
                            }
                            TextField {
                                Layout.fillWidth: true
                                visible: !["choice", "bool"].includes(option.modelData.kind)
                                text: String(option.value ?? "")
                                onTextEdited: editor.editParam(option.modelData.key, text)
                            }
                        }
                    }
                    GlowButton {
                        visible: !!editor.selected
                        text: "移除节点"
                        enabled: !!editor.selected && !editor.nodes.some(node => node.from.includes(editor.chosenId))
                        onClicked: editor.remove()
                    }
                }
            }
        }
        Label { Layout.fillWidth: true; text: editor.notice; visible: !!text; wrapMode: Text.Wrap; color: Theme.secondary }
    }
    footer: RowLayout {
        Item { Layout.fillWidth: true }
        GlowButton { text: "关闭"; onClicked: editor.close() }
        GlowButton {
            text: "运行工作流"; primary: true; Layout.margins: 8
            enabled: editor.nodes.length > 0 && editor.files.length > 0 && !!editor.outputDirectory
            onClicked: {
                if (editor.unfinishedBranch()) {
                    editor.notice = "每条分支都要连接到工具节点"
                    return
                }
                editor.notice = editor.controller.submitGraph(editor.model(), editor.files, editor.outputDirectory)
                if (!editor.notice) editor.close()
            }
        }
    }
}
