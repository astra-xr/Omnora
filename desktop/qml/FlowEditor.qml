pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts
import "ToolHelpData.js" as HelpData

SurfaceDialog {
    id: editor
    title: "文件自动化工作流"
    objectName: "flowEditor"
    anchors.centerIn: Overlay.overlay
    width: parent.width - 22
    height: parent.height - 22
    modal: true
    required property var controller
    helpProvider: controller
    helpId: "page.flowEditor"
    property var files: []
    property string outputDirectory: ""
    property var nodes: []
    property string chosenId: ""
    property string notice: ""
    property string currentRunId: ""
    signal taskSubmitted(string taskId)
    property string wireSource: ""
    property point wireEnd: Qt.point(0, 0)
    property var moving: null
    property bool showNodeProperties: true
    property bool reviewed: false
    // TextField.editingFinished is not sent when a canvas MouseArea changes
    // selection without taking keyboard focus. Keep only the latest user edit,
    // tied to the originating node, until focus, selection or a snapshot settles it.
    property var pendingNodeEdit: null
    onChosenIdChanged: flushNodeEdit()
    onShowNodePropertiesChanged: if (!showNodeProperties) flushNodeEdit()
    readonly property var selected: nodes.find(node => node.id === chosenId) || null
    readonly property var tools: Array.from(controller.tools).filter(item => item.id !== "folder.batch"
        && !item.params.some(param => param.kind === "password"))
    readonly property var spec: selected ? tools.find(item => item.id === selected.tool) : null
    readonly property var diagram: arrange(nodes)
    readonly property var groups: groupBounds()

    function compareWorkflowGraphs(leftText, rightText) {
        function build(text) {
            const doc = JSON.parse(text)
            const graph = doc && doc.portable_workflow === 1 ? doc.workflow : doc
            if (!graph || graph.version !== 1 || !Array.isArray(graph.nodes) ||
                    !graph.nodes.length || graph.nodes.length > 32) throw Error("不是受支持的工作流")
            const index = Object.create(null)
            const validId = id => typeof id === "string" && /^[a-z][a-z0-9_-]{0,31}$/.test(id)
            for (const node of graph.nodes) {
                if (!node || !validId(node.id) || node.id === "input" || index[node.id] ||
                        !["filter", "approval", "tool"].includes(node.kind) ||
                        !Array.isArray(node.from) || !node.from.length || node.from.length > 32 ||
                        !node.from.every(validId)) throw Error("节点或连线格式无效")
                index[node.id] = node
            }
            for (const node of graph.nodes)
                if (node.from.some(parent => parent !== "input" && !index[parent]))
                    throw Error("连线引用不存在的节点")
            const seen = new Set(["input"])
            for (let step = 0; step < graph.nodes.length; ++step)
                for (const node of graph.nodes)
                    if (node.from.every(parent => seen.has(parent))) seen.add(node.id)
            if (seen.size !== graph.nodes.length + 1) throw Error("连线有环")
            return index
        }
        const stable = value => value === undefined ? "undefined"
            : value === null || typeof value !== "object" ? JSON.stringify(value)
            : Array.isArray(value) ? "[" + value.map(stable).join(",") + "]"
            : "{" + Object.keys(value).sort().map(key => JSON.stringify(key) + ":" + stable(value[key])).join(",") + "}"
        try {
            const left = build(leftText), right = build(rightText), rows = []
            for (const id of Array.from(new Set(Object.keys(left).concat(Object.keys(right)))).sort()) {
                const a = left[id], b = right[id]
                if (!a || !b) {
                    rows.push(id + (a ? "：删除节点" : "：新增节点") + ((a || b).kind === "approval" ? "（人工确认）" : ""))
                    for (const parent of Array.from(new Set((a || b).from)))
                        rows.push((a ? "删除连线：" : "新增连线：") + parent + " → " + id)
                    continue
                }
                if (a.kind !== b.kind) rows.push(id + "：节点类型变化")
                for (const name of ["tool", "mode", "extensions", "match", "conditions", "prompt"])
                    if (stable(a[name]) !== stable(b[name]))
                        rows.push(id + "：" + ({tool:"工具", mode:"执行方式", extensions:"后缀条件",
                            match:"匹配方式", conditions:"文件条件", prompt:"审批提示"})[name] + "变化")
                const ap = a.params || {}, bp = b.params || {}
                const count = Array.from(new Set(Object.keys(ap).concat(Object.keys(bp))))
                    .filter(key => stable(ap[key]) !== stable(bp[key])).length
                if (count) rows.push(id + "：" + count + " 项工具参数变化（不显示值）")
                for (const parent of Array.from(new Set(a.from)))
                    if (!b.from.includes(parent)) rows.push("删除连线：" + parent + " → " + id)
                for (const parent of Array.from(new Set(b.from)))
                    if (!a.from.includes(parent)) rows.push("新增连线：" + parent + " → " + id)
                if (stable(a.from) !== stable(b.from) && a.from.length === b.from.length &&
                        a.from.every(parent => b.from.includes(parent)))
                    rows.push(id + "：输入顺序变化")
            }
            return {rows: rows.slice(0, 200), total: rows.length}
        } catch (error) {
            return {error: "无法比较：请选择两份结构有效的工作流 JSON。", rows: [], total: 0}
        }
    }

    function portableCopy(plan) {
        const detached = JSON.parse(JSON.stringify(plan))
        const removed = []
        // Exclude path-shaped values conservatively even in text parameters,
        // rather than trying to redact fragments inside embedded paths.
        const risky = text => /[\x00-\x1f\/\\]|[A-Za-z]:/.test(text)
        if (!detached || !Array.isArray(detached.nodes)) return null
        for (const node of detached.nodes) {
            for (const key of Object.keys(node.params || {})) {
                if (typeof node.params[key] === "string" && risky(node.params[key])) {
                    delete node.params[key]
                    removed.push("第 " + (detached.nodes.indexOf(node) + 1) + " 个节点的参数 " + key)
                }
            }
            for (const [index, rule] of (node.conditions || []).entries()) {
                if (typeof rule.value === "string" && risky(rule.value)) {
                    // Removing a condition would broaden the branch. Refuse
                    // export until the user deliberately changes the selector.
                    return null
                }
            }
        }
        // Check the serialization again: unusual path-bearing node metadata /
        // property names are not safely repairable without changing the graph.
        function clean(value) {
            if (typeof value === "string") return !risky(value)
            if (!value || typeof value !== "object") return true
            return Object.keys(value).every(key => !risky(key) && clean(value[key]))
        }
        return clean(detached) ? {json: JSON.stringify({portable_workflow: 1, workflow: detached}, null, 2), removed: removed} : null
    }

    function previewPortableCopy() {
        const copy = portableCopy(model())
        if (!copy) { notice = "节点名称、条件或布局含路径样式内容，请先手动修改再导出。"; return }
        sharePreview.snapshot = copy
        sharePreview.open()
    }

    function show(paths, output) {
        currentRunId = ""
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
        pendingNodeEdit = null // a replacement graph may reuse the same node IDs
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

    component NodeTextField: TextField {
        required property string editField
        property string editOp: ""
        onTextEdited: {
            const previous = editor.pendingNodeEdit
            if (previous && (previous.id !== editor.chosenId || previous.field !== editField || previous.op !== editOp))
                editor.flushNodeEdit()
            if (acceptableInput && editor.selected)
                editor.pendingNodeEdit = {id: editor.chosenId, field: editField, op: editOp, raw: text}
        }
        onEditingFinished: {
            const pending = editor.pendingNodeEdit
            if (pending && pending.field === editField && pending.op === editOp)
                editor.flushNodeEdit()
        }
    }

    function flushNodeEdit() {
        const edit = pendingNodeEdit
        if (!edit) return
        pendingNodeEdit = null
        const node = nodes.find(item => item.id === edit.id)
        if (!node) return
        let patch
        if (edit.op) {
            if (node.kind !== "filter") return
            const value = edit.field === "name" ? edit.raw.trim() : edit.raw === "" ? null : Number(edit.raw)
            patch = conditionPatch(node, edit.field, edit.op, value)
        } else if (edit.field === "group") {
            patch = {group: edit.raw.trim()}
        } else if (edit.field === "prompt" && node.kind === "approval") {
            patch = {prompt: edit.raw}
        } else if (edit.field === "extensions" && node.kind === "filter") {
            patch = {extensions: edit.raw.split(/[,，\s]+/).filter(Boolean).map(ext => ext.replace(/^\./, ""))}
        } else return
        nodes = nodes.map(item => item.id === edit.id ? Object.assign({}, item, patch) : item)
    }

    function update(fields) {
        flushNodeEdit()
        nodes = nodes.map(node => node.id === chosenId ? Object.assign({}, node, fields) : node)
    }

    function chooseTool(toolId) {
        const tool = tools.find(item => item.id === toolId)
        if (!tool || selected?.kind !== "tool" || selected.tool === toolId) return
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

    function conditionPatch(node, field, op, value) {
        const rest = (node.conditions || []).filter(item => item.field !== field || item.op !== op)
        if (value !== null && value !== "") rest.push({field, op, value})
        return {conditions: rest}
    }

    function editCondition(field, op, value) {
        flushNodeEdit() // don't construct a second rule from stale conditions
        if (selected) update(conditionPatch(selected, field, op, value))
    }

    function condition(field, op) {
        const found = selected && (selected.conditions || []).find(item => item.field === field && item.op === op)
        return found ? found.value : null
    }

    function model() {
        flushNodeEdit()
        return {version: 1, nodes: nodes}
    }

    function planFor(stopId) {
        if (!stopId) return model()
        flushNodeEdit()
        const required = new Set()
        const queue = [stopId]
        while (queue.length) {
            const id = queue.pop()
            const node = nodes.find(entry => entry.id === id)
            if (!node || required.has(id)) continue
            required.add(id)
            queue.push(...node.from)
        }
        return {version: 1, nodes: nodes.filter(node => required.has(node.id))}
    }

    function locateNode(id, guidance) {
        if (!nodes.some(node => node.id === id)) return
        chosenId = id
        showNodeProperties = true
        notice = id + "：" + guidance
        // The properties pane changes the available width. Centre only after
        // the layout has settled, keeping the canvas and all links unmodified.
        Qt.callLater(() => {
            if (chosenId !== id || !diagram[id]) return
            const point = diagram[id], view = area.contentItem
            view.contentX = Math.max(0, Math.min(view.contentWidth - view.width, point.x + 68 - view.width / 2))
            view.contentY = Math.max(0, Math.min(view.contentHeight - view.height, point.y + 22 - view.height / 2))
            properties.contentItem.contentY = 0
        })
    }

    function startPlan(stopId, preview) {
        const leaf = !stopId && unfinishedBranch()
        if (leaf) {
            locateNode(leaf.id, "此筛选分支还没有处理步骤，请连接工具节点。")
            return
        }
        // A direct run is still direct. Once the user has reviewed a plan,
        // going back to the canvas must not bypass the preview safeguards.
        if (preview || reviewed) {
            reviewed = true
            previewBox.showPlan(stopId)
            return
        }
        const size = controller.jobs?.length || 0
        notice = controller.submitGraph(planFor(stopId), files, outputDirectory)
        if (!notice) afterSubmit(stopId, controller.jobs?.length > size ? controller.jobs[controller.jobs.length - 1].taskId : "")
    }

    function afterSubmit(stopId, taskId) {
        currentRunId = taskId || ""
        if (currentRunId) taskSubmitted(currentRunId)
        if (stopId) notice = "已提交所选节点及其上游，可在任务中心查看产物"
        else close()
    }

    function unfinishedBranch() {
        return nodes.find(node => node.kind === "filter" && !nodes.some(next => next.from.includes(node.id)))
    }

    function load(text) {
        try {
            const document = JSON.parse(text)
            const portable = document && document.portable_workflow === 1
            const plan = portable ? document.workflow : document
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
                if (node.params?.terms)
                    throw Error("自定义遮盖词仅限本次处理，请从工作流移除后重新导入")
                if (node.kind === "tool" && (!tools.some(tool => tool.id === node.tool)
                        || Object.keys(node.params || {}).some(key => key.toLowerCase() === "password")))
                    throw Error("包含不可用或带密码的工具")
            }
            if (Object.keys(arrange(plan.nodes)).length !== plan.nodes.length + 1)
                throw Error("工作流包含循环连接")
            pendingNodeEdit = null // never transfer a draft into a newly loaded graph
            nodes = plan.nodes
            chosenId = nodes[0].id
            if (portable) {
                files = []
                outputDirectory = ""
                notice = "已打开分享副本。请重新选择本机文件和输出目录，并检查节点参数。"
            } else {
                notice = ""
            }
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

    FlowPreview {
        id: previewBox
        objectName: "editorFlowPreview"
        controller: editor.controller
        editorRef: editor
        onSubmitted: taskId => editor.afterSubmit(stopId, taskId)
        onLocate: (id, advice) => editor.locateNode(id, advice)
    }
    onClosed: {
        flushNodeEdit()
        previewBox.close()
        reviewed = false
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
    SurfaceDialog {
        id: sharePreview
        objectName: "workflowSharePreview"
        property var snapshot: null
        title: "确认导出可分享副本"
        modal: true
        width: Math.min(620, parent.width - 32)
        anchors.centerIn: Overlay.overlay
        contentItem: ColumnLayout {
            Label {
                Layout.fillWidth: true
                text: "不包含本机输入、输出目录或自动触发规则。打开副本后需在本机重新选择文件与输出目录，并检查下列已清除参数。"
                wrapMode: Text.WrapAnywhere
            }
            Label {
                Layout.fillWidth: true
                text: sharePreview.snapshot && sharePreview.snapshot.removed.length
                    ? sharePreview.snapshot.removed.join("；") : "没有发现需要清除的路径参数。"
                wrapMode: Text.WrapAnywhere
                textFormat: Text.PlainText
            }
            Label {
                Layout.fillWidth: true
                text: "仍请检查其他文字和业务参数是否适合对外分享。只导出副本，不修改当前工作流。"
                wrapMode: Text.WrapAnywhere
            }
        }
        footer: RowLayout {
            Item { Layout.fillWidth: true }
            GlowButton { text: "取消"; onClicked: sharePreview.close() }
            GlowButton {
                text: "保存副本…"
                onClicked: {
                    shareSave.payload = sharePreview.snapshot ? sharePreview.snapshot.json : ""
                    sharePreview.close()
                    shareSave.open()
                }
            }
        }
    }
    FileDialog {
        id: shareSave
        property string payload: ""
        fileMode: FileDialog.SaveFile
        nameFilters: ["工作流 JSON (*.json)"]
        defaultSuffix: "json"
        onAccepted: {
            if (payload && editor.controller.writeWorkflow(selectedFile, payload))
                editor.notice = "可分享副本已保存"
            payload = ""
        }
        onRejected: payload = ""
    }
    FileDialog {
        id: compareFirst
        title: "选择原工作流"
        nameFilters: ["工作流 JSON (*.json)"]
        onAccepted: {
            compareSecond.snapshot = editor.controller.readWorkflow(selectedFile)
            compareSecond.open()
        }
    }
    FileDialog {
        id: compareSecond
        title: "选择对比工作流"
        property string snapshot: ""
        nameFilters: ["工作流 JSON (*.json)"]
        onAccepted: {
            compareResult.outcome = editor.compareWorkflowGraphs(snapshot, editor.controller.readWorkflow(selectedFile))
            snapshot = ""
            compareResult.open()
        }
        onRejected: snapshot = ""
    }
    SurfaceDialog {
        id: compareResult
        objectName: "workflowStructureCompare"
        title: "工作流结构对比（只读）"
        property var outcome: ({rows: [], total: 0})
        modal: true
        anchors.centerIn: Overlay.overlay
        width: Math.min(640, parent.width - 32)
        height: Math.min(440, parent.height - 32)
        contentItem: ColumnLayout {
            Label {
                Layout.fillWidth: true
                text: compareResult.outcome.error ||
                    (compareResult.outcome.total ? "发现 " + compareResult.outcome.total + " 项差异，最多显示 200 项。"
                                                : "未发现结构差异。画布位置不参与比较。")
                wrapMode: Text.WrapAnywhere
            }
            ListView {
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                model: compareResult.outcome.rows
                delegate: Label {
                    required property string modelData
                    width: ListView.view.width
                    text: modelData
                    textFormat: Text.PlainText
                    wrapMode: Text.WrapAnywhere
                }
                ScrollBar.vertical: ScrollBar {}
            }
        }
        footer: RowLayout {
            Item { Layout.fillWidth: true }
            GlowButton { text: "关闭"; onClicked: compareResult.close() }
        }
    }
    FileDialog {
        id: samplePicker
        title: "单独选择 1–3 个试跑样本"
        fileMode: FileDialog.OpenFiles
        onAccepted: {
            const paths = Array.from(selectedFiles, url => editor.controller.localPath(url))
            if (paths.length < 1 || paths.length > 3 || paths.some(path => !path)) {
                editor.notice = "请单独选择 1–3 个本地样本文件"
                return
            }
            sampleConfirm.samples = paths
            sampleConfirm.snapshot = editor.model()
            sampleConfirm.open()
        }
    }
    SurfaceDialog {
        id: sampleConfirm
        objectName: "workflowSampleConfirmation"
        title: "确认执行样本试跑"
        anchors.centerIn: Overlay.overlay
        width: Math.min(650, parent.width - 32)
        modal: true
        property var samples: []
        property var snapshot: null
        onClosed: { samples = []; snapshot = null }
        contentItem: ColumnLayout {
            Label {
                Layout.fillWidth: true
                text: "这不是预演。确认后会复制样本并实际运行；产物保存到独立临时目录，不写入正式输出目录。人工确认节点仍需批准。退出万象或清空历史会移除临时样本和结果；请先另存需要的产物。"
                wrapMode: Text.WrapAnywhere
            }
            Label {
                Layout.fillWidth: true
                text: sampleConfirm.samples.join("\n")
                textFormat: Text.PlainText
                wrapMode: Text.WrapAnywhere
            }
            Label {
                Layout.fillWidth: true
                text: "支持文件哈希、文本清理、图片格式转换及筛选／审批节点。涉及敏感信息时请仅选可测试的副本。"
                wrapMode: Text.WrapAnywhere
            }
        }
        footer: RowLayout {
            Item { Layout.fillWidth: true }
            GlowButton { text: "取消"; onClicked: sampleConfirm.close() }
            GlowButton {
                text: "确认试跑"
                enabled: !!sampleConfirm.snapshot && sampleConfirm.samples.length > 0
                onClicked: {
                    const size = editor.controller.jobs?.length || 0
                    const error = editor.controller.submitGraphSample(sampleConfirm.snapshot, sampleConfirm.samples)
                    if (!error && editor.controller.jobs?.length > size) {
                        editor.currentRunId = editor.controller.jobs[editor.controller.jobs.length - 1].taskId || ""
                        if (editor.currentRunId) editor.taskSubmitted(editor.currentRunId)
                    }
                    editor.notice = error || "样本试跑已入队；可在任务历史查看进度与临时输出。"
                    sampleConfirm.close()
                }
            }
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
                SurfaceMenu {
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
                SurfaceMenu {
                    id: nodeKinds
                    MenuItem { text: "条件"; onTriggered: editor.add("filter") }
                    MenuItem { text: "处理工具"; onTriggered: editor.add("tool") }
                    MenuItem { text: "人工确认"; onTriggered: editor.add("approval") }
                }
            }
            GlowButton {
                compact: true
                objectName: "runFlowToNode"
                text: "运行至此节点"
                enabled: editor.files.length > 0 && !!editor.outputDirectory && !!editor.selected && editor.selected.kind === "tool"
                onClicked: editor.startPlan(editor.chosenId, false)
            }
            GlowButton { text: "打开"; compact: true; quiet: true; onClicked: openGraph.open() }
            GlowButton { text: "保存"; compact: true; quiet: true; enabled: !!editor.nodes.length; onClicked: saveGraph.open() }
            GlowButton { text: "对比 JSON"; compact: true; quiet: true; onClicked: compareFirst.open() }
            GlowButton { text: "样本试跑"; compact: true; quiet: true; enabled: !!editor.nodes.length; onClicked: samplePicker.open() }
            GlowButton { text: "分享副本"; compact: true; quiet: true; enabled: !!editor.nodes.length; onClicked: editor.previewPortableCopy() }
            GlowButton { text: "自动触发"; compact: true; quiet: true; glyph: "clock"; onClicked: trigger.open() }
            GlowButton {
                text: "节点参数"; glyph: "panels"; quiet: true; compact: true
                enabled: !!editor.selected; selected: editor.showNodeProperties && !!editor.selected
                onClicked: editor.showNodeProperties = !editor.showNodeProperties
            }
            GlowButton {
                objectName: "previewEditorFlow"
                text: "预演"; glyph: "search"
                enabled: !!editor.nodes.length && !editor.controller.inspecting
                onClicked: editor.startPlan("", true)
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
                    objectName: "flowCanvasScroll"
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
                            // A property commit during a mouse press must not destroy
                            // the pressed card and cancel a node drag.
                            model: editor.nodes.length
                            delegate: GlowButton {
                                id: card
                                required property int index
                                readonly property var modelData: editor.nodes[index] || {id: "", kind: "", from: []}
                                readonly property var point: editor.diagram[modelData.id]
                                visible: !!point
                                x: point ? point.x : 0
                                y: point ? point.y : 0
                                width: 136; height: 44
                                centered: false
                                glyph: modelData.kind === "filter" ? "code" : "grid"
                                text: modelData.id ? editor.nodeLabel(modelData) : ""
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
                    NodeTextField {
                        editField: "group"
                        visible: !!editor.selected
                        Layout.fillWidth: true
                        text: editor.selected ? editor.selected.group || "" : ""
                        placeholderText: "分组名称（选填）"
                        maximumLength: 40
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
                    NodeTextField {
                        editField: "extensions"
                        visible: !!editor.selected && editor.selected.kind === "filter"
                        Layout.fillWidth: true
                        text: visible ? (editor.selected.extensions || []).join(", ") : ""
                        placeholderText: "例如 pdf, png"
                    }
                    ComboBox {
                        visible: !!editor.selected && editor.selected.kind === "filter"
                        Layout.fillWidth: true
                        model: ["符合全部条件", "排除符合全部条件"]
                        currentIndex: visible && editor.selected.match === "exclude" ? 1 : 0
                        onActivated: editor.update({match: currentIndex ? "exclude" : "include"})
                    }
                    NodeTextField {
                        editField: "name"; editOp: "glob"
                        visible: !!editor.selected && editor.selected.kind === "filter"
                        Layout.fillWidth: true
                        placeholderText: "文件名通配符，如 扫描*.pdf"
                        text: editor.condition("name", "glob") || ""
                        maximumLength: 128
                    }
                    Repeater {
                        model: [
                            {field: "bytes", op: "gte", label: "最小文件大小（字节）"},
                            {field: "bytes", op: "lte", label: "最大文件大小（字节）"},
                            {field: "pages", op: "gte", label: "最少 PDF 页数"},
                            {field: "pages", op: "lte", label: "最多 PDF 页数"}
                        ]
                        delegate: NodeTextField {
                            required property var modelData
                            editField: modelData.field; editOp: modelData.op
                            visible: editor.selected?.kind === "filter"
                            Layout.fillWidth: true
                            placeholderText: modelData.label
                            text: String(editor.condition(modelData.field, modelData.op) ?? "")
                            validator: RegularExpressionValidator { regularExpression: /^\d{0,15}$/ }
                        }
                    }
                    ComboBox {
                        visible: !!editor.selected && editor.selected.kind === "filter"
                        Layout.fillWidth: true
                        model: ["不限 PDF 文字层", "PDF 有文字层", "PDF 没有文字层"]
                        currentIndex: editor.condition("pdf_text", "eq") === null ? 0 : editor.condition("pdf_text", "eq") ? 1 : 2
                        onActivated: editor.editCondition("pdf_text", "eq", currentIndex ? currentIndex === 1 : null)
                    }
                    NodeTextField {
                        editField: "prompt"
                        visible: !!editor.selected && editor.selected.kind === "approval"
                        Layout.fillWidth: true
                        placeholderText: "给审阅者的检查说明"
                        maximumLength: 240
                        text: visible ? editor.selected.prompt || "" : ""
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
                    ToolHelp {
                        id: nodeGuide
                        Layout.fillWidth: true
                        provider: editor.controller
                        tool: editor.spec
                    }
                    Label {
                        visible: !!editor.spec?.params.some(p => p.key === "terms")
                        Layout.fillWidth: true
                        wrapMode: Text.Wrap
                        text: "工作流仅使用号码规则。自定义遮盖词请在单项工具中输入，不会保存到流程。"
                    }
                    Repeater {
                        model: editor.spec ? editor.spec.params.filter(param => param.kind !== "internal" && param.key !== "terms") : []
                        delegate: ToolParameterEditor {
                            required property var modelData
                            parameter: modelData
                            Layout.fillWidth: true
                            value: editor.selected?.params?.[modelData.key] ?? modelData.default
                            defaultChoice: false
                            hint: HelpData.tip(editor.controller, editor.spec, modelData, nodeGuide.guideEntry)
                            onEdited: value => editor.editParam(modelData.key, value)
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
        TaskFeedbackReceipt {
            Layout.fillWidth: true
            controller: editor.controller; taskId: editor.currentRunId
            onRetryNotice: message => editor.notice = message
        }
        Label { Layout.fillWidth: true; text: editor.notice; visible: !!text; textFormat: Text.PlainText; wrapMode: Text.WrapAnywhere; color: Theme.secondary }
    }
    footer: RowLayout {
        Item { Layout.fillWidth: true }
        GlowButton { text: "关闭"; onClicked: editor.close() }
        GlowButton {
            objectName: "runEditorFlow"
            text: editor.reviewed ? "预演后运行" : "运行工作流"; primary: true; Layout.margins: 8
            enabled: editor.nodes.length > 0 && editor.files.length > 0 && !!editor.outputDirectory
            onClicked: editor.startPlan("", false)
        }
    }
}
