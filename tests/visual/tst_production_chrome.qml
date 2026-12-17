import QtQuick
import QtQuick.Controls
import QtTest
import "../../desktop/qml" as C
import "../../desktop/qml/AllToolsState.js" as State
import "../../desktop/qml/visual" as V
Item {
    width: 960; height: 740
    QtObject {
        id: backend
        property var tools: []
        property bool inspecting: false
        function localPath(url){return url.toString()}
        function inputMetadata(path){return {name:path, file:true, bytes:10, suffix:"PNG"}}
    }
    ApplicationWindow {
        id: win
        width: 900; height: 700; visible: true
        property var visualUi: backdrop
        background: V.ProductionVisuals { id: backdrop; anchors.fill: parent }
        C.GlowButton { id: btn; x: 30; y: 28; text: "确定"; primary: true }
        C.AllToolsCanvas {
            id: canvas; x:10; y:96; width:570; height:570; controller: backend
            inputProfile: State.inputProfile(files, path => backend.inputMetadata(path))
        }
        C.AllToolsCatalogPane { id: catalog; x:585; y:96; width:300; height:570 }
        C.FileDrop { id: drop; x:120; y:5; width:450; height:80; controller:backend; count:4 }
        V.ProductionTabTray {
            id: tray; x:120; y:72
            ui: backdrop
            labels: ["全部工具", "图片", "PDF", "视频"]
            icons: ["grid","image","file","play"]
            onChosen: index => currentIndex=index
        }
        Dialog {
            id: prompt
            footer: C.GlassDialogButtons {}
            standardButtons: Dialog.Ok | Dialog.Cancel
        }
        C.AppearanceSettings {
            id: settings
            anchors.fill: parent
            visible: false
            controller: QtObject {
                property bool keepInTray: false
                property bool busy: false
                property bool inspecting: false
                property bool hasBundledEngines: false
                property string outputDefault: ""
                property var jobs: []
                property var engineOptions: []
                signal enginesChecked(var results, string message)
            }
            themeMode: "light"; motionMode: "system"; hoverLight: true
            preferredOutput: ""; canUseTray: false
        }
        C.CommandPalette { id: palette }
        C.SurfaceMenu { id: menu; MenuItem { text: "模板" } }
    }
    TestCase {
        name: "OmnoraCommonChrome"; when: windowShown
        function test_adoptWindowAdapter() {
            compare(btn.visualUi, win.visualUi)
            compare(btn.background.kind, "primary")
            tryCompare(win.visualUi, "renderMode", "cached-textured")
            verify(btn.background.enhanced)
            compare(canvas.visualUi, win.visualUi)
            compare(catalog.visualUi, win.visualUi)
            compare(drop.visualUi,win.visualUi)
            palette.show("测试")
            tryCompare(palette,"opened", true)
            compare(palette.visualUi, win.visualUi)
            compare(palette.background.kind, "popover")
            verify(palette.background.enhanced)
            palette.close()
            menu.open()
            tryCompare(menu,"opened",true)
            compare(menu.visualUi, win.visualUi)
            compare(menu.background.kind, "popover")
            verify(menu.background.enhanced)
            menu.close()
        }
        function test_skipToConflictingRows() {
            const paths = Array.from({length:80}, (_, i) => i + ".png")
            const queue = findChild(canvas, "allToolsInputQueue")
            const next = findChild(canvas, "workspaceNextConflict")
            const previous = findChild(canvas, "workspacePreviousConflict")
            try {
                canvas.files = paths
                canvas.conflictRows = [2, 77]
                tryCompare(queue, "count", 80)
                tryVerify(() => next.visible && previous.visible && queue.height > 0 && queue.width > 0)
                previous.clicked()
                tryVerify(() => !!queue.itemAtIndex(77)?.located)
                tryVerify(() => {
                    const row = queue.itemAtIndex(77)
                    const y = row.mapToItem(canvas.contentItem, 0, 0).y
                    return y >= 0 && y + row.height <= canvas.contentItem.height + 1
                })
                next.clicked()
                tryVerify(() => !!queue.itemAtIndex(2)?.located)
                compare(canvas.files, paths)
                canvas.conflictRows = [51]
                compare(canvas.focusedConflict, -1)
                verify(!previous.visible)
                next.clicked()
                tryVerify(() => !!queue.itemAtIndex(51)?.located)
                canvas.files = paths.slice(1)
                compare(canvas.focusedConflict, -1)
                canvas.conflictRows = []
                verify(!next.visible)
            } finally {
                canvas.conflictRows = []
                canvas.files = []
                canvas.contentItem.contentY = 0
            }
        }
        function test_catalogRetainsRowsForEquivalentPriorities() {
            const ids = ["pdf.a", "pdf.b", "pdf.c"]
            try {
                catalog.tools = ids.map(id => ({id, category:"PDF", label:id}))
                catalog.hasInputs = true
                catalog.recommendedIds = [ids[2]]
                catalog.compatibleIds = ids.slice()
                const row = findChild(catalog, "allToolsRow-pdf.c")
                verify(!!row)
                compare(catalog.catalog.first.id, ids[2])
                catalog.compatibleIds = ids.slice().reverse()
                catalog.recommendedIds = [ids[2]]
                catalog.recentIds = [ids[0]]
                catalog.favoriteIds = [ids[1]]
                compare(findChild(catalog, "allToolsRow-pdf.c"), row)
                catalog.recommendedIds = [ids[1]]
                compare(catalog.catalog.first.id, ids[1])
                catalog.filterMode = "inputs"
                compare(catalog.resultCount, 3)
                catalog.compatibleIds = null
                compare(catalog.resultCount, 1)
                catalog.filterMode = "recent"
                compare(catalog.catalog.first.id, ids[0])
                catalog.recentIds = [ids[1]]
                compare(catalog.catalog.first.id, ids[1])
            } finally {
                catalog.tools = []
                catalog.hasInputs = false
                catalog.filterMode = "all"
                catalog.compatibleIds = null
                catalog.recommendedIds = []
                catalog.recentIds = []
                catalog.favoriteIds = []
            }
        }
        function test_catalogScrollKeepsIcons() {
            const tools = []
            for (let i = 0; i < 24; ++i)
                tools.push({id: "privacy." + i, category: "隐私", label: "脱敏 " + i})
            catalog.tools = tools
            const viewport = findChild(catalog, "allToolsCatalogScroll").contentItem
            const oldTheme = C.Theme.dark
            try {
                tryVerify(() => viewport.contentHeight > viewport.height + 200)
                const rows = tools.map(t => findChild(catalog, "allToolsRow-" + t.id))
                const middle = rows.find(r => {
                    const y = r.mapToItem(viewport, 0, 0).y
                    return y > 230 && y < 280
                })
                verify(!!middle)
                const image = findChild(middle, "lineIconImage")
                const star = findChild(findChild(catalog, "allToolsFavorite-" +
                                     middle.objectName.substring("allToolsRow-".length)), "lineIconImage")
                for (const dark of [false, true]) {
                    backdrop.dark = C.Theme.dark = dark
                    viewport.contentY = 0
                    wait(100)
                    const start = image.source.toString()
                    const starStart = star.source.toString()
                    let reloads = 0
                    for (const y of [15, 39, 70, 120, 151, 200, 160, 111, 50, 21, 0]) {
                        viewport.contentY = y
                        wait(32)
                        compare(image.status, Image.Ready)
                        compare(star.status, Image.Ready)
                        if (image.source.toString() !== start || star.source.toString() !== starStart)
                            ++reloads
                    }
                    compare(reloads, 0, "scroll frames with changed SVG source")
                }
            } finally {
                viewport.contentY = 0
                catalog.tools = []
                backdrop.dark = false
                C.Theme.dark = oldTheme
            }
        }
        function test_catalogFoldReclaimsSpace() {
            const tools = []
            for (let i = 0; i < 7; ++i)
                tools.push({id: "doc." + i, label: "文档 " + i})
            for (let i = 0; i < 11; ++i)
                tools.push({id: "privacy." + i, category: "隐私", label: "隐私 " + i})
            tools.push({id: "video.1", category: "视频", label: "视频"})
            // Give each section a different rank so equal-key sort order is irrelevant.
            catalog.hasInputs = true
            catalog.recommendedIds = tools.slice(0, 7).map(t => t.id)
            catalog.compatibleIds = tools.slice(0, 18).map(t => t.id)
            catalog.tools = tools
            const doc = findChild(catalog, "allToolsSection-办公文档")
            const privacy = findChild(catalog, "allToolsSection-隐私与安全")
            const video = findChild(catalog, "allToolsSection-视频")
            const scroll = findChild(catalog, "allToolsCatalogScroll")
            function gap(a, b) { return b.mapToItem(a, 0, 0).y - a.height }
            try {
                tryVerify(() => gap(doc, privacy) > 200)
                for (let pass = 0; pass < 2; ++pass) {
                    mouseClick(doc)
                    tryVerify(() => gap(doc, privacy) === 3, 900, "document rows must release their height")
                    mouseClick(privacy)
                    tryVerify(() => gap(privacy, video) > 350)
                    mouseClick(privacy)
                    tryVerify(() => gap(privacy, video) === 3, 900, "privacy rows must release their height")
                    tryVerify(() => scroll.contentHeight <= doc.height + privacy.height + video.height + 20)
                    if (pass === 0) {
                        mouseClick(doc)
                        tryVerify(() => gap(doc, privacy) > 200)
                    }
                }
            } finally {
                catalog.tools = []
                catalog.hasInputs = false
                catalog.recommendedIds = []
                catalog.compatibleIds = null
                catalog.browseFolds = ({})
            }
        }
        function test_catalogFoldWhileScrolled() {
            const tools = []
            for (const group of ["doc", "privacy"])
                for (let i = 0; i < 16; ++i)
                    tools.push({id: group + "." + i, label: group + " " + i,
                                category: group === "privacy" ? "隐私" : "文档"})
            catalog.recentIds = tools.map(t => t.id)
            catalog.filterMode = "recent"
            catalog.tools = tools
            const view = findChild(catalog, "allToolsCatalogScroll").contentItem
            const header = findChild(catalog, "allToolsSection-隐私与安全")
            function y() { return header.mapToItem(view, 0, 0).y }
            try {
                verify(!!header)
                tryVerify(() => y() > view.height)
                const expanded = view.contentHeight
                for (let i = 0; i < 3; ++i) {
                    view.contentY += y() - 12
                    tryVerify(() => Math.abs(y() - 12) <= 1)
                    mouseClick(header)
                    tryVerify(() => view.contentHeight < expanded - 300)
                    tryVerify(() => view.contentY + view.height <= view.contentHeight + 1)
                    verify(y() >= 0 && y() + header.height <= view.height + 1)
                    mouseClick(header)
                    tryCompare(view, "contentHeight", expanded)
                }
            } finally {
                view.contentY = 0
                catalog.tools = []
                catalog.filterMode = "all"
                catalog.recentIds = []
            }
        }
        function test_lensReversal() {
            settings.visible = true
            settings.section = "general"
            mouseMove(settings, settings.width - 15, 15)
            const glass = findChild(settings, "settingsGlass")
            const lens = findChild(glass, "glassSelection")
            const row = glass.group.children[4]
            const next = glass.group.children[0]
            try {
                tryVerify(() => !lens.moving)
                mouseMove(row, row.width / 2, row.height / 2, 0)
                verify(lens.moving)
                // Pin the real running lens at peak stretch before reversing.
                // Polling can skip that entire frame on a loaded software renderer.
                lens.phase = .28
                verify(lens.height > row.height + 2)
                verify(lens.frame(.56).y > lens.destination.y)
                verify(lens.frame(.8).y < lens.destination.y)
                mouseMove(next, next.width / 2, next.height / 2, 0)
                // A mouse event can advance the animation clock by a frame.
                // Check continuity at the captured turn, not one tick before it.
                verify(glass.target === next && lens.origin.y > lens.destination.y + 1)
                verify(lens.origin.y < row.y + row.height / 2)
                verify(Math.abs(lens.frame(0).y - lens.origin.y) < .01)
                verify(lens.frame(.4).y < lens.origin.y)
                tryVerify(() => !lens.moving)
                verify(Math.abs(lens.mapToItem(next, 0, 0).y) < 1)
                mouseMove(row, row.width / 2, row.height / 2)
                tryVerify(() => lens.moving)
                backdrop.reduceMotion = true
                verify(!lens.moving)
                verify(Math.abs(lens.mapToItem(row, 0, 0).y) < 1)
            } finally {
                backdrop.reduceMotion = false
                settings.visible = false
            }
        }
        function test_settingsHover() {
            settings.visible = true
            settings.section = "general"
            const glass = findChild(settings, "settingsGlass")
            const lens = findChild(glass, "glassSelection")
            tryVerify(() => glass.target && glass.target.text === "常规")
            const first = glass.target
            const row = glass.group.children[4]
            compare(row.text, "处理引擎")
            try {
                for (const x of [row.width - 3, row.width / 2, 22]) {
                    mouseMove(row, x, row.height / 2)
                    tryVerify(() => !lens.moving)
                    compare(glass.target?.text, row.text, "pointer x=" + x)
                    verify(Math.abs(lens.mapToItem(row, 0, 0).y) < 1)
                }
                mouseMove(row, 25, row.height + 1)
                wait(280)
                compare(glass.target?.text, row.text, "gap between rows")
                const next = glass.group.children[5]
                mouseMove(next, next.width / 2, next.height / 2)
                wait(300)
                compare(glass.target?.text, next.text)
                compare(settings.section, "general")
                mouseMove(settings, settings.width - 15, 15)
                tryVerify(() => glass.target === first)
                mouseClick(row)
                tryCompare(settings, "section", "engines")
                mouseMove(settings, settings.width - 15, 15)
                tryVerify(() => glass.target === row)
            } finally {
                settings.visible = false
            }
        }
        function test_horizontalHover() {
            const glass = findChild(canvas, "importGlass")
            const files = glass.group.children[0]
            const folder = glass.group.children[1]
            mouseMove(folder, folder.width / 2, folder.height / 2)
            tryVerify(() => glass.target === folder)
            mouseMove(folder, -1, folder.height / 2)
            wait(280)
            verify(glass.target === folder)
            mouseMove(canvas, 2, 2)
            tryVerify(() => glass.target === files)
        }
        function test_standardButtons() {
            prompt.open()
            tryCompare(prompt, "opened", true)
            const ok = prompt.standardButton(Dialog.Ok)
            const cancel = prompt.standardButton(Dialog.Cancel)
            verify(ok.primary && ok.background.convex)
            verify(!cancel.primary)
            compare(ok.DialogButtonBox.buttonRole, DialogButtonBox.AcceptRole)
            compare(cancel.DialogButtonBox.buttonRole, DialogButtonBox.RejectRole)
            prompt.close()
        }
        function test_glassButtons() {
            tryCompare(backdrop, "renderMode", "cached-textured")
            verify(btn.background.convex)
            compare(btn.background.radius, btn.height / 2)
            const group = findChild(canvas, "importGlass")
            verify(group && group.visible && group.enhanced)
            verify(group.target.primary)
            const lens = findChild(group, "glassSelection")
            tryVerify(() => Math.abs(lens.mapToItem(group.target, 0, 0).x) < 1)
            tryVerify(() => Math.abs(lens.mapToItem(group.target, 0, 0).y) < 1)
            verify(!group.target.background.painted)
            verify(!backdrop.chooseWallpaper("https://example.invalid/remote.jpg"))
            compare(backdrop.wallpaperSource, "")
            verify(backdrop.chooseWallpaper(""))
        }
        function test_categoryHover() {
            const lens = findChild(tray, "productionTabSelection")
            const viewport = findChild(tray, "productionTabViewport")
            const pdf = findChild(tray, "productionCategory-PDF")
            const picture = findChild(tray, "productionCategory-图片")
            const first = findChild(tray, "productionCategory-全部工具")
            function aligned(tab) {
                return !lens.moving && Math.abs(lens.x - tab.x) < 1 &&
                       Math.abs(lens.width - tab.width) < 1
            }
            tray.currentIndex = 0
            try {
                mouseMove(pdf, pdf.width / 2, pdf.height / 2)
                tryVerify(() => aligned(pdf), 1200, "hover follows without a click")
                compare(tray.currentIndex, 0)
                mouseMove(pdf, -1, pdf.height / 2)
                wait(380)
                verify(aligned(pdf) || aligned(picture))
                backdrop.hoverLight = false
                mouseMove(picture, 14, picture.height / 2)
                tryVerify(() => aligned(picture))
                mouseMove(win.contentItem, 20, 20)
                tryVerify(() => aligned(first))
                tray.width = 148
                viewport.contentX = pdf.x - 10
                mouseMove(pdf, 15, pdf.height / 2)
                tryVerify(() => aligned(pdf))
                compare(tray.currentIndex, 0)
                mouseClick(pdf)
                compare(tray.currentIndex, 2)
                mouseMove(win.contentItem, 20, 20)
                tryVerify(() => aligned(pdf))
            } finally {
                tray.width = tray.implicitWidth
                viewport.contentX = 0
                backdrop.hoverLight = true
                tray.currentIndex = 0
                mouseMove(win.contentItem, 20, 20)
            }
        }
        function test_motionKeepsNativeCategoryAction() {
            tryCompare(backdrop,"renderMode","cached-textured")
            tryVerify(() => tray.activeTab && tray.activeTab.width>20)
            const selected=findChild(tray,"productionTabSelection")
            const pdf=findChild(tray,"productionCategory-PDF")
            verify(selected && pdf)
            wait(140)
            mouseClick(pdf)
            tryCompare(tray,"currentIndex",2)
            tryVerify(() => !selected.moving && Math.abs(selected.x-pdf.x)<.5)
            backdrop.reduceMotion=true
            const first=findChild(tray,"productionCategory-全部工具")
            mouseClick(first)
            tryCompare(tray,"currentIndex",0)
            tryCompare(selected,"x",first.x)
            compare(backdrop.duration,0)
            backdrop.reduceMotion=false
        }
        function test_fallbackWindowWithoutEffects() {
            var original=win.visualUi
            win.visualUi = null
            compare(btn.visualUi,null)
            compare(btn.background.kind,"primary")
            compare(btn.background.radius, 8)
            verify(!btn.background.enhanced)
            palette.show("")
            tryCompare(palette,"opened",true)
            compare(palette.visualUi,null)
            compare(palette.background.radius, 13)
            palette.close()
            win.visualUi=original
        }
    }
}
