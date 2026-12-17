pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts

// The deck lives only for the current body search. Closing the deck returns
// to that search; replacing the results also discards the reviewed rows.
SurfaceDialog {
    id: deck
    required property var controller
    helpProvider: controller
    helpId: "page.studyReview"
    required property string libraryId
    required property string revision
    required property string keyword
    required property var hits
    required property var selectedRows
    required property bool partial
    required property bool batchOnly
    signal visit(var hit, bool origin)

    // Flags belong to original hit indices, not to a position in the drill.
    property var completed: []
    property var hardRows: []
    property bool hardOnly: false
    property var playOrder: []
    property int cursor: 0
    property bool remaining: false
    property bool practice: false
    property bool revealed: false
    property bool previewing: false
    // Only the round owns these row IDs and self-ratings. Leave the browsing
    // cursor, practice preference, marks and canonical export scope untouched.
    property var round: null
    readonly property bool roundFinished: !!round && round.answered === round.order.length
    readonly property bool browsing: !previewing && !round
    readonly property bool masking: (practice || !!round) && !revealed
    property bool includeNames: false
    property bool includeExcerpts: false
    property var reviewed: ({})
    property string notice: ""
    readonly property int doneCount: selectedRows.filter(i => completed.includes(i)).length
    readonly property int hardCount: selectedRows.filter(i => hardRows.includes(i)).length
    readonly property bool shuffled: playOrder.length > 0
    // The review backend validates strictly increasing row IDs. Filtering narrows
    // both views, but shuffling never changes export order or document numbers.
    readonly property var scopeRows: selectedRows.filter(i =>
        (!remaining || !completed.includes(i)) && (!hardOnly || hardRows.includes(i)))
    readonly property var rows: shuffled ? playOrder.filter(i => scopeRows.includes(i)) : scopeRows
    readonly property int index: (round ? round.order[round.answered] : rows[cursor]) ?? -1
    readonly property string positionText: round ? (round.answered + 1) + " / " + round.order.length :
                                                   (cursor + 1) + " / " + rows.length
    readonly property var current: hits[index] || null
    readonly property int documentNumber: {
        const numbers = new Map()
        for (const number of scopeRows) {
            const path = hits[number]?.path
            if (!numbers.has(path)) numbers.set(path, numbers.size + 1)
            if (number === index) return numbers.get(path)
        }
        return 0
    }
    readonly property bool done: completed.includes(index)
    readonly property bool hard: hardRows.includes(index)
    readonly property string scopeLabel: hardOnly ? (remaining ? "待复习难点" : "仅难点") :
                                                   (remaining ? "仅待复习" : "全部勾选")
    readonly property bool retryHard: remaining && hardOnly && hardCount > 0
    readonly property string emptyHint: !selectedRows.length ? "请返回搜索勾选条目。" :
        retryHard ? "难点都已复习，可以再练一次。" :
        hardOnly ? "当前勾选中还没有难点。先在条目旁点「标为难点」。" :
        "已全部复习，可以回顾已勾选的条目。"
    readonly property string excerpt: current?.excerpt || ""
    readonly property string exercise: {
        if ((!practice && !round) || !keyword || !excerpt) return ""
        // Never interpret a query as a regular expression. Only mask a full
        // literal match when case conversion preserves character positions.
        const needle = keyword.toLowerCase()
        const text = excerpt.toLowerCase()
        if (text.length !== excerpt.length || needle.length !== keyword.length) return ""
        let start = 0, result = ""
        for (let pos = text.indexOf(needle); pos !== -1; pos = text.indexOf(needle, start)) {
            result += excerpt.slice(start, pos) + "［　　］"
            start = pos + needle.length
        }
        return start ? result + excerpt.slice(start) : ""
    }
    onIndexChanged: revealed = false
    onPracticeChanged: revealed = false
    onRemainingChanged: restart()
    onHardOnlyChanged: restart()
    onSelectedRowsChanged: {
        playOrder = []
        if (previewing) resetPreview()
        restart()
    }
    readonly property bool ready: visible && previewing && !!reviewed.text && !!reviewed.stamp
    readonly property string scopeText: (batchOnly ? "本批入库副本" : "资料库正文") +
        " · 已复习 " + doneCount + " / " + selectedRows.length + " · 难点 " + hardCount +
        (partial ? " · 搜索有跳过项或达到上限" : "")

    title: previewing ? "核对复习清单" : round ? "遮词自测 · 第 " + round.number + " 轮" : "逐条复习"
    modal: true
    anchors.centerIn: Overlay.overlay
    width: Math.min(parent.width - 32, 670)
    height: Math.min(parent.height - 32, 475)
    onClosed: {
        resetPreview()
        endRound()
    }
    onRevisionChanged: {
        if (visible) close()
        endRound()
        completed = []
        hardRows = []
        playOrder = []
        hardOnly = false
        remaining = false
        practice = false
    }
    function resetPreview() {
        if (picker.visible) picker.close()
        picker.stamp = ""
        previewing = false
        includeNames = false
        includeExcerpts = false
        reviewed = ({})
        notice = ""
    }
    function begin() {
        if (!selectedRows.length || !revision) return
        resetPreview()
        remaining = false
        hardOnly = false
        playOrder = []
        restart()
        open()
    }
    function restart() {
        endRound()
        cursor = 0
        notice = ""
    }
    function startRound() {
        if (!visible || !revision || previewing || !rows.length) return
        if (round && (!roundFinished || !round.missed.length)) return
        revealed = false
        notice = ""
        round = {number: round ? round.number + 1 : 1, order: round ? round.missed : rows.slice(),
                 answered: 0, missed: []}
    }
    function rate(remembered) {
        if (!visible || !round || !current || !revealed) return
        const missed = remembered ? round.missed : round.missed.concat(index)
        revealed = false
        round = {number: round.number, order: round.order, answered: round.answered + 1, missed: missed}
    }
    function endRound() {
        revealed = false
        round = null
    }
    function toggleShuffle() {
        if (!browsing) return
        if (shuffled) {
            playOrder = []
        } else {
            if (rows.length < 2) return
            const order = selectedRows.slice()
            for (let i = order.length - 1; i > 0; --i) {
                const j = Math.floor(Math.random() * (i + 1))
                const tmp = order[i]
                order[i] = order[j]
                order[j] = tmp
            }
            // Even a two-card subset should visibly change when shuffled.
            const visibleRows = order.filter(i => scopeRows.includes(i))
            if (visibleRows[0] === scopeRows[0]) {
                const other = visibleRows[1 + Math.floor(Math.random() * (visibleRows.length - 1))]
                const firstAt = order.indexOf(visibleRows[0])
                order[order.indexOf(other)] = visibleRows[0]
                order[firstAt] = other
            }
            playOrder = order
        }
        restart()
    }
    function move(step) {
        if (!browsing) return
        if (rows.length) cursor = (cursor + step + rows.length) % rows.length
        notice = ""
    }
    function toggleHard() {
        if (!browsing || !current) return
        const old = index
        hardRows = hard ? hardRows.filter(i => i !== old) : hardRows.concat(old)
        if (cursor >= rows.length) cursor = 0
        notice = ""
    }
    function toggle() {
        if (!browsing || !current) return
        const old = index
        const wasDone = done
        completed = wasDone ? completed.filter(i => i !== old) : completed.concat(old)
        revealed = false
        if (remaining) {
            if (cursor >= rows.length) cursor = 0
        } else if (!wasDone) {
            const next = rows.findIndex((i, pos) => pos > cursor && !completed.includes(i))
            const first = rows.findIndex(i => !completed.includes(i))
            if (first >= 0) cursor = next < 0 ? first : next
        }
        notice = ""
    }
    function selection() {
        return {library: libraryId, revision: revision, names: includeNames, excerpts: includeExcerpts,
            rows: scopeRows.map(i => ({index: i, done: completed.includes(i)}))}
    }
    function refreshPreview() {
        if (!visible || round || !rows.length) return
        revealed = false
        reviewed = controller.studyReviewPreview(selection())
        notice = reviewed.error || ""
        previewing = true
        listing.cursorPosition = 0
    }
    function copyReview() {
        if (!ready) return false
        const error = controller.copyStudyReview(selection(), reviewed)
        notice = error || "清单已复制到剪贴板。"
        return !error
    }
    function saveReview(url) {
        if (!ready) return false
        const error = controller.saveStudyReview(selection(), reviewed, url)
        notice = error || "复习清单已另存为 TXT。"
        return !error
    }
    FileDialog {
        id: picker
        property string stamp: ""
        title: "另存复习清单"
        fileMode: FileDialog.SaveFile
        nameFilters: ["文本文件 (*.txt)"]
        defaultSuffix: "txt"
        onAccepted: {
            if (stamp && stamp === deck.reviewed.stamp) deck.saveReview(selectedFile)
            else if (deck.visible) deck.notice = "预览已变化，请重新核对。"
            stamp = ""
        }
        onRejected: stamp = ""
    }
    contentItem: ColumnLayout {
        Label {
            Layout.fillWidth: true
            text: !deck.round ? deck.scopeText :
                (deck.round.number === 1 ? deck.scopeLabel : "上轮没记住的条目") +
                " · 已自评 " + deck.round.answered + " / " + deck.round.order.length
            elide: Text.ElideRight
            color: Theme.secondary
        }
        ProgressBar {
            Layout.fillWidth: true
            visible: !deck.previewing
            from: 0
            to: deck.round ? deck.round.order.length : Math.max(1, deck.selectedRows.length)
            value: deck.round ? deck.round.answered : deck.doneCount
        }
        RowLayout {
            visible: deck.browsing
            Layout.fillWidth: true
            CheckBox {
                objectName: "studyPractice"
                text: "遮住关键词"
                checked: deck.practice
                onToggled: deck.practice = checked
            }
            CheckBox {
                objectName: "studyRemaining"
                text: "只看待复习"
                checked: deck.remaining
                onToggled: deck.remaining = checked
            }
            CheckBox {
                objectName: "studyHardOnly"
                text: "只看难点"
                checked: deck.hardOnly
                onToggled: deck.hardOnly = checked
            }
            Item { Layout.fillWidth: true }
            GlowButton {
                objectName: "studyShuffle"
                text: deck.shuffled ? "恢复原序" : "打乱重练"
                compact: true
                enabled: deck.shuffled || deck.rows.length > 1
                onClicked: deck.toggleShuffle()
            }
        }
        RowLayout {
            visible: !deck.previewing && !deck.roundFinished
            Layout.fillWidth: true
            Label {
                objectName: "studyItemHeading"
                Layout.fillWidth: true
                textFormat: Text.PlainText
                font.bold: true
                wrapMode: Text.WrapAnywhere
                maximumLineCount: 2
                elide: Text.ElideRight
                text: !deck.current ? deck.emptyHint :
                    deck.masking ? deck.positionText +
                        (deck.exercise ? "　回想空白处的关键词" : "　片段中没有完整匹配，请查看原文") :
                    deck.positionText + "　资料 " + deck.documentNumber + " · " + deck.current.name +
                    (deck.current.page > 0 ? " · 第 " + deck.current.page + " 页" :
                     deck.current.start_ms !== undefined ? " · " + (deck.current.start_ms / 1000) + " 秒" : "")
            }
            GlowButton {
                objectName: "markStudyHard"
                visible: deck.browsing && !!deck.current
                selected: deck.hard
                text: deck.hard ? "取消难点" : "标为难点"
                compact: true
                onClicked: deck.toggleHard()
            }
            GlowButton {
                objectName: "studyResetFilter"
                visible: deck.browsing && !deck.current && !!deck.selectedRows.length
                text: deck.retryHard ? "重练全部难点" : "查看全部勾选"
                compact: true
                onClicked: {
                    const retry = deck.retryHard
                    deck.remaining = false
                    deck.hardOnly = retry
                }
            }
        }
        RowLayout {
            visible: deck.previewing
            Label { text: deck.scopeLabel + " · " + deck.scopeRows.length + " 条" }
            CheckBox {
                objectName: "studyIncludeNames"
                text: "附文件名"
                checked: deck.includeNames
                onToggled: { deck.includeNames = checked; deck.refreshPreview() }
            }
            CheckBox {
                objectName: "studyIncludeExcerpts"
                text: "附正文片段"
                checked: deck.includeExcerpts
                onToggled: { deck.includeExcerpts = checked; deck.refreshPreview() }
            }
        }
        Label {
            objectName: "studyRoundSummary"
            visible: deck.roundFinished
            Layout.fillWidth: true
            Layout.fillHeight: true
            color: Theme.ink
            font.pixelSize: 19
            font.weight: Font.DemiBold
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            wrapMode: Text.Wrap
            text: !deck.roundFinished ? "" : "本轮完成，共 " + deck.round.answered + " 条\n" +
                "记得 " + (deck.round.answered - deck.round.missed.length) + " 条　没记住 " + deck.round.missed.length + " 条"
        }
        ScrollView {
            visible: !deck.roundFinished
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
            TextArea {
                id: listing
                objectName: "studyReviewText"
                text: deck.previewing ? deck.reviewed.text || "" :
                    deck.masking ? deck.exercise : deck.excerpt
                textFormat: TextEdit.PlainText
                wrapMode: TextEdit.WrapAnywhere
                readOnly: true
                selectByMouse: true
                font.pixelSize: deck.previewing ? 14 : 17
                onTextChanged: cursorPosition = 0
            }
        }
        RowLayout {
            visible: deck.browsing && !!deck.current
            GlowButton {
                objectName: "previousStudyItem"; text: "上一条"; enabled: deck.rows.length > 1
                onClicked: deck.move(-1)
            }
            GlowButton {
                objectName: "nextStudyItem"; text: "下一条"; enabled: deck.rows.length > 1
                onClicked: deck.move(1)
            }
            GlowButton {
                objectName: "markStudyItem"
                text: deck.done ? "改回待复习" : "标记已复习"
                primary: !deck.done
                onClicked: deck.toggle()
            }
            Item { Layout.fillWidth: true }
            GlowButton {
                objectName: "visitStudyHit"
                text: deck.current?.page > 0 ? "查看该页" : "预览文件"
                enabled: !deck.controller.inspecting
                onClicked: deck.visit(deck.current, false)
            }
            GlowButton {
                objectName: "visitStudyOrigin"
                visible: !!deck.current?.originKind
                enabled: !deck.controller.inspecting
                text: deck.current?.originKind === "transcript" ? "定位原音" : "回原件"
                onClicked: deck.visit(deck.current, true)
            }
        }
        Label {
            Layout.fillWidth: true
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            color: Theme.secondary
            text: deck.previewing ?
                "按搜索顺序导出，不标注难点。片段保留原词，可能含隐私。只核对引用、大小和修改时间。" :
                deck.round ? "自评不改变难点或复习进度。返回复习或关闭清单会清空本轮记录。" :
                "难点和进度只在本次搜索中保留。跳转查看、重新搜索或关闭搜索会清空标记。"
        }
        Label {
            Layout.fillWidth: true
            visible: !!text
            text: deck.notice
            textFormat: Text.PlainText
            wrapMode: Text.WrapAnywhere
            maximumLineCount: 2
            elide: Text.ElideRight
        }
        RowLayout {
            Layout.fillWidth: true
            GlowButton {
                visible: !deck.round
                text: deck.previewing ? "返回复习" : "返回搜索"
                onClicked: deck.previewing ? deck.resetPreview() : deck.close()
            }
            GlowButton {
                objectName: "exitStudyRound"
                text: "返回复习"
                visible: !!deck.round
                onClicked: deck.endRound()
            }
            Item { Layout.fillWidth: true }
            GlowButton {
                objectName: "retryStudyMisses"
                text: "只练没记住的"
                visible: deck.roundFinished && deck.round.missed.length > 0
                primary: true
                onClicked: deck.startRound()
            }
            GlowButton {
                objectName: "studyForgot"
                text: "没记住"
                visible: !!deck.round && deck.revealed
                onClicked: deck.rate(false)
            }
            GlowButton {
                objectName: "studyKnew"
                text: "记得"
                visible: !!deck.round && deck.revealed
                onClicked: deck.rate(true)
            }
            GlowButton {
                objectName: "revealStudyItem"
                text: deck.revealed ? "重新遮住" : "查看答案"
                visible: !deck.previewing && (deck.practice || !!deck.round) && !!deck.current
                primary: !!deck.round && !deck.revealed
                onClicked: deck.revealed = !deck.revealed
            }
            GlowButton {
                objectName: "startStudyRound"
                text: "开始自测"
                visible: deck.browsing
                enabled: !!deck.rows.length
                onClicked: deck.startRound()
            }
            GlowButton {
                objectName: "previewStudyList"
                text: deck.hardOnly ? "预览难点清单" : deck.remaining ? "预览待复习清单" : "预览清单"
                visible: deck.browsing
                enabled: !!deck.rows.length
                onClicked: deck.refreshPreview()
            }
            GlowButton {
                objectName: "copyStudyList"
                text: "复制清单"; visible: deck.previewing; enabled: deck.ready
                onClicked: deck.copyReview()
            }
            GlowButton {
                objectName: "saveStudyList"
                text: "另存 TXT…"; visible: deck.previewing; enabled: deck.ready; primary: true
                onClicked: { picker.stamp = deck.reviewed.stamp; picker.open() }
            }
        }
    }
}
