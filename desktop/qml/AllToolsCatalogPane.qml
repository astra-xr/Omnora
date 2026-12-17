pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import "visual" as Visual
import QtQuick.Layouts
import "ToolNavigation.js" as ToolNavigation
import "ToolSearch.js" as ToolSearch

FocusScope {
    id: pane
    property var visualUi: Window.window?.visualUi || null
    objectName: "allToolsCatalogPane"
    implicitWidth: 300
    implicitHeight: 420
    property var tools: []
    property var compatibleIds: null
    property var recommendedIds: []
    property bool hasInputs: false
    property string category: ""
    property var favoriteIds: []
    property var recentIds: []
    property string selectedToolId: ""
    signal toolChosen(var tool)
    signal favoriteToggled(var tool)

    property string filterMode: "all"
    property var browseFolds: ({})
    property var filteredFolds: ({})
    property string externalQuery: ""
    readonly property string query: catalogSearch.text.trim() || externalQuery.trim()
    readonly property bool filtered: filterMode !== "all" || query !== ""
    readonly property string inputFilterTitle: compatibleIds === null ? "推荐" : "适用"
    readonly property bool hasCompatibility: compatibleIds !== null
    property var priorityById: Object.create(null)
    readonly property var saved: new Set(favoriteIds || [])
    readonly property var used: new Set(recentIds || [])
    readonly property var catalog: buildCatalog()
    readonly property var groups: catalog.groups
    readonly property int resultCount: catalog.resultCount

    function focusSearch() {
        catalogSearch.forceActiveFocus(Qt.ShortcutFocusReason)
    }

    // A reorder, or an additional file of the same kind, can leave every
    // badge unchanged. Keep the live delegates, focus and scroll in that case.
    function updatePriorities() {
        const next = Object.create(null)
        for (const id of (compatibleIds || [])) next[id] = 1
        for (const id of (recommendedIds || [])) next[id] = 0
        const keys = Object.keys(next)
        if (!priorityById || keys.length !== Object.keys(priorityById).length ||
                keys.some(id => next[id] !== priorityById[id]))
            priorityById = next
    }

    onCompatibleIdsChanged: updatePriorities()
    onRecommendedIdsChanged: updatePriorities()
    Component.onCompleted: updatePriorities()

    function priority(tool) {
        if (!hasInputs || (tool.missing_engines || []).length)
            return 2
        return priorityById[tool.id] ?? 2
    }

    function buildCatalog() {
        const source = Array.from(tools || []).filter(tool => !!tool?.id)
        const available = filterMode === "favorite" ? source.filter(tool => saved.has(tool.id)) :
                          filterMode === "recent" ? source.filter(tool => used.has(tool.id)) :
                          filterMode === "inputs" ? source.filter(tool => priority(tool) < (hasCompatibility ? 2 : 1)) :
                          source
        const categoryFilter = category && !["全部工具", "收藏", "最近使用", "常用"].includes(category) && !query
        const filteredTools = categoryFilter ? available.filter(tool => ToolNavigation.toolSection(tool) === category) :
                              !query && category === "收藏" ? available.filter(tool => saved.has(tool.id)) :
                              !query && category === "最近使用" ? available.filter(tool => used.has(tool.id)) : available
        const entries = filteredTools.map(tool => ({
            id: tool.id, label: tool.label, description: tool.description, category: ToolNavigation.toolSection(tool), tool
        }))
        // Preserve relevance for text search. Without a query surface suitable
        // tools first, then the order users set or last used.
        // Do not subscribe the entire default catalog to every job progress
        // notification (recentIds) or star toggle when its order is unchanged.
        const order = filterMode === "recent" ? Array.from(recentIds || []) :
                      filterMode === "favorite" ? Array.from(favoriteIds || []) : []
        const indexById = new Map(order.map((id, index) => [id, index]))
        const ranked = query ? ToolSearch.rank(entries, query) : entries.slice().sort((a, b) =>
            priority(a.tool) - priority(b.tool) ||
            (indexById.get(a.id) ?? 0) - (indexById.get(b.id) ?? 0))
        const grouped = new Map()
        for (const entry of ranked) {
            if (!grouped.has(entry.category))
                grouped.set(entry.category, {title: entry.category, tools: []})
            grouped.get(entry.category).tools.push(entry.tool)
        }
        const groupedEntries = Array.from(grouped.values())
        if (!query && filterMode === "all" && category) {
            groupedEntries.sort((a, b) =>
                priority(a.tools[0]) - priority(b.tools[0]) ||
                Number(b.title === category) - Number(a.title === category))
        }
        return {groups: groupedEntries, first: ranked[0]?.tool ?? null, resultCount: ranked.length}
    }

    function isOpen(group) {
        const overrides = filtered ? filteredFolds : browseFolds
        if (overrides[group.title] !== undefined)
            return overrides[group.title]
        return filtered || group.title === groups[0]?.title || group.title === category
    }

    function toggleGroup(group) {
        if (filtered)
            filteredFolds = Object.assign({}, filteredFolds, {[group.title]: !isOpen(group)})
        else
            browseFolds = Object.assign({}, browseFolds, {[group.title]: !isOpen(group)})
    }

    function showFocused(item) {
        if (!pane.visible)
            return
        const viewport = catalogScroll.contentItem
        const top = item.mapToItem(catalogBody, 0, 0).y
        const bottom = top + item.height + 4
        if (top < viewport.contentY)
            viewport.contentY = Math.max(0, top - 4)
        else if (bottom > viewport.contentY + viewport.height)
            viewport.contentY = Math.min(Math.max(0, catalogBody.height - viewport.height),
                                         bottom - viewport.height)
    }

    function resetFilteredBrowse() {
        filteredFolds = ({})
        if (catalogScroll.contentItem)
            catalogScroll.contentItem.contentY = 0
    }

    onFilterModeChanged: resetFilteredBrowse()
    onQueryChanged: resetFilteredBrowse()
    onHasInputsChanged: if (!hasInputs && filterMode === "inputs") filterMode = "all"

    // Main's workspace rail is the only backing layer for both side panels.
    ColumnLayout {
        anchors.fill: parent
        spacing: 9
        RowLayout {
            Layout.topMargin: 14
            Layout.leftMargin: 13; Layout.rightMargin: 13
            Layout.fillWidth: true
            Label {
                Layout.fillWidth: true
                text: "工具目录"
                color: Theme.ink
                font.pixelSize: 17
                font.weight: Font.DemiBold
                elide: Text.ElideRight
            }
            Label {
                text: pane.resultCount + " 项"
                color: Theme.muted
                font.pixelSize: 12
            }
        }
        Frame {
            Layout.fillWidth: true
            Layout.leftMargin: 12; Layout.rightMargin: 12
            padding: 0
            background: Visual.ProductionSurface {
                visuals: pane.visualUi
                kind: "search"
                dark: Theme.dark
                radius: pane.visualUi?.effectsEnabled ? Theme.controlRadius : Theme.radius
                fillColor: Theme.surface
                borderColor: catalogSearch.activeFocus ? Theme.focusRim : Theme.border
                focused: catalogSearch.activeFocus
                hovered: catalogSearch.hovered
                interactive: true
            }
            RowLayout {
                anchors.fill: parent
                spacing: 0
                LineIcon {
                    Layout.leftMargin: 9
                    Layout.alignment: Qt.AlignVCenter
                    name: "search"
                }
                TextField {
                    id: catalogSearch
                    objectName: "allToolsSearch"
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    Layout.preferredHeight: 34
                    leftPadding: 7; rightPadding: 6
                    background: null
                    color: Theme.ink
                    placeholderTextColor: Theme.muted
                    placeholderText: "按名称或功能查找"
                    maximumLength: 128
                    selectByMouse: true
                    Accessible.name: "搜索工具目录"
                    onAccepted: if (pane.query !== "" && pane.catalog.first) pane.toolChosen(pane.catalog.first)
                    Keys.onEscapePressed: function(event) {
                        if (!text)
                            event.accepted = false
                        else
                            clear()
                    }
                }
                GlowButton {
                    Layout.rightMargin: 3
                    glyph: "close"
                    compact: true
                    quiet: true
                    visible: catalogSearch.text !== ""
                    Accessible.name: "清除工具搜索"
                    onClicked: { catalogSearch.clear(); pane.focusSearch() }
                }
            }
        }
        Item {
            Layout.fillWidth: true
            Layout.leftMargin: 12; Layout.rightMargin: 12
            implicitHeight: filters.implicitHeight + 6
            Visual.GlassSurface {
                id: filterGlass
                anchors.fill: filters
                anchors.margins: -3
                visible: filters.implicitHeight <= 34
                group: filters
            }
            Flow {
                id: filters
                x: 3; y: 3
                readonly property real buttonsWidth: {
                    let total = 0
                    for (let i = 0; i < filterButtons.count; ++i)
                        total += (filterButtons.itemAt(i)?.implicitWidth ?? 0) + (i ? spacing : 0)
                    return total
                }
                width: Math.min(buttonsWidth, Math.max(0, parent.width - 6))
                spacing: 4
                Repeater {
                    id: filterButtons
                    model: [
                        {id: "all", label: "全部"},
                        {id: "favorite", label: "收藏"},
                        {id: "recent", label: "最近"},
                        {id: "inputs", label: pane.inputFilterTitle}
                    ].filter(mode => mode.id !== "inputs" || pane.hasInputs)
                    delegate: GlowButton {
                        required property var modelData
                        objectName: "allToolsFilter-" + modelData.id
                        text: modelData.label
                        compact: true; quiet: true; grouped: filterGlass.visible
                        selected: pane.filterMode === modelData.id
                        Accessible.name: modelData.label + "工具"
                        onClicked: pane.filterMode = modelData.id
                    }
                }
            }
        }
        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.border }
        ScrollView {
            id: catalogScroll
            objectName: "allToolsCatalogScroll"
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            contentWidth: availableWidth
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
            Column {
                id: catalogBody
                width: catalogScroll.availableWidth
                spacing: 3
                topPadding: 2; bottomPadding: 10; leftPadding: 9; rightPadding: 9
                Label {
                    visible: pane.resultCount === 0
                    width: Math.max(0, parent.width - 18)
                    padding: 9
                    text: !pane.tools?.length ? "正在加载工具…" : pane.query ? "没有匹配的工具" :
                        pane.filterMode === "favorite" ? "还没有收藏。点工具旁的星标添加。" :
                        pane.filterMode === "recent" ? "暂无使用记录" :
                        pane.filterMode === "inputs" ? "当前输入没有" + pane.inputFilterTitle + "工具" : "暂无工具"
                    textFormat: Text.PlainText
                    wrapMode: Text.WordWrap
                    color: Theme.muted
                }
                Repeater {
                    model: pane.groups
                    delegate: Column {
                        id: section
                        spacing: 4
                        width: Math.max(0, catalogBody.width - catalogBody.leftPadding - catalogBody.rightPadding)
                        required property var modelData
                        readonly property bool expanded: pane.isOpen(modelData)
                        GlowButton {
                            objectName: "allToolsSection-" + section.modelData.title
                            width: section.width
                            text: section.modelData.title + " · " + section.modelData.tools.length
                            glyph: section.expanded ? "down" : "chevron"
                            glyphSize: 14
                            quiet: true; compact: true; centered: false
                            font.weight: Font.DemiBold
                            Accessible.name: (section.expanded ? "收起" : "展开") + text
                            onClicked: pane.toggleGroup(section.modelData)
                            onActiveFocusChanged: if (activeFocus) pane.showFocused(this)
                        }
                        Loader {
                            width: section.width
                            active: section.expanded
                            // An unloaded Loader can retain its last implicit size.
                            // Exclude it from the Column, including the extra row spacing.
                            visible: active && status === Loader.Ready
                            height: item ? item.implicitHeight : 0
                            sourceComponent: Column {
                                width: section.width
                                spacing: 4
                                Repeater {
                                    model: section.modelData.tools
                                    delegate: RowLayout {
                                        id: toolRow
                                        required property var modelData
                                        width: section.width
                                        spacing: 3
                                        readonly property bool isSaved: pane.saved.has(modelData.id)
                                        readonly property bool current: pane.selectedToolId === modelData.id
                                        readonly property string status: (modelData.missing_engines || []).length ? "需组件" :
                                                  pane.priority(modelData) === 0 ? "推荐" :
                                                  pane.priority(modelData) === 1 ? "适用" : ""
                                        GlowButton {
                                            Layout.fillWidth: true
                                            Layout.minimumWidth: 0
                                            Layout.preferredHeight: 34
                                            objectName: "allToolsRow-" + toolRow.modelData.id
                                            glyph: ToolNavigation.toolIcon(toolRow.modelData.id)
                                            glyphSize: 14
                                            text: toolRow.modelData.label
                                            selected: toolRow.current
                                            quiet: true; compact: true; centered: false
                                            leftPadding: 14
                                            Accessible.description: [toolRow.status, toolRow.modelData.description].filter(Boolean).join(" · ")
                                            ToolTip.text: Accessible.description || text
                                            ToolTip.visible: hovered
                                            onClicked: pane.toolChosen(toolRow.modelData)
                                            onActiveFocusChanged: if (activeFocus) pane.showFocused(this)
                                        }
                                        Label {
                                            text: toolRow.status
                                            color: toolRow.status === "需组件" ? Theme.warning : Theme.emphasis
                                            font.pixelSize: 11
                                            visible: !!text
                                        }
                                        GlowButton {
                                            objectName: "allToolsFavorite-" + toolRow.modelData.id
                                            glyph: "star"; glyphSize: 14
                                            quiet: true; compact: true
                                            selected: toolRow.isSaved
                                            Accessible.name: (toolRow.isSaved ? "取消收藏 " : "收藏 ") + toolRow.modelData.label
                                            ToolTip.text: Accessible.name
                                            ToolTip.visible: hovered
                                            onClicked: pane.favoriteToggled(toolRow.modelData)
                                            onActiveFocusChanged: if (activeFocus) pane.showFocused(this)
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
