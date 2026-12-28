import QtQuick
import QtQuick.Controls

// The round box on a list row's thumbnail that picks the row for actions on several at once. It
// shows while the row is hovered or is the keyboard's current row, or anything is picked, and stays
// filled while the row is picked. Put it inside the row's Thumb; it sits on the card's top-left corner
// (a song's square card, too).
Item {
    id: mark

    property bool checked: false
    // Shown even when unchecked (the row is hovered or current, or other rows are picked).
    property bool shown: false
    // On a row without a picture, where a dark disc would stand out.
    property bool plain: false
    property string itemName: ""

    signal toggled()

    anchors.left: parent.left
    anchors.top: parent.top
    anchors.margins: Theme.spaceXs
    width: 18
    height: 18
    // Fades in and out with the row's hover, and grows a touch under the pointer.
    opacity: mark.shown || mark.checked ? 1 : 0
    visible: opacity > 0
    scale: markHover.hovered ? Theme.iconHoverScale : 1
    Behavior on opacity { NumberAnimation { duration: Theme.motionFast } }
    Behavior on scale { NumberAnimation { duration: Theme.motionMedium; easing.type: Theme.easeSpring } }
    Accessible.role: Accessible.CheckBox
    Accessible.name: "Select " + mark.itemName
    Accessible.checked: mark.checked
    ToolTip.visible: markHover.hovered
    ToolTip.text: mark.checked ? "Deselect (Ctrl+Space)" : "Select for actions on several at once (Ctrl+Space)"
    ToolTip.delay: 500

    Rectangle {
        anchors.fill: parent
        radius: width / 2
        color: mark.checked ? (markHover.hovered ? Theme.accentHover : Theme.accentFill)
            : mark.plain ? (markHover.hovered ? Theme.hoverLayer : "transparent")
            : markHover.hovered ? Qt.lighter(Theme.mediaBadge, 1.6) : Theme.mediaBadge
        border.width: 1.5
        border.color: !mark.plain ? Theme.mediaBadgeText : mark.checked ? Theme.accentFill : Theme.inputBorder
        Behavior on color { ColorAnimation { duration: Theme.motionFast } }
    }
    Icon {
        anchors.centerIn: parent
        opacity: mark.checked ? 1 : 0
        scale: mark.checked ? 1 : 0.4
        name: "check"
        size: Theme.iconXs
        color: Theme.mediaBadgeText
        Behavior on opacity { NumberAnimation { duration: Theme.motionFast } }
        Behavior on scale { NumberAnimation { duration: Theme.motionMedium; easing.type: Theme.easeSpring } }
    }
    // A passive handler for the tooltip, which leaves the row's own hover undisturbed.
    HoverHandler { id: markHover }
    MouseArea {
        anchors.fill: parent
        anchors.margins: -4
        cursorShape: Qt.PointingHandCursor
        onClicked: mark.toggled()
    }
}
