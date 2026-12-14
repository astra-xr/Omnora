pragma Singleton
import QtQuick

QtObject {
    property bool dark: true
    property bool reduceMotion: false
    property bool hoverLight: true
    property bool wallpaperActive: false
    readonly property color canvas: dark ? "#14151A" : "#FAFAFC"
    readonly property color sidebar: dark ? "#191A20" : "#F0F1F5"
    readonly property color surface: dark ? "#1C1D24" : "#FFFFFF"
    readonly property color hover: dark ? "#24262E" : "#ECEEF4"
    readonly property color selection: dark ? "#292638" : "#ECE8F8"
    readonly property color border: dark ? "#30313A" : "#E2E4EB"
    readonly property int radius: 8
    readonly property int gutter: 24
    // Shared chrome geometry only. The window owns live material / motion state.
    readonly property int controlRadius: 9
    readonly property int panelRadius: 16
    readonly property int popupRadius: 14
    readonly property color focusRim: dark ? "#BCB2FC" : "#6556B8"
    readonly property color brand: dark ? "#8274D9" : "#7063CF"
    readonly property color emphasis: dark ? "#A69BFF" : "#5747A9"
    readonly property color primary: dark ? "#6556B8" : "#6658BF"
    readonly property color ink: dark ? "#F4F4F5" : "#242630"
    // A photograph can put a bright or dark patch under any caption.
    readonly property color secondary: wallpaperActive ? (dark ? "#E0E5F0" : "#363C47")
                                                       : (dark ? "#C1C2CA" : "#525563")
    readonly property color muted: wallpaperActive ? (dark ? "#C9D1DF" : "#444B59")
                                                   : (dark ? "#9395A3" : "#676B79")
    readonly property color success: dark ? "#8ECBB4" : "#236A55"
    readonly property color warning: dark ? "#E8B18B" : "#8D4D24"
    readonly property color error: dark ? "#EE9D93" : "#A33930"
    readonly property color artboard: dark ? "#121318" : "#E9EBF2"
    readonly property color drop: dark ? "#1B1A27" : "#F0EDF9"
    readonly property color mask: dark ? "#88000000" : "#65313848"
}
