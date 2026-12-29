import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// One file or folder of an open vault as a row: its picture or icon, name, and facts, with More. It opens
// on a double-click or Enter. While the list shows one kind of media, rows are taller, with wide pictures
// (`large`). VaultFileCard is the same item in the grid.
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
    property bool large: false
    readonly property bool _focused: item.current && !!item.ListView.view && item.ListView.view.activeFocus

    implicitHeight: item.large ? Theme.rowMedia : Theme.rowFile
    Accessible.role: Accessible.ListItem
    Accessible.name: item.name + ", " + item.facts + (item.place ? ", in " + item.place : "")
    Accessible.selectable: true
    Accessible.selected: item.selected
    // Its picture is made when it comes into view, and once more if it was let go of meanwhile.
    onPathChanged: item.pictureWanted(item.path)
    Component.onCompleted: item.pictureWanted(item.path)
    HoverHandler { id: hover }

    RowBackground {
        anchors.fill: parent
        hovered: hover.hovered
        focused: item._focused
        selected: item.selected
    }
    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        onClicked: function (mouse) {
            if (item.ListView.view) {
                item.ListView.view.currentIndex = item.index
                item.ListView.view.forceActiveFocus()
            }
            if (mouse.button === Qt.RightButton) item.menuRequested(item.index)
            else item.rowClicked(item.index, mouse.modifiers)
        }
        onDoubleClicked: item.activated(item.index)
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: Theme.spaceSm
        anchors.rightMargin: Theme.spaceSm
        spacing: Theme.spaceMd

        VaultPicture {
            Layout.preferredWidth: item.large ? Theme.thumbWidth : Theme.fileTile
            Layout.preferredHeight: item.large ? Theme.thumbHeight : Theme.fileTile
            name: item.name
            kind: item.kind
            source: item.picture
            length: item.length
            dimmed: item.dimmed

            SelectMark {
                checked: item.selected
                shown: item.selecting || hover.hovered || item._focused
                itemName: item.name
                onToggled: item.selectToggled(item.index)
            }
        }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 2
            Text {
                id: nameText
                textFormat: Text.PlainText
                Layout.fillWidth: true
                text: item.name
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontBody
                color: item.dimmed ? Theme.textMuted : Theme.text
                elide: Text.ElideMiddle
                ToolTip.visible: nameHover.hovered && nameText.truncated
                ToolTip.text: item.name
                ToolTip.delay: 700
                HoverHandler { id: nameHover }
            }
            Text {
                textFormat: Text.PlainText
                Layout.fillWidth: true
                text: [item.large || !item.length ? "" : item.length, item.facts, item.place].filter(part => part.length > 0).join(Theme.dot)
                font.family: Theme.fontFamilySmall
                font.pixelSize: Theme.fontCaption
                color: Theme.textMuted
                elide: Text.ElideRight
            }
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
