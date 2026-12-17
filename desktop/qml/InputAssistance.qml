pragma ComponentBehavior: Bound
import QtQuick
import "InputAssistRules.js" as Rules

Item {
    id: guide
    objectName: "inputAssistance"
    width: 0
    height: 0
    required property var service
    required property var tool
    required property var paths
    required property var parameters
    required property string scope
    required property bool active
    required property bool admissible
    property var pending: null
    property real generation: 0
    readonly property string revision: String(generation)
    readonly property bool popupVisible: !!csvPane.item?.visible || !!pdfPane.item?.visible
    signal parameterAccepted(string key, string value)

    function invalidate() {
        pending = null
        generation += 1
    }
    onToolChanged: invalidate()
    onPathsChanged: invalidate()
    onParametersChanged: invalidate()
    onScopeChanged: invalidate()
    onActiveChanged: invalidate()
    onAdmissibleChanged: invalidate()

    function actionLabel(key) {
        if (!active || !service) return ""
        const info = Rules.definition(tool, key, parameters)
        return info ? info.label : ""
    }
    function canOpen(key) {
        return active && !!service && !popupVisible && !!Rules.plan(tool, key, paths, parameters, admissible)
    }

    function openFor(key) {
        if (!canOpen(key)) return false
        const options = Rules.plan(tool, key, paths, parameters, admissible)
        generation += 1
        pending = {key, revision, scope, frozen: JSON.stringify(options)}
        const host = options.kind === "pdf" ? pdfPane : csvPane
        host.active = true
        const item = host.item
        const launched = item && (options.kind === "pdf" ?
            item.show(options.path, options.cut, options.order, options.nonLandscape, revision) :
            item.show(options.path, options.encoding, options.delimiter, options.value, options.spec, revision))
        if (!launched) invalidate()
        return !!launched
    }
    function accept(value, token) {
        const request = pending
        if (!request || !active || token !== request.revision || token !== revision ||
                scope !== request.scope ||
                request.frozen !== JSON.stringify(Rules.plan(tool, request.key, paths, parameters, admissible)))
            return false
        if (Rules.definition(tool, request.key, parameters)?.kind === "pdf" &&
                (!Number.isFinite(value) || value < 10 || value > 90))
            return false
        invalidate()
        parameterAccepted(request.key, String(value))
        return true
    }

    Loader {
        id: csvPane
        active: false
        sourceComponent: CsvColumnGuide {
            service: guide.service
            currentRevision: guide.revision
            onConfirmed: (value, token) => guide.accept(value, token)
        }
    }
    Loader {
        id: pdfPane
        active: false
        sourceComponent: PdfSpreadGuide {
            service: guide.service
            currentRevision: guide.revision
            onConfirmed: (value, token) => guide.accept(value, token)
        }
    }
}
