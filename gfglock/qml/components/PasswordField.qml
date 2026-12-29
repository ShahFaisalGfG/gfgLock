// qmllint disable unqualified
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// A labeled password box with a show/hide button, a Caps Lock warning while it has focus, an
// optional error line, and an optional strength meter. The meter is spelled out in words as
// well as with its bar.
ColumnLayout {
    id: field

    property string label: "Password"
    property string errorText: ""
    property string helpText: ""
    property bool showStrength: false
    property alias text: input.text

    signal accepted()
    // Enter or leaving the box (see TextInput.editingFinished).
    signal editingFinished()

    // 0 empty, 1 very weak (under 8 characters), 2 weak, 3 fair, 4 good, 5 strong; the rules are
    // shared with the command line (core/passwords.py).
    readonly property int strength: appController.passwordStrength(input.text)
    readonly property var _strengthNames: ["", "Very weak", "Weak", "Fair", "Good", "Strong"]
    property bool _capsLock: false

    function forceInputFocus() { input.forceActiveFocus() }

    // Focuses the box with its text selected, so typing replaces it.
    function selectInput() {
        input.selectAll()
        input.forceActiveFocus()
    }

    function _checkCapsLock() { field._capsLock = input.activeFocus && appController.capsLockOn() }

    spacing: Theme.spaceXs

    Text {
        textFormat: Text.PlainText
        text: field.label
        font.family: Theme.fontFamily
        font.pixelSize: Theme.fontBody
        color: field.enabled ? Theme.text : Theme.textMuted
        Accessible.ignored: true
    }

    TextField {
        id: input
        Layout.fillWidth: true
        implicitHeight: Theme.controlHeight
        echoMode: revealButton.checked ? TextInput.Normal : TextInput.Password
        font.family: Theme.fontFamily
        font.pixelSize: Theme.fontBody
        color: input.enabled ? Theme.text : Theme.textMuted
        selectByMouse: true
        leftPadding: 10
        rightPadding: revealButton.width + 6
        topPadding: 0
        bottomPadding: 0
        verticalAlignment: TextInput.AlignVCenter
        inputMethodHints: Qt.ImhSensitiveData | Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
        Accessible.name: field.label
        // Qt gives the box no name while the password is hidden, so the description says what it is.
        Accessible.description: [revealButton.checked ? "" : field.label, field.errorText || field.helpText]
            .filter(text => text.length > 0).join(". ")
        Accessible.passwordEdit: !revealButton.checked
        onAccepted: field.accepted()
        onEditingFinished: field.editingFinished()
        onActiveFocusChanged: field._checkCapsLock()
        // Released as well as pressed: the Caps Lock key changes the state as it goes down.
        Keys.onPressed: field._checkCapsLock()
        Keys.onReleased: field._checkCapsLock()

        // StyledTextField's Windows 11 box: a light outline, and a line along the bottom (at least
        // 3:1) that turns into a 2 px accent underline while typing, or danger red with an error. A
        // disabled box (during a run) takes the muted fill, so it doesn't look editable.
        background: Rectangle {
            radius: Theme.radius
            color: input.enabled ? Theme.surface : Theme.surfaceAlt
            border.width: 1
            border.color: field.errorText.length > 0 ? Theme.danger : Theme.border
            Behavior on color { ColorAnimation { duration: Theme.motionFast } }
            Behavior on border.color { ColorAnimation { duration: Theme.motionFast; easing.type: Theme.easeOut } }
            Rectangle {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                anchors.leftMargin: Theme.radius / 2
                anchors.rightMargin: Theme.radius / 2
                height: input.activeFocus || field.errorText.length > 0 ? 2 : 1
                color: field.errorText.length > 0 ? Theme.danger
                    : input.activeFocus ? Theme.accentFill
                    : input.enabled ? Theme.inputBorder : Theme.border
                Behavior on color { ColorAnimation { duration: Theme.motionFast } }
            }
        }

        AppButton {
            id: revealButton
            anchors.right: parent.right
            // Centred in the box, as far from its right edge as from its top.
            anchors.rightMargin: (input.height - revealButton.height) / 2
            anchors.verticalCenter: parent.verticalCenter
            kind: "ghost"
            compact: true
            checkable: true
            iconName: checked ? "hide" : "view"
            toolTipText: checked ? "Hide the password" : "Show the password"
            // Out of the Tab order, so Tab goes straight from one password box to the next.
            focusPolicy: Qt.NoFocus
        }
    }

    RowLayout {
        Layout.fillWidth: true
        visible: field._capsLock
        spacing: Theme.spaceXs

        Icon {
            name: "warning"
            size: Theme.iconSm
            color: Theme.warning
        }
        Text {
            textFormat: Text.PlainText
            Layout.fillWidth: true
            text: "Caps Lock is on"
            font.family: Theme.fontFamilySmall
            font.pixelSize: Theme.fontCaption
            color: Theme.warning
            Accessible.role: Accessible.StaticText
            Accessible.name: text
        }
    }

    // Strength meter: a bar plus the strength in words.
    RowLayout {
        Layout.fillWidth: true
        visible: field.showStrength && input.text.length > 0
        spacing: Theme.spaceSm

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 4
            radius: 2
            color: Theme.border
            Accessible.ignored: true

            Rectangle {
                height: parent.height
                radius: 2
                width: parent.width * field.strength / 5
                color: field.strength <= 2 ? Theme.danger : field.strength === 3 ? Theme.warning : Theme.success
                Behavior on width { NumberAnimation { duration: Theme.motionMedium; easing.type: Theme.easeOut } }
                Behavior on color { ColorAnimation { duration: Theme.motionMedium } }
            }
        }
        Text {
            textFormat: Text.PlainText
            text: "Strength: " + field._strengthNames[field.strength]
            font.family: Theme.fontFamilySmall
            font.pixelSize: Theme.fontCaption
            color: Theme.textMuted
            Accessible.role: Accessible.StaticText
            Accessible.name: text
        }
    }

    Text {
        textFormat: Text.PlainText
        Layout.fillWidth: true
        visible: text.length > 0
        text: field.errorText || field.helpText
        font.family: Theme.fontFamilySmall
        font.pixelSize: Theme.fontCaption
        color: field.errorText.length > 0 ? Theme.danger : Theme.textMuted
        wrapMode: Text.WordWrap
        Accessible.role: Accessible.StaticText
        Accessible.name: text
    }
}
