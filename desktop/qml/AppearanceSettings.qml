pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs
import "visual" as Visual

Item {
    id: pane
    objectName: "appearanceSettings"
    required property var controller
    required property string themeMode
    required property string motionMode
    required property bool hoverLight
    required property string preferredOutput
    required property bool canUseTray
    property var updateService: null
    property string section: "general"
    property var engineResults: ({})
    property string engineMessage: ""
    property bool waitingForEngines: false
    readonly property var categories: [
        {id: "general", name: "常规"},
        {id: "appearance", name: "外观与主题"},
        {id: "output", name: "文件与输出"},
        {id: "resources", name: "性能与资源"},
        {id: "engines", name: "处理引擎"},
        {id: "privacy", name: "隐私与安全"},
        {id: "shortcuts", name: "快捷键"},
        {id: "updates", name: "版本更新"},
        {id: "about", name: "关于万象"}
    ]
    signal themeSelected(string mode)
    signal motionSelected(string mode)
    signal hoverSelected(bool enabled)
    signal outputSelected(string directory)
    signal openEngines()
    signal managePlugins()
    signal reviewDiagnostics()
    signal clearHistory()
    signal openHelpCenter()

    readonly property var visuals: Window.window?.visualUi ?? null
    FileDialog {
        id: wallpaperPicker
        title: "选择万象窗口壁纸"
        nameFilters: ["图片 (*.jpg *.jpeg *.png)"]
        onAccepted: pane.visuals.chooseWallpaper(selectedFile)
    }
    FolderDialog {
        id: outputFolder
        title: "选择默认输出目录"
        onAccepted: pane.outputSelected(pane.controller.localPath(selectedFolder))
    }

    Connections {
        target: pane.controller
        function onEnginesChecked(results, message) {
            if (!pane.waitingForEngines)
                return
            pane.waitingForEngines = false
            pane.engineResults = results
            pane.engineMessage = message
        }
    }

    RowLayout {
        anchors.fill: parent
        anchors.margins: Theme.gutter
        spacing: 18

        ColumnLayout {
            Layout.fillHeight: true
            Layout.preferredWidth: 127
            spacing: 7
            Label { text: "设置"; font.pixelSize: 25; font.weight: Font.DemiBold }
            Flickable {
                id: sections
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                contentHeight: sectionButtons.height + 6
                boundsBehavior: Flickable.StopAtBounds
                Visual.GlassSurface {
                    objectName: "settingsGlass"
                    anchors.fill: sectionButtons
                    anchors.margins: -3
                    group: sectionButtons
                }
                Column {
                    id: sectionButtons
                    x: 3; y: 3
                    width: sections.width - 8
                    spacing: 3
                    Repeater {
                        model: pane.categories
                        delegate: GlowButton {
                            required property var modelData
                            width: sectionButtons.width
                            grouped: true; compact: true; centered: false
                            leftPadding: 12
                            text: modelData.name
                            selected: pane.section === modelData.id
                            onClicked: pane.section = modelData.id
                        }
                    }
                }
                ScrollBar.vertical: ScrollBar {}
            }
        }
        Rectangle { Layout.fillHeight: true; Layout.preferredWidth: 1; color: Theme.border }
        ScrollView {
            id: options
            Layout.fillHeight: true
            Layout.fillWidth: true
            contentWidth: availableWidth
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
            clip: true

            ColumnLayout {
                width: Math.min(650, options.availableWidth - 4)
                spacing: 12
                Label {
                    text: pane.categories.find(item => item.id === pane.section)?.name || ""
                    font.pixelSize: 20; font.weight: Font.DemiBold
                }
                ToolHelp {
                    Layout.fillWidth: true
                    visible: pane.section !== "updates"
                    provider: pane.controller
                    guideId: "page.settings"
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    visible: pane.section === "general"
                    CheckBox {
                        text: "关闭窗口后在系统托盘继续运行"
                        checked: pane.controller.keepInTray
                        enabled: pane.canUseTray
                        onToggled: pane.controller.keepInTray = checked
                    }
                    SettingText { text: pane.canUseTray ? "已启用的自动触发规则可在托盘中继续运行。" : "当前会话没有可用的系统托盘。" }
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    visible: pane.section === "appearance"
                    spacing: 10
                    Label { text: "界面主题" }
                    ComboBox {
                        model: ["跟随系统", "浅色", "深色"]
                        currentIndex: ["system", "light", "dark"].indexOf(pane.themeMode)
                        Accessible.name: "界面主题"
                        onActivated: pane.themeSelected(["system", "light", "dark"][currentIndex])
                    }
                    CheckBox { text: "显示鼠标悬停光感"; checked: pane.hoverLight; onToggled: pane.hoverSelected(checked) }
                    Label { text: "窗口壁纸"; font.weight: Font.DemiBold; topPadding: 10 }
                    RowLayout {
                        GlowButton {
                            objectName: "chooseWindowWallpaper"
                            text: "选择壁纸"; glyph: "image"; primary: true
                            enabled: !!pane.visuals
                            onClicked: wallpaperPicker.open()
                        }
                        GlowButton {
                            text: "恢复默认"
                            enabled: !!pane.visuals?.wallpaperSource || !!pane.visuals?.wallpaperError
                            onClicked: {
                                pane.visuals.chooseWallpaper("")
                                pane.visuals.wallpaperStrength = 32
                            }
                        }
                    }
                    SettingText {
                        text: pane.visuals?.wallpaperNotice || (pane.visuals?.wallpaperSource
                              ? "已使用 " + pane.controller.localPath(pane.visuals.wallpaperSource).split(/[\\\\/]/).pop()
                              : "支持本地 PNG、JPEG。只更改万象窗口背景，不影响系统桌面。")
                        color: pane.visuals?.wallpaperNotice ? Theme.error : Theme.secondary
                        wrapMode: Text.WrapAnywhere
                        textFormat: Text.PlainText
                    }
                    RowLayout {
                        visible: !!pane.visuals?.wallpaperActive
                        Layout.fillWidth: true
                        Label { text: "壁纸浓度" }
                        Slider {
                            id: strength
                            objectName: "windowWallpaperStrength"
                            Accessible.name: "壁纸浓度"
                            Layout.fillWidth: true
                            Layout.maximumWidth: 260
                            from: 10; to: 45; stepSize: 1
                            value: pane.visuals?.wallpaperStrength ?? 32
                            live: false
                            onPressedChanged: if (!pressed) pane.visuals.wallpaperStrength = Math.round(valueAt(position))
                            onMoved: if (!pressed) pane.visuals.wallpaperStrength = Math.round(valueAt(position))
                        }
                        Label { text: Math.round(strength.valueAt(strength.position)) + "%" }
                    }
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    visible: pane.section === "output"
                    spacing: 10
                    SettingText { text: "新任务默认使用此目录，每次处理仍可单独更改。" }
                    SettingText {
                        text: pane.preferredOutput || pane.controller.outputDefault
                        color: Theme.ink; wrapMode: Text.WrapAnywhere
                    }
                    Flow {
                        Layout.fillWidth: true; spacing: 6
                        GlowButton { text: "更改默认输出目录"; glyph: "folder"; onClicked: outputFolder.open() }
                        GlowButton { text: "恢复默认"; quiet: true; enabled: !!pane.preferredOutput; onClicked: pane.outputSelected("") }
                    }
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    visible: pane.section === "resources"
                    spacing: 10
                    Label { text: "界面动效" }
                    ComboBox {
                        model: ["跟随 Windows", "减少动效", "标准动效"]
                        currentIndex: ["system", "reduce", "standard"].indexOf(pane.motionMode)
                        Accessible.name: "界面动效"
                        onActivated: pane.motionSelected(["system", "reduce", "standard"][currentIndex])
                    }
                    SettingText { text: "万象根据处理操作调度任务。可在历史记录中暂停等待中的任务或取消运行中的任务。" }
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    visible: pane.section === "engines"
                    spacing: 10
                    SettingText { text: pane.controller.hasBundledEngines ? "当前安装使用随附的处理引擎。" : "可检测自动发现的本地引擎，也可管理引擎路径。" }
                    Flow {
                        Layout.fillWidth: true; spacing: 6
                        GlowButton {
                            objectName: "engineSettingsButton"
                            visible: !pane.controller.hasBundledEngines
                            text: "管理引擎路径"; glyph: "settings"; onClicked: pane.openEngines()
                        }
                        GlowButton {
                            objectName: "bundledEngineSelfTest"
                            text: "离线自检内置引擎"
                            enabled: !pane.controller.inspecting && !pane.waitingForEngines
                            onClicked: {
                                pane.waitingForEngines = true
                                pane.engineResults = ({})
                                pane.engineMessage = ""
                                pane.controller.checkBundledEngines()
                            }
                        }
                        GlowButton {
                            text: pane.waitingForEngines ? "正在检测…" : "检测处理引擎"
                            enabled: !pane.controller.inspecting && !pane.waitingForEngines
                            onClicked: {
                                pane.waitingForEngines = true
                                pane.engineResults = ({})
                                pane.engineMessage = ""
                                pane.controller.checkEngines(pane.controller.enginePaths(), false)
                            }
                        }
                    }
                    SettingText { visible: !!text; text: pane.engineMessage }
                    Repeater {
                        model: pane.controller.engineOptions.filter(engine => !!pane.engineResults[engine.id])
                        delegate: SettingText {
                            required property var modelData
                            readonly property var result: pane.engineResults[modelData.id]
                            text: modelData.name + " · " + (result?.bundled
                                ? ({"missing": "未安装", "available": "仅可启动", "exercised": "已通过样本", "failed": "试跑失败"}[result.status]
                                    + (result.version ? " · " + result.version : "") + "\n" + result.message)
                                : (result?.ok ? "可用" : result?.message || result?.error || "未通过"))
                        }
                    }
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    visible: pane.section === "privacy"
                    spacing: 10
                    Label {
                        objectName: "localSecurityCenter"
                        text: "安全管理中心  ·  " + Qt.application.version
                        font.weight: Font.DemiBold
                    }
                    SettingText {
                        text: pane.controller.hasBundledEngines
                            ? "检测到随包引擎。文件解析仅部分隔离，具体任务仍需核对引擎自检结果。"
                            : "未检测到完整随包引擎。外置引擎的隔离状态未验证。"
                    }
                    SettingText {
                        text: "拾光检索会话  ·  " + (pane.controller.networkMedia?.live ? "运行中" : "未运行")
                            + "    本地插件  ·  " + (pane.controller.nativePluginsAvailable() ? "可用，授权见插件管理" : "不可用")
                    }
                    SettingText {
                        text: "更新核验  ·  " + (pane.updateService?.message || "本次会话尚无核验结果")
                        textFormat: Text.PlainText
                    }
                    SettingText {
                        text: "本机程序签名和依赖漏洞库未在此页核验。摘要校验不能确认发布者身份。"
                    }
                    Flow {
                        Layout.fillWidth: true; spacing: 6
                        GlowButton {
                            text: "离线引擎自检"
                            enabled: !pane.controller.inspecting && !pane.waitingForEngines
                            onClicked: {
                                pane.section = "engines"
                                pane.waitingForEngines = true
                                pane.engineResults = ({})
                                pane.engineMessage = ""
                                pane.controller.checkBundledEngines()
                            }
                        }
                        GlowButton { text: "更新详情"; onClicked: pane.section = "updates" }
                        GlowButton { text: "预览并导出脱敏诊断"; onClicked: pane.reviewDiagnostics() }
                    }
                    SettingText { text: "处理与任务记录均保存在本机。清除历史会保留原件与已导出的文件。" }
                    Flow {
                        Layout.fillWidth: true; spacing: 6
                        GlowButton { text: "清除任务历史"; enabled: !pane.controller.busy && pane.controller.jobs.length > 0; onClicked: pane.clearHistory() }
                        GlowButton { text: "本地插件"; glyph: "grid"; onClicked: pane.managePlugins() }
                    }
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    visible: pane.section === "shortcuts"
                    spacing: 8
                    SettingText { text: "Ctrl + K　打开命令面板" }
                    SettingText { text: "F1　打开离线帮助；工具页直接查当前工具" }
                    SettingText { text: "↑ / ↓　选择命令" }
                    SettingText { text: "Enter　打开选中的工具或工作台" }
                    SettingText { text: "Esc　关闭命令面板" }
                }
                UpdateSettings {
                    Layout.fillWidth: true
                    visible: pane.section === "updates"
                    updater: pane.updateService
                    helpProvider: pane.controller
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    visible: pane.section === "about"
                    spacing: 10
                    Label {
                        objectName: "aboutVersion"
                        text: "万象 · Omnora " + Qt.application.version
                        font.weight: Font.DemiBold
                    }
                    SettingText { text: "开源、本地运行的 Windows 文件处理工作台。" }
                    Flow {
                        Layout.fillWidth: true; spacing: 6
                        GlowButton { text: "离线帮助中心"; glyph: "help"; onClicked: pane.openHelpCenter() }
                        GlowButton { text: "复制版本号"; quiet: true; onClicked: pane.controller.copyText(Qt.application.version) }
                    }
                }
            }
        }
    }

    component SettingText: Label {
        Layout.fillWidth: true
        textFormat: Text.PlainText
        wrapMode: Text.WordWrap
        color: Theme.secondary
    }
}
