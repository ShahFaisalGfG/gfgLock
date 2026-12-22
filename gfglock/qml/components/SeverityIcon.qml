import QtQuick

// The icon at the start of a notice (an InfoBar in Windows 11): a glyph on a small filled circle in
// the notice's colour, so the kind of notice shows by shape and colour together. `tone` is "accent"
// (information, an offer), "warning", "danger", or "success".
Rectangle {
    id: badge

    property string name: "info"
    property string tone: "accent"

    implicitWidth: 20
    implicitHeight: 20
    radius: width / 2
    color: badge.tone === "warning" ? Theme.warning
         : badge.tone === "danger" ? Theme.danger
         : badge.tone === "success" ? Theme.success : Theme.accentFill
    Accessible.ignored: true

    Icon {
        anchors.centerIn: parent
        name: badge.name
        size: Theme.iconSm
        // Dark on the warning yellow (as Windows draws it), white on the other colours.
        color: badge.tone === "warning" && Theme.dark ? "#1b1b1b" : "#ffffff"
    }
}
