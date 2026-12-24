import QtQuick
import QtQuick.Layouts

// A settings row, as in Windows' Settings: the label, with an optional hint under it, on the left and
// the control on the right. Set `fillControl` for a control that takes a width (a combo box, a text
// box); leave it off for one with its own (a switch, buttons). The same file in every app.
RowLayout {
    id: root

    property string label: ""
    property string hint: ""
    property bool fillControl: false
    default property alias control: slot.data

    Layout.fillWidth: true
    Layout.minimumHeight: Theme.controlHeight
    spacing: Theme.spaceLg

    ColumnLayout {
        Layout.fillWidth: true
        Layout.preferredWidth: 1
        spacing: 2

        Text {
            textFormat: Text.PlainText
            Layout.fillWidth: true
            text: root.label
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontBody
            color: root.enabled ? Theme.text : Theme.textMuted
            wrapMode: Text.WordWrap
            Accessible.ignored: true
        }
        Text {
            textFormat: Text.PlainText
            Layout.fillWidth: true
            visible: root.hint.length > 0
            text: root.hint
            font.family: Theme.fontFamilySmall
            font.pixelSize: Theme.fontCaption
            color: Theme.textMuted
            wrapMode: Text.Wrap
        }
    }

    RowLayout {
        id: slot
        Layout.fillWidth: false
        Layout.preferredWidth: root.fillControl ? Math.min(280, root.width * 0.55) : -1
        Layout.alignment: Qt.AlignVCenter | Qt.AlignRight
        spacing: Theme.spaceSm
    }
}
