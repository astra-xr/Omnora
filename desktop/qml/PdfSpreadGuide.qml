pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

SurfaceDialog {
    id: guide
    objectName: "pdfSpreadGuide"
    required property var service
    required property string currentRevision
    signal confirmed(real cutPercent, string revision)

    property var session: null
    property var pending: null
    property var pageView: null
    property var approval: null
    property real serial: 0
    property real cutPercent: 50
    property int pageNumber: 1
    property int pageCount: 0
    property string sourceRevision: ""
    property string notice: ""
    property bool failed: false
    readonly property bool current: !!session && session.context === currentRevision
    readonly property bool waiting: !!pending
    readonly property bool landscape: pageView?.orientation === "landscape"
    readonly property bool imageReady: !!pageView && previewImage.status === Image.Ready
    readonly property bool canAdjust: visible && current && !waiting && imageReady && landscape
    readonly property bool canApply: opened && canAdjust && previewImage.paintedWidth > 0 && previewImage.paintedHeight > 0
    readonly property bool rightFirst: session?.order === "right_first"

    title: qsTr("双页 PDF · 切线预览")
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(900, Math.max(0, (parent?.width || 0) - 34))
    height: Math.min(688, Math.max(0, (parent?.height || 0) - 34))
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape
    padding: 14
    spacing: 7

    function clearSession() {
        const owned = !!session
        pending = null
        pageView = null
        session = null
        sourceRevision = ""
        approval = null
        pageCount = 0
        pageNumber = 1
        if (owned) service?.cancel()
    }

    function show(path, initialCut, order, nonLandscape, revision) {
        if (visible || typeof path !== "string" || !path || !revision || currentRevision !== revision ||
                (order !== "left_first" && order !== "right_first") ||
                (nonLandscape !== "keep" && nonLandscape !== "reject") ||
                typeof service?.previewSpread !== "function" || service.busy)
            return false
        clearSession()
        session = {path, order, nonLandscape, context:revision}
        const cut = Number(initialCut)
        failed = false
        cutPercent = Number.isFinite(cut) && cut >= 10 && cut <= 90 ? cut : 50
        notice = qsTr("所有横向页会使用同一切线位置。这里只预览所选页。")
        open()
        return loadPage(1)
    }

    function request(page, check = null) {
        if (!visible || !current || waiting || service.busy) return false
        serial = serial >= 4294967295 ? 1 : serial + 1
        const id = serial
        pending = {id, page, context:session.context, source:sourceRevision, check}
        failed = false
        if (!check) {
            pageNumber = page + 1
            pageView = null
        }
        service.previewSpread(session.path, page, id, sourceRevision)
        return true
    }

    function loadPage(physicalPage) {
        if (!Number.isSafeInteger(physicalPage) || physicalPage < 1 ||
                physicalPage > Math.max(1, pageCount)) return false
        return request(physicalPage - 1)
    }

    function setCut(amount) {
        if (!canAdjust || typeof amount !== "number" || !Number.isFinite(amount)) return false
        cutPercent = Math.max(10, Math.min(90, amount))
        return true
    }

    function cutAt(position, paintedWidth) {
        if (!Number.isFinite(position) || paintedWidth <= 0) return
        setCut(Math.round(position / paintedWidth * 1000) / 10)
    }

    function percentText(amount) {
        // Round for display only; opening and confirming need not modify a precise input.
        return Number(amount.toFixed(2)).toLocaleString(Qt.locale(), "f", Number.isInteger(amount) ? 0 :
            Number.isInteger(amount * 10) ? 1 : 2) + "%"
    }

    function applyCut() {
        if (!canApply || !Number.isFinite(cutPercent) || cutPercent < 10 || cutPercent > 90) return false
        return request(pageView.page, {amount:cutPercent, page:pageView})
    }

    function reject(text) {
        pageView = null
        failed = true
        notice = text
    }

    function unpack(result, operation) {
        if (!result || result.page !== operation.page || !Number.isSafeInteger(result.total) ||
                result.total <= result.page || result.total > 750 ||
                !Number.isFinite(result.width) || !Number.isFinite(result.height) ||
                result.width <= 0 || result.height <= 0 || result.width > 200000 || result.height > 200000 ||
                result.orientation !== (result.width > result.height ? "landscape" : "other") ||
                typeof result.revision !== "string" || !/^[0-9a-f]{64}$/.test(result.revision) ||
                (operation.source && operation.source !== result.revision) ||
                (pageCount && pageCount !== result.total))
            return null
        // Only the assist service can mint an approved local PNG URL.
        // A file from the worker, a URL with a host, or a URL with extra fields is never sent to Image.
        const image = String(result.image || "")
        if (!/^file:\/\/\/[^?#]+\.png$/i.test(image)) return null
        return {page:result.page, total:result.total, width:result.width, height:result.height,
                orientation:result.orientation, image, revision:result.revision}
    }

    onCurrentRevisionChanged: {
        if (!session || session.context === currentRevision) return
        clearSession()
        reject(qsTr("所选文件或参数已经变更。请关闭后重新打开预览。"))
    }
    onOpened: cancelButton.forceActiveFocus()
    onClosed: {
        const decision = approval
        const apply = !!decision && decision.context === currentRevision && current
        clearSession()
        if (apply) confirmed(decision.amount, decision.context)
    }

    Connections {
        target: guide.service
        ignoreUnknownSignals: true
        function onReady(kind, id, result, error) {
            const operation = guide.pending
            if (kind !== "pdf" || !operation || operation.id !== id || !guide.visible ||
                    !guide.current || guide.currentRevision !== operation.context) return
            guide.pending = null
            if (error) {
                guide.reject(String(error).slice(0, 360))
                return
            }
            const fresh = guide.unpack(result, operation)
            if (!fresh) {
                guide.reject(qsTr("源文件或回传的页面已变更。请关闭后重新打开预览。"))
                return
            }
            if (operation.check) {
                const original = operation.check.page
                if (fresh.page !== original.page || fresh.revision !== original.revision ||
                        fresh.orientation !== "landscape" || fresh.width !== original.width ||
                        fresh.height !== original.height || operation.check.amount !== guide.cutPercent) {
                    guide.reject(qsTr("源页或切线已变更。本次未应用，请重新预览。"))
                    return
                }
                guide.approval = {amount:operation.check.amount, context:operation.context}
                guide.close()
                return
            }
            guide.pageView = fresh
            guide.pageCount = fresh.total
            guide.sourceRevision = fresh.revision
            guide.notice = fresh.orientation === "landscape" ?
                qsTr("点按或拖动预览中的切线，也可用方向键微调。") :
                (guide.session.nonLandscape === "keep" ?
                    qsTr("这一页不是横向展开页，将保留整页。请切到横向页预览切线。") :
                    qsTr("这一页不是横向展开页。按当前设置，拆分任务遇到这种页面会停止。"))
        }
    }

    contentItem: ColumnLayout {
        spacing: 7
        Label {
            Layout.fillWidth: true
            text: qsTr("按当前可见方向预览；所选比例用于所有横向页。不会修改原 PDF 或启动拆分。")
            textFormat: Text.PlainText
            color: Theme.secondary
            wrapMode: Text.Wrap
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 5
            GlowButton {
                objectName: "pdfSpreadGuidePrevious"
                text: qsTr("上一页")
                compact: true
                enabled: guide.current && !guide.waiting && guide.pageNumber > 1
                onClicked: guide.loadPage(guide.pageNumber - 1)
            }
            Label {
                objectName: "pdfSpreadGuidePage"
                text: guide.pageCount ? qsTr("第 %1 / %2 页").arg(guide.pageNumber).arg(guide.pageCount) :
                    qsTr("第 %1 页").arg(guide.pageNumber)
                textFormat: Text.PlainText
                color: Theme.ink
                font.weight: Font.DemiBold
            }
            GlowButton {
                objectName: "pdfSpreadGuideNext"
                text: qsTr("下一页")
                compact: true
                enabled: guide.current && !guide.waiting && guide.pageNumber < guide.pageCount
                onClicked: guide.loadPage(guide.pageNumber + 1)
            }
            Item { Layout.fillWidth: true }
            Label {
                objectName: "pdfSpreadGuideOrder"
                visible: guide.landscape
                text: guide.rightFirst ? qsTr("右页先输出") : qsTr("左页先输出")
                textFormat: Text.PlainText
                color: Theme.emphasis
                font.weight: Font.DemiBold
            }
        }

        Rectangle {
            id: canvas
            objectName: "pdfSpreadGuideCanvas"
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 100
            color: Theme.artboard
            border.color: Theme.border
            radius: Theme.radius
            clip: true
            Image {
                id: previewImage
                objectName: "pdfSpreadGuideImage"
                anchors.fill: canvas
                anchors.margins: 9
                source: guide.pageView?.image || ""
                cache: false
                asynchronous: true
                fillMode: Image.PreserveAspectFit
                horizontalAlignment: Image.AlignHCenter
                verticalAlignment: Image.AlignVCenter
                Accessible.name: qsTr("当前 PDF 页的只读渲染预览")
                onStatusChanged: if (status === Image.Error && guide.pageView)
                    guide.reject(qsTr("本地页面预览未能显示，请重新加载这页。"))
            }
            Item {
                id: pagePaint
                objectName: "pdfSpreadGuidePaint"
                anchors.centerIn: previewImage
                width: previewImage.paintedWidth
                height: previewImage.paintedHeight
                visible: guide.imageReady && guide.current && guide.landscape
                readonly property real seam: width * guide.cutPercent / 100

                Rectangle {
                    objectName: "pdfSpreadGuideCutLine"
                    x: pagePaint.seam - width / 2
                    anchors.top: parent.top
                    anchors.bottom: parent.bottom
                    width: 4
                    color: "#111319"
                    Rectangle {
                        anchors.centerIn: parent
                        width: 2
                        height: parent.height
                        color: "#FFD36B"
                    }
                }
                OrderTag {
                    objectName: "pdfSpreadGuideLeftOrder"
                    x: pagePaint.seam / 2 - width / 2
                    y: 8
                    visible: pagePaint.seam >= 34 && pagePaint.height >= 42
                    ordinal: guide.rightFirst ? 2 : 1
                }
                OrderTag {
                    objectName: "pdfSpreadGuideRightOrder"
                    x: (pagePaint.seam + pagePaint.width) / 2 - width / 2
                    y: 8
                    visible: pagePaint.width - pagePaint.seam >= 34 && pagePaint.height >= 42
                    ordinal: guide.rightFirst ? 1 : 2
                }
                MouseArea {
                    objectName: "pdfSpreadGuidePointer"
                    anchors.fill: parent
                    enabled: guide.canAdjust
                    hoverEnabled: enabled
                    cursorShape: Qt.SplitHCursor
                    onPressed: mouse => {
                        cutSlider.forceActiveFocus()
                        guide.cutAt(mouse.x, width)
                    }
                    onPositionChanged: mouse => {
                        if (pressed) guide.cutAt(mouse.x, width)
                    }
                }
            }
            Label {
                anchors.centerIn: parent
                width: Math.max(0, parent.width - 30)
                visible: !guide.imageReady
                text: guide.waiting || previewImage.status === Image.Loading ?
                    qsTr("正在本地渲染第 %1 页…").arg(guide.pageNumber) :
                    qsTr("暂无可用页面预览")
                textFormat: Text.PlainText
                color: Theme.secondary
                wrapMode: Text.Wrap
                horizontalAlignment: Text.AlignHCenter
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 7
            Label {
                text: qsTr("从左边缘起")
                textFormat: Text.PlainText
                color: Theme.secondary
            }
            Slider {
                id: cutSlider
                objectName: "pdfSpreadGuideSlider"
                Layout.fillWidth: true
                Layout.preferredHeight: 30
                from: 10; to: 90
                stepSize: 1
                snapMode: Slider.NoSnap
                value: guide.cutPercent
                enabled: guide.canAdjust
                live: true
                wheelEnabled: false
                onMoved: guide.setCut(Math.round(value * 10) / 10)
                Accessible.name: qsTr("从可见页面左边缘量起的切线百分比")
                Accessible.description: qsTr("范围 10 到 90。用方向键每次调整一个百分点。")
                background: Rectangle {
                    x: cutSlider.leftPadding
                    y: cutSlider.topPadding + (cutSlider.availableHeight - height) / 2
                    width: Math.max(0, cutSlider.availableWidth)
                    height: 5; radius: 3
                    color: Theme.border
                    Rectangle {
                        width: Math.round(parent.width * cutSlider.visualPosition)
                        height: parent.height
                        radius: parent.radius
                        color: cutSlider.enabled ? Theme.primary : Theme.muted
                    }
                }
                handle: Rectangle {
                    x: cutSlider.leftPadding + cutSlider.visualPosition * (cutSlider.availableWidth - width)
                    y: cutSlider.topPadding + (cutSlider.availableHeight - height) / 2
                    width: 16; height: 16; radius: 8
                    color: cutSlider.enabled ? Theme.emphasis : Theme.muted
                    border.color: cutSlider.visualFocus ? Theme.focusRim : Theme.border
                    border.width: cutSlider.visualFocus ? 2 : 1
                }
            }
            Label {
                objectName: "pdfSpreadGuidePercent"
                Layout.minimumWidth: 52
                horizontalAlignment: Text.AlignRight
                text: guide.percentText(guide.cutPercent)
                textFormat: Text.PlainText
                color: guide.canAdjust ? Theme.ink : Theme.muted
                font.weight: Font.DemiBold
            }
        }
        Label {
            objectName: "pdfSpreadGuideStatus"
            Layout.fillWidth: true
            text: guide.pending?.check ? qsTr("正在重新核对源文件和当前页，核对成功才会应用。") :
                guide.waiting ? qsTr("正在读取单页，原文件不变。") : guide.notice
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            color: guide.failed || (guide.imageReady && !guide.landscape && guide.session?.nonLandscape === "reject") ?
                Theme.warning : Theme.secondary
        }
    }

    footer: RowLayout {
        spacing: 6
        Item { Layout.fillWidth: true }
        GlowButton {
            objectName: "pdfSpreadGuideRetry"
            text: qsTr("重试本页")
            compact: true
            quiet: true
            visible: guide.failed && guide.current
            enabled: !guide.waiting
            Layout.bottomMargin: 9
            onClicked: guide.loadPage(guide.pageNumber)
        }
        GlowButton {
            id: cancelButton
            objectName: "pdfSpreadGuideClose"
            text: qsTr("取消")
            compact: true
            quiet: true
            Layout.bottomMargin: 9
            onClicked: guide.close()
        }
        GlowButton {
            objectName: "pdfSpreadGuideApply"
            text: qsTr("应用切线")
            compact: true
            primary: true
            enabled: guide.canApply
            Accessible.description: qsTr("仅更新切线百分比，不启动 PDF 拆分")
            Layout.rightMargin: 12
            Layout.bottomMargin: 9
            onClicked: guide.applyCut()
        }
    }

    component OrderTag: Rectangle {
        id: badge
        required property int ordinal
        width: 24; height: 24; radius: 12
        color: "#DA22232A"
        border.color: "#FFD36B"
        Label {
            anchors.centerIn: parent
            text: String(badge.ordinal)
            textFormat: Text.PlainText
            color: "#FFF5D9"
            font.weight: Font.Bold
        }
    }
}
