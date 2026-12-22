import QtQuick

// View membership is keyed separately from row contents: a worker progress notification
// must not destroy focused buttons or reread history for every task on screen.
ListModel {
    id: rows
    required property var entries
    readonly property var snapshot: {
        const keys = [], byKey = new Map()
        for (const entry of entries) {
            // Stored tasks, including migrated history, have unique IDs. An old
            // display-only row without an ID is still visible, but is not retryable by ID.
            const key = entry.task.taskId ? "task:" + entry.task.taskId : "index:" + entry.index
            keys.push(key)
            byKey.set(key, entry)
        }
        return {keys, byKey}
    }

    property bool ready: false
    property var previous: []
    signal membershipChanged()
    Component.onCompleted: { ready = true; reconcile() }
    onSnapshotChanged: if (ready) reconcile()

    function reconcile() {
        const next = snapshot.keys, old = previous
        if (old.length === next.length && old.every((k, i) => k === next[i])) return
        const members = new Set(next)
        for (let i = old.length - 1; i >= 0; --i) {
            if (members.has(old[i])) continue
            remove(i)
            old.splice(i, 1)
        }
        const kept = new Set(old)
        for (let i = 0; i < next.length; ++i) {
            const key = next[i]
            if (old[i] === key) continue
            if (kept.has(key)) {
                const from = old.indexOf(key, i + 1)
                move(from, i, 1)
                old.splice(from, 1)
            } else {
                insert(i, {rowKey: key})
            }
            old.splice(i, 0, key)
        }
        previous = next.slice()
        membershipChanged()
    }
}
