pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Dialog {
    id: searchScopeDialog
    objectName: "pdfSearchScopeDialog"
    anchors.centerIn: Overlay.overlay
    width: Math.min(readerWidth - 32, 480)
    title: "PDF 搜索范围"
    modal: true

    required property real readerWidth
    required property int pageCount
    required property int currentPage
    required property int initialStartPage
    required property int initialEndPage
    required property bool initialWholeWord
    signal scopeSelected(int startPage, int endPage, bool wholeWord)

    function applyScope(allPages) {
        if (!visible || pageCount < 1)
            return
        const start = scopeStart.value - 1
        const end = scopeEnd.value - 1
        if (!allPages && (start < 0 || start > end || end >= pageCount))
            return
        scopeSelected(allPages ? -1 : start, allPages ? -1 : end, scopeWholeWord.checked)
        close()
    }

    onAboutToShow: {
        scopeStart.value = initialStartPage + 1
        scopeEnd.value = initialEndPage + 1
        scopeWholeWord.checked = initialWholeWord
    }
    contentItem: ColumnLayout {
        RowLayout {
            Label { text: "从" }
            SpinBox {
                id: scopeStart
                objectName: "pdfSearchScopeStart"
                from: 1
                to: Math.max(1, searchScopeDialog.pageCount)
                editable: true
                Accessible.name: "搜索起始页"
            }
            Label { text: "到" }
            SpinBox {
                id: scopeEnd
                objectName: "pdfSearchScopeEnd"
                from: 1
                to: Math.max(1, searchScopeDialog.pageCount)
                editable: true
                Accessible.name: "搜索结束页"
            }
            Label { text: "页" }
            GlowButton {
                text: "当前页"
                compact: true
                onClicked: {
                    scopeStart.value = searchScopeDialog.currentPage + 1
                    scopeEnd.value = scopeStart.value
                }
            }
        }
        Label {
            Layout.fillWidth: true
            visible: scopeStart.value > scopeEnd.value
            text: "起始页不能超过结束页。"
            color: Theme.secondary
            wrapMode: Text.Wrap
        }
        CheckBox {
            id: scopeWholeWord
            objectName: "pdfSearchScopeWholeWord"
            text: "整词匹配（适合英文）"
        }
        RowLayout {
            Item { Layout.fillWidth: true }
            GlowButton { text: "取消"; compact: true; onClicked: searchScopeDialog.close() }
            GlowButton {
                objectName: "pdfSearchScopeAll"
                text: "恢复全文"
                compact: true
                onClicked: searchScopeDialog.applyScope(true)
            }
            GlowButton {
                objectName: "pdfSearchScopeApply"
                text: "应用范围"
                compact: true
                primary: true
                enabled: scopeStart.value <= scopeEnd.value
                onClicked: searchScopeDialog.applyScope(false)
            }
        }
    }
}
