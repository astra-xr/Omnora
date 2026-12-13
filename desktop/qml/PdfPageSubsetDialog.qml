pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "PdfPageSelection.js" as PageSelection

Dialog {
    id: dialog
    required property real readerWidth
    required property int pageCount
    required property int readerPage
    required property var bookmarkedPages
    signal selectionReady(var pages)
    signal bundleReady(var pages)
    readonly property var selection: PageSelection.parse(
        modeCombo.currentIndex === 1 ? PageSelection.format(bookmarkedPages) : pageList.text,
        pageCount, 250)

    title: "另存选定页"
    anchors.centerIn: parent
    width: Math.min(readerWidth - 32, 490)
    modal: true
    onAboutToShow: {
        modeCombo.currentIndex = 0
        pageList.text = String(readerPage + 1)
    }
    onOpened: {
        pageList.forceActiveFocus()
        pageList.selectAll()
    }

    function finish() {
        if (selection.error || !selection.pages.length)
            return
        selectionReady(selection.pages)
        close()
    }

    contentItem: ColumnLayout {
        ComboBox {
            id: modeCombo
            objectName: "pdfPageSubsetMode"
            Layout.fillWidth: true
            model: ["输入页码范围", "本次新增书签所在页"]
            Accessible.name: "选页方式"
        }
        TextField {
            id: pageList
            objectName: "pdfPageSubsetText"
            Layout.fillWidth: true
            visible: modeCombo.currentIndex === 0
            maximumLength: 4000
            placeholderText: "例如 1,3-5,9"
            Accessible.name: "另存页码，从第 1 页起"
            onAccepted: dialog.finish()
        }
        Label {
            objectName: "pdfPageSubsetSummary"
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            maximumLineCount: 3
            elide: Text.ElideRight
            textFormat: Text.PlainText
            text: dialog.selection.error
                  ? (modeCombo.currentIndex === 1 && !dialog.bookmarkedPages.length ? "暂无本次新增书签。" : dialog.selection.error)
                  : "共 " + dialog.selection.pages.length + " 页：" + PageSelection.format(dialog.selection.pages)
        }
        Label {
            Layout.fillWidth: true
            color: Theme.secondary
            wrapMode: Text.Wrap
            text: "按原页序另存，重复页自动去除。另存 PDF 只复制页面。复习包另附本次笔记和页码对照；两者都不改原 PDF。"
        }
        RowLayout {
            Item { Layout.fillWidth: true }
            GlowButton { text: "取消"; onClicked: dialog.reject() }
            GlowButton {
                objectName: "pdfSaveReviewBundle"
                text: "导出复习包"
                enabled: !dialog.selection.error && dialog.selection.pages.length > 0
                onClicked: {
                    dialog.bundleReady(dialog.selection.pages)
                    dialog.close()
                }
            }
            GlowButton {
                objectName: "pdfSavePageSubset"
                text: "另存 PDF"
                primary: true
                enabled: !dialog.selection.error && dialog.selection.pages.length > 0
                onClicked: dialog.finish()
            }
        }
    }
}
