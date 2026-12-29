// qmllint disable unqualified
import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts
import "../components"

// One tab: its file list on the left, password and options on the right, and the run bar along
// the bottom. `controller` is that tab's EncryptController ("encrypt" or "decrypt" mode).
Item {
    id: page

    required property var controller
    readonly property bool encrypting: page.controller.mode === "encrypt"
    readonly property var queue: page.controller.fileModel
    readonly property string blocker: page._blocker()
    // The toast sits above the run bar.
    readonly property int runBarHeight: runBar.height
    // The saved choices, read through properties that signal only when a value changes, so saving
    // unrelated preferences doesn't undo a choice made on this tab.
    readonly property bool _hideNamesSaved: prefsController.encFilenames
    readonly property bool _keepOriginals: page.encrypting ? prefsController.encKeepOriginals : prefsController.decKeepOriginals
    readonly property string _outputDir: page.encrypting ? prefsController.encOutputDir : prefsController.decOutputDir
    readonly property string _addFolderTip: "With its subfolders (Ctrl+Shift+O)"
    readonly property var _encryptedExts: appController.encryptedExtensions
    readonly property var _method: algorithmCombo.currentIndex >= 0 ? prefsController.algorithmOptions[algorithmCombo.currentIndex] : null
    // Confirm shows a mismatch once it is as long as the password, or after Enter or leaving it,
    // not while the second copy is still being typed.
    property bool _confirmFinished: false
    readonly property bool _mismatch: page.controller.passwordMismatch(passwordField.text, confirmField.text,
                                                                       page._confirmFinished)
    // Added files are checked by a short scan too, so the list shows a scan only once it has run
    // for a moment; a plain add then doesn't flash the scan banner.
    property bool _scanShown: false
    property bool _optionsOpen: false

    signal notice(string message)

    function openFiles() { filePicker.open() }
    function openFolder() { folderPicker.open() }

    // Keyboard focus when the window opens: the password once files are listed, else Add files.
    function focusStart() {
        if (page.queue.count > 0) passwordField.forceInputFocus()
        else fileList.focusAddFiles()
    }

    function start() {
        if (page.blocker.length > 0 || page.controller.busy || page.controller.scanning) return
        page.controller.start(passwordField.text, encryptNamesSwitch.checked, algorithmCombo.currentValue || "")
    }

    function check() {
        if (page.encrypting || page.blocker.length > 0 || page.controller.busy || page.controller.scanning) return
        page.controller.check(passwordField.text)
    }

    // Says what is still missing before Start, or "" when the tab is ready. The password rules are
    // shared with the command line (core/passwords.py).
    function _blocker() {
        if (page._scanShown) return "Wait for the folder scan to finish, or stop it."
        if (page.queue.count === 0)
            return page.encrypting ? "Add the files or folders you want to encrypt." : "Add the encrypted files you want to decrypt."
        if (page.queue.runnableCount === 0)
            return "Every file is finished. Add more files."
        return page.controller.passwordBlocker(passwordField.text, confirmField.text, page._confirmFinished)
    }

    // What Start will do to the files, said before anything changes.
    function _readyText() {
        var where = page._outputDir ? " in " + page._outputDir : ""
        if (page.encrypting)
            return page._keepOriginals ? "Encrypted copies are saved" + (where || " beside the originals") + "."
                : where ? "Encrypted copies are saved" + where + " and the originals removed."
                : "Each file is replaced by its encrypted copy."
        var text = page._keepOriginals ? "Files are restored" + (where || " beside their encrypted copies") + "."
                                       : "Files are restored" + where + " and their encrypted copies removed."
        if (page.queue.legacyCount > 0 && !page._keepOriginals)
            text += " An older .gfglck file may be kept; its row says why."
        return text
    }

    // The Options card while it is closed: each choice and what it is set to, in the order of the open card.
    function _optionsSet() {
        var place = { label: "Save to", value: page._outputDir || "Next to each file" }
        if (!page.encrypting)
            return [{ label: "Encrypted files", value: page._keepOriginals ? "Kept" : "Removed" }, place]
        return [{ label: "File names", value: encryptNamesSwitch.checked ? "Hidden" : "Shown" },
                { label: "Method", value: page._method ? page._method.label.replace(" (recommended)", "") : "" },
                { label: "Originals", value: page._keepOriginals ? "Kept" : "Replaced" }, place]
    }

    function _rememberOptions() {
        prefsController.rememberEncryptOptions(algorithmCombo.currentValue, encryptNamesSwitch.checked)
    }

    function _rememberOutput(keep, folder) {
        prefsController.rememberOutputOptions(page.controller.mode, keep, folder)
    }

    Timer {
        interval: 150
        running: page.controller.scanning
        onTriggered: page._scanShown = true
    }

    Connections {
        target: page.controller
        function onNotice(message) { page.notice(message) }
        function onScanChanged() { if (!page.controller.scanning) page._scanShown = false }
        // Once every file is done the password is no longer needed on screen. After a failure or
        // Stop it stays, so the remaining files can run without typing it again; after a failed
        // decrypt it is selected, since a wrong password is the usual cause. A screen reader
        // hears how the run went.
        function onOperationFinished(elapsed, total, succeeded, failed, skipped) {
            page.Accessible.announce(page.controller.summary)
            if (succeeded + skipped === total && !page.controller.fileModel.runnableCount) {
                passwordField.text = ""
                confirmField.text = ""
            } else if (failed > 0 && !page.encrypting && page.visible) {
                passwordField.selectInput()
            }
        }
    }

    FileDialog {
        id: filePicker
        currentFolder: appController.documentsFolder
        title: page.encrypting ? "Choose files to encrypt" : "Choose encrypted files to decrypt"
        fileMode: FileDialog.OpenFiles
        nameFilters: page.encrypting
            ? ["All files (*)"]
            : ["gfgLock encrypted files (" + page._encryptedExts.map(ext => "*" + ext).join(" ") + ")", "All files (*)"]
        onAccepted: page.controller.addFiles(selectedFiles)
    }

    FolderDialog {
        id: folderPicker
        currentFolder: appController.documentsFolder
        title: page.encrypting ? "Encrypt every file in a folder (including subfolders)"
                               : "Decrypt every gfgLock file in a folder (including subfolders)"
        onAccepted: page.controller.addFolder(selectedFolder.toString())
    }

    FolderDialog {
        id: outputPicker
        currentFolder: appController.documentsFolder
        title: page.encrypting ? "Save the encrypted files in this folder" : "Save the decrypted files in this folder"
        onAccepted: page._rememberOutput(keepSwitch.checked, selectedFolder.toString())
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        SplitView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            orientation: Qt.Horizontal

            // The divider between the list and the settings: a line on the page's layer, tinted under
            // the pointer, that takes the accent while it is dragged. Both fade in and out.
            handle: Rectangle {
                id: splitHandle
                implicitWidth: 5
                color: splitHandle.SplitHandle.pressed || splitHandle.SplitHandle.hovered ? Theme.accentSoft
                                                                                       : Qt.alpha(Theme.accentSoft, 0)
                Behavior on color { ColorAnimation { duration: Theme.motionFast; easing.type: Theme.easeOut } }
                Rectangle {
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: 1
                    height: parent.height
                    color: splitHandle.SplitHandle.pressed ? Theme.accent : Theme.border
                    Behavior on color { ColorAnimation { duration: Theme.motionFast } }
                }
            }

            // ── File list ─────────────────────────────────────────────────
            Rectangle {
                SplitView.preferredWidth: 420
                SplitView.minimumWidth: 300
                SplitView.fillWidth: true
                color: Theme.surface
                topLeftRadius: Theme.radiusLarge

                ColumnLayout {
                    anchors.fill: parent
                    spacing: 0

                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.margins: Theme.spaceLg
                        Layout.bottomMargin: Theme.spaceSm
                        spacing: Theme.spaceSm

                        RowLayout {
                            Layout.fillWidth: true
                            Text {
                                textFormat: Text.PlainText
                                text: "Files"
                                font.family: Theme.fontFamilyDisplay
                                font.pixelSize: Theme.fontTitle
                                font.weight: Font.DemiBold
                                color: Theme.text
                                Accessible.role: Accessible.Heading
                                Accessible.name: text
                            }
                            Item { Layout.fillWidth: true }
                            Text {
                                textFormat: Text.PlainText
                                text: page.queue.count === 0 ? ""
                                    : page.queue.count + (page.queue.count === 1 ? " file" : " files") + Theme.dot + page.queue.totalSize
                                font.family: Theme.fontFamilySmall
                                font.pixelSize: Theme.fontCaption
                                color: Theme.textMuted
                            }
                        }

                        // The empty list shows its own Add buttons.
                        RowLayout {
                            Layout.fillWidth: true
                            visible: page.queue.count > 0 || page._scanShown
                            spacing: Theme.spaceSm

                            AppButton {
                                kind: "primary"
                                text: "Add files"
                                iconName: "add"
                                toolTipText: "Ctrl+O"
                                onClicked: filePicker.open()
                            }
                            AppButton {
                                text: "Add folder"
                                iconName: "folder"
                                toolTipText: page._addFolderTip
                                onClicked: folderPicker.open()
                            }
                            Item { Layout.fillWidth: true }
                            AppButton {
                                id: listMenuButton
                                kind: "ghost"
                                iconName: "more"
                                toolTipText: "More actions"
                                enabled: page.queue.count > 0
                                onClicked: listMenu.popup(listMenuButton, 0, listMenuButton.height)

                                AppMenu {
                                    id: listMenu
                                    AppMenuItem {
                                        text: "Select all"
                                        onTriggered: page.queue.selectAll()
                                    }
                                    AppMenuItem {
                                        text: "Select failed"
                                        enabled: page.queue.failedCount > 0
                                        onTriggered: page.queue.selectFailed()
                                    }
                                    AppMenuItem {
                                        text: page.queue.failedOnly ? "Show all files" : "Show failed only"
                                        enabled: page.queue.failedOnly || (page.queue.failedCount > 0 && !page.controller.busy)
                                        onTriggered: page.queue.setFailedOnly(!page.queue.failedOnly)
                                    }
                                    AppMenuItem {
                                        text: "Copy results"
                                        onTriggered: page.controller.copyResults()
                                    }
                                    AppMenuSeparator {}
                                    AppMenuItem {
                                        text: "Remove selected"
                                        enabled: !page.controller.busy && page.queue.selectedCount > 0
                                        onTriggered: page.queue.removeSelected()
                                    }
                                    AppMenuItem {
                                        text: "Remove finished files"
                                        enabled: !page.controller.busy && page.queue.finishedCount > 0
                                        onTriggered: page.queue.removeFinished()
                                    }
                                    AppMenuItem {
                                        text: "Clear the list"
                                        danger: true
                                        enabled: !page.controller.busy
                                        onTriggered: page.controller.clearFiles()
                                    }
                                }
                            }
                        }
                    }

                    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border }

                    FileList {
                        id: fileList
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        fileModel: page.queue
                        scanning: page._scanShown
                        scanFound: page.controller.scanFound
                        busy: page.controller.busy
                        opensFiles: !page.encrypting
                        emptyIcon: page.encrypting ? "lock" : "unlock"
                        addFolderTip: page._addFolderTip
                        emptyTitle: page.encrypting ? "Add files to encrypt" : "Add files to decrypt"
                        emptyText: "Drop files or folders here, or right-click them in " + appController.fileManager + "."
                        // Focus moves to the password once there is something to work on, unless
                        // it is on the list, where the next key belongs to the list.
                        onFilled: focused => {
                            if (!focused && passwordField.text.length === 0 && page.visible) passwordField.forceInputFocus()
                        }
                        onAddFilesRequested: filePicker.open()
                        onAddFolderRequested: folderPicker.open()
                        onStopScanRequested: page.controller.cancelScan()
                        onClearRequested: page.controller.clearFiles()
                        onShowInFolderRequested: row => page.controller.showInFolder(row)
                        onOpenRequested: row => page.controller.openRow(row)
                        onOpenWithRequested: row => page.controller.openRowWith(row)
                        onCopyNamesRequested: page.controller.copySelectedNames()
                        onCopyPathsRequested: page.controller.copySelectedPaths()
                        onCopyResultsRequested: page.controller.copyResults()
                    }
                }
            }

            // ── Password and options ──────────────────────────────────────
            ScrollView {
                id: settingsPane
                SplitView.preferredWidth: 400
                SplitView.minimumWidth: 320
                contentWidth: availableWidth
                contentHeight: settingsColumn.implicitHeight + 2 * Theme.spaceLg
                clip: true
                // The app's scroll bar, placed where the style puts its own.
                ScrollBar.vertical: AppScrollBar {
                    parent: settingsPane
                    x: settingsPane.mirrored ? 0 : settingsPane.width - width
                    y: settingsPane.topPadding
                    height: settingsPane.availableHeight
                }

                ColumnLayout {
                    id: settingsColumn
                    x: Theme.spaceXl
                    y: Theme.spaceLg
                    width: settingsPane.availableWidth - 2 * Theme.spaceXl
                    spacing: Theme.spaceLg
                    enabled: !page.controller.busy

                    Card {
                        Layout.fillWidth: true
                        title: "Password"
                        iconName: "key"
                        description: page.encrypting
                            ? "If you lose it, nobody can open the files." : ""

                        PasswordField {
                            id: passwordField
                            objectName: "passwordField"
                            Layout.fillWidth: true
                            label: "Password"
                            showStrength: page.encrypting
                            helpText: page.encrypting && passwordField.strength > 0 && passwordField.strength <= 2
                                ? "Try 12 or more characters." : ""
                            onAccepted: page.encrypting ? confirmField.forceInputFocus() : page.start()
                        }
                        PasswordField {
                            id: confirmField
                            objectName: "confirmField"
                            Layout.fillWidth: true
                            visible: page.encrypting
                            label: "Confirm password"
                            errorText: page._mismatch ? "The two passwords don't match." : ""
                            onAccepted: page.start()
                            onEditingFinished: page._confirmFinished = confirmField.text.length > 0
                            onTextChanged: if (confirmField.text.length === 0) page._confirmFinished = false
                        }
                    }

                    // The tab keeps its own choices: each change is saved for next time. Closed, the
                    // card lists what they are set to.
                    Card {
                        Layout.fillWidth: true
                        title: "Options"
                        iconName: "settings"

                        trailing: AppButton {
                            kind: "ghost"
                            compact: true
                            text: page._optionsOpen ? "Done" : "Change"
                            iconName: page._optionsOpen ? "chevronUp" : "chevronDown"
                            Accessible.name: (page._optionsOpen ? "Close options" : "Change options")
                            onClicked: page._optionsOpen = !page._optionsOpen
                        }

                        ColumnLayout {
                            Layout.fillWidth: true
                            visible: !page._optionsOpen
                            spacing: Theme.spaceSm

                            Repeater {
                                model: page._optionsSet()

                                RowLayout {
                                    id: optionSet
                                    required property var modelData
                                    spacing: Theme.spaceMd
                                    Accessible.role: Accessible.StaticText
                                    Accessible.name: optionSet.modelData.label + ": " + optionSet.modelData.value

                                    Text {
                                        textFormat: Text.PlainText
                                        Layout.preferredWidth: 110
                                        text: optionSet.modelData.label
                                        font.family: Theme.fontFamily
                                        font.pixelSize: Theme.fontBody
                                        color: Theme.textMuted
                                        Accessible.ignored: true
                                    }
                                    Text {
                                        textFormat: Text.PlainText
                                        Layout.fillWidth: true
                                        text: optionSet.modelData.value
                                        font.family: Theme.fontFamily
                                        font.pixelSize: Theme.fontBody
                                        color: Theme.text
                                        elide: Text.ElideMiddle // the end of a folder's path says the most
                                        Accessible.ignored: true
                                    }
                                }
                            }
                        }

                        FormRow {
                            visible: page.encrypting && page._optionsOpen
                            label: "Hide file names"
                            Item { Layout.fillWidth: true }
                            AppSwitch {
                                id: encryptNamesSwitch
                                checked: page._hideNamesSaved
                                accessibleName: "Hide file names"
                                onToggled: {
                                    page._rememberOptions()
                                    encryptNamesSwitch.checked = Qt.binding(() => page._hideNamesSaved)
                                }
                            }
                        }
                        FormRow {
                            visible: page.encrypting && page._optionsOpen
                            label: "Encryption method"
                            hint: page._method ? page._method.hint : ""
                            StyledComboBox {
                                id: algorithmCombo
                                Layout.fillWidth: true
                                model: prefsController.algorithmOptions
                                value: prefsController.encMode
                                accessibleName: "Encryption method"
                                toolTipText: "Decrypting picks the right method by itself"
                                onActivated: page._rememberOptions()
                            }
                        }
                        FormRow {
                            visible: page._optionsOpen
                            label: page.encrypting ? "Keep the originals" : "Keep the encrypted files"
                            hint: page.encrypting
                                ? "Deleted originals may be recoverable on a hard drive." : ""
                            Item { Layout.fillWidth: true }
                            AppSwitch {
                                id: keepSwitch
                                checked: page._keepOriginals
                                accessibleName: page.encrypting ? "Keep the originals" : "Keep the encrypted files"
                                onToggled: {
                                    page._rememberOutput(keepSwitch.checked, page._outputDir)
                                    keepSwitch.checked = Qt.binding(() => page._keepOriginals)
                                }
                            }
                        }
                        FormRow {
                            visible: page._optionsOpen
                            label: "Save to"
                            hint: page._outputDir || "Next to each file."
                            AppButton {
                                text: "Choose..."
                                iconName: "folder"
                                // The row's label isn't read with the button, so the name says what it chooses.
                                Accessible.name: "Choose a folder to save to"
                                onClicked: outputPicker.open()
                            }
                            AppButton {
                                visible: page._outputDir.length > 0
                                kind: "ghost"
                                text: "Next to each file"
                                Accessible.name: "Save next to each file"
                                onClicked: page._rememberOutput(keepSwitch.checked, "")
                            }
                        }
                    }
                }
            }
        }

        RunBar {
            id: runBar
            Layout.fillWidth: true
            controller: page.controller
            updates: updateController
            blocker: page.blocker
            readyText: page._readyText()
            scanning: page._scanShown
            startText: page.encrypting ? "Encrypt" : "Decrypt"
            startIcon: page.encrypting ? "lock" : "unlock"
            checkText: page.encrypting ? "" : "Check"
            checkTip: "Tests the password without changing anything"
            onStartRequested: page.start()
            onCheckRequested: page.check()
        }
    }
}
