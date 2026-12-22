pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Only the current library's reference and its local labels can be removed.
// The file itself, other libraries and existing workspace inputs are never touched.
SurfaceDialog {
    id: review
    objectName: "libraryMemberRemoval"
    required property var controller
    required property string libraryId
    signal refreshRequested(string result)
    property var proposal: null
    property string failure: ""
    readonly property bool actionable: visible && !!proposal && proposal.library === libraryId && !failure

    title: qsTr("从当前资料库移出？")
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.max(0, Math.min(490, (parent?.width || 0) - 24))
    height: Math.max(0, Math.min(310, (parent?.height || 0) - 24))
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape

    function offer(library, name, member) {
        if (proposal || visible || !library || library !== libraryId || !member?.assetId || !member.path)
            return false
        const revision = controller.libraryCatalogRevision()
        proposal = {library: library, name: name, asset: member.assetId, path: member.path,
                    tags: Array.from(member.tags || []), revision: revision}
        failure = revision ? "" : qsTr("无法核对本地资料库的记录版本，未移出。请关闭后重新打开。")
        open()
        return true
    }
    function confirm() {
        if (!actionable) return false
        const item = proposal
        const error = controller.removeReviewedLibraryMember(item.library, item.asset, item.path, item.tags, item.revision)
        if (error) {
            failure = error
            refreshRequested(error)
            return false
        }
        proposal = null
        close()
        refreshRequested(qsTr("已从当前资料库移出，磁盘文件未更改。"))
        return true
    }
    onOpened: cancel.forceActiveFocus()
    onClosed: { proposal = null; failure = "" }
    onLibraryIdChanged: if (proposal && proposal.library !== libraryId) close()

    contentItem: ScrollView {
        id: content
        clip: true
        contentWidth: availableWidth
        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
        ColumnLayout {
            width: content.availableWidth
            spacing: 9
            Label {
                Layout.fillWidth: true
                text: qsTr("仅移出「%1」里的这一条引用。不删除磁盘文件，不影响其他资料库或工作台输入。")
                    .arg(review.proposal?.name || "")
                textFormat: Text.PlainText; wrapMode: Text.Wrap
            }
            Label {
                objectName: "libraryRemovalPath"
                Layout.fillWidth: true
                text: review.proposal?.path || ""
                textFormat: Text.PlainText; wrapMode: Text.WrapAnywhere
                font.weight: Font.DemiBold
            }
            Label {
                objectName: "libraryRemovalLabels"
                Layout.fillWidth: true
                visible: !!review.proposal?.tags.length
                text: qsTr("此引用在本库的标签也会一并移出：%1").arg((review.proposal?.tags || []).join(" · "))
                textFormat: Text.PlainText; wrapMode: Text.WrapAnywhere; color: Theme.secondary
            }
            Label {
                objectName: "libraryRemovalFailure"
                Layout.fillWidth: true
                visible: !!review.failure
                text: review.failure
                textFormat: Text.PlainText; wrapMode: Text.WrapAnywhere; color: Theme.warning
            }
        }
    }
    footer: RowLayout {
        Item { Layout.fillWidth: true }
        GlowButton { id: cancel; objectName: "cancelLibraryRemoval"; text: qsTr("取消"); onClicked: review.close() }
        GlowButton {
            objectName: "confirmLibraryRemoval"
            text: qsTr("移出引用")
            enabled: review.actionable
            onClicked: review.confirm()
        }
    }
}
