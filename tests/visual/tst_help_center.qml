import QtQuick
import QtQuick.Controls
import QtTest
import "../../desktop/qml" as C

Item {
    id: testRoot
    width: 684
    height: 510
    QtObject {
        id: catalogue
        property int queryCalls: 0
        signal toolsChanged()
        property var sample: [
            {id:"page.reader", title:"PDF 阅读与批注", group:"PDF", kind:"page", availability:"guide", action:false},
            {id:"pdf.merge", title:"PDF 合并", group:"PDF", kind:"tool", availability:"available", action:true,
             tool:{id:"pdf.merge",label:"PDF 合并",params:[]}},
            {id:"pdf.render", title:"PDF 转图片", group:"PDF", kind:"tool", availability:"missing", action:true,
             missingEngines:["PDFium"],tool:{id:"pdf.render",label:"PDF 转图片",params:[{key:"dpi",label:"DPI"}]}},
            {id:"image.resize", title:"<img src='file:///path/not-loaded.png'>调整画布", group:"图片", kind:"tool",
             availability:"available",action:true,tool:{id:"image.resize",label:"调整画布",params:[]}},
            {id:"page.viewer", title:"万能文档查看器", group:"办公文档", kind:"page", availability:"guide", action:false},
            {id:"test.unavailable", title:"说明仍可查看", group:"其他", kind:"tool", availability:"unknown", action:false}
        ]
        function helpTopics(query, kind, group, limit) {
            queryCalls += 1
            return sample.filter(t => {
                const terms = query.toLowerCase().split(/\s+/)
                if ((kind && t.kind !== kind) || (group && t.group !== group)) return false
                const guide = helpEntry(t.id)
                const search = [t.id,t.title,guide.summary,...guide.steps,...Object.values(guide.tips)].join(" ").toLowerCase()
                return terms.every(term => search.includes(term))
            }).slice(0, limit)
        }
        function helpEntry(id) {
            if (id === "pdf.render") return {summary:"按分辨率渲染独立图片", steps:["选入 PDF 后设定页码", "选择输出目录"],
                formats:"输入 PDF", tips:{dpi:"DPI 是每英寸的像素密度"}, cautions:["高 DPI 加大图片"], limits:["不会改写原件"]}
            return {summary:"本地说明", steps:Array(18).fill("只读 <img src='file:///no-resource.png'> 不运行"),
                formats:"本机文件", tips:{}, scenarios:["核对文档"], limits:["不上传"]}
        }
        function helpFormat(tool) { return tool.id.startsWith("pdf.") ? "输入 PDF" : "输入图片" }
        function helpParameters(tool) {
            return tool.id === "pdf.render" ? [{key:"dpi",label:"DPI",kind:"number",detail:"每英寸像素密度"}] : []
        }
    }
    readonly property var help: helpLoader.item
    Loader {
        id: helpLoader
        sourceComponent: C.HelpCenter {
            controller: catalogue
            property var fired: []
            onToolRequested: id => fired = ["tool", id, visible]
            onPageRequested: id => fired = ["page", id, visible]
        }
    }
    TestCase {
        name: "HelpCenter"
        when: windowShown
        function part(name) {
            const item = findChild(help, name)
            verify(!!item, name)
            return item
        }
        function tap(name) {
            const item = part(name)
            verify(item.visible && item.enabled, name)
            mouseClick(item)
        }
        function choose(name, index) {
            const box = part(name)
            tap(name)
            tryCompare(box.popup, "opened", true)
            tryVerify(() => !!box.popup.contentItem.itemAtIndex(index))
            mouseClick(box.popup.contentItem.itemAtIndex(index))
            tryCompare(box.popup, "visible", false)
        }
        function init() {
            help.fired = []
            help.pageRoutes = []
            C.Theme.dark = true
        }
        function cleanup() {
            help.close()
            tryCompare(help, "visible", false)
            C.Theme.dark = true
        }
        function test_offlineSearchAndInactiveNavigation() {
            help.show()
            tryCompare(help, "opened", true)
            compare(help.rows.length, 6)
            verify(help.width > 580 && help.height > 435)
            compare(help.selectedTopic.id, "page.reader")
            verify(!part("helpCenterOpenTarget").visible)
            const search = part("helpCenterQuery")
            tryCompare(search, "activeFocus", true)
            search.text = "像素 密度"
            tryCompare(help, "selectedIndex", 0)
            tryVerify(() => help.selectedTopic?.id === "pdf.render")
            compare(help.rows.length, 1)
            compare(help.selectedTopic.availability, "missing")
            keyClick(Qt.Key_Return)
            compare(help.fired, [])
            verify(help.visible)
            keyClick(Qt.Key_F, Qt.ControlModifier)
            tryCompare(search, "activeFocus", true)
            compare(search.selectedText, search.text)
            tap("helpCenterClear")
            compare(help.rows.length, 6)
            keyClick(Qt.Key_Down)
            verify(help.selectedIndex > 0)
            keyClick(Qt.Key_Escape)
            tryCompare(help, "visible", false)
            compare(help.fired, [])
            compare(help.rows, [])
        }
        function test_noStaleTargetDuringTyping() {
            help.showArticle("pdf.merge")
            tryCompare(help, "opened", true)
            verify(help.actionable)
            help.query = "pdf.render"
            verify(!help.activateTopic())
            compare(help.fired, [])
            tryVerify(() => help.selectedTopic?.id === "pdf.render" && help.actionable)
            const original = catalogue.sample
            catalogue.sample = original.map(t => t.id === "pdf.render" ?
                Object.assign({}, t, {action:false, availability:"unknown"}) : t)
            catalogue.toolsChanged()
            verify(!help.actionable)
            compare(help.selectedTopic.availability, "unknown")
            compare(help.selectedTopic.id, "pdf.render")
            catalogue.sample = original
            catalogue.toolsChanged()
            verify(help.actionable)
            const scroll = part("helpCenterArticleScroll")
            scroll.forceActiveFocus()
            tryCompare(scroll, "activeFocus", true)
            help.query = "no matching article"
            tryCompare(help, "selectedTopic", null)
            verify(scroll.activeFocusOnTab || !scroll.activeFocus)
            part("helpCenterQuery").forceActiveFocus()
            tryCompare(scroll, "activeFocusOnTab", false)
        }
        function test_scopeAndExplicitPageTarget() {
            C.Theme.dark = false
            help.show()
            tryCompare(help, "opened", true)
            choose("helpCenterScope", 2)
            compare(help.kind, "page")
            compare(help.rows.length, 2)
            compare(help.groups, ["", "PDF", "办公文档"])
            choose("helpCenterGroup", 2)
            compare(help.group, "办公文档")
            compare(help.selectedTopic.id, "page.viewer")
            verify(!help.activateTopic())
            help.pageRoutes = ["page.viewer"]
            tap("helpCenterOpenTarget")
            tryCompare(help, "visible", false)
            compare(help.fired, ["page", "page.viewer", false])
        }
        function test_toolActionAndPlainText() {
            help.showArticle("image.resize")
            tryCompare(help, "opened", true)
            compare(help.rows.length, 1)
            const title = part("helpCenterArticleTitle")
            compare(title.text, "<img src='file:///path/not-loaded.png'>调整画布")
            compare(title.textFormat, Text.PlainText)
            const scroll = part("helpCenterArticleScroll")
            verify(scroll.clip)
            tryVerify(() => scroll.contentHeight > scroll.height)
            verify(scroll.width < help.width)
            part("helpCenterQuery").forceActiveFocus()
            keyClick(Qt.Key_Return)
            tryCompare(scroll, "activeFocus", true)
            keyClick(Qt.Key_PageDown)
            verify(scroll.contentItem.contentY > 0)
            compare(help.fired, [])
            tap("helpCenterOpenTarget")
            tryCompare(help, "visible", false)
            compare(help.fired, ["tool", "image.resize", false])
            help.showArticle("test.unavailable")
            tryCompare(help, "opened", true)
            verify(!help.actionable)
            help.query = "无结果"
            tryCompare(help, "selectedTopic", null)
            compare(part("helpCenterResultCount").text, "0 条说明")
        }
    }
}
