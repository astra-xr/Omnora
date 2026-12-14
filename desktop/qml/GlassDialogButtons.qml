import QtQuick
import QtQuick.Controls

DialogButtonBox {
    delegate: GlowButton {
        primary: DialogButtonBox.buttonRole === DialogButtonBox.AcceptRole
        destructive: DialogButtonBox.buttonRole === DialogButtonBox.DestructiveRole
    }
    background: Item {}
}
