import QtQuick
import QtQuick.Controls
import QtTest
import "../../desktop/qml" as O

Item {
    width: 720
    height: 480
    QtObject {
        id: updater
        property string status: "idle"
        property string message: ""
        property string version: ""
        property string publishedAt: ""
        property string releaseNotes: ""
        property bool notesTruncated: false
        property int opens: 0
        property bool busy: false
        property bool canCheck: true
        property bool canDownload: false
        property bool canBrowseRelease: false
        property bool hasDownload: false
        property real progress: 0
        property real packageBytes: 0
        property real downloadedBytes: 0
        property string packageDigest: ""
        property string lastCheckedAt: ""
        property int retrySeconds: 0
        property int checks: 0
        property int downloads: 0
        property int cancels: 0
        property int reveals: 0
        function check() { checks++ }
        function download() { downloads++ }
        function cancel() { cancels++ }
        function openRelease() { opens++ }
        function openDownloadFolder() { reveals++ }
    }
    O.UpdateSettings { id: view; width: parent.width; updater: updater }
    TestCase {
        name: "UpdateSettings"
        when: windowShown
        function init() {
            view.width = 720
            updater.version = ""
            updater.publishedAt = ""
            updater.releaseNotes = ""
            updater.notesTruncated = false
            updater.opens = 0
            updater.lastCheckedAt = ""
            updater.packageDigest = ""
            updater.retrySeconds = 0
            updater.packageBytes = 0
            updater.downloadedBytes = 0
            updater.progress = 0
            updater.cancels = 0
            updater.status = "idle"
            updater.busy = false
            updater.canCheck = true
            updater.canDownload = false
            updater.canBrowseRelease = false
            updater.hasDownload = false
            updater.checks = 0
            updater.downloads = 0
            updater.reveals = 0
        }
        function test_check_never_downloads() {
            compare(updater.checks, 0)
            compare(updater.downloads, 0)
            const check = findChild(view, "checkAppUpdate")
            discover(check)
            check.clicked()
            compare(updater.checks, 1)
            compare(updater.downloads, 0)
            updater.canCheck = false
            compare(check.enabled, false)
        }
        function discover(control) { verify(control !== null); verify(control.visible) }
        function test_local_time_cooldown_and_package_details() {
            const check = findChild(view, "checkAppUpdate")
            const timestamp = findChild(view, "lastUpdateCheck")
            const size = findChild(view, "updateByteSummary")
            const toggle = findChild(view, "toggleUpdateDigest")
            const digest = findChild(view, "updateDigest")
            verify(timestamp.text.includes("暂无"))
            verify(!size.visible && !toggle.visible && !digest.visible)
            updater.lastCheckedAt = "2026-12-15 19:00:12"
            updater.retrySeconds = 32
            updater.canCheck = false
            updater.packageBytes = 431126757
            updater.packageDigest = "abcdef12".repeat(8)
            verify(check.text.includes("32") && !check.enabled)
            verify(timestamp.text.includes(updater.lastCheckedAt))
            verify(size.text.includes("411.2 MiB"))
            discover(toggle)
            view.width = 350
            waitForRendering(view)
            mouseClick(toggle)
            tryCompare(digest, "visible", true)
            verify(digest.readOnly && digest.selectByMouse && digest.text.endsWith(updater.packageDigest))
            tryVerify(() => digest.width > 0 && digest.width <= view.width && size.width <= view.width)
            updater.packageDigest = ""
            verify(!digest.visible && !toggle.checked)
            compare(updater.checks, 0)
            compare(updater.downloads, 0)
        }
        function test_notes_are_lazy_selectable_plain_text_and_reset() {
            const info = findChild(view, "officialReleaseInfo")
            const toggle = findChild(view, "toggleReleaseNotes")
            const hint = findChild(view, "releaseNotesHint")
            const official = findChild(view, "openOfficialRelease")
            verify(!info.visible && !toggle.visible && !hint.visible)
            updater.status = "manual"
            updater.canBrowseRelease = true
            updater.version = "3.0.8"
            verify(info.visible && info.text.includes(updater.version))
            verify(hint.visible && hint.text.includes("暂无") && !toggle.visible)
            updater.publishedAt = "2026-12-15 01:13:01"
            updater.releaseNotes = '<img src="https://invalid.test/x"> [link](file:///x)\n' + "新".repeat(2500)
            updater.notesTruncated = true
            verify(info.text.includes(updater.publishedAt) && !hint.visible)
            discover(toggle)
            verify(findChild(view, "releaseNotesPreview") === null)
            view.width = 350
            waitForRendering(view)
            mouseClick(toggle)
            tryVerify(() => findChild(view, "releaseNotesPreview") !== null)
            const notes = findChild(view, "releaseNotesPreview")
            compare(notes.textFormat, TextEdit.PlainText)
            compare(notes.text, updater.releaseNotes)
            verify(notes.readOnly && notes.selectByMouse && hint.visible && hint.text.includes("部分"))
            tryVerify(() => notes.width > 0 && notes.width <= view.width && notes.contentHeight > 190)
            compare(updater.opens, 0)
            compare(updater.downloads, 0)
            compare(updater.checks, 0)
            mouseClick(official)
            compare(updater.opens, 1)
            updater.status = "checking"
            updater.version = ""
            updater.publishedAt = ""
            updater.releaseNotes = ""
            tryVerify(() => !toggle.checked && !toggle.visible && !info.visible && !hint.visible)
            tryVerify(() => findChild(view, "releaseNotesPreview") === null)
            updater.status = "error"
            verify(!info.visible && !hint.visible)
        }
        function test_receive_verify_and_retry() {
            const bar = findChild(view, "updateProgress")
            const detail = findChild(view, "updateByteSummary")
            const cancel = findChild(view, "cancelAppUpdate")
            const download = findChild(view, "downloadAppUpdate")
            updater.status = "downloading"
            updater.busy = true
            updater.canCheck = false
            updater.progress = .25
            updater.downloadedBytes = 512
            updater.packageBytes = 2048
            verify(detail.text.includes("512 B / 2.0 KiB") && detail.text.includes("25%"))
            verify(!bar.indeterminate && bar.visible && !download.visible)
            updater.downloadedBytes = 2048
            updater.progress = 1
            updater.status = "verifying"
            verify(detail.text.includes("100%") && bar.indeterminate && !download.visible)
            verify(!findChild(view, "revealAppUpdate").visible)
            cancel.clicked()
            compare(updater.cancels, 1)
            updater.status = "cancelling"
            verify(!cancel.enabled)
            updater.busy = false
            updater.status = "cancelled"
            updater.canDownload = true
            verify(download.visible && download.text.includes("重新"))
            compare(updater.downloads, 0)
        }
        function test_download_confirmation_and_manual_handoff() {
            const download = findChild(view, "downloadAppUpdate")
            verify(!download.visible)
            updater.packageBytes = 1048576
            updater.canDownload = true
            discover(download)
            download.clicked()
            const confirm = findChild(view, "confirmAppUpdateDownload")
            tryCompare(confirm, "opened", true)
            verify(confirm.contentItem.text.includes("1.0 MiB"))
            verify(confirm.contentItem.text.includes("复核") && confirm.contentItem.text.includes("无法复用才"))
            verify(confirm.contentItem.text.includes("不删除") && confirm.contentItem.text.includes("不自动安装"))
            compare(updater.downloads, 0)
            confirm.reject()
            tryCompare(confirm, "visible", false)
            compare(updater.downloads, 0)

            download.clicked()
            tryCompare(confirm, "opened", true)
            confirm.accept()
            tryCompare(updater, "downloads", 1)
            tryCompare(confirm, "visible", false)
            compare(updater.reveals, 0)
            updater.hasDownload = true
            const reveal = findChild(view, "revealAppUpdate")
            discover(reveal)
            reveal.clicked()
            compare(updater.reveals, 1)
        }
        function test_local_recheck_is_cancellable_without_claiming_a_transfer() {
            view.width = 350
            updater.status = "rechecking"
            updater.busy = true
            updater.canCheck = false
            updater.packageBytes = 432000000
            updater.message = "正在核对本地安装包"
            const bar = findChild(view, "updateProgress")
            const summary = findChild(view, "updateByteSummary")
            const reveal = findChild(view, "revealAppUpdate")
            const cancel = findChild(view, "cancelAppUpdate")
            verify(bar.visible && bar.indeterminate && !summary.text.includes("已接收"))
            verify(!reveal.visible && !findChild(view, "downloadAppUpdate").visible)
            discover(cancel)
            cancel.clicked()
            compare(updater.cancels, 1)
            compare(updater.reveals, 0)
            compare(updater.downloads, 0)
            compare(updater.opens, 0)
        }
    }
}
