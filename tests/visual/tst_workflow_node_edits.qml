import QtQuick
import QtQuick.Controls
import QtTest
import "../../desktop/qml" as C

// Exercise production QML with real mouse/key events. This backend records
// the preview graph; filesystem and worker behavior are tested separately.
Item {
    width: 1180; height: 790
    QtObject {
        id: backend
        signal flowPreviewReady(var result, string error)
        property bool inspecting: false
        property bool keepInTray: false
        property var tools: [
            {id:"text.replace", label:"文本批量替换（字面匹配）", minimum:1, params:[{key:"find",label:"查找",kind:"text",default:""}, {key:"replace",label:"替换为",kind:"text",default:""}]},
            {id:"file.hash", label:"哈希", minimum:1, params:[]}
        ]
        property var previews: []
        property int jobs: 0
        function previewGraph(graph, files) { previews = previews.concat([JSON.parse(JSON.stringify(graph))]); inspecting = true }
        function submitGraph(graph, files, output) { ++jobs; return "" }
    }
    ApplicationWindow {
        id: win
        width:1180; height:790; visible:true
        C.FlowEditor { id: editor; controller:backend; property bool trayAvailable:false }
    }
    TestCase {
        name:"WorkflowNodeEdits"
        when:windowShown
        function by(root, fn) {
            if (!root) return null
            if (fn(root)) return root
            for (const child of (root.children || [])) { const hit = by(child, fn); if (hit) return hit }
            return null
        }
        function field(placeholder) { return by(editor.contentItem, c=>c.visible && c.placeholderText===placeholder) }
        function card(id) { return by(findChild(editor,"automationCanvas"), c=>c.caption===id && c.width===136) }
        function clickCard(id) {
            const item = card(id)
            verify(!!item, id); mouseClick(item, 66, 22); tryCompare(editor,"chosenId",id)
        }
        function reveal(item) {
            for (let parent=item.parent; parent; parent=parent.parent) {
                if (!("contentY" in parent) || !("contentHeight" in parent) || !parent.contentItem) continue
                const y=item.mapToItem(parent.contentItem,0,0).y
                if (y < parent.contentY || y+item.height > parent.contentY+parent.height)
                    parent.contentY=Math.max(0,Math.min(parent.contentHeight-parent.height,y-parent.height/2))
                break
            }
            verify(waitForPolish(win,1000))
        }
        function typeValue(input, words) {
            verify(!!input)
            reveal(input)
            mouseClick(input); tryCompare(input,"activeFocus",true,1000)
            input.selectAll()
            if (!words.length) keyClick(Qt.Key_Backspace)
            else for (const letter of words) keyClick(letter)
            compare(input.text,words)
        }
        function load(nodes) {
            verify(editor.load(JSON.stringify({version:1,nodes:nodes})),editor.notice)
            verify(waitForPolish(win,1000))
        }
        function approval(id) { return {id:id,kind:"approval",from:["input"],prompt:"before-"+id, group:"group-"+id} }
        function filter(id) { return {id:id,kind:"filter",from:["input"],extensions:["pdf"],conditions:[{field:"name",op:"glob",value:"before-"+id}]} }
        function tool(id) { return {id:id,kind:"tool",from:["input"],tool:"text.replace",mode:"each",params:{find:"before-"+id}} }
        function init() {
            backend.previews=[]; backend.jobs=0; backend.inspecting=false
            win.requestActivate(); tryCompare(win,"active",true, 1200)
            editor.show(["/in.txt"],"/out"); editor.showNodeProperties=true
            tryCompare(editor,"opened",true)
        }
        function cleanup() {
            findChild(editor,"editorFlowPreview").close(); editor.close(); tryCompare(editor,"visible",false)
        }
        function test_groupStaysWithOriginalNode() {
            load([approval("first"),approval("other")])
            typeValue(field("分组名称（选填）"),"blue")
            clickCard("other")
            compare(editor.nodes[0].group,"blue"); compare(editor.nodes[1].group,"group-other")
            clickCard("first")
            compare(field("分组名称（选填）").text,"blue")
        }
        function test_promptStaysWithOriginalNode() {
            load([approval("first"),approval("other")])
            typeValue(field("给审阅者的检查说明"),"approve")
            clickCard("other")
            compare(editor.nodes[0].prompt,"approve"); compare(editor.nodes[1].prompt,"before-other")
        }
        function test_filterStaysWithOriginalNode() {
            load([filter("first"),filter("other")])
            typeValue(field("例如 pdf, png"),"txt, md")
            clickCard("other")
            compare(editor.nodes[0].extensions,["txt","md"]); compare(editor.nodes[1].extensions,["pdf"])
        }
        function test_globStaysWithOriginalNode() {
            load([filter("first"),filter("other")])
            typeValue(field("文件名通配符，如 扫描*.pdf"),"test*.txt")
            clickCard("other")
            compare(editor.nodes[0].conditions,[{field:"name",op:"glob",value:"test*.txt"}])
            compare(editor.nodes[1].conditions[0].value,"before-other")
        }
        function pickTool(index) {
            const combo=by(editor.contentItem,c=>c.visible && c.valueRole==="id")
            verify(!!combo); reveal(combo); mouseClick(combo); tryCompare(combo.popup,"opened",true)
            const view=combo.popup.contentItem
            view.forceLayout(); const item=view.itemAtIndex(index)
            verify(!!item); mouseClick(item); tryCompare(combo.popup,"visible",false)
        }
        function test_sameToolReselectionKeepsParameters() {
            load([tool("first")])
            pickTool(0)
            compare(editor.nodes[0].tool,"text.replace"); compare(editor.nodes[0].params,{find:"before-first"})
        }
        function test_differentToolDoesNotInheritOldParameters() {
            load([tool("first")])
            pickTool(1)
            compare(editor.nodes[0].tool,"file.hash"); compare(editor.nodes[0].params,{})
            compare(backend.jobs,0)
        }
        function test_blankNewSelectionDoesNotInheritDraft() {
            const first=approval("first"), other=approval("other")
            delete first.group; delete other.group
            load([first,other])
            typeValue(field("分组名称（选填）"),"group")
            clickCard("other")
            compare(editor.nodes[0].group,"group")
            verify(!("group" in editor.nodes[1]))
            compare(field("分组名称（选填）").text,"")
            clickCard("first"); compare(field("分组名称（选填）").text,"group")
        }
        function test_numericConditionPreservesOtherRulesAndZero() {
            const first=filter("first"), other=filter("other")
            first.conditions.push({field:"bytes",op:"lte",value:1024})
            load([first,other])
            typeValue(field("最小文件大小（字节）"),"0")
            clickCard("other")
            compare(editor.nodes[0].conditions,[
                {field:"name",op:"glob",value:"before-first"},
                {field:"bytes",op:"lte",value:1024},
                {field:"bytes",op:"gte",value:0}
            ])
            compare(editor.nodes[1].conditions,other.conditions)
            clickCard("first")
            typeValue(field("最小文件大小（字节）"),"")
            clickCard("other"); compare(editor.nodes[0].conditions,first.conditions)
        }
        function test_immediateSnapshotIncludesLatestText() {
            load([approval("first"),approval("other")])
            typeValue(field("给审阅者的检查说明"),"review now")
            const snap=editor.model()
            compare(snap.nodes[0].prompt,"review now")
            compare(snap.nodes[1].prompt,"before-other")
            compare(backend.jobs,0); compare(backend.previews.length,0)
        }
        function test_previewReceivesEditedFilterAfterNavigation() {
            const first=filter("first"), other=tool("other")
            other.from=["first"]
            load([first,other]); typeValue(field("例如 pdf, png"),".txt, md")
            clickCard("other")
            const preview=findChild(editor,"previewEditorFlow")
            verify(!!preview); mouseClick(preview)
            tryCompare(findChild(editor,"editorFlowPreview"),"opened",true,1000)
            compare(backend.previews.length,1);compare(backend.previews[0].nodes[0].extensions,["txt","md"])
            compare(backend.previews[0].nodes[1].from,["first"]); compare(backend.jobs,0)
        }
        function test_replacementWithReusedIdKeepsOnlyNewGraph() {
            load([approval("first")])
            typeValue(field("给审阅者的检查说明"),"discard mark")
            verify(!editor.load("{invalid"))
            const replacement=approval("first"); replacement.prompt="new document"
            load([replacement])
            compare(editor.model().nodes,[replacement])
            compare(field("给审阅者的检查说明").text,"new document")
            compare(backend.jobs,0)
        }
        function test_invalidImportRetainsPendingEdit() {
            load([approval("first"),approval("other")])
            typeValue(field("分组名称（选填）"),"keep")
            verify(!editor.load("invalid"))
            clickCard("other")
            compare(editor.nodes[0].group,"keep"); compare(editor.nodes[1].group,"group-other")
        }
        function test_predragEditDoesNotCancelMovingNextCard() {
            load([approval("first"),approval("other")])
            typeValue(field("分组名称（选填）"),"pending")
            const canvas=findChild(editor,"automationCanvas")
            const target=card("other"), x=target.x+66, y=target.y+22
            const oldX=target.x, oldY=target.y
            mouseDrag(canvas,x,y,44,24)
            compare(editor.chosenId,"other")
            verify(!!editor.nodes[1].position,"the selected card completed its drag")
            verify(editor.nodes[1].position.x > oldX+15 && editor.nodes[1].position.y > oldY+8)
            compare(editor.nodes[0].group,"pending"); compare(editor.nodes[1].group,"group-other")
        }
        function test_appendingNodeSettlesOriginalDraft() {
            load([approval("first")])
            typeValue(field("分组名称（选填）"),"one")
            editor.add("approval")
            compare(editor.chosenId,"node1"); compare(editor.nodes[0].group,"one")
            compare(editor.nodes[1].from,["first"]); verify(!("group" in editor.nodes[1]))
        }
        function test_adjacentFilterEditsCannotOverwriteOneAnother() {
            load([filter("first"),filter("other")])
            typeValue(field("最小文件大小（字节）"),"42")
            editor.editCondition("pdf_text","eq",true)
            clickCard("other")
            compare(editor.nodes[0].conditions,[
                {field:"name",op:"glob",value:"before-first"},
                {field:"bytes",op:"gte",value:42},
                {field:"pdf_text",op:"eq",value:true}
            ])
            compare(editor.nodes[1].conditions,[{field:"name",op:"glob",value:"before-other"}])
        }
        function test_closeReopenRestoresEditedNodeOnly() {
            load([approval("first"),approval("other")])
            typeValue(field("给审阅者的检查说明"),"next run")
            editor.close(); tryCompare(editor,"visible",false)
            editor.show(["/in.txt"],"/out"); tryCompare(editor,"opened",true)
            compare(editor.nodes[0].prompt,"next run"); compare(editor.nodes[1].prompt,"before-other")
        }
        function test_typingParametersDoesNotLoseFocus() {
            load([tool("first")])
            const get=()=>by(editor.contentItem,item=>item.objectName==="toolParameterEditor" && item.parameter?.key==="find")
            tryVerify(()=>!!get()?.control,1000)
            typeValue(get().control,"one two")
            compare(editor.nodes[0].params.find,"one two")
        }
    }
}
