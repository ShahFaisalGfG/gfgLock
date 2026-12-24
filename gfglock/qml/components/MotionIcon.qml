import QtQuick

// A button's icon that answers the pointer. Under the pointer it grows a little, or moves its own way
// by name (Theme.iconMotions): a download arrow dips, a chevron slides, a refresh icon turns, a folder
// lifts. Pressed, it squeezes. Becoming selected (its filled form), it springs into place. Still while
// Windows' Animation effects is off, and while `active` is false (a disabled button).
Icon {
    id: icon

    // The owning control's state.
    property bool hovered: false
    property bool down: false
    property bool active: true

    readonly property string _motion: Theme.iconMotions[icon.name] ?? ""
    readonly property bool _over: icon.active && icon.hovered && Theme.motion
    readonly property bool _pressed: icon.active && icon.down && Theme.motion
    // Icons that move or turn don't also grow; "pulse" grows more than the rest.
    readonly property bool _grows: icon._motion === "" || icon._motion === "pulse"
    readonly property real _hoverScale: icon._motion === "pulse" ? 1 + (Theme.iconHoverScale - 1) * 1.5 : Theme.iconHoverScale

    // Distance-field text keeps the glyph sharp while it scales and turns.
    renderType: Text.QtRendering
    transformOrigin: Item.Center
    scale: (icon._pressed ? Theme.iconPressScale : icon._over && icon._grows ? icon._hoverScale : 1) * icon.glyphScale
    rotation: !icon._over ? 0
        : icon._motion === "spin" ? 180 : icon._motion === "turn" ? 45 : icon._motion === "quarter" ? 90 : 0
    transform: [
        Translate {
            x: !icon._over ? 0 : icon._motion === "right" ? Theme.nudge : icon._motion === "left" ? -Theme.nudge : 0
            y: !icon._over ? 0 : icon._motion === "dip" ? Theme.nudge : icon._motion === "lift" ? -Theme.nudge : 0
            Behavior on x { NumberAnimation { duration: Theme.motionMedium; easing.type: Theme.easeOut } }
            Behavior on y { NumberAnimation { duration: Theme.motionMedium; easing.type: Theme.easeOut } }
        },
        Scale {
            id: pop
            origin.x: icon.width / 2
            origin.y: icon.height / 2
        }
    ]
    Behavior on scale { NumberAnimation { duration: Theme.motionMedium; easing.type: Theme.easeSpring } }
    Behavior on rotation { NumberAnimation { duration: Theme.motionSlow; easing.type: Theme.easeOut } }

    onSelectedChanged: if (icon.selected && Theme.motion) popIn.restart()

    ParallelAnimation {
        id: popIn
        NumberAnimation { target: pop; property: "xScale"; from: 0.7; to: 1; duration: Theme.motionSlow; easing.type: Theme.easeSpring }
        NumberAnimation { target: pop; property: "yScale"; from: 0.7; to: 1; duration: Theme.motionSlow; easing.type: Theme.easeSpring }
    }
}
