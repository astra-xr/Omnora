import QtQuick
import QtQuick.Controls
import QtTest
import "../../desktop/qml" as C
import "../../desktop/qml/visual" as V
Item {
    width: 960; height: 740
    QtObject { id: backend; property var tools: []; function localPath(url){return url.toString()} }
    ApplicationWindow {
        id: win
        width: 900; height: 700; visible: true
        property var visualUi: backdrop
        background: V.ProductionVisuals { id: backdrop; anchors.fill: parent }
        C.GlowButton { id: btn; x: 30; y: 28; text: "确定"; primary: true }
        C.AllToolsCanvas { id: canvas; x:10; y:96; width:570; height:570; controller: backend }
        C.AllToolsCatalogPane { id: catalog; x:585; y:96; width:300; height:570 }
        C.FileDrop { id: drop; x:120; y:5; width:450; height:80; controller:backend; count:4 }
        V.ProductionTabTray {
            id: tray; x:120; y:72
            ui: backdrop
            labels: ["全部工具", "图片", "PDF", "视频"]
            icons: ["grid","image","file","play"]
            onChosen: index => currentIndex=index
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
        function test_motionKeepsNativeCategoryAction() {
            tryCompare(backdrop,"renderMode","cached-textured")
            tryVerify(() => tray.activeTab && tray.activeTab.width>20)
            const selected=findChild(tray,"productionTabSelection")
            const pdf=findChild(tray,"productionCategory-PDF")
            verify(selected && pdf)
            wait(140)
            mouseClick(pdf)
            tryCompare(tray,"currentIndex",2)
            tryVerify(() => Math.abs(selected.x-pdf.x)<.5)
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
