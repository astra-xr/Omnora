import QtQuick
import QtQuick.Controls
import QtTest
import "../../desktop/qml" as C

// Production controls and popups in a real window; only the catalog and files
// are fixture data. Filesystem validation belongs to the desktop integration tests.
Item {
    QtObject {
        id: catalog
        property var libraries: []
        property string outputDefault: ""
        property bool inspecting: false
        property var jobs: []
        signal flowPreviewReady(var result, string error)
        signal libraryImportPreviewed(string id, var result)
        signal libraryReferencesChecked(string id, var result)
        signal libraryRelocationPreviewed(string id, var result)
        signal librarySearchReady(string id, var result, string error)
        signal libraryCollectionReady(string id, string query, var result, string error)
        function localPath(url) { return url.toString() }
        function libraryView() { return {libraries: libraries} }
        function filterLibraryMembers(members, criteria) {
            return members.filter(row => (!criteria.source || criteria.source === row.kind) &&
                (criteria.tag === undefined || (criteria.tag ? row.tags.includes(criteria.tag) : !row.tags.length)))
        }
        function reset() {
            const members = []
            for (let i = 0; i < 25; i++) {
                const dir = (i % 2 ? "年度复查/" : "首次备考/") + i + "/"
                const path = "/复习/" + "课程资料很长/".repeat(14) + dir + "同名<1>.txt"
                members.push({assetId: "m" + i, path, originalPath: i === 1 ? "/此前目录/同名<1>.txt" : path,
                    kind: i % 2 ? "file" : "artifact", tags: i === 2 ? [] : ["待复习"]})
            }
            libraries = [{id:"a", name:"学习资料库", members, savedQueries:[], savedWorkflows:[]},
                {id:"b", name:"第二资料库", members: [], savedQueries:[], savedWorkflows:[]}]
        }
    }
    ApplicationWindow {
        id: win; visible: true; width: 684; height: 510
        C.LibraryWorkbench {
            id: lib
            controller: catalog
            workspaceInputs: []
            workspaceRevision: "initial"
            temporaryBatch: false
        }
    }
    TestCase {
        name: "LibraryMemberNavigation"
        when: windowShown
        function sizes() { return [{tag:"small", w:684, h:510}, {tag:"large", w:1180, h:790}] }
        function openWin(size) {
            win.width = size.w; win.height = size.h
            catalog.reset()
            lib.selectedId = "a"
            lib.show("", "", "")
            tryCompare(lib, "opened", true)
            win.requestActivate()
            tryVerify(() => win.active)
            verify(waitForPolish(win))
        }
        function cleanup() { lib.close(); tryCompare(lib, "visible", false) }
        function named(id, root) {
            const o = findChild(root || win, id)
            verify(!!o, id)
            return o
        }
        function bounds(item) {
            const p = item.mapToItem(win.contentItem, 0, 0)
            return Qt.rect(p.x, p.y, item.width, item.height)
        }
        function inWindow(item) {
            const b = bounds(item)
            verify(item.visible && b.width > 0 && b.height > 0 && b.x >= 0 && b.y >= 0 &&
                   b.x + b.width <= win.width+1 && b.y + b.height <= win.height+1, item.objectName)
        }
        function realClick(o) { verify(waitForPolish(win)); inWindow(o); verify(o.enabled); mouseClick(o) }
        function test_layout_data() { return sizes() }
        function test_layout(data) {
            openWin(data)
            const list = named("libraryMemberList"), compact = named("libraryCompactPicker")
            const wide = named("libraryCatalogList")
            compare(compact.visible, data.w === 684)
            compare(wide.visible, !compact.visible)
            inWindow(compact.visible ? compact : wide)
            verify(list.width >= 510 && list.height >= 160)
            list.forceLayout()
            const r = list.itemAtIndex(0), r1 = list.itemAtIndex(1)
            verify(!!r && !!r1)
            const name = named("libraryMemberName_m0", r), folder = named("libraryMemberDirectory_m0", r)
            compare(name.text, "同名<1>.txt")
            compare(named("libraryMemberName_m1", r1).text, name.text)
            verify(folder.text.endsWith("首次备考/0/"))
            verify(named("libraryMemberDirectory_m1", r1).text.endsWith("年度复查/1/"))
            verify(name.width >= 350 && r.height < 100 && r1.height < 100)
            const preview = named("previewLibraryMember_m0", r), more = named("libraryMemberActions_m0", r)
            verify(bounds(name).x + name.width <= bounds(preview).x)
            verify(bounds(preview).x + preview.width <= bounds(more).x)
            for (let id of ["librarySourceFilter","libraryTagFilter","librarySelectionSummary","loadSelectedLibraryMembers",
                "openLibraryReferenceCheck","openStudyArchive","openLibraryFavoriteWorkflows","openLibraryDynamicCollection",
                "openLibraryComparison","openLibraryFileSearch","openLibraryBodySearch","loadVisibleLibraryMembers","closeLibraryWorkbench"])
                inWindow(named(id))
            lib.message = "一条需要详细说明的消息。".repeat(100)
            const status = named("libraryStatus"); verify(waitForPolish(win))
            verify(status.visible && status.height <= 57 && status.contentHeight > status.height)
            verify(list.height > 90)
            realClick(named("closeLibraryWorkbench")); tryCompare(lib, "visible", false)
        }
        function test_keyboardAndExactPath_data() { return sizes() }
        function test_keyboardAndExactPath(data) {
            openWin(data)
            const list = named("libraryMemberList")
            list.forceLayout()
            const first = named("checkLibraryMember_m0", list.itemAtIndex(0))
            first.forceActiveFocus(Qt.TabFocusReason)
            tryCompare(first, "activeFocus", true)
            keyClick(Qt.Key_Down)
            tryVerify(() => win.activeFocusItem?.objectName === "checkLibraryMember_m1")
            compare(lib.selectedMembers.length, 0)
            keyClick(Qt.Key_Space)
            compare(lib.selectedMembers, ["m1"])
            keyClick(Qt.Key_End)
            tryVerify(() => win.activeFocusItem?.objectName === "checkLibraryMember_m24")
            compare(lib.selectedMembers, ["m1"])
            keyClick(Qt.Key_Home)
            tryVerify(() => win.activeFocusItem?.objectName === "checkLibraryMember_m0")
            const menu = named("libraryMemberMenu")
            const more = named("libraryMemberActions_m0", list.itemAtIndex(0))
            more.forceActiveFocus(Qt.TabFocusReason)
            keyClick(Qt.Key_Space)
            tryCompare(menu, "opened", true)
            verify(named("inspectLibraryMember_m0").enabled)
            // Real keyboard activation of the first menu item, no checkbox or file action.
            if (menu.currentIndex < 0) keyClick(Qt.Key_Down)
            tryCompare(menu, "currentIndex", 0)
            keyClick(Qt.Key_Return)
            const details = named("libraryMemberDetails")
            tryCompare(details, "opened", true)
            compare(named("libraryMemberFullPath").text, catalog.libraries[0].members[0].path)
            compare(lib.selectedMembers, ["m1"])
            keyClick(Qt.Key_Escape)
            tryCompare(details, "visible", false)
            const second = list.itemAtIndex(1)
            realClick(named("libraryMemberActions_m1", second))
            tryCompare(menu, "opened", true)
            realClick(named("inspectLibraryMember_m1"))
            tryCompare(details, "opened", true)
            compare(named("libraryMemberFullPath").text, catalog.libraries[0].members[1].path)
            compare(lib.selectedMembers, ["m1"])
        }
        function test_catalogAndFilter(data) {
            openWin(data)
            const list = named("libraryMemberList"); list.forceLayout()
            realClick(named("checkLibraryMember_m0", list.itemAtIndex(0)))
            compare(lib.selectedMembers, ["m0"])
            const sources = named("librarySourceFilter")
            realClick(sources); tryCompare(sources.popup, "opened", true)
            keyClick(Qt.Key_End); keyClick(Qt.Key_Return)
            tryCompare(lib, "sourceFilter", "file"); compare(lib.selectedMembers, [])
            compare(list.count, 12)
            if (data.w === 684) {
                const picker = named("libraryCompactPicker")
                realClick(picker); tryCompare(picker.popup, "opened", true)
                keyClick(Qt.Key_Down); keyClick(Qt.Key_Escape)
                compare(lib.selectedId, "a")
                realClick(picker); tryCompare(picker.popup, "opened", true)
                keyClick(Qt.Key_End); keyClick(Qt.Key_Return)
            } else {
                const picker = named("libraryCatalogList")
                picker.forceLayout()
                tryVerify(() => !!picker.itemAtIndex(0))
                const a = picker.itemAtIndex(0)
                compare(a.objectName, "chooseLibrary_a")
                a.forceActiveFocus(Qt.TabFocusReason)
                keyClick(Qt.Key_Down)
                tryVerify(() => win.activeFocusItem?.objectName === "chooseLibrary_b")
                compare(lib.selectedId, "a")
                keyClick(Qt.Key_Space)
            }
            tryCompare(lib, "selectedId", "b")
            compare(lib.sourceFilter, "")
            compare(list.count, 0)
        }
        function test_catalogAndFilter_data() { return sizes() }
        function test_staleMenuAndDetails(data) {
            openWin(data)
            const list = named("libraryMemberList"); list.forceLayout()
            const menu = named("libraryMemberMenu"), details = named("libraryMemberDetails")
            realClick(named("libraryMemberActions_m1", list.itemAtIndex(1)))
            tryCompare(menu, "opened", true)
            // Same ID now denotes a different path: old menu must not act on it.
            const libs = catalog.libraries.slice()
            const rows = libs[0].members.slice()
            rows[1] = Object.assign({}, rows[1], {path:"/变过/同名<1>.txt"})
            libs[0] = Object.assign({}, libs[0], {members:rows})
            catalog.libraries = libs; lib.refresh()
            tryCompare(menu, "visible", false)
            list.forceLayout()
            realClick(named("libraryMemberActions_m1", list.itemAtIndex(1)))
            tryCompare(menu, "opened", true)
            realClick(named("inspectLibraryMember_m1")); tryCompare(details, "opened", true)
            compare(named("libraryMemberFullPath").text, rows[1].path)
            lib.selectedId = "b"
            tryCompare(details, "visible", false)
            tryVerify(() => details.target === null); compare(lib.selectedMembers.length, 0)
        }
        function test_staleMenuAndDetails_data() { return sizes() }
    }
}
