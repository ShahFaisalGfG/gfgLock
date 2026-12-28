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
        // Shares the row 45 to 55 with the label, up to 280. Not from the row's width: a size that
        // follows the layout's own makes it arrange itself again.
        Layout.fillWidth: root.fillControl
        Layout.preferredWidth: root.fillControl ? 1.22 : -1
        Layout.maximumWidth: root.fillControl ? 280 : implicitWidth
        Layout.alignment: Qt.AlignVCenter | Qt.AlignRight
        spacing: Theme.spaceSm
    }
}
