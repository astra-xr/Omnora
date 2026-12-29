pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts

SurfaceDialog {
    id: review
    objectName: "mediaHandoff"
    required property var controller
    signal appendFiles(var files)
    signal ordinary(var urls)
    property string manifest: ""
    property string folder: ""
    property var remaining: []
    property var pendingUrls: []
    property var preview: null
    property string problem: ""
    property bool checking: false
    property int generation: 0
    title: qsTr("导入拾光清单")
    parent: Overlay.overlay
    width: Math.min(660, parent.width - 32)
    height: Math.min(480, parent.height - 32)
    anchors.centerIn: parent
    modal: true
    closePolicy: Popup.CloseOnEscape
    onClosed: {
        if (checking) controller.checkHandoff(++generation, "", "")
        checking = false
        preview = null
        pendingUrls = []
        manifest = folder = problem = ""
    }
    function choose() { picker.open() }
    function begin(path, urls, others) {
        remaining = others || []
        if (visible) return
        manifest = path
        pendingUrls = urls
        open()
        check("")
    }
    function check(rootPath) {
        if (checking || !manifest) return
        folder = rootPath
        problem = ""
        checking = true
        controller.checkHandoff(++generation, manifest, folder)
    }
    function confirmFiles() {
        if (!checking && preview && !problem) check(folder)
    }
    function receive(request, result) {
        if (request !== generation || !checking) return
        checking = false
        if (result.error) {
            problem = result.error
            preview = null
        } else if (result.ordinary && !folder) {
            if (remaining.length) {
                manifest = remaining.shift()
                check("")
                return
            }
            ordinary(pendingUrls)
            close()
        } else if (result.selectFolder) {
            if (pendingUrls.length !== 1)
                problem = qsTr("请单独拖入一份拾光清单，本批尚未添加。")
            else directory.open()
        } else if (!result.files || !result.stamp || (preview && preview.stamp !== result.stamp)) {
            preview = null
            problem = qsTr("预览后清单或文件已改变，请重新选择并核对。")
        } else if (preview) {
            appendFiles(Array.from(result.files))
            close()
        } else {
            preview = result
            confirmButton.forceActiveFocus()
        }
    }
    Connections {
        target: review.controller
        function onHandoffChecked(request, result) { review.receive(request, result) }
    }
    FileDialog {
        id: picker
        title: review.title
        nameFilters: [qsTr("拾光交接清单 (*.omnora.json *.OMNORA.JSON)")]
        onAccepted: review.begin(review.controller.localPath(selectedFile), [selectedFile])
    }
    FolderDialog {
        id: directory
        title: qsTr("选择包含清单和文件的本地下载目录")
        onAccepted: review.check(review.controller.localPath(selectedFolder))
        onRejected: review.reject()
    }
    contentItem: ColumnLayout {
        Label {
            Layout.fillWidth: true
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            color: Theme.ink
            text: review.checking ? qsTr("正在核对清单和文件…") : review.preview ?
                  qsTr("共 %1 个文件 · 仅追加到工作台，不启动处理").arg(review.preview.files.length) :
                  qsTr("请选择包含清单和作品文件的本地下载目录。")
        }
        ErrorFeedback {
            Layout.fillWidth: true
            controller: review.controller
            feedback: review.problem ? {reason: review.problem, code: "shiguang_handoff",
                detail: qsTr("整批未导入。可手动添加实际文件。"),
                copyText: "Shiguang 2.0.8 · shiguang_handoff · " + review.problem} : null
        }
        ScrollView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            contentWidth: availableWidth
            TextArea {
                readOnly: true
                selectByMouse: true
                wrapMode: TextEdit.WrapAnywhere
                textFormat: TextEdit.PlainText
                color: Theme.ink
                background: Rectangle { radius: 9; color: Theme.surface; border.color: Theme.border }
                text: review.preview ? [qsTr("作品  ") + review.preview.title, qsTr("来源  ") + review.preview.source,
                    qsTr("目录  ") + review.folder, ""].concat(Array.from(review.preview.files,
                    (p, i) => (i + 1) + ".  " + p.split(".").pop().toUpperCase() + "    " + p)).join("\n") : review.manifest
            }
        }
        RowLayout {
            Item { Layout.fillWidth: true }
            GlowButton { text: qsTr("取消"); onClicked: review.reject() }
            GlowButton {
                visible: !!review.problem
                text: qsTr("重新选择")
                onClicked: { review.close(); picker.open() }
            }
            GlowButton {
                id: confirmButton
                objectName: "confirmMediaFiles"
                text: qsTr("追加至工作台")
                primary: true
                enabled: !!review.preview && !review.checking && !review.problem
                onClicked: review.confirmFiles()
            }
        }
    }
}
