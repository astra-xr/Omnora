pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs

SurfaceDialog {
    id: pane
    objectName: "nativePluginCatalog"
    required property var controller
    signal installed()
    title: "社区插件目录"
    anchors.centerIn: Overlay.overlay
    width: Math.min(parent.width - 32, 850)
    height: Math.min(parent.height - 32, 570)
    modal: true
    property var catalog: null
    property var source: null
    property var candidate: null
    property var review: null
    property string pending: ""
    property string notice: ""
    readonly property bool working: pending !== "" || controller.inspecting
    readonly property var matches: {
        const query = filter.text.trim().toLowerCase()
        return (catalog?.entries || []).filter(entry =>
            (entry.name + " " + entry.id + " " + entry.version + " " + entry.description).toLowerCase().includes(query))
    }
    readonly property var selected: matches[list.currentIndex] || null

    function request(action, fields) {
        if (working)
            return false
        pending = action
        notice = ""
        const error = controller.manageNativePlugins(action, fields)
        if (error) {
            pending = ""
            notice = error
            return false
        }
        return true
    }

    function loadCatalog(path, signature, key, signer) {
        const files = {
            catalog: controller.localPath(path), signature: controller.localPath(signature),
            catalog_key: controller.localPath(key), catalog_signer: signer.trim()
        }
        if (!request("catalog-list", files))
            return false
        source = files
        catalog = null
        return true
    }

    function reviewPackage(packageUrl, keyUrl) {
        if (!catalog || !selected || working)
            return false
        const fields = Object.assign({}, source, {
            catalog_sha256: catalog.catalog_sha256, id: selected.id, version: selected.version,
            package: controller.localPath(packageUrl), key: controller.localPath(keyUrl)
        })
        if (!request("catalog-check", fields))
            return false
        candidate = fields
        review = null
        return true
    }

    function installReviewed(signer) {
        if (!review || !candidate || signer.trim() !== review.signer_sha256)
            return false
        if (!request("catalog-install", Object.assign({}, candidate, {signer: signer.trim()})))
            return false
        confirmInstall.close()
        return true
    }

    onMatchesChanged: list.currentIndex = matches.length ? 0 : -1
    Connections {
        target: pane.controller
        function onNativePluginsReady(action, result, error) {
            if (action !== pane.pending)
                return
            pane.pending = ""
            if (!pane.visible)
                return
            if (error) {
                pane.notice = error
                return
            }
            if (action === "catalog-list") {
                filter.clear()
                pane.catalog = result
            } else if (action === "catalog-check") {
                pane.review = result
                publisherFingerprint.clear()
                confirmInstall.open()
            } else {
                pane.notice = "已安装 " + result.id + " " + result.version + "，默认禁用。"
                pane.review = null
                pane.candidate = null
                pane.installed()
            }
        }
    }

    FileDialog { id: catalogFile; title: "选择社区目录"; nameFilters: ["目录 JSON (*.json)"]; onAccepted: signatureFile.open() }
    FileDialog { id: signatureFile; title: "选择社区目录的签名文件"; nameFilters: ["签名 (*.sig *.ed25519)"]; onAccepted: curatorKey.open() }
    FileDialog {
        id: curatorKey
        title: "选择独立取得的目录维护者公钥"
        nameFilters: ["Ed25519 公钥 (*.pem)"]
        onAccepted: { catalogFingerprint.clear(); confirmCatalog.open() }
    }
    FileDialog { id: packageFile; title: "选择本地签名插件包"; nameFilters: ["签名插件包 (*.omnora-native.zip)"]; onAccepted: publisherKey.open() }
    FileDialog {
        id: publisherKey
        title: "选择独立取得的插件发行方公钥"
        nameFilters: ["Ed25519 公钥 (*.pem)"]
        onAccepted: pane.reviewPackage(packageFile.selectedFile, selectedFile)
    }

    SurfaceDialog {
        id: confirmCatalog
        title: "确认社区目录来源"
        anchors.centerIn: Overlay.overlay
        width: Math.min(pane.width - 20, 550)
        modal: true
        contentItem: ColumnLayout {
            Label { Layout.fillWidth: true; text: "输入通过可信渠道核对的目录维护者公钥指纹。"; wrapMode: Text.WordWrap }
            TextField {
                id: catalogFingerprint
                Layout.fillWidth: true
                maximumLength: 64
                placeholderText: "目录维护者公钥 SHA-256"
                Accessible.name: placeholderText
            }
        }
        footer: RowLayout {
            Item { Layout.fillWidth: true }
            GlowButton { text: "取消"; onClicked: confirmCatalog.close() }
            GlowButton {
                text: "验证并打开"; primary: true
                enabled: /^[a-f0-9]{64}$/.test(catalogFingerprint.text.trim()) && !pane.working
                onClicked: if (pane.loadCatalog(catalogFile.selectedFile, signatureFile.selectedFile,
                                               curatorKey.selectedFile, catalogFingerprint.text)) confirmCatalog.close()
            }
        }
    }

    SurfaceDialog {
        id: confirmInstall
        title: "确认插件发行方"
        anchors.centerIn: Overlay.overlay
        width: Math.min(pane.width - 20, 550)
        modal: true
        contentItem: ColumnLayout {
            Label {
                Layout.fillWidth: true
                text: pane.review ? pane.review.id + " · " + pane.review.version : ""
                textFormat: Text.PlainText; wrapMode: Text.WrapAnywhere
            }
            Label { Layout.fillWidth: true; text: "目录条目与本地签名包一致。请输入独立核对的发行方公钥指纹。"; wrapMode: Text.WordWrap }
            TextField {
                id: publisherFingerprint
                Layout.fillWidth: true
                maximumLength: 64
                placeholderText: "发行方公钥 SHA-256"
                Accessible.name: placeholderText
            }
        }
        footer: RowLayout {
            Item { Layout.fillWidth: true }
            GlowButton { text: "取消"; onClicked: confirmInstall.close() }
            GlowButton {
                text: "确认安装"; primary: true
                enabled: !!pane.review && !pane.working && publisherFingerprint.text.trim() === pane.review.signer_sha256
                onClicked: pane.installReviewed(publisherFingerprint.text)
            }
        }
    }

    contentItem: ColumnLayout {
        RowLayout {
            Layout.fillWidth: true
            GlowButton { text: "打开签名目录…"; enabled: !pane.working; onClicked: catalogFile.open() }
            TextField {
                id: filter
                Layout.fillWidth: true
                placeholderText: "搜索插件、编号或版本"
                Accessible.name: placeholderText
                enabled: !!pane.catalog
            }
        }
        Label {
            Layout.fillWidth: true
            text: pane.catalog ? pane.catalog.name : "选择本地目录、签名文件和目录维护者公钥。"
            textFormat: Text.PlainText; wrapMode: Text.WrapAnywhere
        }
        RowLayout {
            Layout.fillWidth: true; Layout.fillHeight: true
            ListView {
                id: list
                Layout.preferredWidth: Math.min(pane.width * 0.39, 295)
                Layout.fillHeight: true
                model: pane.matches
                clip: true
                ScrollBar.vertical: ScrollBar {}
                delegate: GlowButton {
                    required property var modelData
                    required property int index
                    width: list.width - 8
                    text: modelData.name + " · " + modelData.version
                    caption: modelData.id; quiet: true; centered: false
                    selected: list.currentIndex === index
                    onClicked: list.currentIndex = index
                }
            }
            ScrollView {
                id: details
                Layout.fillWidth: true; Layout.fillHeight: true
                contentWidth: availableWidth
                ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                ColumnLayout {
                    width: details.availableWidth
                    Label {
                        Layout.fillWidth: true
                        text: pane.selected?.description || (pane.catalog ? "没有匹配的目录条目。" : "")
                        textFormat: Text.PlainText; wrapMode: Text.WordWrap
                    }
                    Label {
                        Layout.fillWidth: true
                        visible: !!pane.selected
                        text: pane.selected ? "发行方公钥 SHA-256\n" + pane.selected.signer_sha256 : ""
                        textFormat: Text.PlainText; wrapMode: Text.WrapAnywhere
                    }
                    Label {
                        Layout.fillWidth: true
                        visible: !!pane.selected
                        text: pane.selected?.source || ""
                        textFormat: Text.PlainText; wrapMode: Text.WrapAnywhere
                    }
                    GlowButton {
                        text: "复制来源地址"; quiet: true; visible: !!pane.selected
                        onClicked: pane.controller.copyText(pane.selected.source)
                    }
                }
            }
        }
        Label {
            Layout.fillWidth: true
            text: pane.pending ? "正在验证…" : pane.notice
            visible: !!text
            textFormat: Text.PlainText; wrapMode: Text.WordWrap
        }
    }
    footer: RowLayout {
        Item { Layout.fillWidth: true }
        GlowButton { text: "核对本地安装包…"; primary: true; enabled: !!pane.selected && !pane.working; onClicked: packageFile.open() }
        GlowButton { text: "关闭"; enabled: !pane.working; onClicked: pane.close() }
    }
}
