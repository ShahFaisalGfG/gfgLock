import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// The app's single button style: "primary", "secondary", "ghost", or "danger", with an optional
// icon. Icon-only buttons must set toolTipText, which also becomes their accessible name.
// Keyboard focus draws a visible ring (WCAG 2.4.7). A checked toggle shows on a tinted background
// and says so to screen readers; an icon-only one (Show the password) also turns its icon the
// accent color, while one with a label keeps its label in the text color.
// Hover and press wash over the button's own fill (Theme.hoverLayer, pressLayer), so they show on a
// hovered row and on a checked button too; colors fade between states, a press sinks the button in
// slightly, and its icon answers the pointer (MotionIcon).
Button {
    id: control

    property string kind: "secondary"
    property string iconName: ""
    property string toolTipText: ""
    property bool compact: false
    // Square corners on one side, where the button joins another in a row of choices.
    property bool flatLeft: false
    property bool flatRight: false
    // False for buttons joined to others, where a sinking one would open a gap.
    property bool sinks: true
    // No outline for a "secondary" button inside a group that draws one around all of them.
    property bool outlined: control.kind === "secondary"
    // Drawn in place of the font icon, for an icon that changes shape (a tab's turning busy arrow).
    property Component iconComponent: null
    // The background while checked.
    property color checkedTint: Theme.accentSoft
    // Drawn over an accent fill that isn't its own (a tab strip's sliding highlight): light text and icon.
    property bool onAccent: false
    // A circle in place of the rounded square, for an icon-only button that leads its row.
    property bool round: false
    // Its icon outlined, and filled while checked or chosen (Icon's `selectable`): toggles and tabs.
    property bool selectable: control.checkable
    readonly property real _radius: control.round ? control.height / 2 : Theme.radius

    readonly property bool _iconOnly: control.text.length === 0 && (control.iconName.length > 0 || control.iconComponent !== null)
    // Primary buttons are already accent-filled, so only the other kinds draw a checked state.
    readonly property bool _on: control.checked && control.kind !== "primary"
    readonly property color _fg: {
        if (!control.enabled) return Theme.textMuted
        if (control.onAccent) return Theme.textOnAccent
        if (control._on) return control._iconOnly ? Theme.accent : Theme.text
        switch (control.kind) {
        case "primary": return Theme.textOnAccent
        case "danger":  return Theme.danger
        case "ghost":   return Theme.text
        default:        return Theme.text
        }
    }

    implicitHeight: control.compact ? Theme.controlCompact : Theme.controlHeight
    implicitWidth: control._iconOnly
        ? implicitHeight
        : Math.max(implicitHeight, contentItem.implicitWidth + leftPadding + rightPadding)
    leftPadding: control._iconOnly ? 0 : (control.compact ? 10 : 14)
    rightPadding: control._iconOnly ? 0 : (control.compact ? 10 : 14)
    topPadding: 0
    bottomPadding: 0
    // The Material style insets the background 6 px top and bottom by default, which drew every
    // button 12 px shorter than its layout height (cramped pills, misaligned with text fields).
    topInset: 0
    bottomInset: 0
    leftInset: 0
    rightInset: 0
    font.family: Theme.fontFamily
    font.pixelSize: Theme.fontBody
    focusPolicy: Qt.StrongFocus
    hoverEnabled: true
    scale: control.down && control.sinks ? Theme.pressScale : 1
    Behavior on scale { NumberAnimation { duration: Theme.motionFast; easing.type: Theme.easeOut } }

    ToolTip.visible: control.toolTipText.length > 0 && (control.hovered || control.visualFocus)
    ToolTip.text: control.toolTipText
    ToolTip.delay: 500
    ToolTip.timeout: control.hovered ? -1 : Theme.focusTipTimeout

    Accessible.role: Accessible.Button
    Accessible.name: control.text.length > 0 ? control.text : control.toolTipText
    Accessible.description: control.text.length > 0 ? control.toolTipText : ""
    Accessible.checkable: control.checkable
    Accessible.checked: control.checked

    contentItem: RowLayout {
        spacing: 6

        MotionIcon {
            Layout.alignment: Qt.AlignVCenter
            Layout.fillWidth: control._iconOnly
            visible: control.iconName.length > 0 && control.iconComponent === null
            name: control.iconName
            size: control.compact ? Theme.iconSm : Theme.iconMd
            color: control._fg
            selectable: control.selectable
            selected: control._on || control.onAccent
            hovered: control.hovered
            down: control.down
            active: control.enabled
            Behavior on color { ColorAnimation { duration: Theme.motionFast } }
        }
        // A drawn icon answers the pointer like a plain font one (MotionIcon): it grows under the
        // pointer and squeezes while pressed.
        Loader {
            readonly property bool _moves: control.enabled && Theme.motion
            Layout.alignment: control._iconOnly ? Qt.AlignCenter : Qt.AlignVCenter
            Layout.preferredWidth: control.compact ? Theme.iconSm : Theme.iconMd
            Layout.preferredHeight: control.compact ? Theme.iconSm : Theme.iconMd
            visible: control.iconComponent !== null
            active: control.iconComponent !== null
            sourceComponent: control.iconComponent
            scale: !_moves ? 1 : control.down ? Theme.iconPressScale : control.hovered ? Theme.iconHoverScale : 1
            Behavior on scale { NumberAnimation { duration: Theme.motionMedium; easing.type: Theme.easeSpring } }
        }
        Text {
            textFormat: Text.PlainText
            Layout.alignment: Qt.AlignVCenter
            visible: control.text.length > 0
            text: control.text
            font: control.font
            color: control._fg
            Behavior on color { ColorAnimation { duration: Theme.motionFast } }
            elide: Text.ElideRight
            Accessible.ignored: true
        }
    }

    background: Rectangle {
        id: fill
        radius: control._radius
        topLeftRadius: control.flatLeft ? 0 : control._radius
        bottomLeftRadius: control.flatLeft ? 0 : control._radius
        topRightRadius: control.flatRight ? 0 : control._radius
        bottomRightRadius: control.flatRight ? 0 : control._radius
        // The kind's own fill; primary and danger also darken for hover and press, the rest take the
        // wash below.
        color: {
            if (control.kind === "primary") {
                if (!control.enabled) return Theme.border
                return control.down ? Theme.accentPressed : control.hovered ? Theme.accentHover : Theme.accentFill
            }
            if (control.kind === "danger" && control.enabled && (control.hovered || control.down))
                return control.down ? Theme.dangerPressed : Theme.dangerSoft
            if (control._on && control.enabled) return control.checkedTint
            return control.kind === "secondary" ? Theme.surface : "transparent"
        }
        Behavior on color { ColorAnimation { duration: Theme.motionFast; easing.type: Theme.easeOut } }
        border.width: control.outlined ? 1 : 0
        border.color: control.hovered && control.enabled ? Theme.borderStrong : Theme.border
        Behavior on border.color { ColorAnimation { duration: Theme.motionFast } }

        // Windows 11's raised edge: along the bottom in the light theme, the top in the dark one.
        Rectangle {
            visible: control.enabled && (control.kind === "primary" || control.outlined)
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.leftMargin: control._radius
            anchors.rightMargin: control._radius
            y: Theme.dark ? 0 : parent.height - 1
            height: 1
            color: control.kind === "primary" ? Theme.accentEdge : Theme.controlEdge
        }

        // Hover and press over any fill: a row the pointer is on, a checked toggle, a tinted card.
        Rectangle {
            anchors.fill: parent
            visible: control.kind !== "primary" && control.kind !== "danger"
            topLeftRadius: fill.topLeftRadius
            bottomLeftRadius: fill.bottomLeftRadius
            topRightRadius: fill.topRightRadius
            bottomRightRadius: fill.bottomRightRadius
            color: !control.enabled ? "transparent"
                : control.down ? Theme.pressLayer : control.hovered ? Theme.hoverLayer : "transparent"
            Behavior on color { ColorAnimation { duration: Theme.motionFast; easing.type: Theme.easeOut } }
        }

        Rectangle {
            anchors.fill: parent
            anchors.margins: -Theme.focusRingGap
            radius: control._radius + Theme.focusRingGap
            color: "transparent"
            border.width: Theme.focusRingWidth
            border.color: Theme.focusRing
            opacity: control.visualFocus ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: Theme.motionFast } }
        }
    }
}
