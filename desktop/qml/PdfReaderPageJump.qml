pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "PdfReaderNavigation.js" as Navigation

Dialog {
    id: dialog
    required property real readerWidth
    required property int pageCount
    required property int readerPage
    required property string signature
    signal lookupRequested()
    signal pageChosen(int page)

    property var labels: null
    property string lookupError: ""
    readonly property bool ready: labels !== null
    readonly property bool hasLabels: ready && labels.some(label => !!label.trim())
    readonly property bool physical: mode.currentIndex === 1
    readonly property var candidates: ready
        ? Navigation.pageCandidates(labels, pageCount, query.text, physical) : []
    property int chosen: -1
    readonly property int destination: candidates.length === 1 ? candidates[0]
                                     : candidates.includes(chosen) ? chosen : -1

    title: "定位页面"
    anchors.centerIn: Overlay.overlay
    width: Math.min(readerWidth - 32, 465)
    modal: true

    // Look up fresh metadata on explicit demand, with no impact on first paint.
    onAboutToShow: {
        mode.currentIndex = 0
        lookupRequested()
    }
    onOpened: query.forceActiveFocus()
    onClosed: {
        query.clear()
        labels = null
        chosen = -1
        lookupError = ""
    }

    function finishLookup(reply, error) {
        if (!visible)
            return
        labels = error ? null : Navigation.checkedLabels(reply, signature, pageCount)
        if (!ready)
            lookupError = error || "页码标签和当前文档不一致，请重新打开 PDF。"
        else if (!hasLabels)
            mode.currentIndex = 1
    }

    function jump() {
        if (!visible || !ready || !Navigation.validPage(destination, pageCount))
            return
        pageChosen(destination)
        close()
    }

    contentItem: ColumnLayout {
        spacing: 10
        Label {
            Layout.fillWidth: true
            textFormat: Text.PlainText
            elide: Text.ElideRight
            text: "当前第 " + (dialog.readerPage + 1) + " / " + dialog.pageCount + " 页"
                + (dialog.hasLabels ? "   ·   标签：" + (dialog.labels[dialog.readerPage]?.trim() || "空白") : "")
        }
        RowLayout {
            ComboBox {
                id: mode
                objectName: "pdfLocateMode"
                model: ["PDF 页标签", "实际页序"]
                enabled: dialog.hasLabels
                Accessible.name: "定位方式"
                onCurrentIndexChanged: dialog.chosen = -1
            }
            TextField {
                id: query
                objectName: "pdfLocateQuery"
                Layout.fillWidth: true
                maximumLength: 512
                placeholderText: dialog.physical ? "输入 1 至 " + dialog.pageCount : "例如 ii、1 或 A-3"
                Accessible.name: dialog.physical ? "实际页序" : "页码标签，区分大小写"
                enabled: !dialog.lookupError
                onTextChanged: dialog.chosen = -1
                onAccepted: dialog.jump()
            }
        }
        Label {
            objectName: "pdfLocateStatus"
            Layout.fillWidth: true
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            color: Theme.secondary
            text: dialog.lookupError || (!dialog.ready ? "正在读取 PDF 页码标签…"
                : !query.text.trim() ? (!dialog.hasLabels ? "此文档没有可用的页码标签，请按实际页序定位。"
                    : dialog.physical ? "从文档第一页开始计数，包含封面和目录。"
                    : "按 PDF 内置标签精确匹配，区分大小写，不识别页脚图片。")
                : !dialog.candidates.length ? (dialog.physical ? "请输入范围内的整数页码。"
                    : "没有匹配的标签。请检查大小写，或改用实际页序。")
                : dialog.destination >= 0 ? "将前往文档第 " + (dialog.destination + 1) + " 页。"
                : "有 " + dialog.candidates.length + " 页使用相同标签，请选择实际页序。")
        }
        ComboBox {
            id: choices
            objectName: "pdfLocateChoices"
            Layout.fillWidth: true
            visible: dialog.candidates.length > 1
            model: dialog.candidates.map(page => "文档第 " + (page + 1) + " 页")
            currentIndex: dialog.candidates.indexOf(dialog.chosen)
            displayText: dialog.chosen >= 0 ? "文档第 " + (dialog.chosen + 1) + " 页" : "选择实际页序"
            Accessible.name: "同名标签所在的实际页面"
            onActivated: index => dialog.chosen = dialog.candidates[index]
        }
        RowLayout {
            Item { Layout.fillWidth: true }
            GlowButton { text: "取消"; onClicked: dialog.reject() }
            GlowButton {
                objectName: "pdfLocateGo"
                text: "前往"
                primary: true
                enabled: dialog.destination >= 0
                onClicked: dialog.jump()
            }
        }
    }
}
