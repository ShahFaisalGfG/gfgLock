// qmllint disable unqualified
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// One vault in the Vaults tab, as a row of the list or a `card` of the grid: its shield (filled while open),
// name, kind, state, and what can be done with it now. A click opens it, or asks for its password.
// `vault` is one of vaultsController.vaults' maps.
Item {
    id: row

    // One of vaultsController.vaults' maps; the list's delegate passes its modelData.
    property var vault: ({})
    readonly property bool isOpen: row.vault.state === "open"
    readonly property bool isBusy: row.vault.state === "busy"
    readonly property bool isMissing: row.vault.state === "missing"

    property bool card: false
    // The keyboard's current vault, in a list that has focus.
    property bool focused: false

    signal pressed()
    signal unlockRequested()
    signal browseRequested()
    signal addFilesRequested()
    signal addFolderRequested()
    signal settingsRequested()
    signal changePasswordRequested()
    signal recoverRequested()
    signal removeRequested()
    signal deleteRequested()

    // Open it, or ask for its password.
    function activate() {
        if (row.isMissing) return
        if (row.vault.state === "locked") row.unlockRequested()
        else row.browseRequested()
    }
    // At the mouse, or in the row for the keyboard.
    function openMenu(atMouse) {
        if (atMouse) moreMenu.popup()
        else moreMenu.popup(moreButton, 0, moreButton.height)
    }

    implicitHeight: row.card ? content.implicitHeight + 2 * Theme.spaceLg + Theme.spaceSm : Theme.rowFile + 2 * Theme.spaceSm
    Accessible.role: Accessible.ListItem
    Accessible.onPressAction: row.activate()
    Accessible.name: row.vault.name + ", " + (row.vault.sealed ? "sealed" : "accepts files while locked") + ", "
        + row._stateText()

    readonly property string _openText: row.vault.drive ? "Open as " + (appController.onWindows ? "drive " : "") + row.vault.drive
        : row.vault.mode === "copies" ? "Open with temporary copies" : "Open"

    function _stateText() {
        if (row.isBusy) return "working"
        if (row.isMissing) return "folder missing"
        if (!row.isOpen) return "locked"
        var where = row._openText.charAt(0).toLowerCase() + row._openText.slice(1)
        return where + (row.vault.locksIn ? ", " + row.vault.locksIn.toLowerCase() : "")
    }

    // Each vault is a card of its own, like the cards on the Encrypt and Decrypt tabs; an open vault's
    // edge takes the accent.
    Rectangle {
        id: background
        anchors.fill: parent
        anchors.rightMargin: row.card ? Theme.spaceSm : 0
        anchors.bottomMargin: anchors.rightMargin
        radius: Theme.radiusLarge
        color: hover.hovered ? Theme.surfaceHover : Theme.surface
        border.width: row.focused ? Theme.focusRingWidth : 1
        border.color: row.focused ? Theme.focusRing : row.isOpen ? Theme.accent : Theme.border
        Behavior on color { ColorAnimation { duration: Theme.motionFast; easing.type: Theme.easeOut } }
        Behavior on border.color { ColorAnimation { duration: Theme.motionFast; easing.type: Theme.easeOut } }
    }
    HoverHandler { id: hover }
    MouseArea {
        anchors.fill: background
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        cursorShape: row.isMissing ? Qt.ArrowCursor : Qt.PointingHandCursor
        onClicked: function (mouse) {
            row.pressed()
            if (mouse.button === Qt.RightButton) row.openMenu(true)
            else row.activate()
        }
    }

    // In the grid, the text and the buttons each take a line of their own.
    GridLayout {
        id: content
        anchors.left: background.left
        anchors.right: background.right
        anchors.verticalCenter: background.verticalCenter
        anchors.leftMargin: Theme.spaceLg
        anchors.rightMargin: row.card ? Theme.spaceSm : Theme.spaceMd
        columnSpacing: Theme.spaceMd
        rowSpacing: Theme.spaceSm

        Icon {
            Layout.row: 0
            Layout.column: 0
            name: "shield"
            selectable: true
            selected: row.isOpen
            size: Theme.iconLg
            color: row.isOpen ? Theme.accent : Theme.textMuted
        }

        ColumnLayout {
            Layout.row: row.card ? 1 : 0
            Layout.column: row.card ? 0 : 1
            Layout.columnSpan: row.card ? 3 : 1
            Layout.fillWidth: true
            spacing: 2

            GridLayout {
                Layout.fillWidth: true
                columns: row.card ? 1 : 3
                columnSpacing: Theme.spaceSm
                rowSpacing: Theme.spaceXs
                Text {
                    textFormat: Text.PlainText
                    Layout.fillWidth: row.card || implicitWidth > parent.width - kindBadge.width - Theme.spaceSm
                    text: row.vault.name
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontBody
                    font.weight: Font.DemiBold
                    color: Theme.text
                    elide: Text.ElideRight
                }
                // The vault's kind: sealed (made in gfgLock) or taking files while locked (for Media Downloader).
                StatusBadge {
                    id: kindBadge
                    visible: !row.isMissing
                    tone: row.vault.sealed ? "success" : "neutral"
                    iconName: row.vault.sealed ? "shield" : "download"
                    text: row.vault.sealed ? "Sealed" : "Accepts files while locked"
                    HoverHandler { id: kindHover }
                    ToolTip.visible: kindHover.hovered
                    ToolTip.delay: 500
                    ToolTip.text: row.vault.sealed
                        ? "Nothing can be put into this vault without its password or recovery key"
                        : "Files can be added to it while it is locked, by apps and the command line; they join it at the next unlock"
                }
                Item { visible: !row.card; Layout.fillWidth: true }
            }
            Text {
                textFormat: Text.PlainText
                Layout.fillWidth: true
                text: row.isBusy ? "Working on it..."
                    : row.isOpen ? [row._openText, row.vault.detail, row.vault.locksIn].filter(t => t.length > 0).join(Theme.dot)
                    : row.vault.detail
                font.family: Theme.fontFamilySmall
                font.pixelSize: Theme.fontCaption
                color: row.isMissing ? Theme.warning : Theme.textMuted
                elide: Text.ElideRight
            }
        }

        RowLayout {
            Layout.row: row.card ? 2 : 0
            Layout.column: row.card ? 0 : 2
            Layout.columnSpan: row.card ? 3 : 1
            Layout.topMargin: row.card ? Theme.spaceXs : 0
            // As tall while the vault works, so its card keeps its size.
            Layout.preferredHeight: row.card ? Theme.controlCompact : -1
            spacing: Theme.spaceSm

            Spinner { running: row.isBusy }

            AppButton {
                Accessible.description: row.vault.name
                visible: !row.isOpen && !row.isBusy && !row.isMissing
                compact: row.card
                kind: "primary"
                text: "Unlock"
                iconName: "unlock"
                onClicked: row.unlockRequested()
            }
            AppButton {
                Accessible.description: row.vault.name
                visible: row.isOpen && row.vault.drive.length > 0
                compact: row.card
                text: appController.onWindows ? "Open " + row.vault.drive : "Open folder"
                iconName: "folderOpen"
                onClicked: vaultsController.openDrive(row.vault.vaultId)
            }
            AppButton {
                Accessible.description: row.vault.name
                id: addButton
                visible: row.isOpen
                compact: row.card
                text: "Add"
                iconName: "add"
                onClicked: addMenu.popup(addButton, 0, addButton.height)
            }
            AppButton {
                Accessible.description: row.vault.name
                visible: row.isOpen
                compact: row.card
                text: "Lock"
                iconName: "lock"
                onClicked: vaultsController.lock(row.vault.vaultId)
            }
        }

        AppButton {
            Accessible.description: row.vault.name
            id: moreButton
            Layout.row: 0
            Layout.column: row.card ? 2 : 3
            Layout.alignment: Qt.AlignRight
            kind: "ghost"
            compact: true
            iconName: "more"
            toolTipText: "More actions"
            onClicked: row.openMenu(false)
        }
    }

    AppMenu {
        id: addMenu
        AppMenuItem { text: "Files..."; onTriggered: row.addFilesRequested() }
        AppMenuItem { text: "Folder..."; onTriggered: row.addFolderRequested() }
    }

    AppMenu {
        id: moreMenu
        AppMenuItem {
            text: row.vault.extendText
            visible: row.isOpen && row.vault.extendText.length > 0
            onTriggered: vaultsController.extend(row.vault.vaultId)
        }
        AppMenuItem {
            text: "Force lock"
            visible: row.isOpen
            onTriggered: vaultsController.lockNow(row.vault.vaultId)
        }
        AppMenuSeparator { visible: row.isOpen }
        AppMenuItem {
            text: "Change password..."
            visible: row.isOpen
            onTriggered: row.changePasswordRequested()
        }
        AppMenuItem {
            text: "Recover access..."
            visible: !row.isOpen && !row.isMissing
            onTriggered: row.recoverRequested()
        }
        AppMenuItem {
            text: "Vault settings..."
            onTriggered: row.settingsRequested()
        }
        AppMenuItem {
            text: "Open file location"
            visible: !row.isMissing
            onTriggered: vaultsController.revealFolder(row.vault.vaultId)
        }
        AppMenuSeparator {}
        AppMenuItem {
            text: "Remove from list..."
            onTriggered: row.removeRequested()
        }
        AppMenuItem {
            text: "Delete vault..."
            danger: true
            visible: row.vault.canDelete && !row.isBusy
            onTriggered: row.deleteRequested()
        }
    }
}
