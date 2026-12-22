pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ListView {
    id: memberList
    objectName: "libraryMemberList"
    required property string libraryId
    required property bool libraryOpen
    required property bool inspectionBusy
    required property var checkedIds
    signal checkRequested(string asset, bool checked)
    signal previewRequested(string asset)
    signal loadRequested(string asset)
    signal tagRequested(string asset)
    signal removalRequested(string asset)
    clip: true
    spacing: 3
    keyNavigationEnabled: false
    function focusMember(index) {
        if (index < 0 || index >= count) return
        positionViewAtIndex(index, ListView.Contain)
        forceLayout()
        itemAtIndex(index)?.focusCheck()
    }
    ScrollBar.vertical: ScrollBar {}
    // Keep a single stable target for the menu. A refresh can retire a
    // delegate while its menu is open. Neither menu navigation nor path
    // inspection is a member selection or authorization to load/remove.
    SurfaceMenu {
        id: memberMenu
        objectName: "libraryMemberMenu"
        property var target: null
        readonly property var currentMember: target && memberList.libraryOpen && memberList.libraryId === target.library ?
            memberList.model.find(row => row.assetId === target.asset && row.path === target.path) || null : null
        function showFor(button, row) {
            target = { library: memberList.libraryId, asset: row.assetId, path: row.path }
            if (!currentMember) return
            const p = button.mapToItem(memberList, 0, button.height)
            popup(memberList, p.x, p.y)
        }
        onCurrentMemberChanged: if (visible && !currentMember) close()
        onClosed: Qt.callLater(() => { if (!visible) target = null })
        MenuItem {
            objectName: "inspectLibraryMember_" + (memberMenu.target?.asset || "")
            text: "查看完整路径"
            enabled: !!memberMenu.currentMember
            onTriggered: {
                if (!memberMenu.currentMember) return
                memberDetails.target = memberMenu.target
                memberDetails.open()
            }
        }
        MenuItem {
            objectName: "loadLibraryMember_" + (memberMenu.target?.asset || "")
            text: "仅载入此项…"
            enabled: !!memberMenu.currentMember
            onTriggered: if (memberMenu.currentMember) memberList.loadRequested(memberMenu.target.asset)
        }
        MenuItem {
            objectName: "editLibraryMemberTags_" + (memberMenu.target?.asset || "")
            text: "编辑标签"
            enabled: !!memberMenu.currentMember
            onTriggered: if (memberMenu.currentMember) memberList.tagRequested(memberMenu.target.asset)
        }
        MenuSeparator {}
        MenuItem {
            objectName: "reviewRemoval_" + (memberMenu.target?.asset || "")
            text: "移出资料库…"
            enabled: !!memberMenu.currentMember
            onTriggered: if (memberMenu.currentMember) memberList.removalRequested(memberMenu.target.asset)
        }
    }
    SurfaceDialog {
        id: memberDetails
        objectName: "libraryMemberDetails"
        property var target: null
        readonly property var record: target && memberList.libraryOpen && memberList.libraryId === target.library ?
            memberList.model.find(row => row.assetId === target.asset && row.path === target.path) || null : null
        onRecordChanged: if (visible && !record) close()
        onClosed: Qt.callLater(() => { if (!visible) target = null })
        title: "成员完整路径"
        parent: Overlay.overlay
        anchors.centerIn: parent
        modal: true
        width: Math.max(0, Math.min((parent?.width || 0) - 48, 620))
        height: Math.max(0, Math.min((parent?.height || 0) - 48, 295))
        contentItem: ColumnLayout {
            ScrollView {
                id: detailScroll
                Layout.fillWidth: true
                Layout.fillHeight: true
                contentWidth: availableWidth
                clip: true
                Column {
                    width: detailScroll.availableWidth
                    spacing: 6
                    Label { text: "当前位置"; color: Theme.secondary }
                    TextArea {
                        objectName: "libraryMemberFullPath"
                        Accessible.name: qsTr("当前位置")
                        readOnly: true; selectByMouse: true
                        padding: 0; background: null
                        color: Theme.ink
                        width: parent.width
                        text: memberDetails.record?.path || ""
                        textFormat: TextEdit.PlainText
                        wrapMode: TextEdit.WrapAnywhere
                    }
                    Label {
                        visible: !!priorPath.text
                        text: "加入时的位置"
                        color: Theme.secondary
                    }
                    Label {
                        id: priorPath
                        width: parent.width
                        visible: !!text
                        text: memberDetails.record && memberDetails.record.originalPath !== memberDetails.record.path ?
                            memberDetails.record.originalPath : ""
                        textFormat: Text.PlainText
                        wrapMode: Text.WrapAnywhere
                    }
                }
            }
            GlowButton { Layout.alignment: Qt.AlignRight; text: "关闭"; onClicked: memberDetails.close() }
        }
    }
    delegate: RowLayout {
        id: member
        required property var modelData
        required property int index
        readonly property string displayPath: Qt.platform.os === "windows" ? modelData.path.replace(/\\/g, "/") : modelData.path
        readonly property int slash: displayPath.lastIndexOf("/")
        readonly property string directory: slash < 0 ? "" : displayPath.slice(0, slash + 1)
        width: Math.max(0, memberList.width - 12)
        function focusCheck() { check.forceActiveFocus(Qt.TabFocusReason) }
        function ensureVisible() { memberList.positionViewAtIndex(index, ListView.Contain) }
        CheckBox {
            id: check
            objectName: "checkLibraryMember_" + member.modelData.assetId
            checked: memberList.checkedIds.includes(member.modelData.assetId)
            onToggled: memberList.checkRequested(member.modelData.assetId, checked)
            Accessible.name: "选择 " + member.modelData.path
            onActiveFocusChanged: if (activeFocus) member.ensureVisible()
            Keys.onDownPressed: memberList.focusMember(member.index + 1)
            Keys.onUpPressed: memberList.focusMember(member.index - 1)
            Keys.onPressed: event => {
                if (event.modifiers !== Qt.NoModifier) return
                if (event.key === Qt.Key_Home || event.key === Qt.Key_End) {
                    memberList.focusMember(event.key === Qt.Key_Home ? 0 : memberList.count - 1)
                    event.accepted = true
                }
            }
        }
        ColumnLayout {
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            spacing: 1
            HoverHandler { id: pathHover }
            Label {
                id: memberName
                objectName: "libraryMemberName_" + member.modelData.assetId
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                text: member.displayPath.slice(member.slash + 1) || member.displayPath
                textFormat: Text.PlainText
                font.weight: Font.DemiBold
                elide: Text.ElideMiddle
                ToolTip {
                    id: pathTip
                    delay: 450; timeout: 6500
                    visible: memberList.libraryOpen && !memberMenu.visible && (pathHover.hovered || check.visualFocus) &&
                             (memberName.truncated || memberFolder.truncated)
                    width: Math.max(110, Math.min(440, memberList.width - 16))
                    text: visible ? member.modelData.path : ""
                    contentItem: Label {
                        text: pathTip.text; textFormat: Text.PlainText; wrapMode: Text.WrapAnywhere
                        maximumLineCount: 4; elide: Text.ElideRight
                    }
                }
            }
            Label {
                id: memberFolder
                objectName: "libraryMemberDirectory_" + member.modelData.assetId
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                visible: !!text
                text: member.directory
                textFormat: Text.PlainText
                elide: Text.ElideLeft
                color: Theme.secondary
            }
            Label {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                text: [member.modelData.kind === "projectInput" ? "项目输入" :
                       member.modelData.kind === "artifact" ? "任务产物" : "本地文件"]
                      .concat(member.modelData.tags, member.modelData.originalPath !== member.modelData.path ? ["已更新位置"] : []).join(" · ")
                textFormat: Text.PlainText
                elide: Text.ElideRight
                color: Theme.muted
                font.pixelSize: 12
            }
        }
        GlowButton {
            objectName: "previewLibraryMember_" + member.modelData.assetId
            text: "预览"
            compact: true
            enabled: !memberList.inspectionBusy
            Accessible.name: "预览 " + member.modelData.path
            onActiveFocusChanged: if (activeFocus) member.ensureVisible()
            onClicked: memberList.previewRequested(member.modelData.assetId)
        }
        GlowButton {
            id: actions
            objectName: "libraryMemberActions_" + member.modelData.assetId
            text: "更多 ▾"
            compact: true
            Accessible.name: "更多成员操作：" + member.modelData.path
            onActiveFocusChanged: if (activeFocus) member.ensureVisible()
            onClicked: memberMenu.showFor(actions, member.modelData)
        }
    }
}
