pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs

SurfaceDialog {
    id: pane
    helpProvider: pane.controller
    helpId: "page.nativeExtension"
    required property var controller
    property var plugins: []
    property var inputs: []
    property string output: ""
    property string selectedId: ""
    property string notice: ""
    property string pending: ""
    property string packagePath: ""
    property string keyPath: ""
    property var review: null
    property string updatePath: ""
    property var updateReview: null
    property var rollbackReview: null
    property var permissionReview: null
    property alias artifactName: artifact.text
    readonly property var selected: plugins.find(plugin => plugin.id === selectedId) || null
    readonly property bool working: pending !== "" || controller.inspecting
    signal submitted()
    NativePluginCatalog {
        id: communityCatalog
        controller: pane.controller
        onInstalled: { pane.notice = "目录插件已安装，默认禁用。"; pane.request("list", {}) }
    }

    title: "签名插件"
    anchors.centerIn: Overlay.overlay
    modal: true
    width: Math.min(parent.width - 32, 720)
    height: Math.min(parent.height - 32, 500)

    function request(action, fields) {
        if (pending)
            return false
        pending = action
        const error = controller.manageNativePlugins(action, fields)
        if (error) {
            notice = error
            pending = ""
            return false
        }
        return true
    }

    function show(paths, destination) {
        inputs = Array.from(paths)
        output = destination
        artifactName = "插件产物.bin"
        notice = ""
        open()
        request("list", {})
    }

    function verifyPackage(packageUrl, keyUrl) {
        if (working)
            return false
        packagePath = controller.localPath(packageUrl)
        keyPath = controller.localPath(keyUrl)
        review = null
        notice = ""
        return request("verify", {package: packagePath, key: keyPath})
    }

    function installReviewed(fingerprint) {
        if (!review || fingerprint.trim() !== review.signer_sha256) {
            confirmation.error = "请填写与已核对的发行方公钥一致的指纹。"
            return false
        }
        if (!request("install", {package: packagePath, key: keyPath,
                                 signer: fingerprint.trim(), package_sha256: review.package_sha256}))
            return false
        confirmation.close()
        review = null
        return true
    }

    function setEnabled(enabled) {
        return !!selected && !selected.revoked && request(enabled ? "enable" : "disable", {id: selectedId})
    }

    function showPermissions() {
        if (!selected || working)
            return false
        permissionReview = selected
        signerAgain.text = ""
        permissionDialog.open()
        return true
    }

    function applyPermissions(fingerprint) {
        if (!permissionReview || working)
            return false
        const review = permissionReview
        if (review.revoked && fingerprint.trim() !== review.signer_sha256)
            return false
        if (!request(review.revoked ? "authorize" : "revoke",
                     {id: review.id, grant_id: review.grant_id, signer: fingerprint.trim()}))
            return false
        permissionDialog.close()
        permissionReview = null
        return true
    }

    function previewUpdate(id, packageUrl) {
        if (working)
            return false
        updatePath = controller.localPath(packageUrl)
        updateReview = null
        notice = ""
        return request("preview-update", {id: id, package: updatePath})
    }

    function applyUpdate() {
        if (!updateReview || working)
            return false
        if (!request("update", {id: updateReview.id, package: updatePath,
                                current_sha256: updateReview.current_sha256,
                                package_sha256: updateReview.package_sha256}))
            return false
        updateConfirmation.close()
        updateReview = null
        return true
    }

    function prepareRollback() {
        if (!selected || selected.revoked || !selected.rollback || working)
            return false
        rollbackReview = {
            id: selected.id, current_version: selected.version, current_sha256: selected.package_sha256,
            version: selected.rollback.version, package_sha256: selected.rollback.package_sha256
        }
        rollbackConfirmation.open()
        return true
    }

    function applyRollback() {
        if (!rollbackReview || working)
            return false
        if (!request("rollback", {id: rollbackReview.id, current_sha256: rollbackReview.current_sha256,
                                  package_sha256: rollbackReview.package_sha256}))
            return false
        rollbackConfirmation.close()
        rollbackReview = null
        return true
    }

    function uninstall(id) {
        return request("uninstall", {id: id})
    }

    function run() {
        if (!selected || selected.revoked || !selected.enabled)
            return false
        const error = controller.runNativePlugin(selected.id, selected.package_sha256, inputs, output, artifactName, selected.grant_id)
        if (error) {
            notice = error
            return false
        }
        close()
        submitted()
        return true
    }

    Connections {
        target: pane.controller
        function onNativePluginsReady(action, result, error) {
            if (action !== pane.pending)
                return
            pane.pending = ""
            if (!pane.visible)
                return
            if (error) {
                if (action === "list")
                    pane.plugins = []
                pane.notice = error
                if (["update", "rollback", "revoke", "authorize"].includes(action))
                    pane.request("list", {})
                return
            }
            if (action === "list") {
                pane.plugins = result.plugins || []
                if (!pane.selected)
                    pane.selectedId = pane.plugins.length ? pane.plugins[0].id : ""
            } else if (action === "verify") {
                pane.review = result
                fingerprint.text = ""
                confirmation.error = ""
                confirmation.open()
                fingerprint.forceActiveFocus()
            } else if (action === "preview-update") {
                pane.updateReview = result
                updateConfirmation.open()
            } else {
                if (action === "install")
                    pane.selectedId = result.id
                pane.notice = action === "install" ? "已安装，默认禁用。" :
                              action === "update" ? "已更新到 " + result.version + "，上一版快照已保存。" :
                              action === "rollback" ? "已回退到 " + result.version + "。" :
                              action === "revoke" ? "运行授权已撤销，相关旧任务无法继续运行。" :
                              action === "authorize" ? "已重新授权，启用后可提交新任务。" :
                              action === "enable" ? "已启用。" :
                              action === "disable" ? "已禁用。" : "已卸载。"
                pane.request("list", {})
            }
        }
    }

    FileDialog {
        id: packagePicker
        title: "选择签名插件包"
        nameFilters: ["万象签名插件包 (*.omnora-native.zip)"]
        onAccepted: keyPicker.open()
    }

    SurfaceDialog {
        id: permissionDialog
        readonly property bool restoring: pane.permissionReview?.revoked ?? false
        title: restoring ? "重新授权签名插件" : "撤销签名插件运行授权"
        width: Math.min(pane.width - 20, 560)
        anchors.centerIn: Overlay.overlay
        modal: true
        contentItem: ColumnLayout {
            Label {
                Layout.fillWidth: true
                text: pane.permissionReview?.id || ""
                textFormat: Text.PlainText
                wrapMode: Text.WrapAnywhere
            }
            Label {
                Layout.fillWidth: true
                text: permissionDialog.restoring ? "重新核对发行方指纹。授权后仍需手动启用。" :
                      "将中止正在运行的插件，旧任务无法重试。已完成的产物与版本快照会保留。"
                wrapMode: Text.WordWrap
            }
            Label {
                Layout.fillWidth: true
                visible: permissionDialog.restoring
                text: pane.permissionReview?.signer_sha256 || ""
                textFormat: Text.PlainText
                wrapMode: Text.WrapAnywhere
            }
            TextField {
                id: signerAgain
                Layout.fillWidth: true
                visible: permissionDialog.restoring
                placeholderText: "已重新核对的发行方公钥指纹"
                Accessible.name: placeholderText
                maximumLength: 64
            }
        }
        footer: RowLayout {
            Item { Layout.fillWidth: true }
            GlowButton { text: "取消"; onClicked: permissionDialog.close() }
            GlowButton {
                text: permissionDialog.restoring ? "确认重新授权" : "撤销授权"
                primary: true
                enabled: !pane.working && (!permissionDialog.restoring ||
                         signerAgain.text.trim() === pane.permissionReview?.signer_sha256)
                onClicked: pane.applyPermissions(signerAgain.text)
            }
        }
    }

    FileDialog {
        id: keyPicker
        title: "选择独立取得的发行方公钥"
        nameFilters: ["Ed25519 公钥 (*.pem)"]
        onAccepted: pane.verifyPackage(packagePicker.selectedFile, selectedFile)
    }

    FileDialog {
        id: updatePicker
        property string pluginId: ""
        title: "选择同一发行方的更新包"
        nameFilters: ["万象签名插件包 (*.omnora-native.zip)"]
        onAccepted: pane.previewUpdate(pluginId, selectedFile)
    }

    SurfaceDialog {
        id: updateConfirmation
        title: "确认签名插件更新"
        width: Math.min(pane.width - 20, 575)
        anchors.centerIn: Overlay.overlay
        modal: true
        contentItem: ColumnLayout {
            Label {
                Layout.fillWidth: true
                text: pane.updateReview ? pane.updateReview.id + "  ·  " + pane.updateReview.current_version
                      + " → " + pane.updateReview.version : ""
                textFormat: Text.PlainText
                wrapMode: Text.WrapAnywhere
            }
            Label {
                Layout.fillWidth: true
                text: pane.updateReview ? "已核验发行方 SHA-256 " + pane.updateReview.signer_sha256 : ""
                textFormat: Text.PlainText
                wrapMode: Text.WrapAnywhere
            }
            Label { Layout.fillWidth: true; text: "更新保留现有启用状态及上一版快照。"; wrapMode: Text.WordWrap }
        }
        footer: RowLayout {
            Item { Layout.fillWidth: true }
            GlowButton { text: "取消"; onClicked: updateConfirmation.close() }
            GlowButton { text: "确认更新"; primary: true; enabled: !pane.working; onClicked: pane.applyUpdate() }
        }
    }

    SurfaceDialog {
        id: rollbackConfirmation
        title: "确认回退到上一版"
        width: Math.min(pane.width - 20, 575)
        anchors.centerIn: Overlay.overlay
        modal: true
        contentItem: ColumnLayout {
            Label {
                Layout.fillWidth: true
                text: pane.rollbackReview ? pane.rollbackReview.id + "  ·  " + pane.rollbackReview.current_version
                      + " → " + pane.rollbackReview.version : ""
                textFormat: Text.PlainText
                wrapMode: Text.WrapAnywhere
            }
            Label {
                Layout.fillWidth: true
                text: "回退会消耗已保存的上一版快照。后续更新仍须高于此安装曾使用的最高版本。"
                wrapMode: Text.WordWrap
            }
        }
        footer: RowLayout {
            Item { Layout.fillWidth: true }
            GlowButton { text: "取消"; onClicked: rollbackConfirmation.close() }
            GlowButton { text: "确认回退"; primary: true; enabled: !pane.working; onClicked: pane.applyRollback() }
        }
    }

    Dialog {
        id: confirmation
        property string error: ""
        title: "确认签名插件"
        width: Math.min(pane.width - 20, 570)
        anchors.centerIn: Overlay.overlay
        modal: true
        contentItem: ColumnLayout {
            Label {
                Layout.fillWidth: true
                text: pane.review ? pane.review.id + " · " + pane.review.version + " · 协议 " + pane.review.protocol : ""
                textFormat: Text.PlainText
                wrapMode: Text.WrapAnywhere
            }
            Label {
                Layout.fillWidth: true
                text: pane.review ? "公钥 SHA-256 " + pane.review.signer_sha256 : ""
                textFormat: Text.PlainText
                wrapMode: Text.WrapAnywhere
            }
            Label { Layout.fillWidth: true; text: "从可信渠道核对发行方后，填写其公钥指纹。"; wrapMode: Text.WordWrap }
            TextField {
                id: fingerprint
                Layout.fillWidth: true
                placeholderText: "64 位小写十六进制指纹"
                Accessible.name: "发行方公钥指纹"
                maximumLength: 64
                selectByMouse: true
                enabled: !pane.working
            }
            Label { Layout.fillWidth: true; visible: !!confirmation.error; text: confirmation.error; wrapMode: Text.WordWrap }
        }
        footer: RowLayout {
            Item { Layout.fillWidth: true }
            GlowButton { text: "取消"; onClicked: confirmation.close() }
            GlowButton {
                text: "确认并安装"
                primary: true
                enabled: !pane.working && fingerprint.text.length === 64
                onClicked: pane.installReviewed(fingerprint.text)
            }
        }
    }

    Dialog {
        id: removal
        property string pluginId: ""
        title: "卸载签名插件"
        anchors.centerIn: Overlay.overlay
        modal: true
        footer: GlassDialogButtons {}
        standardButtons: Dialog.Ok | Dialog.Cancel
        Label { text: "卸载后，已生成的产物和任务历史仍可查看。" }
        onAccepted: pane.uninstall(pluginId)
    }

    contentItem: ColumnLayout {
        RowLayout {
            Layout.fillWidth: true
            GlowButton { text: "安装签名包…"; enabled: !pane.working; onClicked: packagePicker.open() }
            GlowButton { text: "社区目录…"; enabled: !pane.working; onClicked: communityCatalog.open() }
            Item { Layout.fillWidth: true }
            Label { visible: pane.working; text: "正在校验或读取插件…"; color: Theme.secondary }
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            ListView {
                id: catalog
                Layout.preferredWidth: Math.min(pane.width * 0.38, 240)
                Layout.fillHeight: true
                model: pane.plugins
                clip: true
                spacing: 6
                ScrollBar.vertical: ScrollBar {}
                delegate: GlowButton {
                    required property var modelData
                    width: catalog.width - 10
                    text: modelData.id
                    caption: modelData.revoked ? "授权已撤销" : modelData.enabled ? "已启用" : "已禁用"
                    primary: pane.selectedId === modelData.id
                    enabled: !pane.working
                    onClicked: { pane.selectedId = modelData.id; pane.notice = "" }
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                Layout.alignment: Qt.AlignTop
                Label {
                    Layout.fillWidth: true
                    font.bold: true
                    text: pane.selected ? pane.selected.id + " · " + pane.selected.version : "尚未安装签名插件"
                    textFormat: Text.PlainText
                    wrapMode: Text.WrapAnywhere
                }
                Label {
                    Layout.fillWidth: true
                    visible: !!pane.selected
                    text: pane.selected ? "发行方 SHA-256 " + pane.selected.signer_sha256 : ""
                    textFormat: Text.PlainText
                    wrapMode: Text.WrapAnywhere
                }
                Label {
                    Layout.fillWidth: true
                    visible: !!text
                    text: pane.selected?.rollback ? "可回退到 " + pane.selected.rollback.version :
                          pane.selected?.highest_version && pane.selected.highest_version !== pane.selected.version ?
                          "后续更新须高于 " + pane.selected.highest_version : ""
                    color: Theme.muted
                }
                Flow {
                    Layout.fillWidth: true
                    spacing: 6
                    visible: !!pane.selected
                    GlowButton {
                        text: "选择更新包…"
                        enabled: !pane.working && !pane.selected?.revoked
                        onClicked: { updatePicker.pluginId = pane.selectedId; updatePicker.open() }
                    }
                    GlowButton {
                        text: "回退上一版…"
                        enabled: !pane.working && !pane.selected?.revoked && !!pane.selected?.rollback
                        onClicked: pane.prepareRollback()
                    }
                }
                Label {
                    Layout.fillWidth: true
                    visible: !!pane.selected
                    text: "读取工作台所选的一个文件并生成一个产物，输入与产物各限 1 MiB。"
                    wrapMode: Text.WordWrap
                }
                Label { visible: !!pane.selected; text: "产物文件名" }
                TextField {
                    id: artifact
                    Layout.fillWidth: true
                    visible: !!pane.selected
                    Accessible.name: "产物文件名"
                    maximumLength: 120
                    selectByMouse: true
                }
            }
        }
        Label {
            Layout.fillWidth: true
            text: pane.notice || (pane.inputs.length === 1 ? "使用工作台当前选中的文件和输出目录。" : "请在工作台选择一个输入文件。")
            textFormat: Text.PlainText
            wrapMode: Text.WrapAnywhere
        }
        RowLayout {
            Item { Layout.fillWidth: true }
            GlowButton {
                text: pane.selected?.revoked ? "重新授权…" : "撤销授权…"
                enabled: !!pane.selected && !pane.working
                onClicked: pane.showPermissions()
            }
            GlowButton {
                text: pane.selected && pane.selected.enabled ? "禁用" : "启用"
                enabled: !!pane.selected && !pane.selected.revoked && !pane.working
                onClicked: pane.setEnabled(!pane.selected.enabled)
            }
            GlowButton {
                text: "卸载"
                enabled: !!pane.selected && !pane.working
                onClicked: { removal.pluginId = pane.selectedId; removal.open() }
            }
            GlowButton {
                text: "运行"
                primary: true
                enabled: !!pane.selected && !pane.selected.revoked && pane.selected.enabled && !pane.working && pane.inputs.length === 1 &&
                         !!pane.output.trim() && !!pane.artifactName.trim()
                onClicked: pane.run()
            }
            GlowButton { text: "关闭"; onClicked: pane.close() }
        }
    }
}
