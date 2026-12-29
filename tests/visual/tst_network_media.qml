import QtQuick
import QtQuick.Controls
import QtTest
import "../../desktop/qml" as C

// A local test double emits session messages only. No browser or downloader runs here.
Item {
    width: 684; height: 510
    QtObject {
        id: session
        property bool pending: false
        property bool live: false
        property string browsers: "Edge"
        property string note: ""
        property var items: []
        property var selected: []
        signal searchChanged()
        signal failed(string reason)
        signal linksReady(var rows)
        signal newSearch()
        signal coverReady(string id, string data)
        function selectHits(ids) { selected = ids.slice() }
        function importTxt(file) { failed("无效的 TXT") }
        function stop() { live = false }
        function detect() {}
    }
    QtObject {
        id: backend
        property var jobs: []
        property var networkMedia: session
        property var submitted: []
        function submitNetworkMedia(rows, compatible, output) {
            submitted = rows.slice()
            return {accepted: rows.length, message: "ok"}
        }
    }
    QtObject {
        id: host
        property var states: ({})
        property bool encoder: true
        property int launches: 0
        property bool dark: true
        function hasMediaEncoder() { return encoder }
        function launch(id, theme) {
            if (id === "shiguang") { launches++; dark = theme }
        }
    }
    ApplicationWindow {
        id: win
        width: 684; height: 510; visible: true
        C.NetworkMediaPage {
            id: page
            anchors.fill: parent
            manager: host
            controller: backend; visuals: null; defaultOutput: "C:/output"
        }
    }
    TestCase {
        name: "NetworkMedia"
        when: windowShown
        function init() {
            page.visible = true
            page.changeTab(0)
            session.live = false
            session.items = []
            session.selected = []
            backend.submitted = []
            session.newSearch()
            session.linksReady([])
        }
        function click(key) {
            const button = findChild(page, key)
            verify(button && button.visible && button.enabled)
            button.click()
        }
        function test_queueNeedsExplicitAction() {
            session.linksReady([{URL:"one"}, {URL:"two"}])
            compare(page.chosen, ["one", "two"])
            compare(backend.submitted, [])
            click("mediaInvert")
            verify(!findChild(page,"mediaDownload").enabled)
            click("mediaAll")
            click("mediaDownload")
            compare(backend.submitted.length, 2)
            compare(page.tab, 2)
        }
        function test_failedSecondTxtCannotSubmitPreviousLinks() {
            session.linksReady([{URL:"old"}])
            const picker = findChild(page, "mediaTxtDialog")
            verify(picker)
            picker.accepted()
            compare(page.notice, "无效的 TXT")
            compare(page.links, [])
            compare(page.chosen, [])
            verify(!findChild(page, "mediaDownload").enabled)
            page.download()
            compare(backend.submitted, [])
        }
        function test_lostSessionClearsSelectionAndCover() {
            page.changeTab(1)
            session.items = [{ID:"a"}]
            click("mediaAll")
            session.coverReady("a", "data:image/jpeg;base64,")
            session.items = []
            session.searchChanged()
            session.failed("连接中断")
            compare(page.chosen, [])
            compare(Object.keys(page.covers), [])
            verify(!findChild(page, "mediaDownload").enabled)
            page.download()
            compare(session.selected, [])
        }
        function test_paginationAndIsolation() {
            session.linksReady([{URL:"link"}])
            click("mediaTab1")
            session.items = [{ID:"a", Seconds:61}]
            click("mediaAll")
            session.items = session.items.concat([{ID:"b", Seconds:9}])
            compare(page.chosen, ["a"])
            click("mediaInvert")
            compare(page.chosen, ["b"])
            click("mediaDownload")
            compare(session.selected, ["b"])
            compare(backend.submitted, [])
            session.failed("expired")
            compare(page.notice,"expired")
            session.newSearch()
            compare(page.chosen, [])
            click("mediaTab0")
            compare(page.chosen, ["link"])
            compare(page.duration(61), "1:01")
        }
        function test_shiguangWindow() {
            const dark = C.Theme.dark, wallpaper = C.Theme.wallpaperActive
            try {
                win.width = 492
                win.requestActivate()
                const button = findChild(page, "openShiguang")
                const picker = findChild(page, "importShiguang")
                for (const theme of [false, true]) {
                    C.Theme.dark = theme
                    C.Theme.wallpaperActive = theme
                    waitForPolish(page)
                    verify(button.visible && picker.visible)
                    verify(picker.mapToItem(page, picker.width, 0).x <= page.width)
                    const before = host.launches
                    button.forceActiveFocus()
                    tryCompare(button, "activeFocus", true)
                    keyClick(Qt.Key_Space)
                    tryCompare(host, "launches", before + 1)
                    compare(host.dark, theme)
                    for (const phase of ["opening", "running", "other"]) {
                        host.states = {shiguang:{phase}}
                        verify(!button.enabled)
                    }
                    host.states = {shiguang:{phase:"error",error:"无法打开浏览器"}}
                    verify(button.enabled && page.issue.includes("浏览器"))
                    host.states = {}
                    host.encoder = false
                    page.enter()
                    verify(page.issue.includes("FFmpeg") && button.enabled)
                    host.encoder = true
                    page.enter()
                    compare(page.issue, "")
                }
            } finally {
                win.width = 684
                C.Theme.dark = dark
                C.Theme.wallpaperActive = wallpaper
                host.states = {}
                host.encoder = true
                page.enter()
            }
        }
        function test_stopOnLeave() {
            page.changeTab(1)
            session.live = true
            session.items = [{ID:"a"}]
            page.visible = false
            tryCompare(session, "live", false)
            compare(session.items.length, 1)
            compare(backend.submitted, [])
        }
    }
}
