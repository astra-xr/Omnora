import QtQuick
import QtTest
import "../../desktop/qml/AllToolsState.js" as State

TestCase {
    name: "WorkspaceAdmission"
    property var rows: []
    readonly property var selection: State.inputProfile(rows)
    readonly property var tool: ({id: "demo", minimum: 1, maximum: 0, missing_engines: [],
                                input_contract: {kind: "file", suffixes: ["pdf"], strict: true}})
    readonly property var checked: State.compatibility(tool, selection)

    function test_reorderedSelection() {
        const pdf = {file: true, suffix: "PDF"}
        const txt = {file: true, suffix: "txt"}
        rows = [pdf, txt, pdf]
        const previous = checked
        compare(previous.reason, "suffix")
        rows = [txt, pdf, pdf]
        compare(checked.indices, [0])
        compare(previous.indices, [1])
        compare(State.sequenceCompatibility([tool], selection, {suffixes:["pdf"]}).indices, [0])
        rows = [pdf, pdf, pdf]
        compare(checked.state, "confirmed")
        rows = [pdf, {}, {directory: true}]
        compare(checked.reason, "kind")
        compare(checked.indices, [2])
        rows = []
        compare(checked.reason, "count")
    }
}
