// qmllint disable unqualified
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// One vault in the Vaults tab: its shield (filled while open), name, kind, state, and what can be
// done with it now. `vault` is one of vaultsController.vaults' maps.
Item {
    id: row

    // One of vaultsController.vaults' maps; the list's delegate passes its modelData.
    property var vault: ({})
    readonly property bool isOpen: row.vault.state === "open"
    readonly property bool isBusy: row.vault.state === "busy"
    readonly property bool isMissing: row.vault.state === "missing"

    signal unlockRequested()
    signal browseRequested()
    signal settingsRequested()
    signal changePasswordRequested()
    signal recoverRequested()
    signal removeRequested()
    signal deleteRequested()

    implicitHeight: Theme.rowFile + 2 * Theme.spaceSm
    Accessible.role: Accessible.ListItem
    Accessible.name: row.vault.name + ", " + (row.vault.sealed ? "sealed" : "takes files while locked") + ", "
        + row._stateText()

    function _stateText() {
        if (row.isBusy) return "working"
        if (row.isMissing) return "folder missing"
        if (!row.isOpen) return "locked"
        var where = row.vault.letter ? "open as " + row.vault.letter + ":" : "open with temporary copies"
        return where + (row.vault.locksIn ? ", " + row.vault.locksIn.toLowerCase() : "")
    }

    // Each vault is a card of its own, like the cards on the Encrypt and Decrypt tabs; an open vault's
    // edge takes the accent.
    Rectangle {
        anchors.fill: parent
        radius: Theme.radiusLarge
        color: hover.hovered ? Theme.surfaceHover : Theme.surface
        border.width: 1
        border.color: row.isOpen ? Theme.accent : Theme.border
        Behavior on color { ColorAnimation { duration: Theme.motionFast; easing.type: Theme.easeOut } }
        Behavior on border.color { ColorAnimation { duration: Theme.motionFast; easing.type: Theme.easeOut } }
    }
    HoverHandler { id: hover }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: Theme.spaceLg
        anchors.rightMargin: Theme.spaceMd
        spacing: Theme.spaceMd

        Icon {
            name: "shield"
            selectable: true
            selected: row.isOpen
            size: Theme.iconLg
            color: row.isOpen ? Theme.accent : Theme.textMuted
        }

        ColumnLayout {
            Layout.fillWidth: true
            spacing: 2

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceSm
                Text {
                    textFormat: Text.PlainText
                    Layout.fillWidth: implicitWidth > parent.width - kindBadge.width - Theme.spaceSm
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
                    text: row.vault.sealed ? "Sealed" : "Takes files while locked"
                    HoverHandler { id: kindHover }
                    ToolTip.visible: kindHover.hovered
                    ToolTip.delay: 500
                    ToolTip.text: row.vault.sealed
                        ? "Nothing can be put into this vault without its password or recovery key"
                        : "Files can be added to it while it is locked, by apps and the command line; they join it at the next unlock"
                }
                Item { Layout.fillWidth: true }
            }
            Text {
                textFormat: Text.PlainText
                Layout.fillWidth: true
                text: row.isBusy ? "Working on it..."
                    : row.isOpen ? [row.vault.letter ? "Open as drive " + row.vault.letter + ":" : "Open with temporary copies",
                                    row.vault.detail, row.vault.locksIn].filter(t => t.length > 0).join(" · ")
                    : row.vault.detail
                font.family: Theme.fontFamilySmall
                font.pixelSize: Theme.fontCaption
                color: row.isMissing ? Theme.warning : Theme.textMuted
                elide: Text.ElideRight
            }
        }

        Spinner { running: row.isBusy }

        AppButton {
            visible: !row.isOpen && !row.isBusy && !row.isMissing
            kind: "primary"
            text: "Unlock"
            iconName: "unlock"
            onClicked: row.unlockRequested()
        }
        AppButton {
            visible: row.isOpen && row.vault.letter.length > 0
            text: "Open " + row.vault.letter + ":"
            iconName: "folderOpen"
            onClicked: vaultsController.openDrive(row.vault.vaultId)
        }
        AppButton {
            visible: row.isOpen
            text: "Files"
            iconName: "openFile"
            onClicked: row.browseRequested()
        }
        AppButton {
            visible: row.isOpen
            text: "Lock"
            iconName: "lock"
            onClicked: vaultsController.lock(row.vault.vaultId)
        }
        AppButton {
            id: moreButton
            kind: "ghost"
            compact: true
            iconName: "more"
            toolTipText: "More actions"
            onClicked: moreMenu.popup(moreButton, 0, moreButton.height)
        }
    }

    AppMenu {
        id: moreMenu
        AppMenuItem {
            text: row.vault.extendText
            visible: row.isOpen && row.vault.extendText.length > 0
            onTriggered: vaultsController.extend(row.vault.vaultId)
        }
        AppMenuItem {
            text: "Lock now, even with files open"
            visible: row.isOpen
            onTriggered: vaultsController.lockNow(row.vault.vaultId)
        }
        AppMenuItem {
            text: row.vault.sealed ? "Allow adding files while locked" : "Seal it: no adding while locked"
            visible: row.isOpen
            onTriggered: vaultsController.setTakesLockedFiles(row.vault.vaultId, row.vault.sealed)
        }
        AppMenuItem {
            text: "Change password..."
            visible: row.isOpen
            onTriggered: row.changePasswordRequested()
        }
        AppMenuItem {
            text: "Recover with the recovery key..."
            visible: !row.isOpen && !row.isMissing
            onTriggered: row.recoverRequested()
        }
        AppMenuItem {
            text: "Opening and auto-lock..."
            onTriggered: row.settingsRequested()
        }
        AppMenuItem {
            text: "Show the vault's folder"
            visible: !row.isMissing
            onTriggered: vaultsController.revealFolder(row.vault.vaultId)
        }
        AppMenuSeparator {}
        AppMenuItem {
            text: "Remove from the list"
            onTriggered: row.removeRequested()
        }
        AppMenuItem {
            text: "Delete vault..."
            visible: row.vault.canDelete && !row.isBusy
            onTriggered: row.deleteRequested()
        }
    }
}
