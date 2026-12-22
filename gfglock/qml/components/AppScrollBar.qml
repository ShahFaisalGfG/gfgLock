import QtQuick
import QtQuick.Controls

// The apps' one scroll bar, in each app's own colors (Theme): a thin rounded handle that widens under
// the pointer and takes the accent color while dragged, over a faint track while the pointer is on it.
// It shows while the content scrolls or the pointer is on it and fades out a moment after (at once,
// with no fade, while Windows' Animation effects is off), and never while the content fits. It sits in
// the lane every list and scrolling page keeps free on its right (Theme.scrollLane), so it never
// covers a row, a card, or a button.
ScrollBar {
    id: bar

    // The room the rows beside it leave free: the lane while the bar can show, none while the content
    // fits. Only for rows of a fixed height; rows that wrap keep Theme.scrollLane always, so their
    // height never depends on whether the bar shows.
    readonly property int lane: bar.visible ? Theme.scrollLane : 0
    // Scrolling, dragged, or under the pointer.
    readonly property bool engaged: bar.active || bar.pressed || bar.hovered

    readonly property bool _vertical: bar.orientation === Qt.Vertical
    readonly property bool _wide: bar.hovered || bar.pressed
    readonly property real _length: bar._vertical ? bar.height - bar.topPadding - bar.bottomPadding
                                                  : bar.width - bar.leftPadding - bar.rightPadding
    property bool _shown: false

    function _wake() {
        bar._shown = true
        if (!bar.engaged) idle.restart()
    }

    policy: ScrollBar.AsNeeded
    visible: bar.size > 0 && bar.size < 1
    hoverEnabled: true
    padding: Theme.scrollBarInset
    // A long list still gets a handle long enough to grab.
    minimumSize: bar._length > 0 ? Math.min(1, Theme.scrollHandleMin / bar._length) : 0
    opacity: bar._shown ? 1 : 0
    Behavior on opacity { NumberAnimation { duration: Theme.motionMedium; easing.type: Theme.easeOut } }

    onEngagedChanged: {
        if (bar.engaged) {
            idle.stop()
            bar._shown = true
        } else {
            idle.restart()
        }
    }
    // Scrolled by the wheel, the keyboard, or the app: show where the view is now.
    onPositionChanged: if (bar.visible) bar._wake()

    Timer {
        id: idle
        interval: Theme.scrollIdle
        onTriggered: if (!bar.engaged) bar._shown = false
    }

    contentItem: Item {
        implicitWidth: Theme.scrollBarWidth
        implicitHeight: Theme.scrollBarWidth

        Rectangle {
            property real thickness: bar._wide ? Theme.scrollBarWidth : Theme.scrollBarThin
            Behavior on thickness { NumberAnimation { duration: Theme.motionFast; easing.type: Theme.easeOut } }
            // Against the outer edge, as Windows draws its own bars.
            x: bar._vertical ? parent.width - thickness : 0
            y: bar._vertical ? 0 : parent.height - thickness
            width: bar._vertical ? thickness : parent.width
            height: bar._vertical ? parent.height : thickness
            radius: thickness / 2
            color: bar.pressed ? Theme.accent : bar.hovered ? Theme.scrollHandleHover : Theme.scrollHandle
            Behavior on color { ColorAnimation { duration: Theme.motionFast } }
        }
    }

    background: Item {
        implicitWidth: Theme.scrollBarWidth + 2 * Theme.scrollBarInset
        implicitHeight: Theme.scrollBarWidth + 2 * Theme.scrollBarInset

        Rectangle {
            anchors.fill: parent
            anchors.margins: Theme.scrollBarInset
            radius: Math.min(width, height) / 2
            color: Theme.scrollTrack
            opacity: bar._wide ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: Theme.motionFast } }
        }
    }
}
