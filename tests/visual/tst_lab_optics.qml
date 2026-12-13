import QtQuick
import QtQuick.Window
import QtTest
import "../../desktop/qml/visual" as Lab
import "OpticalTestSettings.js" as Settings

Item {
    id: fixture
    width: 720; height: 460
    property int method: 0
    OpticalTestBackdrop { id: backdrop; anchors.fill: parent; mode: 3 }
    Lab.LabMaterial {
        x: 120; y: 75; width: 420; height: 270; scene: backdrop
        settings: Object.assign(Settings.preset(3), {
            level: 3, opacity: .3, blur: 4, refraction: 13, edgeRange: 24, opticalMode: fixture.method
        })
    }
    Lab.LabMaterial {
        x: 120; y: 12; width: 420; height: 42; scene: backdrop
        settings: Object.assign(Settings.preset(1), {
            clearRibbon: true, level: 3, edgeRange: 12, opticalMode: fixture.method
        })
    }
    TestCase {
        name: "Optics"
        when: windowShown
        function test_clear_ribbon_refraction() {
            fixture.method = 0; wait(125); const flat = grabImage(fixture)
            fixture.method = 1; wait(125); const convex = grabImage(fixture)
            const scale = fixture.Screen.devicePixelRatio
            let center = 0, lip = 0
            for (let x = 150; x < 460; x += 3) {
                for (let y = 14; y < 52; y += 2) {
                    const px = Math.floor(x * scale), py = Math.floor(y * scale)
                    if (px >= flat.width || py >= flat.height) continue
                    if (flat.pixel(px, py) !== convex.pixel(px, py)) {
                        if (y >= 25 && y <= 40) center++
                        else lip++
                    }
                }
            }
            compare(center, 0, "Text zone must not be optically warped")
            verify(lip > 70, "High quality must visibly displace the backdrop at the lip")
        }
        function test_actual_displacement() {
            fixture.method = 0; wait(125); const flat = grabImage(fixture)
            fixture.method = 1; wait(125); const convex = grabImage(fixture)
            fixture.method = 2; wait(125); const meniscus = grabImage(fixture)
            verify(flat.width > 500)
            // QuickTest software captures can crop at logical size while pixmaps are physical.
            const scale = fixture.Screen.devicePixelRatio
            let outer = 0, modes = 0, interior = 0
            for (let x=123; x<537; x+=4) {
                for (let y=79; y<340; y+=4) {
                    const inside = x > 150 && x < 510 && y > 105 && y < 315
                    const px = Math.floor(x * scale), py = Math.floor(y * scale)
                    if (px >= flat.width || py >= flat.height) continue
                    if (flat.pixel(px,py) !== convex.pixel(px,py)) {
                        if (inside) interior++
                        else outer++
                    }
                    if (!inside && convex.pixel(px,py) !== meniscus.pixel(px,py)) modes++
                }
            }
            compare(interior,0,"The material should not warp the center")
            verify(outer > 80,"Edge displacement must change the actual texture pixels")
            verify(modes > 80,"The two edge methods must give different output")
        }
    }
}
