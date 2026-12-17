.pragma library

// The active page isn't on either stack.  Keep only bounded navigation
// metadata, never a parsed preview, list of results or file contents.
const limit = 48

function empty() {
    return {back: [], forward: []}
}

function top(trail, direction) {
    const list = direction === -1 ? trail.back : direction === 1 ? trail.forward : []
    return list[list.length - 1]
}

function same(a, b) {
    if (!a || !b || a.key !== b.key || a.identity !== b.identity ||
            a.part !== b.part || a.outlineOffset !== b.outlineOffset ||
            a.structureMode !== b.structureMode || a.textSize !== b.textSize)
        return false
    const left = a.location, right = b.location
    return left.page === right.page && left.block === right.block && left.selected === right.selected &&
        left.row === right.row && left.column === right.column &&
        left.begin === right.begin && left.end === right.end &&
        Math.abs((left.x || 0) - (right.x || 0)) < 1 && Math.abs((left.y || 0) - (right.y || 0)) < 1
}

function append(list, entry) {
    if (!entry || same(list[list.length - 1], entry)) return list
    return [...list.slice(1 - limit), entry]
}

function record(trail, from, destination) {
    if (!from || same(from, destination)) return trail
    return {back: append(trail.back, from), forward: []}
}

// Called only after the destination has been re-read and verified. A cancelled
// request must leave BOTH stacks untouched; an invalid entry can be discarded
// without creating a return link to a file we never reached.
function move(trail, direction, from) {
    if (!top(trail, direction)) return trail
    return direction < 0 ?
        {back: trail.back.slice(0, -1), forward: append(trail.forward, from)} :
        {back: append(trail.back, from), forward: trail.forward.slice(0, -1)}
}

function forget(trail, key) {
    // Closing B in A → B → A must not leave adjacent identical visits.
    const keep = (list, entry) => entry.key === key ? list : append(list, entry)
    return {back: trail.back.reduce(keep, []), forward: trail.forward.reduce(keep, [])}
}

function resume(trail, current) {
    // Closing a tab can automatically restore the very position on top.
    const trim = list => same(list[list.length - 1], current) ? list.slice(0, -1) : list
    return {back: trim(trail.back), forward: trim(trail.forward)}
}

function readOptions(entry) {
    // A match can straddle a stream boundary. Replaying the validated byte
    // cursor reconstructs the full displayed slice, not just its first chunk.
    if (entry.params?.mode === "text" && entry.streamByteMatch >= 0 && entry.query)
        return Object.assign({}, entry.params, {offset: entry.streamByteMatch, query: entry.query, direction: 1})
    return entry.params
}
