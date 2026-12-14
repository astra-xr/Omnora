import QtQuick

// Animate only the optical layer. Buttons, labels and hit areas stay fixed.
Item {
    id: lens
    required property rect destination
    required property bool animate
    required property size bounds
    readonly property bool moving: travel.running
    property bool initialized: false
    property rect origin
    property real phase: 1

    function ease(t) { return t * t * (3 - 2 * t) }
    function place(r) {
        x = r.x; y = r.y
        width = r.width; height = r.height
    }
    function frame(t) {
        const a = origin, b = destination
        if (t >= 1) return b
        const dx = b.x - a.x + (b.width - a.width) / 2
        const dy = b.y - a.y + (b.height - a.height) / 2
        const distance = Math.hypot(dx, dy)
        const vertical = Math.abs(dy) > Math.abs(dx)
        const progress = ease(Math.min(1, t / .56))
        // Stretch in flight, squash on arrival, then spring back once.
        const kick = t < .56 ? progress : t < .80
            ? 1 - 1.32 * ease((t - .56) / .24) : -.32 * (1 - ease((t - .80) / .20))
        const recoil = kick * Math.min(.15, 8 / Math.max(1, distance))
        const wave = t < .28 ? ease(t / .28) : t < .56
            ? 1 - 1.6 * ease((t - .28) / .28) : -.6 * kick
        const strain = wave * Math.min(1, distance / 30)
        const w = a.width + (b.width - a.width) * progress
        const h = a.height + (b.height - a.height) * progress
        const width = w + strain * (vertical ? -Math.min(10, w * .08) : Math.min(22, w * .20))
        const height = h + strain * (vertical ? Math.min(11, h * .28) : -h * .10)
        const x = a.x + (a.width - width) / 2 + dx * (progress + recoil)
        const y = a.y + (a.height - height) / 2 + dy * (progress + recoil)
        return Qt.rect(Math.max(0, Math.min(x, bounds.width - width)),
                       Math.max(0, Math.min(y, bounds.height - height)), width, height)
    }
    function retarget() {
        if (!initialized) return
        travel.stop()
        // A reversal starts from the current, possibly stretched rectangle.
        origin = Qt.rect(x, y, width, height)
        if (!animate || !visible || width <= 0 || height <= 0 ||
                destination.width <= 0 || destination.height <= 0 ||
                (Math.abs(x - destination.x) < .1 && Math.abs(y - destination.y) < .1)) {
            phase = 1
            place(destination)
            return
        }
        phase = 0
        travel.start()
    }
    onPhaseChanged: place(frame(phase))
    onDestinationChanged: retarget()
    onAnimateChanged: if (!animate) retarget()
    onVisibleChanged: if (!visible) retarget()
    Component.onCompleted: { place(destination); initialized = true }
    NumberAnimation {
        id: travel
        target: lens
        property: "phase"
        from: 0; to: 1; duration: 340
        easing.type: Easing.Linear
    }
}
