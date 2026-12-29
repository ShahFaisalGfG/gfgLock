// qmllint disable unqualified
pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts
import "../components"

// The Vaults tab. A vault is a virtual encrypted partition: unlocked with its password it opens as a
// drive in File Explorer (or, without WinFsp, as temporary copies), and locked, everything in it is
// encrypted again. The list or grid shows every vault, and a click on an open one lists its files here.
Item {
    id: page

    // The window's toast sits this far above the page's bottom (this tab has no run bar).
    readonly property int runBarHeight: 0

    signal notice(string message)

    function focusStart() { (page._grid ? grid : list).forceActiveFocus() }

    // The vault a dialog acts on.
    property string _vaultId: ""
    property string _vaultName: ""
    readonly property bool _browsing: vaultFiles.vaultId.length > 0
    readonly property int _count: vaultsController.vaults.length
    readonly property bool _grid: prefsController.vaultListGrid
    readonly property int _openCount: vaultsController.vaults.filter(vault => vault.state === "open").length

    // A vault made here is sealed; Media Downloader's Create opens this dialog for one that takes its
    // downloads while locked (`gfglock vault create --window --takes-locked-files`).
    function createVault(takesLockedFiles) { createDialog.openFresh(takesLockedFiles === true) }

    // "2 vaults • 1 open": the toolbar's line.
    function _summary() {
        var list = vaultsController.vaults
        var open = page._openCount
        var text = list.length + (list.length === 1 ? " vault" : " vaults")
        return open > 0 ? text + Theme.dot + open + " open" : text + Theme.dot + "all locked"
    }

    // One vault's files, or the dialog that unlocks it (gfgLock started or called with "vault <vault id>").
    function unlockById(vaultId) {
        var vault = page._vault(vaultId)
        if (!vault) {
            page.notice("That vault isn't in the list.")
            return
        }
        if (vault.state === "open") {
            vaultFiles.open(vaultId)
            return
        }
        vaultFiles.close()
        page._target(vault)
        unlockDialog.openFor(false)
    }

    function _vault(id) {
        var list = vaultsController.vaults
        for (var i = 0; i < list.length; ++i)
            if (list[i].vaultId === id) return list[i]
        return null
    }

    function _activate(view) { if (view.currentItem) view.currentItem.activate() }
    function _openMenu(view) { if (view.currentItem) view.currentItem.openMenu(false) }

    function _target(vault) {
        page._vaultId = vault.vaultId
        page._vaultName = vault.name
    }

    Connections {
        target: vaultFiles
        function onNotice(message) { page.notice(message) }
    }
    Connections {
        target: vaultsController
        function onNotice(message) { page.notice(message) }
        function onCreated(vaultId, key) {
            createDialog.close()
            recoveryDialog.show(vaultId, page._vault(vaultId) ? page._vault(vaultId).name : "", key)
        }
        function onCreateFailed(message) {
            createDialog.busy = false
            createDialog.error = message
        }
        function onUnlockFailed(vaultId, message) {
            if (unlockDialog.opened && vaultId === page._vaultId) {
                unlockDialog.busy = false
                unlockDialog.error = message
            } else {
                page.notice(message)
            }
        }
        function onRecoveryKeyShown(vaultId, key) {
            if (key.length === 0) {
                unlockDialog.close()
                newPasswordDialog.openFor(vaultId)
            } else {
                recoveryDialog.show(vaultId, page._vault(vaultId) ? page._vault(vaultId).name : "", key)
            }
        }
        function onChanged() {
            if (unlockDialog.opened && page._vault(page._vaultId) && page._vault(page._vaultId).state === "open")
                unlockDialog.close()
            if (settingsDialog.opened) settingsDialog.showKind()
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Theme.spaceXl
        spacing: Theme.spaceMd

        // ── Toolbar: how many vaults, and the two ways to get one ────────
        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.spaceSm
            visible: !page._browsing && page._count > 0

            Text {
                textFormat: Text.PlainText
                Layout.fillWidth: true
                text: page._summary()
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontBody
                color: Theme.textMuted
                elide: Text.ElideRight
                Accessible.role: Accessible.StaticText
                Accessible.name: text
            }
            AppButton {
                visible: page._openCount > 1
                text: "Lock all"
                iconName: "lock"
                onClicked: vaultsController.lockAll()
            }
            AppButton {
                text: "Add existing vault"
                iconName: "folder"
                toolTipText: "From this or another PC"
                onClicked: existingPicker.open()
            }
            AppButton {
                kind: "primary"
                text: "Create vault"
                iconName: "add"
                onClicked: page.createVault()
            }
            SegmentedChoice {
                compact: true
                accessibleName: "View"
                options: [{ label: "", code: "list", icon: "list", name: "List" }, { label: "", code: "grid", icon: "grid", name: "Grid" }]
                value: page._grid ? "grid" : "list"
                onActivated: function (code) { prefsController.rememberVaultListView(code === "grid") }
            }
        }

        // WinFsp or FUSE missing: say what it is for, with the install button (a Windows 11 InfoBar).
        Rectangle {
            Layout.fillWidth: true
            visible: !page._browsing && !vaultsController.vaultSupportInstalled
            implicitHeight: supportRow.implicitHeight + 2 * Theme.spaceMd
            radius: Theme.radiusLarge
            color: Theme.warningSoft
            border.width: 1
            border.color: Qt.alpha(Theme.warning, 0.25)
            RowLayout {
                id: supportRow
                anchors.fill: parent
                anchors.margins: Theme.spaceMd
                spacing: Theme.spaceMd
                SeverityIcon { name: "warning"; tone: "warning" }
                Text {
                    textFormat: Text.PlainText
                    Layout.fillWidth: true
                    text: appController.onWindows ? "WinFsp, a free driver, keeps opened files off the disk."
                        : "The fuse3 package keeps opened files off the disk."
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontBody
                    color: Theme.text
                    wrapMode: Text.WordWrap
                }
                AppButton {
                    visible: appController.onWindows
                    kind: "primary"
                    text: vaultsController.vaultSupportBusy ? "Installing..." : "Install WinFsp"
                    iconName: "download"
                    enabled: !vaultsController.vaultSupportBusy
                    onClicked: vaultsController.installVaultSupport()
                }
            }
        }

        // ── The vaults, as a list or a grid: Enter opens the current one, the Menu key its actions ──
        ListView {
            id: list
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: !page._browsing && !page._grid && page._count > 0
            clip: true
            spacing: Theme.spaceSm
            keyNavigationEnabled: true
            activeFocusOnTab: true
            model: list.visible ? vaultsController.vaults : null
            ScrollBar.vertical: AppScrollBar {}
            Accessible.role: Accessible.List
            Accessible.name: "Vaults"
            Keys.onReturnPressed: page._activate(list)
            Keys.onEnterPressed: page._activate(list)
            ContextMenu.onRequested: page._openMenu(list)
            delegate: vaultCard
        }
        CardGrid {
            id: grid
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: !page._browsing && page._grid && page._count > 0
            cardWidth: 320
            cellHeight: measure.implicitHeight
            reuseItems: false
            model: grid.visible ? vaultsController.vaults : null
            Accessible.name: "Vaults"
            Keys.onReturnPressed: page._activate(grid)
            Keys.onEnterPressed: page._activate(grid)
            ContextMenu.onRequested: page._openMenu(grid)
            delegate: vaultCard
        }
        Component {
            id: vaultCard
            VaultItem {
                id: item
                required property var modelData
                required property int index
                readonly property var view: item.ListView.view || item.GridView.view
                vault: item.modelData
                card: item.GridView.view !== null
                focused: !!item.view && item.view.activeFocus && item.view.currentIndex === item.index
                width: item.GridView.view ? item.GridView.view.cellWidth
                    : item.ListView.view ? item.ListView.view.width - Theme.scrollLane : 0
                height: item.implicitHeight
                onPressed: if (item.view) item.view.currentIndex = item.index
                onAddFilesRequested: { page._target(vault); addFilesPicker.open() }
                onAddFolderRequested: { page._target(vault); addFolderPicker.open() }
                onUnlockRequested: { page._target(vault); unlockDialog.openFor(false) }
                onRecoverRequested: { page._target(vault); unlockDialog.openFor(true) }
                onBrowseRequested: vaultFiles.open(vault.vaultId)
                onSettingsRequested: { page._target(vault); settingsDialog.openFor(vault) }
                onChangePasswordRequested: { page._target(vault); changePasswordDialog.openFresh() }
                onRemoveRequested: { page._target(vault); removeDialog.open() }
                onDeleteRequested: { page._target(vault); deleteVaultDialog.open() }
            }
        }

        // No vaults yet: what a vault is, and the way to make one, in the middle of the page. The
        // empty state is a layout, which can't grow past its content, so an Item takes the space.
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: !page._browsing && page._count === 0

            ColumnLayout {
                anchors.centerIn: parent
                width: Math.min(parent.width, 520)
                spacing: Theme.spaceLg

                EmptyState {
                    Layout.alignment: Qt.AlignHCenter
                    Layout.fillWidth: true
                    iconName: "shield"
                    title: "No vaults yet"
                    text: "Encrypted storage that opens with your password."
                }
                RowLayout {
                    Layout.alignment: Qt.AlignHCenter
                    spacing: Theme.spaceSm
                    AppButton {
                        kind: "primary"
                        text: "Create vault"
                        iconName: "add"
                        onClicked: page.createVault()
                    }
                    AppButton {
                        text: "Add existing vault"
                        iconName: "folder"
                        toolTipText: "Add a vault folder made on this or another PC"
                        onClicked: existingPicker.open()
                    }
                }
            }
        }

        // ── An open vault's files ───────────────────────────────────────
        VaultFiles {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: page._browsing
        }
    }

    // A grid card's height: every one is as tall.
    VaultItem {
        id: measure
        visible: false
        card: true
        width: 320
        vault: ({ vaultId: "", name: "X", state: "locked", drive: "", mode: "", detail: "X", locksIn: "",
                  extendText: "", sealed: true, canDelete: false })
    }

    // ── Pickers ─────────────────────────────────────────────────────────
    FileDialog {
        id: addFilesPicker
        currentFolder: appController.documentsFolder
        title: "Add files to " + page._vaultName
        fileMode: FileDialog.OpenFiles
        onAccepted: vaultFiles.addTo(page._vaultId, selectedFiles)
    }
    FolderDialog {
        id: addFolderPicker
        currentFolder: appController.documentsFolder
        title: "Add a folder to " + page._vaultName
        onAccepted: vaultFiles.addTo(page._vaultId, [selectedFolder])
    }
    FolderDialog {
        id: existingPicker
        currentFolder: appController.documentsFolder
        title: "Choose a vault folder"
        onAccepted: vaultsController.addExisting(selectedFolder.toString())
    }
    FolderDialog {
        id: locationPicker
        currentFolder: appController.documentsFolder
        title: "Choose where to keep the vault's encrypted folder"
        onAccepted: {
            createDialog.folder = vaultsController.folderInside(selectedFolder.toString())
            createDialog.folderChosen = true
        }
    }

    // ── Create ──────────────────────────────────────────────────────────
    AppDialog {
        id: createDialog
        property string folder: ""
        property bool folderChosen: false
        property string error: ""
        property bool busy: false
        property bool confirmFinished: false
        property bool takesLockedFiles: false
        // Without a typed name, the vault takes the one the empty box shows.
        readonly property string vaultName: nameField.text.trim() || nameField.placeholderText
        readonly property string blocker:
            vaultsController.passwordBlocker(createPassword.text, createConfirm.text, createDialog.confirmFinished)

        function openFresh(takesLockedFiles) {
            createDialog.takesLockedFiles = takesLockedFiles
            nameField.text = ""
            createPassword.text = ""
            createConfirm.text = ""
            createDialog.folderChosen = false
            createDialog.folder = vaultsController.defaultFolder()
            createDialog.error = ""
            createDialog.busy = false
            createDialog.confirmFinished = false
            createDialog.open()
            nameField.selectInput()
        }

        title: createDialog.takesLockedFiles ? "Create a vault that accepts files while locked" : "Create a vault"
        width: Math.min(page.width - 2 * Theme.spaceXl, 560)
        footer: DialogFooter {
            Item { Layout.fillWidth: true }
            AppButton {
                text: "Cancel"
                enabled: !createDialog.busy
                onClicked: createDialog.close()
            }
            AppButton {
                id: createButton
                kind: "primary"
                text: createDialog.busy ? "Creating..." : "Create"
                iconName: "shield"
                enabled: !createDialog.busy && createDialog.blocker.length === 0
                onClicked: {
                    createDialog.busy = true
                    createDialog.error = ""
                    vaultsController.createVault(createDialog.vaultName, createDialog.folder, createPassword.text,
                                                 createDialog.takesLockedFiles)
                }
            }
        }
        closePolicy: createDialog.busy ? Popup.NoAutoClose : Popup.CloseOnEscape

        ColumnLayout {
            width: parent.width
            spacing: Theme.spaceMd

            Text {
                textFormat: Text.PlainText
                Layout.fillWidth: true
                text: createDialog.takesLockedFiles
                    ? "Apps and the command line can add files to this vault while it is locked; they join it at the next unlock. "
                      + "It can be sealed later in its Vault settings."
                    : "The vault is sealed: nothing can be put into it without its password or recovery key."
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontBody
                color: Theme.textMuted
                wrapMode: Text.WordWrap
            }
            StyledTextField {
                id: nameField
                Layout.fillWidth: true
                label: "Name"
                placeholderText: createDialog.takesLockedFiles ? "Downloads" : "Personal"
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceXs
                Text {
                    textFormat: Text.PlainText
                    text: "Encrypted folder"
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontBody
                    color: Theme.text
                }
                RowLayout {
                    Layout.fillWidth: true
                    Text {
                        textFormat: Text.PlainText
                        Layout.fillWidth: true
                        text: createDialog.folder
                        font.family: Theme.fontFamilySmall
                        font.pixelSize: Theme.fontCaption
                        color: Theme.textMuted
                        elide: Text.ElideMiddle
                    }
                    AppButton {
                        compact: true
                        text: "Change..."
                        toolTipText: "Choose where the vault's encrypted files are kept (an empty folder is made there)"
                        onClicked: locationPicker.open()
                    }
                }
            }
            PasswordField {
                id: createPassword
                Layout.fillWidth: true
                label: "Password"
                showStrength: true
            }
            PasswordField {
                id: createConfirm
                Layout.fillWidth: true
                label: "Confirm the password"
                errorText: vaultsController.passwordMismatch(createPassword.text, createConfirm.text, createDialog.confirmFinished)
                    ? "The passwords don't match" : ""
                onEditingFinished: createDialog.confirmFinished = true
                onAccepted: if (createDialog.blocker.length === 0) createButton.clicked()
            }
            Text {
                textFormat: Text.PlainText
                Layout.fillWidth: true
                text: createDialog.error || createDialog.blocker
                    || "Next you save the vault's recovery key: without the password or that key, nobody can open the vault, gfgLock included."
                font.family: Theme.fontFamilySmall
                font.pixelSize: Theme.fontCaption
                color: createDialog.error ? Theme.danger : Theme.textMuted
                wrapMode: Text.WordWrap
            }
        }
    }

    RecoveryKeyDialog { id: recoveryDialog }

    // ── Unlock, or recover ─────────────────────────────────────────────
    AppDialog {
        id: unlockDialog
        property bool recovery: false
        property string error: ""
        property bool busy: false

        function openFor(recover) {
            unlockDialog.recovery = recover
            unlockDialog.error = ""
            unlockDialog.busy = false
            unlockPassword.text = ""
            recoveryField.text = ""
            unlockDialog.open()
            if (recover) recoveryField.selectInput()
            else unlockPassword.forceInputFocus()
        }
        function submit() {
            if (unlockDialog.busy) return
            var value = unlockDialog.recovery ? recoveryField.text : unlockPassword.text
            if (value.length === 0) return
            unlockDialog.busy = true
            unlockDialog.error = ""
            if (unlockDialog.recovery) vaultsController.recover(page._vaultId, value)
            else vaultsController.unlock(page._vaultId, value)
        }

        title: (unlockDialog.recovery ? "Recover " : "Unlock ") + page._vaultName
        width: Math.min(page.width - 2 * Theme.spaceXl, 480)
        footer: DialogFooter {
            AppButton {
                kind: "ghost"
                text: unlockDialog.recovery ? "Use the password instead" : "Forgot the password?"
                onClicked: unlockDialog.openFor(!unlockDialog.recovery)
            }
            Item { Layout.fillWidth: true }
            AppButton {
                text: "Cancel"
                onClicked: unlockDialog.close()
            }
            AppButton {
                kind: "primary"
                text: unlockDialog.busy ? "Unlocking..." : "Unlock"
                iconName: "unlock"
                enabled: !unlockDialog.busy
                onClicked: unlockDialog.submit()
            }
        }

        ColumnLayout {
            width: parent.width
            spacing: Theme.spaceMd
            PasswordField {
                id: unlockPassword
                Layout.fillWidth: true
                visible: !unlockDialog.recovery
                label: "Password"
                errorText: unlockDialog.error
                onAccepted: unlockDialog.submit()
            }
            StyledTextField {
                id: recoveryField
                Layout.fillWidth: true
                visible: unlockDialog.recovery
                label: "Recovery key"
                placeholderText: "ABCD-EFGH-..."
                errorText: unlockDialog.error
                helpText: "Type the 14 groups from the saved key; case and hyphens don't matter. You choose a new password next."
                onAccepted: unlockDialog.submit()
            }
        }
    }

    // ── A new password after recovering ────────────────────────────────
    AppDialog {
        id: newPasswordDialog
        property string vaultId: ""
        property string error: ""
        property bool confirmFinished: false
        readonly property string blocker: vaultsController.passwordBlocker(newPassword.text, newConfirm.text, newPasswordDialog.confirmFinished)

        function openFor(id) {
            newPasswordDialog.vaultId = id
            newPassword.text = ""
            newConfirm.text = ""
            newPasswordDialog.error = ""
            newPasswordDialog.confirmFinished = false
            newPasswordDialog.open()
            newPassword.forceInputFocus()
        }

        title: "Choose a new password"
        closePolicy: Popup.NoAutoClose
        width: Math.min(page.width - 2 * Theme.spaceXl, 480)
        footer: DialogFooter {
            Item { Layout.fillWidth: true }
            AppButton {
                kind: "primary"
                text: "Set password"
                iconName: "key"
                enabled: newPasswordDialog.blocker.length === 0
                onClicked: {
                    newPasswordDialog.error = vaultsController.setPasswordAfterRecovery(newPasswordDialog.vaultId, newPassword.text)
                    if (newPasswordDialog.error.length === 0) newPasswordDialog.close()
                }
            }
        }

        ColumnLayout {
            width: parent.width
            spacing: Theme.spaceMd
            Text {
                textFormat: Text.PlainText
                Layout.fillWidth: true
                text: "The vault is open. A new recovery key replaces the one you used."
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontBody
                color: Theme.text
                wrapMode: Text.WordWrap
            }
            PasswordField { id: newPassword; Layout.fillWidth: true; label: "New password"; showStrength: true }
            PasswordField {
                id: newConfirm
                Layout.fillWidth: true
                label: "Confirm the new password"
                errorText: newPasswordDialog.error || (vaultsController.passwordMismatch(newPassword.text, newConfirm.text, newPasswordDialog.confirmFinished)
                    ? "The passwords don't match" : "")
                onEditingFinished: newPasswordDialog.confirmFinished = true
            }
        }
    }

    // ── Change password ────────────────────────────────────────────────
    AppDialog {
        id: changePasswordDialog
        property string error: ""
        property bool confirmFinished: false
        readonly property string blocker: currentPassword.text.length === 0 ? "Type the current password."
            : vaultsController.passwordBlocker(changeNew.text, changeConfirm.text, changePasswordDialog.confirmFinished)

        function openFresh() {
            currentPassword.text = ""
            changeNew.text = ""
            changeConfirm.text = ""
            changePasswordDialog.error = ""
            changePasswordDialog.confirmFinished = false
            changePasswordDialog.open()
            currentPassword.forceInputFocus()
        }

        title: "Change the password of " + page._vaultName
        width: Math.min(page.width - 2 * Theme.spaceXl, 480)
        footer: DialogFooter {
            Item { Layout.fillWidth: true }
            AppButton { text: "Cancel"; onClicked: changePasswordDialog.close() }
            AppButton {
                kind: "primary"
                text: "Change password"
                enabled: changePasswordDialog.blocker.length === 0
                onClicked: {
                    changePasswordDialog.error = vaultsController.changePassword(page._vaultId, currentPassword.text, changeNew.text)
                    if (changePasswordDialog.error.length === 0) changePasswordDialog.close()
                }
            }
        }

        ColumnLayout {
            width: parent.width
            spacing: Theme.spaceMd
            PasswordField { id: currentPassword; Layout.fillWidth: true; label: "Current password"; errorText: changePasswordDialog.error }
            PasswordField { id: changeNew; Layout.fillWidth: true; label: "New password"; showStrength: true }
            PasswordField {
                id: changeConfirm
                Layout.fillWidth: true
                label: "Confirm the new password"
                errorText: vaultsController.passwordMismatch(changeNew.text, changeConfirm.text, changePasswordDialog.confirmFinished)
                    ? "The passwords don't match" : ""
                onEditingFinished: changePasswordDialog.confirmFinished = true
            }
            Text {
                textFormat: Text.PlainText
                Layout.fillWidth: true
                text: "The recovery key keeps working; files in the vault aren't touched."
                font.family: Theme.fontFamilySmall
                font.pixelSize: Theme.fontCaption
                color: Theme.textMuted
                wrapMode: Text.WordWrap
            }
        }
    }

    // ── A vault's own settings ─────────────────────────────────────────
    AppDialog {
        id: settingsDialog
        property bool canSeal: false
        // Its kind is part of the encrypted vault, so only an unlocked one can change it.
        function showKind() {
            var vault = page._vault(page._vaultId)
            if (!vault) return
            settingsDialog.canSeal = vault.state === "open"
            if (vault.state !== "busy") lockedFilesSwitch.checked = !vault.sealed
        }
        function openFor(vault) {
            settingsDialog.showKind()
            driveSwitch.checked = vault.showDrive
            lockCombo.value = vault.ownMinutes
            closeFilesSwitch.checked = vault.closeFiles
            appChangesSwitch.checked = vault.appChanges
            settingsDialog.open()
        }
        title: page._vaultName + " settings"
        width: Math.min(page.width - 2 * Theme.spaceXl, 520)
        standardButtons: Dialog.Close
        defaultButton: Dialog.Close

        ColumnLayout {
            width: parent.width
            spacing: Theme.spaceMd
            FormRow {
                Layout.fillWidth: true
                label: "Show as a drive"
                hint: vaultsController.vaultSupportInstalled ? "Applies at the next unlock."
                    : "Applies at the next unlock. Needs " + vaultsController.vaultSupportName + "."
                AppSwitch {
                    id: driveSwitch
                    accessibleName: "Show as a drive"
                    onToggled: vaultsController.setShowDrive(page._vaultId, checked)
                }
            }
            FormRow {
                Layout.fillWidth: true
                label: "Auto-lock"
                StyledComboBox {
                    id: lockCombo
                    Layout.fillWidth: true
                    accessibleName: "Auto-lock"
                    model: [{ label: "As Preferences say", code: -1 }].concat(vaultsController.autoLockOptions)
                    onActivated: vaultsController.setAutoLock(page._vaultId, currentValue)
                }
            }
            FormRow {
                Layout.fillWidth: true
                label: "Close open files when locking"
                hint: "Unsaved changes in them are lost."
                AppSwitch {
                    id: closeFilesSwitch
                    accessibleName: "Close open files when locking"
                    onToggled: vaultsController.setCloseFiles(page._vaultId, checked)
                }
            }
            FormRow {
                Layout.fillWidth: true
                label: "Let other apps change files"
                hint: "Off, they open read-only. A drive always allows changes."
                AppSwitch {
                    id: appChangesSwitch
                    accessibleName: "Let other apps change files"
                    onToggled: vaultsController.setAppChanges(page._vaultId, checked)
                }
            }
            FormRow {
                Layout.fillWidth: true
                label: "Accept files while locked"
                hint: settingsDialog.canSeal ? "From Media Downloader and the command line." : "Unlock the vault to change this."
                AppSwitch {
                    id: lockedFilesSwitch
                    accessibleName: "Accept files while locked"
                    enabled: settingsDialog.canSeal
                    onToggled: vaultsController.setTakesLockedFiles(page._vaultId, checked)
                }
            }
        }
    }

    // ── Confirmations ──────────────────────────────────────────────────
    AppDialog {
        id: deleteVaultDialog
        title: "Delete " + page._vaultName + "?"
        width: Math.min(page.width - 2 * Theme.spaceXl, 460)
        standardButtons: Dialog.Yes | Dialog.Cancel
        onAccepted: vaultsController.deleteVault(page._vaultId)
        Text {
            textFormat: Text.PlainText
            width: parent.width
            text: "Its encrypted folder goes to the " + appController.trashName + ". Copy out anything you want to keep first."
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontBody
            color: Theme.text
            wrapMode: Text.WordWrap
        }
    }
    AppDialog {
        id: removeDialog
        title: "Remove " + page._vaultName + " from the list?"
        width: Math.min(page.width - 2 * Theme.spaceXl, 440)
        standardButtons: Dialog.Yes | Dialog.Cancel
        onAccepted: vaultsController.removeFromList(page._vaultId)
        Text {
            textFormat: Text.PlainText
            width: parent.width
            text: "Its encrypted folder stays. Add existing vault brings it back."
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontBody
            color: Theme.text
            wrapMode: Text.WordWrap
        }
    }
}
