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
    required property var bookmarkReview
    required property var annotationReview
    required property bool reviewValid
    property string initialReviewKind: ""
    signal selectionReady(var pages, bool bundle, string kind)
    readonly property string reviewKind: modeCombo.currentIndex === 2 ? "bookmarks"
                                         : modeCombo.currentIndex === 3 ? "annotations" : ""
    readonly property var review: reviewKind === "bookmarks" ? bookmarkReview
                                  : reviewKind === "annotations" ? annotationReview : null
    readonly property string reviewLabel: reviewKind === "bookmarks" ? "书签" : "批注"
    readonly property var selection: {
        if (review && !reviewValid)
            return {pages: [], error: "复习范围已变化，请关闭后重新选页。"}
        if (review && !review.pages.length)
            return {pages: [], error: "当前筛选没有匹配的本次" + reviewLabel + "。"}
        if (modeCombo.currentIndex === 1 && !bookmarkedPages.length)
            return {pages: [], error: "暂无本次新增书签。"}
        const text = modeCombo.currentIndex === 0 ? pageList.text
                   : PageSelection.format(review ? review.pages : bookmarkedPages)
        return PageSelection.parse(text, pageCount, 250)
    }

    title: "另存选定页"
    anchors.centerIn: parent
    width: Math.min(readerWidth - 32, 490)
    modal: true
    onAboutToShow: {
        modeCombo.currentIndex = initialReviewKind === "bookmarks" ? 2 : initialReviewKind === "annotations" ? 3 : 0
        pageList.text = String(readerPage + 1)
    }
    onOpened: {
        if (modeCombo.currentIndex === 0) {
            pageList.forceActiveFocus()
            pageList.selectAll()
        } else {
            modeCombo.forceActiveFocus()
        }
    }

    function finish(bundle) {
        if (selection.error || !selection.pages.length)
            return
        selectionReady(selection.pages, bundle, reviewKind)
        close()
    }

    contentItem: ColumnLayout {
        ComboBox {
            id: modeCombo
            objectName: "pdfPageSubsetMode"
            Layout.fillWidth: true
            model: ["输入页码范围", "本次新增书签所在页", "书签复习页（按当前筛选）", "批注复习页（按当前筛选）"]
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
            onAccepted: dialog.finish(false)
        }
        Label {
            objectName: "pdfPageSubsetSummary"
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            maximumLineCount: 3
            elide: Text.ElideRight
            textFormat: Text.PlainText
            text: dialog.selection.error ? dialog.selection.error
                  : "共 " + dialog.selection.pages.length + " 页：" + PageSelection.format(dialog.selection.pages)
        }
        Label {
            Layout.fillWidth: true
            color: Theme.secondary
            wrapMode: Text.Wrap
            text: "按原页序去重，不改原 PDF。另存 PDF 只复制页面。"
                + (dialog.review ? "复习包另附页码对照和筛选命中的 " + dialog.review.items.length
                    + " 条" + dialog.reviewLabel + "，不包含其他笔记。"
                    : "复习包另附选中页的全部本次笔记和页码对照。")
        }
        RowLayout {
            Item { Layout.fillWidth: true }
            GlowButton { text: "取消"; onClicked: dialog.reject() }
            GlowButton {
                objectName: "pdfSaveReviewBundle"
                text: "导出复习包"
                enabled: !dialog.selection.error && dialog.selection.pages.length > 0
                onClicked: dialog.finish(true)
            }
            GlowButton {
                objectName: "pdfSavePageSubset"
                text: "另存 PDF"
                primary: true
                enabled: !dialog.selection.error && dialog.selection.pages.length > 0
                onClicked: dialog.finish(false)
            }
        }
    }
}
