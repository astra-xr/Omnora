pragma Singleton
import QtQuick

QtObject {
    property bool dark: true
    readonly property color canvas: dark ? "#111217" : "#F8F9FC"
    readonly property color sidebar: dark ? "#17181F" : "#EFF0F5"
    readonly property color surface: dark ? "#1B1C24" : "#FFFFFF"
    readonly property color hover: dark ? "#252630" : "#E9EAF1"
    readonly property color selection: dark ? "#292A37" : "#E5E1F8"
    readonly property color border: dark ? "#2C2E39" : "#DFE1E8"
    readonly property color brand: dark ? "#8274D9" : "#7063CF"
    readonly property color emphasis: dark ? "#A69BFF" : "#5747A9"
    readonly property color primary: dark ? "#6556B8" : "#6658BF"
    readonly property color ink: dark ? "#F4F4F5" : "#242630"
    readonly property color secondary: dark ? "#C1C2CA" : "#525563"
    readonly property color muted: dark ? "#9395A3" : "#676B79"
    readonly property color success: dark ? "#8ECBB4" : "#236A55"
    readonly property color warning: dark ? "#E8B18B" : "#8D4D24"
    readonly property color error: dark ? "#EE9D93" : "#A33930"
    readonly property color artboard: dark ? "#121318" : "#E9EBF2"
    readonly property color drop: dark ? "#1B1A27" : "#F0EDF9"
    readonly property color mask: dark ? "#88000000" : "#65313848"
}
