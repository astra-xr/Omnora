pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "CsvColumnChoices.js" as Columns

SurfaceDialog {
    id: guide
    objectName: "csvColumnGuide"
    required property var service
    property string currentRevision: ""
    signal confirmed(string value, string revision)

    property var session: null
    property var source: null
    property var operation: null
    property var pending: null
    property real serial: 0
    property var selected: []
    property bool malformed: false
    property bool stale: false
    property string readNotice: ""
    readonly property var headers: source?.names || []
    readonly property var rows: Columns.sourceRows(headers)
    readonly property var filteredRows: filter.text ? rows.filter(row => row.name.includes(filter.text)) : rows
    readonly property var headerSet: new Set(headers)
    readonly property var checkedSet: new Set(selected)
    readonly property bool missingSelection: !!source && selected.some(name => !headerSet.has(name))
    readonly property bool loading: operation?.purpose === "load"
    readonly property bool verifying: operation?.purpose === "verify"
    readonly property bool current: !!session && !stale && currentRevision === session.revision
    readonly property bool editable: visible && current && !!source && !operation && !pending
    readonly property var chosenValue: session ? Columns.valueFor(selected, session.spec) : null
    readonly property bool canConfirm: editable && !malformed && !missingSelection && chosenValue !== null
    readonly property bool multiple: session?.spec.mode === "array"
    readonly property bool sideBySide: availableWidth >= 510
    readonly property string activeNotice: readNotice || (stale ?
        qsTr("文件、工具或参数已变化。请关闭后重新选择；还没有写入参数。") : malformed ? qsTr("当前参数格式有误，请先清空并重选。") :
        missingSelection ? qsTr("有已填写的列不在当前表头中。请移除不存在的列，或清空后重新选择。") :
        editable && chosenValue === null && !selected.length && (session?.spec.min ?? 0) > 0 ? qsTr("请先选至少一列。") :
        editable && chosenValue === null ? qsTr("选择数量或参数长度不符合要求。请调整所选列。") : "")

    title: session?.spec.title ? qsTr("选择表头 · %1").arg(session.spec.title) : qsTr("从 CSV / TSV 选择表头")
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(754, Math.max(0, (parent?.width || 0) - 32))
    height: Math.min(550, Math.max(0, (parent?.height || 0) - 32))
    padding: 13
    spacing: 7
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape

    function nextSerial() {
        serial = serial >= 4294967295 ? 1 : serial + 1
        return serial
    }

    function show(path, encoding, delimiter, currentValue, specification, revision) {
        const checked = Columns.spec(specification)
        if (visible || session || !checked || !revision || revision !== currentRevision ||
                typeof path !== "string" || !path || path.length > 32767 || service?.busy ||
                typeof service?.previewCsv !== "function" || typeof service?.cancel !== "function")
            return false
        const chosen = Columns.existing(currentValue, checked)
        session = {path, encoding, delimiter, revision, spec: checked}
        source = null
        readNotice = ""
        selected = chosen ?? []
        malformed = chosen === null
        stale = false
        pending = null
        filter.text = ""
        open()
        requestPreview("load", "", "")
        return true
    }

    function stopOwnRequest() {
        if (!operation) return
        operation = null // Ignore any synchronous/error reply from cancellation.
        service.cancel()
    }

    function requestPreview(purpose, expected, value) {
        if (!visible || !current || operation || pending || service.busy) return false
        operation = {purpose, id: nextSerial(), expected, value}
        readNotice = ""
        service.previewCsv(session.path, session.encoding, session.delimiter, operation.id, expected)
        return true
    }

    function chooseColumn(sourceIndex) {
        if (!editable || malformed || !Number.isSafeInteger(sourceIndex) || sourceIndex < 0 || sourceIndex >= rows.length)
            return false
        const name = rows[sourceIndex].name
        const existing = selected.indexOf(name)
        if (existing >= 0)
            return multiple ? removeSelected(existing) : true
        if (multiple && selected.length >= session.spec.max) return false
        selected = multiple ? selected.concat(name) : [name]
        chosenList.currentIndex = selected.length - 1
        chosenList.positionViewAtIndex(chosenList.currentIndex, ListView.Contain)
        return true
    }

    function removeSelected(index) {
        if (!editable || malformed || !Number.isSafeInteger(index) || index < 0 || index >= selected.length)
            return false
        selected = selected.filter((_, slot) => slot !== index)
        chosenList.currentIndex = Math.min(index, selected.length - 1)
        return true
    }

    function moveSelected(index, delta) {
        const next = index + delta
        if (!editable || !multiple || malformed || !Number.isSafeInteger(index) ||
                (delta !== -1 && delta !== 1) || index < 0 || index >= selected.length ||
                next < 0 || next >= selected.length)
            return false
        const changed = selected.slice()
        const before = changed[index]
        changed[index] = changed[next]
        changed[next] = before
        selected = changed
        chosenList.currentIndex = next
        chosenList.positionViewAtIndex(next, ListView.Contain)
        return true
    }

    function clearSelection() {
        if (!editable || (!selected.length && !malformed)) return false
        selected = []
        malformed = false
        chosenList.currentIndex = -1
        filter.forceActiveFocus()
        return true
    }

    function confirmChoice() {
        if (!canConfirm) return false
        return requestPreview("verify", source.revision, chosenValue)
    }

    onCurrentRevisionChanged: {
        if (!session || session.revision === currentRevision) return
        stale = true // Returning to the old value does not revive an obsolete dialog.
        readNotice = ""
        pending = null
        stopOwnRequest()
    }
    onOpened: if (!source) cancelButton.forceActiveFocus()
    onClosed: {
        const accepted = current ? pending : null
        stopOwnRequest()
        pending = null
        session = null
        source = null
        selected = []
        malformed = false
        stale = false
        readNotice = ""
        filter.text = ""
        if (accepted) confirmed(accepted.value, accepted.revision)
    }

    Connections {
        target: guide.service
        ignoreUnknownSignals: true
        function onReady(kind, requestId, result, error) {
            const op = guide.operation
            if (kind !== "csv" || !op || op.id !== requestId || !guide.visible || !guide.current) return
            guide.operation = null
            const reply = error ? null : Columns.unpack(result)
            if (op.purpose === "verify") {
                if (!reply || reply.revision !== op.expected || !Columns.sameNames(reply.names, guide.headers) ||
                        reply.encoding !== guide.source.encoding || reply.delimiter !== guide.source.delimiter ||
                        guide.chosenValue !== op.value || guide.malformed || guide.missingSelection) {
                    guide.readNotice = String(error ?? "").includes("变化") ?
                        qsTr("文件或表头已变化。请关闭后重读；未修改参数。") :
                        qsTr("表头没有通过复核。请关闭后重读；未修改参数。")
                    guide.stale = true
                    return
                }
                guide.pending = {value: op.value, revision: guide.session.revision}
                guide.close()
                return
            }
            if (!reply) {
                // Service errors are not displayed verbatim: they can include implementation details.
                const message = String(error ?? "")
                guide.readNotice = message.includes("编码") ? qsTr("无法按当前编码读取表头。请关闭后检查编码。") :
                    message.includes("重复") ? qsTr("表头有重名，不能准确选列。请先在源表区分列名。") :
                    message.includes("超时") ? qsTr("读取表头超时，可以重试。") :
                    qsTr("无法读取表头。请核对 CSV / TSV 文件、编码和分隔符。")
                return
            }
            guide.source = reply
            chosenList.currentIndex = guide.selected.length ? 0 : -1
            filter.forceActiveFocus()
        }
    }

    contentItem: ColumnLayout {
        spacing: 7
        Label {
            Layout.fillWidth: true
            text: qsTr("只解析表头，确认后仅填写当前参数。␠ 表示空格，填入时保留原样。")
            textFormat: Text.PlainText
            color: Theme.secondary
            wrapMode: Text.Wrap
        }
        Label {
            objectName: "csvColumnStatus"
            Layout.fillWidth: true
            visible: !!text
            text: guide.verifying ? qsTr("正在复核文件和表头…") :
                guide.loading ? qsTr("正在读取表头…") : guide.activeNotice
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            color: guide.activeNotice ? Theme.warning : Theme.secondary
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 6
            TextField {
                id: filter
                objectName: "csvColumnSearch"
                Layout.fillWidth: true
                enabled: guide.editable
                maximumLength: 256
                placeholderText: qsTr("筛选表头，不改变已选列")
                Accessible.name: qsTr("筛选表头")
                onAccepted: availableList.forceActiveFocus()
                Keys.onDownPressed: if (availableList.count) availableList.forceActiveFocus()
            }
            GlowButton {
                objectName: "csvColumnReload"
                visible: !guide.source && !guide.loading && guide.current && !!guide.readNotice
                enabled: !guide.service.busy
                text: qsTr("重读")
                compact: true
                onClicked: guide.requestPreview("load", "", "")
            }
            Label {
                Layout.maximumWidth: Math.floor(guide.availableWidth * 0.39)
                visible: !!guide.source?.delimiter && !!guide.source?.encoding
                text: (guide.source?.encoding || "") + " · " + (guide.source?.delimiter || "")
                textFormat: Text.PlainText
                elide: Text.ElideRight
                color: Theme.muted
            }
        }
        GridLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            columns: guide.sideBySide ? 2 : 1
            rowSpacing: 7
            columnSpacing: 9
            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.preferredWidth: 1
                spacing: 4
                Label {
                    Layout.fillWidth: true
                    text: qsTr("原表头 · %1 / %2").arg(guide.filteredRows.length).arg(guide.headers.length)
                    textFormat: Text.PlainText
                    color: Theme.ink
                    font.weight: Font.DemiBold
                }
                ListTray {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    ListView {
                        id: availableList
                        objectName: "csvColumnChoices"
                        anchors.fill: parent
                        anchors.margins: 4
                        clip: true
                        reuseItems: true
                        activeFocusOnTab: true
                        enabled: guide.editable && !guide.malformed
                        model: guide.filteredRows
                        currentIndex: count ? 0 : -1
                        Accessible.name: qsTr("源表中的列")
                        ScrollBar.vertical: ScrollBar {}
                        Keys.onSpacePressed: if (currentItem) currentItem.toggleColumn()
                        Keys.onReturnPressed: if (currentItem) currentItem.toggleColumn()
                        delegate: ColumnRow {
                            id: choice
                            required property var modelData
                            objectName: "csvColumnChoice"
                            width: Math.max(0, availableList.width - 8)
                            text: (modelData.index + 1) + ". " + modelData.label
                            picked: guide.checkedSet.has(modelData.name)
                            emphasized: ListView.isCurrentItem && availableList.activeFocus
                            Accessible.description: picked ? qsTr("已选列") : qsTr("未选列")
                            function toggleColumn() { guide.chooseColumn(modelData.index) }
                            onClicked: toggleColumn()
                        }
                    }
                    Label {
                        anchors.centerIn: parent
                        visible: !!guide.source && !guide.filteredRows.length
                        text: qsTr("没有符合筛选的表头")
                        textFormat: Text.PlainText
                        color: Theme.muted
                    }
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.preferredWidth: 1
                spacing: 4
                Label {
                    Layout.fillWidth: true
                    text: guide.multiple ? qsTr("已选顺序 · %1 列").arg(guide.selected.length) :
                                           qsTr("已选 · %1 列").arg(guide.selected.length)
                    textFormat: Text.PlainText
                    color: Theme.ink
                    font.weight: Font.DemiBold
                }
                ListTray {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    ListView {
                        id: chosenList
                        objectName: "csvColumnSelected"
                        anchors.fill: parent
                        anchors.margins: 4
                        model: guide.selected
                        clip: true
                        reuseItems: true
                        activeFocusOnTab: true
                        enabled: guide.editable && !guide.malformed
                        Accessible.name: qsTr("将填写的列及顺序")
                        ScrollBar.vertical: ScrollBar {}
                        Keys.onDeletePressed: guide.removeSelected(currentIndex)
                        delegate: ColumnRow {
                            id: chosenRow
                            objectName: "csvColumnSelectedRow"
                            required property string modelData
                            required property int index
                            width: Math.max(0, chosenList.width - 8)
                            readonly property bool missing: !guide.headerSet.has(modelData)
                            text: (index + 1) + ". " + Columns.label(modelData) +
                                  (missing ? qsTr("（列不存在）") : "")
                            picked: ListView.isCurrentItem
                            emphasized: picked && chosenList.activeFocus
                            onClicked: {
                                chosenList.currentIndex = index
                                chosenList.forceActiveFocus()
                            }
                        }
                    }
                    Label {
                        anchors.centerIn: parent
                        visible: !guide.selected.length
                        text: qsTr("尚未选择列")
                        textFormat: Text.PlainText
                        color: Theme.muted
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 3
                    GlowButton {
                        visible: guide.multiple
                        objectName: "csvColumnUp"
                        compact: true; quiet: true
                        text: qsTr("上移")
                        enabled: guide.editable && chosenList.currentIndex > 0 && !guide.malformed
                        onClicked: guide.moveSelected(chosenList.currentIndex, -1)
                    }
                    GlowButton {
                        visible: guide.multiple
                        objectName: "csvColumnDown"
                        compact: true; quiet: true
                        text: qsTr("下移")
                        enabled: guide.editable && chosenList.currentIndex >= 0 &&
                            chosenList.currentIndex + 1 < guide.selected.length && !guide.malformed
                        onClicked: guide.moveSelected(chosenList.currentIndex, 1)
                    }
                    GlowButton {
                        objectName: "csvColumnRemove"
                        compact: true; quiet: true
                        text: qsTr("移除")
                        enabled: guide.editable && chosenList.currentIndex >= 0 && !guide.malformed
                        onClicked: guide.removeSelected(chosenList.currentIndex)
                    }
                    GlowButton {
                        objectName: "csvColumnClear"
                        compact: true; quiet: true
                        text: guide.malformed ? qsTr("清空并重选") : qsTr("清空")
                        enabled: guide.editable && (guide.selected.length > 0 || guide.malformed)
                        onClicked: guide.clearSelection()
                    }
                }
            }
        }
        Label {
            Layout.fillWidth: true
            visible: !!guide.session?.spec.followHint
            text: guide.session?.spec.followHint || ""
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            color: Theme.secondary
        }
    }

    footer: RowLayout {
        spacing: 6
        Item { Layout.fillWidth: true }
        GlowButton {
            id: cancelButton
            objectName: "csvColumnCancel"
            text: qsTr("取消")
            quiet: true
            Layout.bottomMargin: 10
            onClicked: guide.close()
        }
        GlowButton {
            objectName: "csvColumnConfirm"
            text: guide.verifying ? qsTr("复核中…") : qsTr("填入所选列")
            primary: true
            enabled: guide.canConfirm
            Accessible.description: qsTr("重新校验文件和表头后，仅填写当前参数")
            Layout.rightMargin: 12
            Layout.bottomMargin: 10
            onClicked: guide.confirmChoice()
        }
    }

    component ListTray: Rectangle {
        Layout.minimumHeight: 54
        color: Theme.canvas
        border.color: Theme.border
        radius: Theme.radius
    }

    component ColumnRow: Button {
        id: line
        property bool picked: false
        property bool emphasized: false
        height: 32
        horizontalPadding: 6
        verticalPadding: 2
        activeFocusOnTab: false
        hoverEnabled: true
        contentItem: Label {
            id: caption
            text: line.text
            textFormat: Text.PlainText
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideMiddle
            color: Theme.ink
        }
        background: Rectangle {
            radius: Theme.radius
            color: line.picked || line.hovered ? Theme.surface : "transparent"
            border.width: line.emphasized || line.picked ? 1 : 0
            border.color: line.emphasized ? Theme.focusRim : Theme.border
        }
        ToolTip {
            visible: line.hovered && caption.truncated
            delay: 550
            width: Math.min(336, Math.max(1, guide.availableWidth - 16))
            contentItem: Label {
                text: line.text
                textFormat: Text.PlainText
                wrapMode: Text.WrapAnywhere
                maximumLineCount: 6
                elide: Text.ElideRight
                color: Theme.ink
            }
        }
    }
}
