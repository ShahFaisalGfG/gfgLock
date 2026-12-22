import QtQuick

// A list row's background, shared by every list: the hover and the keyboard's current row (only
// while its list has focus) fade in and out, a picked row keeps its tint and still shows the hover,
// and keyboard focus rings the row inside its edge. Put it in the row with anchors.fill and a z
// below the row's content. A `card` row (a download, a Library item) is a Windows 11 card even at
// rest: filled, outlined, and rounded, in a list that leaves a gap between its cards.
Rectangle {
    id: background

    property bool hovered: false
    // The keyboard's current row, in a list that has focus.
    property bool focused: false
    property bool selected: false
    property bool card: false

    radius: background.card ? Theme.radiusLarge : Theme.radius
    // Fading from the hover color with no alpha, not from transparent black, keeps the light theme
    // from flashing grey.
    color: background.selected ? (background.hovered ? Theme.selectedHover : Theme.accentSoft)
        : background.hovered || background.focused ? Theme.surfaceHover
        : background.card ? Theme.surface : Qt.alpha(Theme.surfaceHover, 0)
    border.width: background.card && !background.focused ? 1 : Theme.focusRingWidth
    border.color: background.focused ? Theme.focusRing
        : background.card ? Theme.border : Qt.alpha(Theme.focusRing, 0)
    Behavior on color { ColorAnimation { duration: Theme.motionFast; easing.type: Theme.easeOut } }
    Behavior on border.color { ColorAnimation { duration: Theme.motionFast } }
}
