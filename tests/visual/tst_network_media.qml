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
    ApplicationWindow {
        width: 684; height: 510; visible: true
        C.NetworkMediaPage {
            id: page
            anchors.fill: parent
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
