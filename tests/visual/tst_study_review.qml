import QtQuick
import QtQuick.Controls
import QtTest
import "../../desktop/qml" as C

// Exercise the real review controls and state changes. The production
// controller, OCR and atomic TXT write run under --verify-study-archive.
Item {
    width: 700; height: 530
    QtObject {
        id: backend
        property bool inspecting: false
        function studyReviewPreview(request) {
            return {text: request.rows.map(row => row.index).join(","), stamp: JSON.stringify(request)}
        }
    }
    ApplicationWindow {
        id: win
        width: 690; height: 520; visible: true
        C.StudyReview {
            id: deck
            controller: backend
            libraryId: "A"
            revision: "initial"
            hits: [
                {path: "/first/一.pdf", name: "一.pdf", page: 3, excerpt: "A.x and a.X are not abx."},
                {path: "/first/一.pdf", name: "一.pdf", page: 4, excerpt: "A.X"},
                {path: "/second/三.txt", name: "三.txt", excerpt: "片段已截断"}
            ]
            keyword: "a.x"
            selectedRows: [0, 1, 2]
            partial: true
            batchOnly: false
        }
    }
    TestCase {
        name: "StudyReview"
        when: windowShown
        function init() {
            deck.selectedRows = [0, 1, 2]
            deck.revision = "current"
            deck.begin()
            tryCompare(deck, "opened", true)
        }
        function cleanup() {
            deck.revision = ""
            tryCompare(deck, "visible", false)
            compare(deck.hardRows, [])
            compare(deck.completed, [])
            compare(deck.playOrder, [])
            compare(deck.round, null)
            C.Theme.dark = true
        }
        function tap(name) {
            const item = findChild(win, name)
            verify(!!item && item.visible && item.enabled, name)
            verify(waitForPolish(win))
            mouseClick(item)
        }
        function test_exercise() {
            tap("studyPractice")
            compare(deck.exercise, "［　　］ and ［　　］ are not abx.")
            tap("revealStudyItem")
            compare(findChild(win, "studyReviewText").text, deck.hits[0].excerpt)
            tap("previousStudyItem")
            verify(!deck.revealed)
            compare(findChild(win, "studyReviewText").text, "")
            tap("revealStudyItem")
            compare(findChild(win, "studyReviewText").text, deck.hits[2].excerpt)
            tap("nextStudyItem")
            compare(deck.index, 0)
            verify(!deck.revealed)
        }
        function test_remaining() {
            tap("markStudyItem")
            compare(deck.index, 1)
            compare(deck.documentNumber, 1)
            tap("studyRemaining")
            compare(deck.rows, [1, 2])
            tap("markStudyItem")
            compare(deck.index, 2)
            compare(deck.documentNumber, 1)
            tap("previewStudyList")
            compare(deck.reviewed.text, "2")
            deck.resetPreview()
            tap("markStudyItem")
            compare(deck.doneCount, 3)
            verify(!findChild(win, "previewStudyList").enabled)
            tap("studyRemaining")
            tap("markStudyItem")
            compare(deck.doneCount, 2)
        }
        function test_hardAndRemaining() {
            tap("studyPractice")
            tap("markStudyHard")
            compare(deck.index, 0)
            compare(deck.doneCount, 0)
            tap("revealStudyItem")
            tap("studyHardOnly")
            compare(deck.rows, [0])
            verify(!deck.revealed)
            verify(!findChild(win, "studyItemHeading").text.includes(deck.hits[0].name))
            tap("studyRemaining")
            tap("markStudyItem")
            compare(deck.rows, [])
            compare(deck.hardCount, 1)
            verify(deck.retryHard && !findChild(win, "previewStudyList").enabled)
            tap("studyResetFilter")
            verify(deck.hardOnly && !deck.remaining && deck.done && deck.hard)
            tap("markStudyHard")
            compare(deck.rows, [])
            verify(!deck.retryHard && !findChild(win, "markStudyHard").visible)
            tap("studyResetFilter")
            compare(deck.rows, [0, 1, 2])
            compare(deck.doneCount, 1)
            compare(deck.hardCount, 0)
        }
        function test_shuffledSubsetExport() {
            tap("markStudyHard")
            tap("previousStudyItem")
            tap("markStudyHard")
            tap("studyHardOnly")
            tap("studyPractice")
            tap("revealStudyItem")
            tap("studyShuffle")
            compare(deck.rows, [2, 0])
            compare(deck.documentNumber, 2)
            verify(!deck.revealed)
            compare(findChild(win, "studyReviewText").text, "")
            tap("markStudyItem")
            compare(deck.index, 0)
            compare(deck.documentNumber, 1)
            tap("revealStudyItem")
            tap("previewStudyList")
            compare(deck.reviewed.text, "0,2")
            compare(deck.selection(), {library:"A", revision:"current", names:false, excerpts:false,
                rows:[{index:0, done:false}, {index:2, done:true}]})
            deck.resetPreview()
            verify(!deck.revealed && deck.shuffled && deck.index === 0)
            tap("studyRemaining")
            compare(deck.rows, [0])
            tap("studyRemaining")
            compare(deck.rows, [2, 0])
            tap("studyShuffle")
            compare(deck.rows, [0, 2])
            compare(deck.selectedRows, [0, 1, 2])
            compare(deck.completed, [2])
            compare(deck.hardCount, 2)
        }
        function test_advanceByPosition() {
            // An unreviewed lower ID precedes a higher ID in this permutation.
            deck.playOrder = [1, 0, 2]
            tap("markStudyItem")
            compare(deck.index, 0)
            tap("markStudyItem")
            compare(deck.index, 2)
            tap("markStudyItem")
            compare(deck.doneCount, 3)
            tap("studyShuffle")
            verify(!deck.shuffled && deck.index === 0 && deck.done)
        }
        function test_rounds() {
            deck.playOrder = [2, 0, 1]
            tap("startStudyRound")
            verify(!deck.practice && deck.masking)
            compare(deck.index, 2)
            const body = findChild(win, "studyReviewText")
            const summary = findChild(win, "studyRoundSummary")
            compare(body.text, "") // truncated excerpt must not show the answer
            verify(!findChild(win, "studyItemHeading").text.includes("三.txt"))
            verify(!findChild(win, "studyKnew").visible && !findChild(win, "studyForgot").visible)
            deck.rate(true)
            compare(deck.round.answered, 0)
            tap("revealStudyItem")
            compare(body.text, deck.hits[2].excerpt)
            tap("revealStudyItem")
            verify(!findChild(win, "studyForgot").visible)
            tap("revealStudyItem")
            tap("studyForgot")
            compare(body.text, "［　　］ and ［　　］ are not abx.")
            verify(!deck.revealed)
            tap("revealStudyItem")
            tap("studyKnew")
            tap("revealStudyItem")
            tap("studyForgot")
            verify(summary.visible && !body.visible && !findChild(win, "revealStudyItem").visible)
            verify(summary.text.includes("记得 1 条") && summary.text.includes("没记住 2 条"))
            compare(deck.index, -1)
            tap("retryStudyMisses")
            compare(deck.round, {number:2, order:[2, 1], answered:0, missed:[]})
            verify(!deck.revealed && !summary.visible && body.visible)
            tap("revealStudyItem")
            tap("studyKnew")
            tap("revealStudyItem")
            tap("studyForgot")
            tap("retryStudyMisses")
            compare(deck.round, {number:3, order:[1], answered:0, missed:[]})
            tap("revealStudyItem")
            tap("studyKnew")
            verify(summary.text.includes("没记住 0 条") && !findChild(win, "retryStudyMisses").visible)
            tap("exitStudyRound")
            compare(deck.round, null)
            verify(!deck.practice && !deck.revealed && !deck.doneCount && !deck.hardCount)
            compare(body.text, deck.hits[2].excerpt)
        }
        function test_roundScopeAndExport() {
            tap("markStudyHard")
            tap("nextStudyItem")
            tap("markStudyItem")
            tap("markStudyHard")
            tap("studyHardOnly")
            tap("studyRemaining")
            tap("studyShuffle")
            tap("nextStudyItem")
            tap("studyPractice")
            tap("revealStudyItem")
            const before = deck.selection()
            compare(deck.index, 0)
            tap("startStudyRound")
            compare(deck.round.order, [2, 0])
            verify(!deck.revealed && deck.index === 2)
            for (const name of ["studyShuffle", "markStudyItem", "markStudyHard", "studyRemaining",
                                "studyHardOnly", "previousStudyItem", "previewStudyList", "visitStudyHit"])
                verify(!findChild(win, name).visible, name)
            tap("revealStudyItem")
            tap("studyForgot")
            tap("revealStudyItem")
            tap("exitStudyRound")
            verify(!deck.revealed && deck.practice && deck.shuffled && deck.hardOnly && deck.remaining)
            compare(deck.index, 0)
            compare(deck.hardRows, [0, 2])
            compare(deck.completed, [1])
            compare(deck.selection(), before)
            tap("previewStudyList")
            verify(!findChild(win, "startStudyRound").visible)
            compare(deck.reviewed.text, "0,2")
        }
        function test_roundInvalidation() {
            tap("studyHardOnly")
            verify(!findChild(win, "startStudyRound").enabled)
            tap("studyHardOnly")
            tap("startStudyRound")
            tap("revealStudyItem")
            tap("studyForgot")
            deck.selectedRows = [1, 2]
            compare(deck.round, null)
            tap("startStudyRound")
            compare(deck.round, {number:1, order:[1, 2], answered:0, missed:[]})
            tap("revealStudyItem")
            deck.close()
            tryCompare(deck, "visible", false)
            compare(deck.round, null)
            deck.begin()
            tryCompare(deck, "opened", true)
            tap("startStudyRound")
            verify(!deck.revealed)
            deck.revision = "replacement"
            tryCompare(deck, "visible", false)
            compare(deck.round, null)
        }
        function test_changeSelection() {
            tap("markStudyHard")
            tap("markStudyItem")
            tap("studyPractice")
            tap("studyShuffle")
            tap("previewStudyList")
            tap("studyIncludeExcerpts")
            deck.selectedRows = [1, 2]
            verify(!deck.previewing && !deck.ready && !deck.includeExcerpts && !deck.shuffled)
            compare(deck.reviewed, {})
            compare(deck.hardCount, 0)
            compare(deck.doneCount, 0)
            compare(deck.rows, [1, 2])
            deck.close()
            tryCompare(deck, "visible", false)
            deck.selectedRows = [0, 2]
            deck.begin()
            tryCompare(deck, "opened", true)
            verify(deck.hard && deck.done && deck.practice && !deck.revealed)
            compare(deck.rows, [0, 2])
            compare(deck.hardCount, 1)
        }
        function test_narrowKeyboard_data() {
            return [{tag:"light", dark:false}, {tag:"dark", dark:true}]
        }
        function test_narrowKeyboard(data) {
            C.Theme.dark = data.dark
            win.width = 684
            win.height = 510
            win.requestActivate()
            tryCompare(win, "active", true)
            verify(waitForPolish(win))
            for (const name of ["studyHardOnly", "studyShuffle", "markStudyHard", "startStudyRound", "previewStudyList"]) {
                const button = findChild(win, name)
                const point = button.mapToItem(deck.contentItem, button.width, button.height)
                verify(point.x <= deck.contentItem.width + 1 && point.y <= deck.contentItem.height + 1, name)
                verify(button.width >= button.implicitWidth - 1, name)
            }
            const mark = findChild(win, "markStudyHard")
            mark.forceActiveFocus()
            tryCompare(mark, "activeFocus", true)
            keyClick(Qt.Key_Space)
            verify(deck.hard)
            findChild(win, "studyHardOnly").forceActiveFocus()
            keyClick(Qt.Key_Space)
            compare(deck.rows, [0])
            keyClick(Qt.Key_Space)
            compare(deck.rows, [0, 1, 2])
        }
        function test_privateByDefault() {
            tap("previewStudyList")
            verify(!deck.includeNames && !deck.includeExcerpts)
            tap("studyIncludeNames")
            tap("studyIncludeExcerpts")
            verify(deck.includeNames && deck.includeExcerpts)
            deck.close()
            tryCompare(deck, "visible", false)
            deck.begin()
            tryCompare(deck, "opened", true)
            verify(!deck.ready && !deck.includeNames && !deck.includeExcerpts)
            compare(deck.reviewed, {})
        }
    }
}
