.pragma library

// Pure transitions: the reader owns all session state and UI side effects.
const historyLimit = 50
const recentDocumentLimit = 20

function validPage(index, count) {
    return Number.isInteger(index) && index >= 0 && index < count
}

function findJump(stack, current, count) {
    for (let i = stack.length - 1; i >= 0; --i) {
        if (validPage(stack[i], count) && stack[i] !== current)
            return i
    }
    return -1
}

function pushHistory(stack, current, count) {
    if (!validPage(current, count) || stack[stack.length - 1] === current)
        return stack
    return stack.slice(1 - historyLimit).concat(current)
}

function recordJump(past, future, current, destination, count) {
    if (!validPage(destination, count))
        return null
    if (destination === current)
        return {past: past, future: future, page: current}
    return {past: pushHistory(past, current, count), future: [], page: destination}
}

function travel(past, future, current, count, backward) {
    const stack = backward ? past : future
    const index = findJump(stack, current, count)
    if (index < 0)
        return null
    const page = stack[index]
    return backward
        ? {past: past.slice(0, index), future: pushHistory(future, current, count), page: page}
        : {past: pushHistory(past, current, count), future: future.slice(0, index), page: page}
}

function rememberPosition(positions, path, signature, page, count) {
    if (!path || !signature || !validPage(page, count))
        return positions
    return positions.filter(entry => entry.path !== path).slice(1 - recentDocumentLimit)
                    .concat({path: path, signature: signature, page: page})
}

function startPosition(positions, path, signature, requestedPage, count) {
    const saved = positions.find(entry => entry.path === path)
    const sameRevision = saved && saved.signature === signature
    const remaining = saved && !sameRevision ? positions.filter(entry => entry !== saved) : positions
    // An explicit page (including zero) always wins over an ordinary reopen.
    const page = requestedPage >= 0 ? Math.min(requestedPage, count - 1)
               : sameRevision && validPage(saved.page, count) ? saved.page : 0
    return {positions: remaining, page: page}
}
