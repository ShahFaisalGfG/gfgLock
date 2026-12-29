// qmllint disable unqualified
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "FileKind.js" as FileKind

// One row of a queue: what kind of file it is, name, size or result, and a status badge. Status is always
// spelled out in text and with an icon, never by color alone. Once a file has a result, its
// message (where it was saved, why it failed, or a note on a finished file) replaces the size
// and folder line. Double-clicking a finished row opens its result.
Rectangle {
    id: fileItem

    signal clicked(int index, int modifiers)
    signal doubleClicked(int index)
    signal contextMenuRequested(int index)
    signal removeRequested(int index)

    required property int index
    required property string name
    required property string path
    required property string folder
    required property string size
    required property string ext
    required property bool selected
    required property string status
    required property real progress
    required property string message
    property bool current: false
    property bool listHasFocus: false
    // While the list runs, rows can't be removed: the run already has its files.
    property bool listBusy: false

    readonly property bool _busy: fileItem.status === "working"
    // Under the pointer, a row the list can still drop shows Remove in place of its status.
    readonly property bool _removable: hover.hovered && !fileItem._busy && !fileItem.listBusy
    readonly property bool _encrypted: appController.encryptedExtensions.indexOf("." + fileItem.ext.toLowerCase()) >= 0
    readonly property string statusText: {
        switch (fileItem.status) {
        case "working":
            // Once every byte is read, the output is still being flushed to disk.
            if (fileItem.progress >= 0.999) return "Finishing..."
            return fileItem.progress > 0 ? Math.floor(fileItem.progress * 100) + "%" : "Working"
        case "done":    return "Done"
        case "checked": return "Checked"
        case "skipped": return "Skipped"
        case "failed":  return "Failed"
        default:        return "Waiting"
        }
    }
    readonly property string _tone: {
        switch (fileItem.status) {
        case "working": return "accent"
        case "done":    return "success"
        case "checked": return "success"
        case "failed":  return "danger"
        default:        return "neutral"
        }
    }
    readonly property string _statusIcon: {
        switch (fileItem.status) {
        case "done":    return "completed"
        case "checked": return "check"
        case "failed":  return "error"
        case "skipped": return "skip"
        case "working": return "sync"
        default:        return ""
        }
    }

    implicitHeight: Theme.rowFile
    color: "transparent"

    Accessible.role: Accessible.ListItem
    Accessible.name: fileItem.name + ", " + fileItem.statusText + (fileItem.message ? ", " + fileItem.message : "")
    Accessible.description: fileItem.size + ", " + fileItem.folder
    Accessible.selectable: true
    Accessible.selected: fileItem.selected

    HoverHandler { id: hover }

    // The full path and message, when the row cuts one short or the message hides the folder.
    ToolTip.visible: hover.hovered && !removeButton.hovered
        && (nameText.truncated || detailText.truncated || fileItem.message.length > 0)
    ToolTip.text: fileItem.message ? fileItem.path + "\n" + fileItem.message : fileItem.path
    ToolTip.delay: 900

    // The hover, the keyboard's current row (only while the list has focus), and a picked row's
    // tint, as every list in the sister apps draws them.
    RowBackground {
        anchors.fill: parent
        z: -2
        hovered: hover.hovered
        focused: fileItem.current && fileItem.listHasFocus
        selected: fileItem.selected
    }

    // A picked row's accent edge, which fades with its tint.
    Rectangle {
        anchors.left: parent.left
        anchors.verticalCenter: parent.verticalCenter
        width: 3
        height: parent.height - 2 * Theme.spaceSm
        radius: width / 2
        color: Theme.accent
        opacity: fileItem.selected ? 1 : 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: Theme.motionFast; easing.type: Theme.easeOut } }
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: Theme.spaceMd
        anchors.rightMargin: Theme.spaceSm
        spacing: Theme.spaceMd

        // What kind of file it is; an encrypted one has a lock in the corner.
        Rectangle {
            Layout.preferredWidth: Theme.fileTile
            Layout.preferredHeight: Theme.fileTile
            radius: Theme.radius
            color: Theme.surfaceAlt
            border.width: 1
            border.color: Theme.border

            Icon {
                anchors.centerIn: parent
                name: FileKind.iconOf(fileItem.name, appController.encryptedExtensions)
                size: Theme.iconLg
                color: name === "file" ? Theme.textMuted : Theme.accent
            }
            Rectangle {
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                anchors.margins: -3
                visible: fileItem._encrypted
                width: 18
                height: 18
                radius: 9
                color: Theme.accentFill
                border.width: 2
                border.color: Theme.surface
                Icon {
                    anchors.centerIn: parent
                    name: "lock"
                    size: 9
                    color: Theme.textOnAccent
                }
            }
        }

        ColumnLayout {
            Layout.fillWidth: true
            spacing: 2

            Text {
                id: nameText
                textFormat: Text.PlainText
                Layout.fillWidth: true
                text: fileItem.name
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontBody
                font.weight: Font.DemiBold
                color: Theme.text
                elide: Text.ElideMiddle
            }
            Text {
                id: detailText
                textFormat: Text.PlainText
                Layout.fillWidth: true
                text: fileItem.message ? fileItem.message : fileItem.size + Theme.dot + fileItem.folder
                font.family: Theme.fontFamilySmall
                font.pixelSize: Theme.fontCaption
                color: fileItem.status === "failed" ? Theme.danger : Theme.textMuted
                // A message is read from its start (the tooltip has all of it); a folder path
                // keeps both ends.
                elide: fileItem.message ? Text.ElideRight : Text.ElideMiddle
            }
        }

        // The status, or under the pointer the Remove button in its place. Both share one slot as
        // wide as the wider of them, so the name doesn't shift as they cross-fade.
        Item {
            Layout.preferredWidth: Math.max(statusBadge.implicitWidth, removeButton.implicitWidth)
            Layout.preferredHeight: Math.max(statusBadge.implicitHeight, removeButton.implicitHeight)

            StatusBadge {
                id: statusBadge
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                text: fileItem.statusText
                iconName: fileItem._statusIcon
                tone: fileItem._tone
                opacity: fileItem._removable ? 0 : 1
                visible: opacity > 0
                Behavior on opacity { NumberAnimation { duration: Theme.motionFast; easing.type: Theme.easeOut } }
            }

            AppButton {
                id: removeButton
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                kind: "ghost"
                compact: true
                iconName: "cancel"
                toolTipText: "Remove " + fileItem.name + " from the list (the file itself is not deleted)"
                opacity: fileItem._removable ? 1 : 0
                visible: opacity > 0
                Behavior on opacity { NumberAnimation { duration: Theme.motionFast; easing.type: Theme.easeOut } }
                focusPolicy: Qt.NoFocus
                onClicked: fileItem.removeRequested(fileItem.index)
            }
        }
    }

    ProgressBar {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.leftMargin: Theme.spaceMd
        anchors.rightMargin: Theme.spaceMd
        height: 3
        visible: fileItem._busy
        from: 0
        to: 1
        value: Math.max(0, fileItem.progress)
        indeterminate: fileItem.progress <= 0
        Accessible.ignored: true
    }

    MouseArea {
        anchors.fill: parent
        z: -1
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        onClicked: function(mouse) {
            if (mouse.button === Qt.RightButton) {
                fileItem.contextMenuRequested(fileItem.index)
            } else {
                fileItem.clicked(fileItem.index, mouse.modifiers)
            }
        }
        onDoubleClicked: function(mouse) {
            if (mouse.button === Qt.LeftButton) fileItem.doubleClicked(fileItem.index)
        }
    }
}
