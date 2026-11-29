import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

SurfaceDialog {
    id: pane
    title: "设置"
    anchors.centerIn: Overlay.overlay
    width: Math.min(650, parent.width - 32)
    height: Math.min(350, parent.height - 32)
    modal: true
    required property string themeMode
    required property bool bundledEngines
    signal themeSelected(string mode)
    signal openEngines()
    property string section: "appearance"

    contentItem: RowLayout {
        spacing: 16
        ColumnLayout {
            Layout.preferredWidth: 132
            Layout.alignment: Qt.AlignTop
            spacing: 4
            GlowButton {
                text: "外观"; glyph: "moon"; quiet: true; centered: false
                selected: pane.section === "appearance"; Layout.fillWidth: true
                onClicked: pane.section = "appearance"
            }
            GlowButton {
                text: "处理引擎"; glyph: "settings"; quiet: true; centered: false
                selected: pane.section === "engines"; Layout.fillWidth: true
                onClicked: pane.section = "engines"
            }
        }
        Rectangle { Layout.fillHeight: true; Layout.preferredWidth: 1; color: Theme.border }
        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.topMargin: 4
            spacing: 8
            Label {
                text: pane.section === "appearance" ? "界面主题" : "处理引擎"
                font.pixelSize: 17
                font.weight: Font.DemiBold
            }
            Label {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                color: Theme.secondary
                text: pane.section === "appearance" ? "选择万象的配色，或随 Windows 自动切换。"
                      : pane.bundledEngines ? "本安装使用随附的处理引擎。"
                      : "检测本机的 FFmpeg、Tesseract、LibreOffice 和 whisper.cpp。"
            }
            ComboBox {
                visible: pane.section === "appearance"
                Layout.preferredWidth: Math.min(200, parent.width)
                model: ["跟随系统", "瓷白 · 浅色", "曜石紫 · 深色"]
                currentIndex: ["system", "light", "dark"].indexOf(pane.themeMode)
                onActivated: pane.themeSelected(["system", "light", "dark"][currentIndex])
                Accessible.name: "界面主题"
            }
            GlowButton {
                visible: pane.section === "engines" && !pane.bundledEngines
                text: "打开引擎设置"
                glyph: "settings"
                onClicked: { pane.close(); pane.openEngines() }
            }
            Item { Layout.fillHeight: true }
        }
    }
    footer: RowLayout {
        Item { Layout.fillWidth: true }
        GlowButton { text: "完成"; Layout.margins: 8; onClicked: pane.close() }
    }
}
