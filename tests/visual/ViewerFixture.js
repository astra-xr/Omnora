.pragma library

// Keep synthetic viewer paths absolute on both Windows and Unix.
function path(value) {
    return Qt.platform.os === "windows" ? "C:" + value : value
}

function url(value) {
    return (Qt.platform.os === "windows" ? "file:///C:" : "file://") + value
}

function localPath(value) {
    const decoded = decodeURIComponent(String(value).slice(7))
    return Qt.platform.os === "windows" && /^\/[A-Za-z]:\//.test(decoded)
            ? decoded.slice(1) : decoded
}
