pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts

SurfaceDialog {
    id: pane
    objectName: "flowRules"
    title: "自动触发规则"
    anchors.centerIn: Overlay.overlay
    width: Math.min(890, parent.width - 36)
    height: Math.min(610, parent.height - 40)
    modal: true
    required property var controller
    helpProvider: controller
    helpId: "page.flowRules"
    required property var editor
    property var rules: []
    property string ruleId: ""
    property var workflow: null
    property bool writable: false
    property string notice: ""
    property var days: [1, 2, 3, 4, 5, 6, 7]
    readonly property var selectedRule: rules.find(item => item.id === ruleId) || null

    function activityStatus(event) {
        const reason = event.feedback?.reason || event.message || ""
        if (event.kind === "failed") return reason || qsTr("检查或提交失败；这条旧记录未保存原因。")
        if (event.kind === "stale") return "跳过：待处理文件已变化"
        if (event.state === "完成") return "任务成功"
        if (["失败", "部分成功", "已中断", "已取消"].includes(event.state))
            return event.state + "：" + (reason || qsTr("这条旧记录没有保存具体原因。"))
        if (event.state) return "任务" + event.state
        return "已提交；执行结果不可查"
    }

    function reload() {
        const data = controller.flowRule()
        // Preserve the list identity until the stored information changes.
        if (JSON.stringify(rules) !== JSON.stringify(data.rules)) rules = data.rules || []
        writable = data.writable
        if (data.message) notice = data.message
    }

    function choose(rule) {
        ruleId = rule ? rule.id : ""
        workflow = rule ? rule.workflow : editor.nodes.length ? editor.model() : null
        nameField.text = rule ? rule.name : ""
        source.text = rule ? rule.source : ""
        target.text = rule ? rule.output : editor.outputDirectory
        mode.currentIndex = rule && rule.mode === "interval" ? 1 : 0
        frequency.value = rule ? rule.minutes : 30
        settle.value = rule ? rule.settle : 10
        startField.text = clock(rule ? rule.start : 0)
        endField.text = clock(rule ? rule.end : 1440)
        enabledField.checked = rule ? rule.enabled : true
        days = rule ? Array.from(rule.days) : [1, 2, 3, 4, 5, 6, 7]
        notice = ""
    }

    function clock(minutes) {
        return String(Math.floor(minutes / 60)).padStart(2, "0") + ":" + String(minutes % 60).padStart(2, "0")
    }

    function parseTime(text) {
        return /^(?:[01]\d|2[0-3]):[0-5]\d$|^24:00$/.test(text)
            ? Number(text.slice(0, 2)) * 60 + Number(text.slice(3)) : -1
    }

    function act(operation) {
        const error = controller.flowRuleAction(ruleId, operation)
        if (!error && operation === "remove") choose(null)
        if (!error && operation === "disable") enabledField.checked = false
        if (!error && operation === "enable") enabledField.checked = true
        notice = error || ({run: "已请求执行，文件稳定后会进入任务中心", disable: "规则已暂停",
                            enable: "规则已启用", remove: "已移除规则"})[operation]
        reload()
    }

    function save() {
        const start = parseTime(startField.text), end = parseTime(endField.text)
        if (start < 0 || end <= start) {
            notice = "请用 HH:mm 填写同日时段，结束时间可以是 24:00"
            return
        }
        const known = new Set(rules.map(item => item.id))
        const error = controller.configureFlow({id: ruleId, name: nameField.text, source: source.text,
            output: target.text, mode: mode.currentIndex ? "interval" : "folder", minutes: frequency.value,
            settle: settle.value, days, start, end, enabled: enabledField.checked, workflow})
        reload()
        if (!error && !ruleId) choose(rules.find(item => !known.has(item.id)) || null)
        notice = error || "已保存规则"
    }

    onOpened: {
        reload()
        choose(rules.find(item => item.id === ruleId) || rules[0] || null)
        if (!writable) notice = "规则由另一个万象窗口管理"
    }
    Timer { interval: 2000; running: pane.visible; repeat: true; onTriggered: pane.reload() }
    FolderDialog {
        id: sourcePicker
        onAccepted: source.text = pane.controller.localPath(selectedFolder)
    }
    FolderDialog {
        id: outputPicker
        onAccepted: target.text = pane.controller.localPath(selectedFolder)
    }

    contentItem: RowLayout {
        spacing: 15
        ColumnLayout {
            Layout.preferredWidth: 195
            Layout.fillHeight: true
            GlowButton { text: "新建规则"; Layout.fillWidth: true; enabled: pane.writable; onClicked: pane.choose(null) }
            ListView {
                id: rulesList
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                spacing: 4
                model: pane.rules
                delegate: ItemDelegate {
                    required property var modelData
                    width: rulesList.width - 5
                    highlighted: pane.ruleId === modelData.id
                    text: (modelData.pausedUntil > 0 ? "定时暂停 · " : modelData.enabled ? "启用 · " : "暂停 · ") + modelData.name
                    onClicked: pane.choose(modelData)
                }
                ScrollBar.vertical: ScrollBar {}
            }
            GlowButton {
                text: "移除规则"; Layout.fillWidth: true
                enabled: pane.writable && !!pane.selectedRule
                onClicked: pane.act("remove")
            }
        }
        ScrollView {
            id: form
            objectName: "ruleForm"
            Layout.fillWidth: true
            Layout.fillHeight: true
            contentWidth: availableWidth
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
            ColumnLayout {
                width: form.availableWidth - 5
                spacing: 8
                TextField { id: nameField; objectName: "ruleName"; Layout.fillWidth: true; placeholderText: "规则名称"; maximumLength: 80 }
                RowLayout {
                    Layout.fillWidth: true
                    TextField { id: source; objectName: "ruleSource"; Layout.fillWidth: true; placeholderText: "监听的本地目录" }
                    GlowButton { text: "选择"; onClicked: sourcePicker.open() }
                }
                RowLayout {
                    Layout.fillWidth: true
                    TextField { id: target; Layout.fillWidth: true; placeholderText: "独立的输出目录" }
                    GlowButton { text: "选择"; onClicked: outputPicker.open() }
                }
                RowLayout {
                    ComboBox { id: mode; model: ["目录新增或更新", "按间隔批量检查"] }
                    SpinBox { id: frequency; visible: mode.currentIndex === 1; editable: true; from: 1; to: 1440; value: 30 }
                    Label { visible: mode.currentIndex === 1; text: "分钟" }
                }
                RowLayout {
                    Label { text: "稳定等待" }
                    SpinBox { id: settle; editable: true; from: 3; to: 600; value: 10 }
                    Label { text: "秒" }
                    CheckBox { id: enabledField; text: "启用"; checked: true }
                }
                RowLayout {
                    visible: !!pane.selectedRule
                    Label {
                        text: pane.selectedRule && pane.selectedRule.pausedUntil > 0
                              ? "暂停至 " + Qt.formatDateTime(new Date(pane.selectedRule.pausedUntil), "MM-dd hh:mm")
                              : "暂停自动触发"
                    }
                    SpinBox { id: snoozeMinutes; from: 1; to: 43200; value: 60; editable: true }
                    Label { text: "分钟" }
                    GlowButton {
                        text: "定时暂停"
                        enabled: pane.writable && !!pane.selectedRule && pane.selectedRule.enabled
                        onClicked: {
                            pane.notice = pane.controller.snoozeFlowRule(pane.ruleId, Date.now() + snoozeMinutes.value * 60000)
                                          || "期间不提交新任务；恢复后重新检查，已处理且未变的文件不会重跑。"
                            pane.reload()
                        }
                    }
                    GlowButton {
                        text: "提前恢复"
                        enabled: pane.writable && !!pane.selectedRule && pane.selectedRule.pausedUntil > 0
                        onClicked: {
                            pane.notice = pane.controller.snoozeFlowRule(pane.ruleId, 0) || "已请求恢复自动检查"
                            pane.reload()
                        }
                    }
                }
                CheckBox {
                    text: "关闭窗口后在系统托盘继续运行"
                    visible: trayAvailable
                    enabled: pane.writable
                    checked: pane.controller.keepInTray
                    onToggled: pane.controller.keepInTray = checked
                }
                Flow {
                    Layout.fillWidth: true
                    Repeater {
                        model: ["一","二","三","四","五","六","日"]
                        delegate: CheckBox {
                            required property int index
                            required property string modelData
                            text: modelData
                            checked: pane.days.includes(index + 1)
                            onToggled: pane.days = checked ? [...new Set(pane.days.concat(index + 1))] : pane.days.filter(day => day !== index + 1)
                        }
                    }
                }
                RowLayout {
                    Label { text: "时段" }
                    TextField { id: startField; Layout.preferredWidth: 85; placeholderText: "00:00"; maximumLength: 5 }
                    Label { text: "至" }
                    TextField { id: endField; Layout.preferredWidth: 85; placeholderText: "24:00"; maximumLength: 5 }
                }
                RowLayout {
                    Label { text: pane.workflow ? pane.workflow.nodes.length + " 个工作流节点" : "请选择工作流"; color: Theme.secondary }
                    GlowButton {
                        text: "使用画布上的流程"; enabled: pane.editor.nodes.length > 0
                        onClicked: pane.workflow = pane.editor.model()
                    }
                    GlowButton {
                        text: "载入画布"; enabled: !!pane.workflow
                        onClicked: { if (pane.editor.load(JSON.stringify(pane.workflow))) pane.close() }
                    }
                }
                Label {
                    visible: !!pane.selectedRule && (pane.selectedRule.queuedAt > 0 || !!pane.selectedRule.error)
                    text: !visible ? "" : pane.selectedRule.error || ("最近提交 " +
                          Qt.formatDateTime(new Date(pane.selectedRule.queuedAt), "MM-dd hh:mm") +
                          " · " + pane.selectedRule.queuedCount + " 个文件")
                    textFormat: Text.PlainText
                    wrapMode: Text.WrapAnywhere
                    Layout.fillWidth: true
                    color: Theme.secondary
                }
                Label {
                    visible: !!pane.selectedRule
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    text: !pane.selectedRule ? "" : pane.selectedRule.nextCheckAt > 0
                          ? "预计最早可检查：" + Qt.formatDateTime(new Date(pane.selectedRule.nextCheckAt), "MM-dd hh:mm")
                            + "（须保持万象运行，文件稳定且任务队列可用）"
                          : "没有计划中的自动检查"
                }
                Label {
                    visible: !!pane.selectedRule
                    Layout.fillWidth: true
                    text: "活动时间线 · 最近 20 条（时间为检查或提交时刻）"
                    font.bold: true
                }
                Label {
                    visible: !!pane.selectedRule && !(pane.selectedRule.activity || []).length
                    Layout.fillWidth: true
                    text: "暂无历史记录；旧版本未保存的记录无法补回。"
                }
                Repeater {
                    model: pane.selectedRule ? (pane.selectedRule.activity || []) : []
                    delegate: ColumnLayout {
                        id: tick
                        required property var modelData
                        readonly property string stamp: Qt.formatDateTime(new Date(modelData.at), "MM-dd hh:mm")
                        readonly property string qty: modelData.count ? " · " + modelData.count + " 个文件" : ""
                        Layout.fillWidth: true
                        Label {
                            visible: !tick.modelData.feedback?.reason
                            Layout.fillWidth: true
                            text: tick.stamp + " · " + pane.activityStatus(tick.modelData) + tick.qty
                            textFormat: Text.PlainText
                            wrapMode: Text.WrapAnywhere
                        }
                        Loader {
                            active: !!tick.modelData.feedback?.reason
                            visible: active
                            Layout.fillWidth: true
                            sourceComponent: ErrorFeedback {
                                controller: pane.controller
                                heading: tick.stamp + tick.qty
                                feedback: tick.modelData.feedback
                                identity: (tick.modelData.task || pane.ruleId) + ":" + tick.modelData.at
                            }
                        }
                    }
                }
                Label { visible: !!pane.notice; text: pane.notice; wrapMode: Text.Wrap; Layout.fillWidth: true }
            }
        }
    }
    footer: RowLayout {
        GlowButton {
            text: pane.selectedRule && pane.selectedRule.enabled ? "暂停" : "启用"
            enabled: pane.writable && !!pane.selectedRule
            Layout.margins: 6
            onClicked: pane.act(pane.selectedRule.enabled ? "disable" : "enable")
        }
        GlowButton { text: "运行已保存规则"; enabled: pane.writable && !!pane.selectedRule && !(pane.selectedRule.pausedUntil > 0); onClicked: pane.act("run") }
        Item { Layout.fillWidth: true }
        GlowButton { text: "关闭"; onClicked: pane.close() }
        GlowButton {
            text: "保存规则"; primary: true; Layout.margins: 6
            enabled: pane.writable && !!pane.workflow && !!nameField.text && !!source.text && !!target.text
            onClicked: pane.save()
        }
    }
}
