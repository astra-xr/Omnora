import QtQuick
import QtQuick.Controls
import QtTest
import "../../desktop/qml" as C

Item {
    id: stage
    width: 740
    height: 538
    property string token: "first"
    property var applied: []
    property string sourcePath: "/fixtures/私密目录/工作表.csv"
    readonly property string fingerprint: "b".repeat(64)
    readonly property var fixture: ["地区", "  城市 ", "销售,额", "精确\t列\r\n名😀",
                                     "<img src=\"file:///not-a-preview.png\">", "A\u202EB"]
    QtObject {
        id: assist
        property bool busy: false
        property var calls: []
        property int cancelled: 0
        signal ready(string kind, int requestId, var result, string error)
        function previewCsv(path, encoding, delimiter, requestId, expectedRevision) {
            busy = true
            calls = calls.concat([[path, encoding, delimiter, requestId, expectedRevision]])
        }
        function cancel() { busy = false; ++cancelled }
        function reply(headers = stage.fixture, rev = stage.fingerprint, error = "", kind = "csv",
                       id = calls[calls.length - 1][3]) {
            busy = false
            ready(kind, id, {headers, revision: rev, encoding: "UTF-8", delimiter: "逗号"}, error)
        }
    }

    Loader {
        id: opener
        sourceComponent: C.CsvColumnGuide {
            service: assist
            currentRevision: stage.token
            onConfirmed: (value, revision) => stage.applied =
                stage.applied.concat([{value, revision, open: visible}])
        }
    }
    readonly property var guide: opener.item

    TestCase {
        name: "CsvColumnGuide"
        when: windowShown
        function part(name) {
            const obj = findChild(guide, name)
            verify(obj !== null, name)
            return obj
        }
        function start(value, spec = {mode: "array", min: 1, max: 16}) {
            verify(guide.show(stage.sourcePath, "UTF-8", "按扩展名", value, spec, stage.token))
            tryCompare(guide, "opened", true)
            verify(guide.loading)
            compare(assist.calls[0].slice(0, 3), [stage.sourcePath, "UTF-8", "按扩展名"])
            compare(assist.calls[0][4], "")
            verify(!guide.canConfirm)
            assist.reply()
            verify(!guide.loading)
        }
        function expectValue(value) {
            verify(guide.confirmChoice())
            verify(guide.verifying)
            const last = assist.calls[assist.calls.length - 1]
            compare(last.slice(0, 3), [stage.sourcePath, "UTF-8", "按扩展名"])
            compare(last[4], stage.fingerprint)
            verify(last[3] !== assist.calls[0][3])
            compare(stage.applied.length, 0)
            assist.reply()
            tryCompare(guide, "visible", false)
            compare(stage.applied, [{value, revision: stage.token, open: false}])
        }
        function init() {
            stage.width = 740
            stage.height = 538
            stage.token = "t1"
            stage.applied = []
            assist.calls = []
            assist.busy = false
            assist.cancelled = 0
            C.Theme.dark = true
        }
        function cleanup() {
            if (guide.visible) guide.close()
            tryCompare(guide, "visible", false)
            compare(guide.headers, [])
            compare(guide.selected, [])
        }
        function test_orderExactAndNoImplicitSubmission() {
            start(JSON.stringify([stage.fixture[1]]))
            compare(guide.selected, [stage.fixture[1]])
            const list = part("csvColumnChoices")
            tryCompare(list, "count", stage.fixture.length)
            tryVerify(() => !!list.itemAtIndex(2))
            const literal = list.itemAtIndex(1)
            verify(literal.text.includes("␠␠城市␠"))
            const escaped = list.itemAtIndex(5)
            if (escaped) verify(escaped.text.includes("\\u{202E}"))
            const filter = part("csvColumnSearch")
            verify(!!filter)
            filter.text = "精确"
            tryCompare(list, "count", 1)
            tryVerify(() => !!list.itemAtIndex(0))
            mouseClick(list.itemAtIndex(0))
            compare(guide.selected, [stage.fixture[1], stage.fixture[3]])
            compare(stage.applied.length, 0)
            mouseClick(part("csvColumnUp"))
            compare(guide.selected, [stage.fixture[3], stage.fixture[1]])
            mouseClick(part("csvColumnDown"))
            verify(guide.moveSelected(1, -1))
            expectValue(JSON.stringify([stage.fixture[3], stage.fixture[1]]))
        }
        function test_missingColumnsRequireExplicitRemoval() {
            start(JSON.stringify(["找不到的列", stage.fixture[0]]))
            verify(guide.missingSelection && !guide.canConfirm)
            compare(guide.selected, ["找不到的列", stage.fixture[0]])
            verify(part("csvColumnStatus").text.includes("不在当前表头"))
            verify(guide.chooseColumn(2))
            verify(!guide.confirmChoice())
            verify(guide.removeSelected(0))
            expectValue(JSON.stringify([stage.fixture[0], stage.fixture[2]]))
        }
        function test_malformedRequiresExplicitReset() {
            start('["地区","地区"]')
            verify(guide.malformed && !guide.canConfirm)
            verify(!guide.chooseColumn(2))
            mouseClick(part("csvColumnClear"))
            compare(guide.selected, [])
            verify(!guide.malformed && !guide.canConfirm)
            verify(guide.chooseColumn(2))
            expectValue(JSON.stringify([stage.fixture[2]]))
        }
        function test_optionalSemantics_data() {
            return [
                {tag: "optional-sum", spec: {mode: "single", min: 0, max: 1}, current: stage.fixture[0], expected: ""},
                {tag: "fixed-columns", spec: {mode: "array", min: 0, max: 512}, current: "[\"地区\"]", expected: "[]"},
                {tag: "right-inherit", spec: {mode: "array", min: 2, max: 2, emptyValue: "", followHint: "留空沿用左表"},
                    current: "[\"地区\",\"销售,额\"]", expected: ""}
            ]
        }
        function test_optionalSemantics(data) {
            start(data.current, data.spec)
            verify(guide.canConfirm)
            verify(guide.clearSelection())
            expectValue(data.expected)
        }
        function test_rightArityAndExplicitMalformedEmpty() {
            start("[]", {mode: "array", min: 2, max: 2, emptyValue: ""})
            verify(guide.malformed)
            verify(!guide.canConfirm)
            verify(guide.clearSelection())
            verify(guide.canConfirm)
            verify(guide.chooseColumn(0) && !guide.canConfirm)
            verify(guide.chooseColumn(1) && guide.canConfirm)
            verify(!guide.chooseColumn(2))
            expectValue(JSON.stringify([stage.fixture[0], stage.fixture[1]]))
        }
        function test_singleRetainsWhitespace() {
            start(stage.fixture[1], {mode: "single", min: 0, max: 1})
            verify(guide.chooseColumn(3))
            compare(guide.selected, [stage.fixture[3]])
            verify(!guide.moveSelected(0, 1))
            expectValue(stage.fixture[3])
        }
        function test_staleContextAndLateReply() {
            start("", {mode: "array", min: 1, max: 16})
            verify(guide.chooseColumn(0))
            verify(guide.confirmChoice())
            stage.token = "second"
            tryCompare(guide, "stale", true)
            compare(assist.cancelled, 1)
            stage.token = "t1"
            assist.reply()
            verify(guide.stale && !guide.canConfirm && !guide.confirmChoice())
            compare(stage.applied.length, 0)
            mouseClick(part("csvColumnCancel"))
            tryCompare(guide, "visible", false)
            compare(stage.applied.length, 0)
        }
        function test_digestAndHeaderRecheck_data() {
            return [
                {tag: "worker-changed", headers: stage.fixture, revision: stage.fingerprint,
                    error: "文件变化，/private/error.csv"},
                {tag: "different-revision", headers: stage.fixture, revision: "c".repeat(64), error: ""},
                {tag: "different-order", headers: stage.fixture.slice().reverse(), revision: stage.fingerprint, error: ""}
            ]
        }
        function test_digestAndHeaderRecheck(data) {
            start("", {mode: "array", min: 1, max: 16})
            verify(guide.chooseColumn(1))
            verify(guide.confirmChoice())
            const id = assist.calls[assist.calls.length - 1][3]
            assist.reply(data.headers, data.revision, data.error, "other", id)
            assist.reply(data.headers, data.revision, data.error, "csv", id - 1)
            verify(guide.verifying)
            assist.reply(data.headers, data.revision, data.error, "csv", id)
            verify(guide.stale && !guide.canConfirm)
            verify(!part("csvColumnStatus").text.includes("/private"))
            compare(stage.applied.length, 0)
        }
        function test_initialErrorRetryAndNoUnsafeHeader() {
            verify(guide.show(stage.sourcePath, "UTF-8", "按扩展名", "",
                {mode: "array", min: 1, max: 16}, stage.token))
            tryCompare(guide, "opened", true)
            assist.reply(["值", "值"])
            compare(guide.headers, [])
            verify(!guide.canConfirm)
            mouseClick(part("csvColumnReload"))
            verify(guide.loading)
            assist.reply(stage.fixture, stage.fingerprint, "编码读取失败 /secret")
            verify(!part("csvColumnStatus").text.includes("/secret"))
            mouseClick(part("csvColumnReload"))
            assist.reply()
            compare(guide.headers, stage.fixture)
        }
        function test_narrowLightAndLargeList() {
            stage.width = 446
            stage.height = 455
            C.Theme.dark = false
            const wide = Array.from({length: 512}, (_, i) => "表头 " + i)
            wide[511] = "<img src=file:///not-a-preview.bmp>" + "📄".repeat(219)
            verify(guide.show(stage.sourcePath, "UTF-8", "按扩展名", "[]",
                {mode: "array", min: 0, max: 512}, stage.token))
            tryCompare(guide, "opened", true)
            assist.reply(wide)
            verify(!guide.sideBySide)
            tryCompare(part("csvColumnChoices"), "count", 512)
            verify(guide.chooseColumn(511))
            compare(guide.selected, [wide[511]])
            const selection = part("csvColumnSelected")
            tryVerify(() => !!selection.itemAtIndex(0))
            verify(selection.itemAtIndex(0).contentItem.textFormat === Text.PlainText)
            verify(selection.itemAtIndex(0).text.includes("📄"))
            verify(part("csvColumnConfirm").height >= 28)
            const spot = part("csvColumnConfirm").mapToItem(null, 0, 0)
            verify(spot.y + part("csvColumnConfirm").height <= stage.height)
            compare(stage.applied.length, 0)
        }
    }
}
