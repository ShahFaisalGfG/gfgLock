import QtQuick
import "FileKind.js" as FileKind

// A vault file's picture, or the icon of its kind until (or unless) it has one, with a video's or song's
// length in the corner. The picture comes as a data: address (services/vault_pictures.py) and isn't kept
// by Qt either. What is put inside (a SelectMark) sits on its top-left corner.
Rectangle {
    id: tile

    property string name: ""
    property string kind: ""
    property string source: ""
    property string length: ""
    property bool dimmed: false
    property int iconSize: Theme.iconLg

    radius: Theme.radius
    color: Theme.surfaceAlt
    border.width: 1
    border.color: Theme.border
    opacity: tile.dimmed ? 0.6 : 1

    Icon {
        anchors.centerIn: parent
        visible: picture.image.status !== Image.Ready
        name: tile.kind === "folder" ? "folder" : FileKind.iconOf(tile.name, [])
        size: tile.iconSize
        color: name === "file" ? Theme.textMuted : Theme.accent
    }
    RoundedImage {
        id: picture
        anchors.fill: parent
        anchors.margins: 1
        radius: tile.radius - 1
        source: tile.source
        image.cache: false
        // Portrait pictures and videos fit whole on a wide tile instead of being cut to a strip.
        fillMode: tile.width > tile.height && picture.image.implicitHeight > picture.image.implicitWidth
            ? Image.PreserveAspectFit : Image.PreserveAspectCrop
    }
    Rectangle {
        visible: tile.length.length > 0 && tile.width >= Theme.thumbWidth
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.margins: 3
        width: lengthText.implicitWidth + 8
        height: lengthText.implicitHeight + 2
        radius: 4
        color: Theme.mediaBadge
        Accessible.ignored: true

        Text {
            id: lengthText
            textFormat: Text.PlainText
            anchors.centerIn: parent
            text: tile.length
            font.family: Theme.fontFamilySmall
            font.pixelSize: Theme.fontCaption - 1
            font.weight: Font.DemiBold
            font.features: { "tnum": 1 }
            color: Theme.mediaBadgeText
        }
    }
}
