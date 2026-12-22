import QtQuick
import QtQuick.Controls
import QtTest
import "../../desktop/qml" as C

Item {
    id: stage
    width: 684
    height: 510
    property bool slowEntry: false
    property string token: ""
    property var effects: []
    Loader {
        id: opener
        sourceComponent: C.InputBatchReview {
            revision: stage.token
            enter: Transition {
                NumberAnimation { property: "opacity"; from:0; to:1; duration:stage.slowEntry ? 700 : 0 }
            }
            onConfirmed: revision => stage.effects = stage.effects.concat([["confirm", revision, visible]])
            onEditRequested: revision => stage.effects = stage.effects.concat([["edit", revision, visible]])
            onCancelled: stage.effects = stage.effects.concat([["cancel", visible]])
        }
    }
    readonly property var review: opener.item

    TestCase {
        name: "InputBatchReview"
        when: windowShown
        function part(name) {
            const item = findChild(review, name)
            verify(item !== null, name)
            return item
        }
        function plan(revision = stage.token) {
            return {kind:"activate", revision, toolTitle:"PDF 合并", originalCount:35, includedCount:20,
                    excludedCount:15, addedCount:0, notice:"当前只按可确认的文件类型核对。",
                    included:Array.from({length:16}, (_, i) => ({name:i === 0 ?
                        "<img src='file:///not-a-preview.png'>同名.pdf" : "同名.pdf",ordinal:i + 2})),
                    excluded:Array.from({length:15}, (_, i) => ({name:"未使用" + (i + 1) + ".png", ordinal:i + 21}))}
        }
        function init() {
            stage.token = "fresh"
            stage.effects = []
            C.Theme.dark = true
        }
        function cleanup() {
            stage.slowEntry = false
            if (review.visible) review.close()
            tryCompare(review, "visible", false)
            verify(!review.proposal.revision)
            C.Theme.dark = true
        }
        function test_countsAndExplicitConfirm() {
            const model = plan()
            review.show(model)
            tryCompare(review, "opened", true)
            verify(review.width > 620 && review.height > 435)
            compare(part("inputBatchCounts").text, "原始选择 35 项 · 本批使用 20 项 · 暂不使用 15 项")
            const use = part("inputBatchIncluded"), skip = part("inputBatchExcluded")
            tryCompare(use, "count", 16)
            compare(skip.count, 15)
            const overflow = part("inputBatchIncludedOverflow")
            verify(overflow.visible)
            compare(overflow.text, "仅预览前 16 项，另有 4 项")
            verify(!part("inputBatchExcludedOverflow").visible)
            tryVerify(() => !!use.itemAtIndex(0))
            const first = use.itemAtIndex(0)
            compare(first.textFormat, Text.PlainText)
            verify(first.text.startsWith("2. <img"))
            model.included[0].name = "不应替换已核对的预览"
            compare(review.proposal.included[0].name, "<img src='file:///not-a-preview.png'>同名.pdf")
            compare(stage.effects, [])
            verify(part("confirmInputBatch").enabled)
            mouseClick(part("confirmInputBatch"))
            tryCompare(review, "visible", false)
            compare(stage.effects, [["confirm", "fresh", false]])
        }
        function test_escapeAndStale() {
            review.show(plan())
            tryCompare(review, "opened", true)
            const cancel = part("cancelInputBatch")
            tryCompare(cancel, "activeFocus", true)
            stage.token = "new"
            verify(review.stale && !part("confirmInputBatch").enabled)
            verify(!review.confirmReview())
            verify(part("inputBatchNotice").text.includes("已变化"))
            stage.token = "fresh"
            verify(review.stale) // A preview is not re-approved merely by reverting the workspace.
            keyClick(Qt.Key_Escape)
            tryCompare(review, "visible", false)
            compare(stage.effects, [["cancel", false]])
        }
        function test_editIsNotConfirmAndNeverOfferedForAutomatic() {
            review.show(plan()); tryCompare(review,"opened",true)
            verify(!part("editInputBatchSelection").visible); verify(!review.confirmReview(true))
            mouseClick(part("cancelInputBatch")); tryCompare(review,"visible",false)
            const model=plan(); model.manual=true; review.show(model); tryCompare(review,"opened",true)
            verify(part("editInputBatchSelection").enabled); mouseClick(part("editInputBatchSelection"))
            tryCompare(review,"visible",false); compare(stage.effects,[["cancel",false],["edit","fresh",false]])
            review.show(model); tryCompare(review,"opened",true); stage.token="changed"
            verify(!part("editInputBatchSelection").enabled); verify(!review.confirmReview(true))
        }
        function test_editFocusDuringEntrance() {
            stage.slowEntry = true; const model=plan(); model.manual=true
            review.show(model)
            const cancel=part("cancelInputBatch"), back=part("editInputBatchSelection")
            tryVerify(()=>cancel.activeFocus && back.width>20,250)
            keyClick(Qt.Key_Backtab, Qt.ShiftModifier)
            verify(review.visible && !review.opened)
            verify(back.activeFocus, "Shift+Tab from cancel reaches edit during entrance")
            tryCompare(review,"opened",true)
            verify(back.activeFocus, "opening animation must not send focus back to cancel")
            keyClick(Qt.Key_Space); tryCompare(review,"visible",false)
            compare(stage.effects,[["edit","fresh",false]])
        }
        function test_keepEmptyRequiresConfirmation() {
            stage.token = "empty-kept"
            const keep = {kind:"keep", revision:"empty-kept", originalCount:3, includedCount:0,
                          excludedCount:0, addedCount:0, included:[], excluded:[]}
            review.show(keep)
            tryCompare(review, "opened", true)
            compare(part("inputBatchCounts").text, "当前队列 0 项 · 原始选择快照 3 项")
            compare(part("confirmInputBatch").text, "留用空队列")
            verify(part("confirmInputBatch").enabled)
            keyClick(Qt.Key_Escape)
            tryCompare(review, "visible", false)
            compare(stage.effects, [["cancel", false]])
            review.show(keep)
            tryCompare(review, "opened", true)
            mouseClick(part("confirmInputBatch"))
            tryCompare(review, "visible", false)
            compare(stage.effects, [["cancel", false], ["confirm", "empty-kept", false]])
        }
        function test_restoreAndValidation() {
            C.Theme.dark = false
            stage.token = "restore"
            review.show({kind:"restore", revision:"restore", originalCount:3, includedCount:4, addedCount:1, excludedCount:0,
                         included:[{name:"1.pdf", ordinal:1},{name:"2.png",ordinal:2},{name:"3.pdf",ordinal:3},
                                   {name:"新增.xlsx",ordinal:4}], excluded:[]})
            tryCompare(review, "opened", true)
            compare(part("inputBatchCounts").text, "恢复后 4 项 · 原始选择 3 项 · 保留新增 1 项")
            compare(part("inputBatchIncluded").count, 4)
            verify(!part("inputBatchExcluded").visible)
            compare(part("confirmInputBatch").text, "恢复 4 项输入")
            part("confirmInputBatch").forceActiveFocus()
            keyClick(Qt.Key_Space)
            tryCompare(review, "visible", false)
            compare(stage.effects, [["confirm", "restore", false]])
            review.show(Object.assign(plan("restore"), {included:[]}))
            tryCompare(review, "opened", true)
            verify(!review.validPlan)
            verify(!review.confirmReview())
            mouseClick(part("cancelInputBatch"))
            tryCompare(review, "visible", false)
            compare(stage.effects, [["confirm", "restore", false], ["cancel", false]])
        }
    }
}
