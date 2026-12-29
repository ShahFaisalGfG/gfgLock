import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// One file or folder of an open vault as a card in the grid: its picture over its name and facts. It does
// what the list's rows do (VaultFileItem).
Item {
    id: item

    signal activated(int index)
    signal menuRequested(int index)
    signal selectToggled(int index)
    signal rowClicked(int index, int modifiers)
    signal pictureWanted(string path)

    required property int index
    required property string path
    required property string name
    required property string kind
    required property string facts
    required property string place
    required property bool dimmed
    required property string picture
    required property string length
    property bool current: false
    property bool selected: false
    // Something is selected, so every item shows its mark.
    property bool selecting: false
    readonly property bool _focused: item.current && !!item.GridView.view && item.GridView.view.activeFocus

    Accessible.role: Accessible.ListItem
    Accessible.name: item.name + ", " + item.facts + (item.place ? ", in " + item.place : "")
    Accessible.selectable: true
    Accessible.selected: item.selected
    // Its picture is made when it comes into view, and once more if it was let go of meanwhile.
    onPathChanged: item.pictureWanted(item.path)
    Component.onCompleted: item.pictureWanted(item.path)
    HoverHandler { id: hover }

    RowBackground {
        id: background
        anchors.fill: parent
        anchors.rightMargin: Theme.spaceSm
        anchors.bottomMargin: Theme.spaceSm
        hovered: hover.hovered
        focused: item._focused
        selected: item.selected
        card: true
    }
    MouseArea {
        anchors.fill: background
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        onClicked: function (mouse) {
            if (item.GridView.view) {
                item.GridView.view.currentIndex = item.index
                item.GridView.view.forceActiveFocus()
            }
            if (mouse.button === Qt.RightButton) item.menuRequested(item.index)
            else item.rowClicked(item.index, mouse.modifiers)
        }
        onDoubleClicked: item.activated(item.index)
    }

    ColumnLayout {
        anchors.fill: background
        anchors.margins: Theme.spaceSm
        spacing: Theme.spaceXs

        VaultPicture {
            Layout.fillWidth: true
            Layout.preferredHeight: Math.round(width * 9 / 16)
            name: item.name
            kind: item.kind
            source: item.picture
            length: item.length
            dimmed: item.dimmed
            iconSize: Theme.iconXl

            SelectMark {
                checked: item.selected
                shown: item.selecting || hover.hovered || item._focused
                itemName: item.name
                onToggled: item.selectToggled(item.index)
            }
        }
        Text {
            id: nameText
            textFormat: Text.PlainText
            Layout.fillWidth: true
            Layout.fillHeight: true
            text: item.name
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontBody
            color: item.dimmed ? Theme.textMuted : Theme.text
            wrapMode: Text.Wrap
            maximumLineCount: 2
            elide: Text.ElideRight
            ToolTip.visible: nameHover.hovered && nameText.truncated
            ToolTip.text: item.name
            ToolTip.delay: 700
            HoverHandler { id: nameHover }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 0
            Text {
                textFormat: Text.PlainText
                Layout.fillWidth: true
                text: item.place || item.facts
                font.family: Theme.fontFamilySmall
                font.pixelSize: Theme.fontCaption
                color: Theme.textMuted
                elide: Text.ElideRight
            }
            AppButton {
                Accessible.description: item.name
                kind: "ghost"
                compact: true
                iconName: "more"
                toolTipText: "More actions"
                onClicked: item.menuRequested(item.index)
            }
        }
    }
}
