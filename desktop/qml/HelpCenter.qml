pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

SurfaceDialog {
    id: center
    objectName: "helpCenter"
    required property var controller
    // Only these explicitly wired Main routes may escape the Help Center.
    property var pageRoutes: []
    signal toolRequested(string id)
    signal pageRequested(string id)

    property alias query: field.text
    property string kind: ""
    property string group: ""
    property var allTopics: []
    property var rows: []
    property int selectedIndex: -1
    readonly property var selectedTopic: rows[selectedIndex] || null
    readonly property var kinds: ["", "tool", "page"]
    readonly property var groups: groupsForKind()
    readonly property bool actionable: !debounce.running && !!selectedTopic && (selectedTopic.kind === "tool" ?
        !!selectedTopic.action && selectedTopic.availability !== "unknown" :
        pageRoutes.includes(selectedTopic.id))
    property var pendingRoute: null
    property bool refreshing: false

    title: qsTr("帮助中心")
    parent: Overlay.overlay
    anchors.centerIn: parent
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape
    width: Math.min(1060, Math.max(0, (parent?.width || 0) - 28))
    height: Math.min(748, Math.max(0, (parent?.height || 0) - 28))
    spacing: 8

    function groupsForKind() {
        const categories = new Set()
        for (const topic of allTopics)
            if (topic.group && (!kind || topic.kind === kind)) categories.add(topic.group)
        return ["", ...categories]
    }

    function searchNow() {
        debounce.stop()
        if (refreshing || !visible) return
        const current = selectedTopic?.id || ""
        const found = controller.helpTopics(query.trim(), kind, group, 256)
        // Keep backend relevance within each group and order the categories by
        // their first ranked match. Each category gets one heading.
        const groups = new Map()
        for (const topic of found) {
            if (!groups.has(topic.group)) groups.set(topic.group, [])
            groups.get(topic.group).push(topic)
        }
        const ordered = []
        for (const bucket of groups.values())
            for (const topic of bucket) ordered.push(topic)
        rows = ordered
        const stillPresent = rows.findIndex(topic => topic.id === current)
        select(stillPresent >= 0 ? stillPresent : rows.length ? 0 : -1)
    }

    function select(index) {
        selectedIndex = index >= 0 && index < rows.length ? index : -1
        results.reveal(selectedIndex)
    }

    function move(delta) {
        if (rows.length) select(Math.max(0, Math.min(rows.length - 1, selectedIndex + delta)))
    }

    function show(initialQuery = "") {
        pendingRoute = null
        refreshing = true
        allTopics = controller.helpTopics("", "", "", 256)
        kind = ""
        group = ""
        query = String(initialQuery || "")
        rows = []
        selectedIndex = -1
        open()
        refreshing = false
        searchNow()
        field.forceActiveFocus()
    }

    function showArticle(id) {
        // Exact-ID backend lookup; this only opens guidance, never a tool.
        show(id)
    }

    function activateTopic() {
        if (!visible || !actionable) return false
        pendingRoute = {id: selectedTopic.id, kind: selectedTopic.kind}
        close()
        return true
    }

    onOpened: field.forceActiveFocus()
    onClosed: {
        const route = pendingRoute
        pendingRoute = null
        refreshing = true
        debounce.stop()
        rows = []
        selectedIndex = -1
        allTopics = []
        query = ""
        refreshing = false
        if (route?.kind === "tool") toolRequested(route.id)
        else if (route?.kind === "page") pageRequested(route.id)
    }

    onKindChanged: {
        if (!refreshing && visible) {
            if (!groups.includes(group)) group = ""
            debounce.restart()
        }
    }
    onGroupChanged: if (!refreshing && visible) debounce.restart()
    Timer { id: debounce; interval: 90; onTriggered: center.searchNow() }
    Connections {
        target: center.controller
        ignoreUnknownSignals: true
        function onToolsChanged() {
            if (!center.visible || center.refreshing) return
            center.allTopics = center.controller.helpTopics("", "", "", 256)
            if (!center.groups.includes(center.group)) center.group = ""
            center.searchNow()
        }
    }
    Shortcut {
        sequence: "Ctrl+F"
        enabled: center.visible
        onActivated: { field.forceActiveFocus(); field.selectAll() }
    }
    contentItem: ColumnLayout {
        spacing: 7
        Label {
            Layout.fillWidth: true
            text: qsTr("离线查阅工具与工作台说明，不会更改文件或提交任务。")
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            color: Theme.secondary
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 5
            TextField {
                id: field
                objectName: "helpCenterQuery"
                Layout.fillWidth: true
                Layout.minimumWidth: 110
                Layout.preferredHeight: 34
                leftPadding: 10
                rightPadding: 10
                maximumLength: 120
                color: Theme.ink
                placeholderTextColor: Theme.muted
                selectionColor: Theme.primary
                selectedTextColor: "white"
                placeholderText: qsTr("搜索标题、步骤、参数或工具 ID")
                Accessible.name: qsTr("搜索使用说明")
                selectByMouse: true
                background: Rectangle {
                    color: Theme.canvas
                    border.color: field.activeFocus ? Theme.focusRim : Theme.border
                    radius: Theme.radius
                }
                onTextChanged: if (center.visible && !center.refreshing) debounce.restart()
                Keys.onDownPressed: { if (debounce.running) center.searchNow(); center.move(1) }
                Keys.onUpPressed: { if (debounce.running) center.searchNow(); center.move(-1) }
                onAccepted: {
                    if (debounce.running) center.searchNow()
                    article.focusContent()
                }
            }
            GlowButton {
                objectName: "helpCenterClear"
                visible: !!field.text
                glyph: "close"
                compact: true
                quiet: true
                Accessible.name: qsTr("清空搜索")
                onClicked: { field.clear(); field.forceActiveFocus(); center.searchNow() }
            }
            ViewerChoice {
                objectName: "helpCenterScope"
                Layout.preferredWidth: 106
                model: [qsTr("全部说明"), qsTr("工具说明"), qsTr("页面指南")]
                currentIndex: center.kinds.indexOf(center.kind)
                Accessible.name: qsTr("说明类型")
                onActivated: index => {
                    center.kind = center.kinds[index]
                    center.group = ""
                    center.searchNow()
                }
            }
            ViewerChoice {
                objectName: "helpCenterGroup"
                Layout.preferredWidth: center.width < 770 ? 104 : 132
                model: center.groups.map(name => name || qsTr("全部分类"))
                currentIndex: Math.max(0, center.groups.indexOf(center.group))
                Accessible.name: qsTr("查看分类")
                enabled: center.groups.length > 1
                onActivated: index => { center.group = center.groups[index]; center.searchNow() }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 7
            HelpCenterResults {
                id: results
                Layout.preferredWidth: center.width < 760 ? 176 : 232
                Layout.fillHeight: true
                rows: center.rows
                selected: center.selectedIndex
                onChosen: index => center.select(index)
                onReadRequested: article.focusContent()
            }
            HelpCenterArticle {
                id: article
                Layout.fillWidth: true
                Layout.fillHeight: true
                provider: center.controller
                topic: center.selectedTopic
            }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 5
            Label {
                objectName: "helpCenterResultCount"
                Layout.fillWidth: true
                text: qsTr("%1 条说明").arg(center.rows.length)
                color: Theme.muted
                elide: Text.ElideRight
            }
            GlowButton {
                objectName: "helpCenterPrevious"
                text: qsTr("上一条")
                compact: true
                quiet: true
                enabled: center.selectedIndex > 0
                onClicked: center.move(-1)
            }
            GlowButton {
                objectName: "helpCenterNext"
                text: qsTr("下一条")
                compact: true
                quiet: true
                enabled: center.selectedIndex >= 0 && center.selectedIndex + 1 < center.rows.length
                onClicked: center.move(1)
            }
            GlowButton {
                objectName: "helpCenterOpenTarget"
                visible: center.actionable
                text: center.selectedTopic?.kind === "page" ? qsTr("打开页面") : qsTr("打开此工具")
                compact: true
                primary: true
                Accessible.description: qsTr("只打开入口，不执行任务")
                onClicked: center.activateTopic()
            }
            GlowButton {
                objectName: "helpCenterClose"
                text: qsTr("关闭")
                compact: true
                onClicked: center.close()
            }
        }
    }
}
