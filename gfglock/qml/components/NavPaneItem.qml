import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// One item of the navigation pane (NavPane.qml), as Windows 11 draws them: an icon and a label on a
// rounded row that fills under the pointer and while chosen. NavPane draws the accent mark beside
// the chosen page. Collapsed (`compact`), only the icon shows and the label becomes a tooltip.
// `iconComponent` replaces the icon (Smart Mode's bulb, a busy page's turning arrow); `checked`
// tints a toggle such as Smart Mode with `checkedTint`.
AbstractButton {
    id: item

    property string iconName: ""
    property Component iconComponent: null
    property bool chosen: false
    property bool compact: false
    property color checkedTint: Theme.accentSoft
    property string toolTipText: ""

    implicitHeight: 36
    implicitWidth: item.compact ? 40 : 200
    hoverEnabled: true
    focusPolicy: Qt.TabFocus
    Accessible.name: item.text
    ToolTip.visible: (item.hovered || item.visualFocus) && (item.compact || item.toolTipText.length > 0)
    ToolTip.text: item.toolTipText.length > 0 ? item.toolTipText : item.text
    ToolTip.delay: 500

    background: Rectangle {
        radius: Theme.radius
        color: item.checked ? item.checkedTint
             : item.chosen || item.hovered ? Theme.hoverLayer : "transparent"
        Behavior on color { ColorAnimation { duration: Theme.motionFast; easing.type: Theme.easeOut } }
        Rectangle {
            anchors.fill: parent
            radius: parent.radius
            color: item.down ? Theme.pressLayer : "transparent"
        }
        Rectangle {
            anchors.fill: parent
            radius: parent.radius
            visible: item.visualFocus
            color: "transparent"
            border.width: Theme.focusRingWidth
            border.color: Theme.focusRing
        }
    }

    contentItem: RowLayout {
        spacing: Theme.spaceMd
        Item {
            Layout.leftMargin: Theme.spaceMd - 2
            Layout.preferredWidth: 20
            Layout.preferredHeight: 20
            Loader {
                anchors.centerIn: parent
                sourceComponent: item.iconComponent
                active: item.iconComponent !== null
            }
            MotionIcon {
                anchors.centerIn: parent
                visible: item.iconComponent === null
                name: item.iconName
                size: Theme.iconLg
                selectable: true
                selected: item.chosen
                color: Theme.text
                hovered: item.hovered
                down: item.down
            }
        }
        Text {
            textFormat: Text.PlainText
            Layout.fillWidth: true
            visible: !item.compact
            text: item.text
            color: Theme.text
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontBody
            font.weight: item.chosen ? Font.DemiBold : Font.Normal
            elide: Text.ElideRight
        }
    }
}
