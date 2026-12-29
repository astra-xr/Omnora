import QtQuick
import QtQuick.Controls
import QtTest
import "../../desktop/qml" as C
import "../../desktop/qml/visual" as Visual

Item {
    QtObject {
        id: service
        property var states: ({})
        property string called: ""
        function launch(id, dark) { called = id; states = ({feidu: {phase: "opening"}}) }
        function helpEntry(id) {
            return {summary: id, steps: ["配对", "检查传输"], formats: "ZIP", limits: ["本机浏览器"], cautions: ["可信网络"]}
        }
    }
    ApplicationWindow {
        id: host
        width: 510; height: 445; visible: true
        Visual.ProductionVisuals { id: visuals; anchors.fill: parent; dark: C.Theme.dark }
        C.WorkWindowPage {
            id: page
            anchors.fill: parent
            controller: service; manager: service; visuals: visuals
            entry: ({id:"feidu", title:"局域网互传", brand:"飞渡", name:"Feidu", version:"0.9.0"})
        }
    }
    TestCase {
        name: "WorkWindow"
        when: windowShown
        function cleanup() {
            C.Theme.wallpaperActive = false
            C.Theme.dark = true
            service.states = ({})
        }
        function test_guideRetryAndState() {
            const button = findChild(page, "openWorkWindow")
            compare(page.guide.summary, "page.feidu")
            verify(findChild(page, "toolHelpButton").visible)
            verify(button.enabled)
            button.click()
            compare(service.called, "feidu")
            verify(!button.enabled)
            service.states = ({feidu: {phase:"error", error:"缺少文件"}})
            verify(button.enabled)
            compare(button.text, "重试")
            service.states = ({feidu: {phase:"running"}})
            verify(!button.enabled)
        }
        function test_layout() {
            for (const dark of [true, false]) {
                C.Theme.dark = dark
                for (const wallpaper of [true, false]) {
                    C.Theme.wallpaperActive = wallpaper
                    for (const size of [480, 900]) {
                        host.width = size
                        wait(45)
                        const button = findChild(page, "openWorkWindow")
                        const pos = button.mapToItem(page, 0, 0)
                        verify(pos.x >= 0 && pos.x + button.width < page.width)
                        verify(pos.y > 30 && pos.y + button.height < page.height)
                        verify(page.contentHeight > button.height * 6)
                    }
                }
            }
        }
    }
}
