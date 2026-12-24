import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// A labeled single-line text box in Theme colors, with an optional error line.
ColumnLayout {
    id: field

    property string label: ""
    property string placeholderText: ""
    property string errorText: ""
    property string helpText: ""
    property string toolTipText: ""
    // What a screen reader calls the box when it has no visible label (the row's label beside it).
    property string accessibleName: ""
    property alias text: input.text
    property alias input: input
    // Controls drawn inside the box on its right (a paste button, a chip); the text stops before them.
    property alias trailing: trailingRow.data
    // A search box's look: fully round ends, and an icon (such as "search") before the text.
    property bool pill: false
    property string leadingIcon: ""

    signal accepted()
    signal editingFinished()

    function selectInput() {
        input.selectAll()
        input.forceActiveFocus()
    }

    spacing: Theme.spaceXs
    // A layout fills its row by default; a text box keeps the width it is given (the Part fields'
    // 96 px) unless its user asks it to fill.
    Layout.fillWidth: false

    Text {
        textFormat: Text.PlainText
        visible: field.label.length > 0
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
        font.family: Theme.fontFamily
        font.pixelSize: Theme.fontBody
        color: input.enabled ? Theme.text : Theme.textMuted
        selectByMouse: true
        leftPadding: field.leadingIcon.length > 0 ? 36 : field.pill ? 16 : 10
        rightPadding: (field.pill ? 6 : 10) + (trailingRow.implicitWidth > 0 ? trailingRow.implicitWidth + 4 : 0)
        topPadding: 0
        bottomPadding: 0
        verticalAlignment: TextInput.AlignVCenter
        Accessible.name: field.accessibleName || field.label || field.placeholderText
        Accessible.description: field.errorText || field.helpText || field.toolTipText
        onAccepted: field.accepted()
        onEditingFinished: field.editingFinished()

        // Shown on hover, and when Tab brings the keyboard here (not when a page puts the caret in it).
        ToolTip.visible: field.toolTipText.length > 0 && (input.hovered || input.activeFocus
            && (input.focusReason === Qt.TabFocusReason || input.focusReason === Qt.BacktabFocusReason))
        ToolTip.text: field.toolTipText
        ToolTip.delay: 600

        // Windows 11's text box: a light outline, and a line along the bottom (at least 3:1, WCAG
        // 1.4.11) that turns into a 2 px accent underline while typing, or danger red with an error.
        // A round search box (`pill`) has no straight edge for that line: its whole outline is 3:1,
        // and turns into a 2 px accent outline while typing.
        background: Rectangle {
            radius: field.pill ? height / 2 : Theme.radius
            color: input.enabled ? Theme.surface : Theme.surfaceAlt
            border.width: field.pill && input.activeFocus ? 2 : 1
            border.color: field.errorText.length > 0 ? Theme.danger
                : !field.pill ? Theme.border
                : input.activeFocus ? Theme.accentFill
                : input.enabled ? Theme.inputBorder : Theme.border
            Behavior on border.color { ColorAnimation { duration: Theme.motionFast } }
            Rectangle {
                visible: !field.pill
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                anchors.leftMargin: field.pill ? parent.radius : Theme.radius / 2
                anchors.rightMargin: field.pill ? parent.radius : Theme.radius / 2
                height: input.activeFocus || field.errorText.length > 0 ? 2 : 1
                color: field.errorText.length > 0 ? Theme.danger
                    : input.activeFocus ? Theme.accentFill
                    : input.enabled ? Theme.inputBorder : Theme.border
                Behavior on color { ColorAnimation { duration: Theme.motionFast } }
            }
        }

        Icon {
            anchors.left: parent.left
            anchors.leftMargin: 14
            anchors.verticalCenter: parent.verticalCenter
            visible: field.leadingIcon.length > 0
            name: field.leadingIcon
            size: Theme.iconLg
            color: input.activeFocus ? Theme.accent : Theme.textMuted
            Behavior on color { ColorAnimation { duration: Theme.motionFast } }
        }

        // A plain centred placeholder. The Material style's own placeholder floats up to the top
        // border as a label, which, with no top padding, overlaps the field's edge.
        Text {
            textFormat: Text.PlainText
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            leftPadding: input.leftPadding
            rightPadding: input.rightPadding
            visible: input.text.length === 0
            text: field.placeholderText
            color: Theme.textMuted
            font: input.font
            elide: Text.ElideRight
            verticalAlignment: Text.AlignVCenter
            Accessible.ignored: true
        }

        Row {
            id: trailingRow
            anchors.right: parent.right
            anchors.rightMargin: 4
            anchors.verticalCenter: parent.verticalCenter
            spacing: 2
        }
    }

    Text {
        textFormat: Text.PlainText
        Layout.fillWidth: true
        // A blank errorText (" ") marks the box without a line of text under it.
        visible: text.trim().length > 0
        text: field.errorText || field.helpText
        font.family: Theme.fontFamilySmall
        font.pixelSize: Theme.fontCaption
        color: field.errorText.length > 0 ? Theme.danger : Theme.textMuted
        wrapMode: Text.WordWrap
        Accessible.role: Accessible.StaticText
        Accessible.name: text
    }
}
