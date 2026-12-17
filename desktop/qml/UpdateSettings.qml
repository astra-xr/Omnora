pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: panel
    objectName: "updateSettings"
    property var updater: null
    property var helpProvider: null
    readonly property bool transferring: updater?.status === "downloading" || updater?.status === "verifying"
    readonly property string packageSize: formatBytes(updater?.packageBytes || 0)
    spacing: 10

    function formatBytes(bytes) {
        if (bytes < 1024) return bytes + " B"
        if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + " KiB"
        return (bytes / (1024 * 1024)).toFixed(1) + " MiB"
    }

    Label { text: "当前版本 " + Qt.application.version; font.weight: Font.DemiBold }
    ToolHelp {
        Layout.fillWidth: true
        provider: panel.helpProvider
        guideId: "page.update"
    }
    Label {
        objectName: "lastUpdateCheck"
        Layout.fillWidth: true
        text: panel.updater?.lastCheckedAt ? "上次成功检查：" + panel.updater.lastCheckedAt + "（本机时间）"
                                         : "暂无成功检查记录"
        textFormat: Text.PlainText
        wrapMode: Text.WordWrap
        color: Theme.secondary
    }
    Label {
        Layout.fillWidth: true
        text: "只在你点击时查询万象官方 GitHub 正式发行版，不上传本机资料。仅已登记的 Windows x64 安装版支持在应用内准备安装包，免安装版仍可检查。"
        wrapMode: Text.WordWrap
        color: Theme.secondary
    }
    Label {
        objectName: "updateMessage"
        Layout.fillWidth: true
        visible: !!panel.updater?.message
        text: panel.updater?.message || ""
        textFormat: Text.PlainText
        wrapMode: Text.WrapAnywhere
    }
    Label {
        objectName: "officialReleaseInfo"
        Layout.fillWidth: true
        visible: !!panel.updater?.version
        text: "官方稳定版 " + (panel.updater?.version || "")
              + (panel.updater?.publishedAt ? " · 发布于 " + panel.updater.publishedAt + "（本机时间）" : "")
        textFormat: Text.PlainText
        wrapMode: Text.Wrap
        color: Theme.secondary
    }
    ProgressBar {
        objectName: "updateProgress"
        Layout.fillWidth: true
        visible: !!panel.updater?.busy
        value: panel.updater?.progress || 0
        indeterminate: panel.updater?.status !== "downloading"
        Accessible.name: "检查或下载更新进度"
        Accessible.description: panel.transferring ? byteSummary.text : panel.updater?.message || ""
    }
    Label {
        id: byteSummary
        objectName: "updateByteSummary"
        Layout.fillWidth: true
        visible: (panel.updater?.packageBytes || 0) > 0
        text: panel.transferring
            ? ("已接收 " + panel.formatBytes(panel.updater.downloadedBytes) + " / " + panel.packageSize
                + " · " + Math.floor(panel.updater.progress * 100) + "%")
            : "Windows x64 完整安装包 · " + panel.packageSize
        wrapMode: Text.Wrap
        color: Theme.secondary
    }
    Flow {
        Layout.fillWidth: true
        spacing: 8
        GlowButton {
            objectName: "checkAppUpdate"
            text: panel.updater?.retrySeconds > 0 && !panel.updater.busy
                ? panel.updater.retrySeconds + " 秒后可再检查" : "检查更新"
            enabled: !!panel.updater?.canCheck
            Accessible.description: "仅查询官方正式版，不下载安装包"
            onClicked: panel.updater.check()
        }
        GlowButton {
            objectName: "downloadAppUpdate"
            text: ["error", "cancelled"].includes(panel.updater?.status) ? "重新下载并核验" : "下载并核验"
            visible: !!panel.updater?.canDownload
            primary: true
            Accessible.description: "确认后复核上次的安装包，无法复用才下载 " + panel.packageSize + "，不自动运行"
            onClicked: confirmDownload.open()
        }
        GlowButton {
            objectName: "cancelAppUpdate"
            text: "取消"
            visible: !!panel.updater?.busy
            enabled: panel.updater?.status !== "cancelling"
            onClicked: panel.updater.cancel()
        }
        GlowButton {
            id: notesButton
            objectName: "toggleReleaseNotes"
            text: checked ? "收起发布说明" : "查看发布说明"
            checkable: true
            visible: !!panel.updater?.version && !!panel.updater?.releaseNotes
            onVisibleChanged: if (!visible) checked = false
            Accessible.description: "展开本次检查取得的纯文本说明，不另外联网"
        }
        GlowButton {
            objectName: "openOfficialRelease"
            text: "查看官方发布"
            visible: !!panel.updater?.canBrowseRelease
            onClicked: panel.updater.openRelease()
        }
        GlowButton {
            objectName: "revealAppUpdate"
            text: "打开安装包所在文件夹"
            visible: !!panel.updater?.hasDownload
            onClicked: panel.updater.openDownloadFolder()
        }
        GlowButton {
            id: fingerprintButton
            objectName: "toggleUpdateDigest"
            text: checked ? "收起校验值" : "查看校验值"
            checkable: true
            visible: !!panel.updater?.packageDigest
            onVisibleChanged: if (!visible) checked = false
        }
    }
    Loader {
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        Layout.preferredHeight: 190
        active: notesButton.visible && notesButton.checked
        visible: active
        sourceComponent: ScrollView {
            clip: true
            contentWidth: availableWidth
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
            TextArea {
                objectName: "releaseNotesPreview"
                readOnly: true
                selectByMouse: true
                textFormat: TextEdit.PlainText
                wrapMode: TextEdit.Wrap
                text: panel.updater?.releaseNotes || ""
                Accessible.name: "官方发布说明，纯文本"
            }
        }
    }
    Label {
        objectName: "releaseNotesHint"
        Layout.fillWidth: true
        visible: !!panel.updater?.version && (!panel.updater.releaseNotes ||
                 (notesButton.checked && panel.updater.notesTruncated))
        text: panel.updater?.releaseNotes ? "这里只展示部分说明，完整内容请点「查看官方发布」。"
                                          : "暂无发布说明，详情请点「查看官方发布」。"
        textFormat: Text.PlainText
        wrapMode: Text.Wrap
        color: Theme.secondary
    }
    TextEdit {
        objectName: "updateDigest"
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        visible: fingerprintButton.visible && fingerprintButton.checked
        readOnly: true
        selectByMouse: true
        textFormat: TextEdit.PlainText
        wrapMode: TextEdit.WrapAnywhere
        color: Theme.secondary
        text: "官方 SHA-256：" + (panel.updater?.packageDigest || "")
        Accessible.name: "官方公布的安装包 SHA-256，不是发布者签名"
    }
    Label {
        Layout.fillWidth: true
        visible: !!panel.updater?.hasDownload
        text: "等任务结束并退出万象后，手动运行安装包。安装器沿用原目录，只替换程序文件，保留个人设置和任务历史。SHA-256 校验不等于 Windows 发布者签名。"
        wrapMode: Text.WordWrap
        color: Theme.secondary
    }
    Dialog {
        id: confirmDownload
        objectName: "confirmAppUpdateDownload"
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(440, parent.width - 28)
        height: Math.min(220, parent.height - 24)
        modal: true
        title: "下载万象 " + (panel.updater?.version || "")
        standardButtons: Dialog.Ok | Dialog.Cancel
        onAccepted: if (panel.updater?.canDownload) panel.updater.download()
        contentItem: Label {
            text: "先用本次官方 SHA-256 复核上次的安装包，无法复用才从官方发布页下载 " + panel.packageSize + " 并核验。不删除旧包、不关闭应用，也不自动安装。"
            textFormat: Text.PlainText
            wrapMode: Text.WordWrap
        }
    }
}
