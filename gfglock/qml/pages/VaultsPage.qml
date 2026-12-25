// qmllint disable unqualified
pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts
import "../components"
import "../components/FileKind.js" as FileKind

// The Vaults tab. A vault is a virtual encrypted partition: unlocked with its password it opens as a
// drive in File Explorer (or, without WinFsp, as temporary copies), and locked, everything in it is
// encrypted again. The list shows every vault; an open vault's files can also be listed here.
Item {
    id: page

    // The window's toast sits this far above the page's bottom (this tab has no run bar).
    readonly property int runBarHeight: 0

    signal notice(string message)

    function focusStart() { list.forceActiveFocus() }

    // The vault a dialog acts on.
    property string _vaultId: ""
    property string _vaultName: ""
    readonly property bool _browsing: vaultsController.browseVault.length > 0
    readonly property int _openCount: vaultsController.vaults.filter(vault => vault.state === "open").length

    // A vault made here is sealed; Media Downloader's Create opens this dialog for one that takes its
    // downloads while locked (`gfglock vault create --window --takes-locked-files`).
    function createVault(takesLockedFiles) { createDialog.openFresh(takesLockedFiles === true) }

    // "2 vaults · 1 open as a drive": the toolbar's line.
    function _summary() {
        var list = vaultsController.vaults
        var open = page._openCount
        var text = list.length + (list.length === 1 ? " vault" : " vaults")
        return open > 0 ? text + " · " + open + " open" : text + " · all locked"
    }

    // The unlock dialog for one vault (gfgLock started or called with "vault <vault id>").
    function unlockById(vaultId) {
        var vault = page._vault(vaultId)
        if (!vault) {
            page.notice("That vault isn't in the list.")
            return
        }
        vaultsController.closeBrowser()
        if (vault.state === "open") return
        page._target(vault)
        unlockDialog.openFor(false)
    }

    function _vault(id) {
        var list = vaultsController.vaults
        for (var i = 0; i < list.length; ++i)
            if (list[i].vaultId === id) return list[i]
        return null
    }

    function _target(vault) {
        page._vaultId = vault.vaultId
        page._vaultName = vault.name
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
            visible: !page._browsing && list.count > 0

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
        }

        // WinFsp missing: say what drive mode needs, with the install button (a Windows 11 InfoBar).
        Rectangle {
            Layout.fillWidth: true
            visible: !page._browsing && !vaultsController.winfspInstalled && prefsController.vaultOpenMode === "drive"
            implicitHeight: winfspRow.implicitHeight + 2 * Theme.spaceMd
            radius: Theme.radiusLarge
            color: Theme.warningSoft
            border.width: 1
            border.color: Qt.alpha(Theme.warning, 0.25)
            RowLayout {
                id: winfspRow
                anchors.fill: parent
                anchors.margins: Theme.spaceMd
                spacing: Theme.spaceMd
                SeverityIcon { name: "warning"; tone: "warning" }
                Text {
                    textFormat: Text.PlainText
                    Layout.fillWidth: true
                    text: "Vaults open as drives with WinFsp, a free driver."
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontBody
                    color: Theme.text
                    wrapMode: Text.WordWrap
                }
                AppButton {
                    kind: "primary"
                    text: vaultsController.winfspBusy ? "Installing..." : "Install WinFsp"
                    iconName: "download"
                    enabled: !vaultsController.winfspBusy
                    onClicked: vaultsController.installWinfsp()
                }
            }
        }

        // ── The list: one card per vault ─────────────────────────────────
        ListView {
            id: list
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: !page._browsing && count > 0
            clip: true
            spacing: Theme.spaceSm
            model: vaultsController.vaults
            ScrollBar.vertical: AppScrollBar {}
            delegate: VaultItem {
                required property var modelData
                vault: modelData
                width: ListView.view.width - Theme.scrollLane
                onUnlockRequested: { page._target(vault); unlockDialog.openFor(false) }
                onRecoverRequested: { page._target(vault); unlockDialog.openFor(true) }
                onBrowseRequested: vaultsController.browse(vault.vaultId, "")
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
            visible: !page._browsing && list.count === 0

            ColumnLayout {
                anchors.centerIn: parent
                width: Math.min(parent.width, 520)
                spacing: Theme.spaceLg

                EmptyState {
                    Layout.fillWidth: true
                    iconName: "shield"
                    title: "No vaults yet"
                    text: "An encrypted drive that opens with your password."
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
        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: page._browsing
            spacing: Theme.spaceSm

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceSm
                AppButton {
                    kind: "ghost"
                    text: "All vaults"
                    iconName: "back"
                    toolTipText: "Back to the list of vaults"
                    onClicked: vaultsController.closeBrowser()
                }
                AppButton {
                    kind: "ghost"
                    compact: true
                    iconName: "up"
                    enabled: vaultsController.browseFolder.length > 0
                    toolTipText: "Up one folder"
                    onClicked: vaultsController.browseUp()
                }
                Text {
                    textFormat: Text.PlainText
                    Layout.fillWidth: true
                    readonly property var vault: page._vault(vaultsController.browseVault)
                    text: (vault ? vault.name : "") + (vaultsController.browseFolder ? " › " + vaultsController.browseFolder.split("/").join(" › ") : "")
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontSubtitle
                    font.weight: Font.DemiBold
                    color: Theme.text
                    elide: Text.ElideMiddle
                }
                AppButton {
                    text: "New folder"
                    iconName: "newFolder"
                    toolTipText: "Make a folder here"
                    onClicked: nameDialog.openFor("", "")
                }
                AppButton {
                    text: "Add folder"
                    iconName: "folder"
                    toolTipText: "The originals stay where they are"
                    onClicked: addFolderPicker.open()
                }
                AppButton {
                    kind: "primary"
                    text: "Add files"
                    iconName: "add"
                    toolTipText: "The originals stay where they are"
                    onClicked: addFilesPicker.open()
                }
            }

            ListView {
                id: files
                Layout.fillWidth: true
                Layout.fillHeight: true
                visible: count > 0
                clip: true
                model: vaultsController.browseItems
                ScrollBar.vertical: AppScrollBar {}
                delegate: Item {
                    id: fileRow
                    required property var modelData
                    width: ListView.view.width - Theme.scrollLane
                    height: Theme.controlHeight + Theme.spaceSm
                    Accessible.role: Accessible.ListItem
                    Accessible.name: fileRow.modelData.name + ", " + fileRow.modelData.detail
                    RowBackground { anchors.fill: parent; hovered: rowHover.hovered }
                    HoverHandler { id: rowHover }
                    TapHandler { onDoubleTapped: vaultsController.openItem(fileRow.modelData.path) }
                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: Theme.spaceMd
                        anchors.rightMargin: Theme.spaceSm
                        spacing: Theme.spaceSm
                        Icon {
                            name: fileRow.modelData.isDir ? "folder" : FileKind.iconOf(fileRow.modelData.name, [])
                            size: Theme.iconMd
                            color: fileRow.modelData.isDir ? Theme.accent : Theme.textMuted
                        }
                        Text {
                            textFormat: Text.PlainText
                            Layout.fillWidth: true
                            text: fileRow.modelData.name
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.fontBody
                            color: Theme.text
                            elide: Text.ElideMiddle
                        }
                        Text {
                            textFormat: Text.PlainText
                            text: fileRow.modelData.detail
                            font.family: Theme.fontFamilySmall
                            font.pixelSize: Theme.fontCaption
                            color: Theme.textMuted
                        }
                        AppButton {
                            compact: true
                            text: "Open"
                            toolTipText: fileRow.modelData.isDir ? "Show this folder" : "Open with its usual program"
                            onClicked: vaultsController.openItem(fileRow.modelData.path)
                        }
                        AppButton {
                            id: rowMore
                            kind: "ghost"
                            compact: true
                            iconName: "more"
                            toolTipText: "More actions"
                            onClicked: rowMenu.popup(rowMore, 0, rowMore.height)
                        }
                    }
                    AppMenu {
                        id: rowMenu
                        AppMenuItem {
                            text: "Save a decrypted copy..."
                            visible: !fileRow.modelData.isDir
                            onTriggered: { exportPicker.itemPath = fileRow.modelData.path; exportPicker.open() }
                        }
                        AppMenuItem {
                            text: "Rename..."
                            onTriggered: nameDialog.openFor(fileRow.modelData.path, fileRow.modelData.name)
                        }
                        AppMenuSeparator {}
                        AppMenuItem {
                            text: "Delete from the vault..."
                            danger: true
                            onTriggered: { deleteDialog.itemPath = fileRow.modelData.path; deleteDialog.itemName = fileRow.modelData.name; deleteDialog.open() }
                        }
                    }
                }
            }

            Item {
                Layout.fillWidth: true
                Layout.fillHeight: true
                visible: files.count === 0
                EmptyState {
                    anchors.centerIn: parent
                    width: Math.min(parent.width, 520)
                    iconName: "folderOpen"
                    title: "This folder is empty"
                    text: "Add files or a folder. The originals stay where they are."
                }
            }
        }
    }

    // ── Pickers ─────────────────────────────────────────────────────────
    FolderDialog {
        id: existingPicker
        title: "Choose a vault folder"
        onAccepted: vaultsController.addExisting(selectedFolder.toString())
    }
    FolderDialog {
        id: locationPicker
        title: "Choose where to keep the vault's encrypted folder"
        onAccepted: {
            createDialog.folder = vaultsController.folderInside(selectedFolder.toString())
            createDialog.folderChosen = true
        }
    }
    FileDialog {
        id: addFilesPicker
        title: "Choose files to add to the vault"
        fileMode: FileDialog.OpenFiles
        onAccepted: vaultsController.addFiles(selectedFiles)
    }
    FolderDialog {
        id: addFolderPicker
        title: "Choose a folder to add to the vault"
        onAccepted: vaultsController.addFiles([selectedFolder])
    }
    FolderDialog {
        id: exportPicker
        property string itemPath: ""
        title: "Choose where to save the decrypted copy"
        onAccepted: vaultsController.exportItem(exportPicker.itemPath, selectedFolder.toString())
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
        readonly property string blocker: nameField.text.trim().length === 0 ? "Give the vault a name."
            : vaultsController.passwordBlocker(createPassword.text, createConfirm.text, createDialog.confirmFinished)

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

        title: createDialog.takesLockedFiles ? "Create a vault that takes files while locked" : "Create a vault"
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
                    vaultsController.createVault(nameField.text.trim(), createDialog.folder, createPassword.text,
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
                      + "It can be sealed later from its More actions."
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

    // ── A vault's own opening and auto-lock ────────────────────────────
    AppDialog {
        id: settingsDialog
        function openFor(vault) {
            modeCombo.value = vault.ownMode
            lockCombo.value = vault.ownMinutes
            closeFilesSwitch.checked = vault.closeFiles
            settingsDialog.open()
        }
        title: "Opening and auto-lock for " + page._vaultName
        width: Math.min(page.width - 2 * Theme.spaceXl, 520)
        standardButtons: Dialog.Close
        defaultButton: Dialog.Close

        ColumnLayout {
            width: parent.width
            spacing: Theme.spaceMd
            FormRow {
                Layout.fillWidth: true
                label: "Opens"
                StyledComboBox {
                    id: modeCombo
                    Layout.fillWidth: true
                    accessibleName: "Opens"
                    model: [{ label: "As Preferences say", code: "" }].concat(vaultsController.modeOptions)
                    onActivated: vaultsController.setMode(page._vaultId, currentValue)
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
                hint: "Unsaved changes are lost. For vaults opened as a drive."
                AppSwitch {
                    id: closeFilesSwitch
                    accessibleName: "Close open files when locking"
                    onToggled: vaultsController.setCloseFiles(page._vaultId, checked)
                }
            }
            Text {
                textFormat: Text.PlainText
                Layout.fillWidth: true
                text: "Changes to how it opens apply at the next unlock."
                font.family: Theme.fontFamilySmall
                font.pixelSize: Theme.fontCaption
                color: Theme.textMuted
                wrapMode: Text.WordWrap
            }
        }
    }

    // ── New folder / rename ────────────────────────────────────────────
    AppDialog {
        id: nameDialog
        property string itemPath: ""
        property string error: ""
        function openFor(path, name) {
            nameDialog.itemPath = path
            nameDialog.error = ""
            nameInput.text = name
            nameDialog.open()
            nameInput.selectInput()
        }
        function submit() {
            var text = nameInput.text.trim()
            if (text.length === 0) return
            nameDialog.error = nameDialog.itemPath ? vaultsController.renameItem(nameDialog.itemPath, text)
                                                   : vaultsController.newFolder(text)
            if (nameDialog.error.length === 0) nameDialog.close()
        }
        title: nameDialog.itemPath ? "Rename" : "New folder"
        width: Math.min(page.width - 2 * Theme.spaceXl, 420)
        footer: DialogFooter {
            Item { Layout.fillWidth: true }
            AppButton { text: "Cancel"; onClicked: nameDialog.close() }
            AppButton { kind: "primary"; text: nameDialog.itemPath ? "Rename" : "Create"; onClicked: nameDialog.submit() }
        }
        StyledTextField {
            id: nameInput
            width: parent.width
            label: "Name"
            errorText: nameDialog.error
            onAccepted: nameDialog.submit()
        }
    }

    // ── Confirmations ──────────────────────────────────────────────────
    AppDialog {
        id: deleteDialog
        property string itemPath: ""
        property string itemName: ""
        title: "Delete " + deleteDialog.itemName + "?"
        width: Math.min(page.width - 2 * Theme.spaceXl, 440)
        standardButtons: Dialog.Yes | Dialog.Cancel
        onAccepted: vaultsController.deleteItem(deleteDialog.itemPath)
        Text {
            textFormat: Text.PlainText
            width: parent.width
            text: "This can't be undone."
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontBody
            color: Theme.text
            wrapMode: Text.WordWrap
        }
    }
    AppDialog {
        id: deleteVaultDialog
        title: "Delete " + page._vaultName + "?"
        width: Math.min(page.width - 2 * Theme.spaceXl, 460)
        standardButtons: Dialog.Yes | Dialog.Cancel
        onAccepted: vaultsController.deleteVault(page._vaultId)
        Text {
            textFormat: Text.PlainText
            width: parent.width
            text: "Its encrypted folder goes to the Recycle Bin. Copy out anything you want to keep first."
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
