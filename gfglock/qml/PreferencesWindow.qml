// qmllint disable unqualified
pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "components"

// Preferences, saved as each one changes (as in the sister apps): Close, Esc, and the title bar
// only close the window.
AppWindow {
    id: prefsWin

    width: 820
    height: 600
    minimumWidth: 640
    minimumHeight: 480
    title: "Preferences"
    showMaximize: false
    modality: Qt.ApplicationModal

    property string _statusMessage: ""
    property bool _statusIsError: false
    property string _speedTestMessage: ""
    // The values shown when the speed test started, by setting key, so the lists it changes
    // can be pointed out.
    property var _beforeTest: ({})
    readonly property bool _runBusy: encryptController.busy || decryptController.busy

    readonly property var sections: [
        { name: "General", icon: "settings" },
        { name: "Speed", icon: "speed" },
        { name: "Vaults", icon: "shield" },
        { name: "Logs", icon: "notify" },
        { name: "Updates", icon: "sync" },
        { name: "Advanced", icon: "more" }
    ]

    // 1 up to every thread, or one fewer when a thread is kept free for Windows.
    readonly property var threadOptions: {
        var total = prefsController.cpuCount
        var max = prefsController.clampThreads ? Math.max(1, total - 1) : total
        var list = []
        for (var i = 1; i <= max; i++) list.push({ label: i === 1 ? "1 file" : i + " files", code: i })
        return list
    }

    onClosing: {
        prefsController.cancelReadSizeTest()
        prefsWin.destroy()
    }

    Connections {
        target: prefsController
        // The speed test saves what it measured: a read size and a number of files at a time for
        // each direction, -1 for any it didn't measure. The lists show the saved values, so the
        // ones it changed are pointed out.
        function onReadSizeTestFinished(encryptSize, decryptSize, encryptThreads, decryptThreads, message) {
            var results = [
                { key: "encryption.read_size", value: encryptSize, combo: encReadCombo },
                { key: "decryption.read_size", value: decryptSize, combo: decReadCombo },
                { key: "encryption.cpu_threads", value: encryptThreads, combo: encThreadsCombo },
                { key: "decryption.cpu_threads", value: decryptThreads, combo: decThreadsCombo }
            ].filter(result => result.value >= 0)
            for (var i = 0; i < results.length; i++) {
                if (results[i].value !== prefsWin._beforeTest[results[i].key]) results[i].combo.flash()
            }
            prefsWin._speedTestMessage = message
        }
        function onSaveFinished(success, message) {
            prefsWin._statusMessage = success ? (message || "Saved.") : message
            prefsWin._statusIsError = !success
            statusClear.restart()
        }
    }

    Timer {
        id: statusClear
        interval: 4000
        onTriggered: if (!prefsWin._statusIsError) prefsWin._statusMessage = ""
    }

    Shortcut { sequence: "Escape"; onActivated: prefsWin.close() }

    // Save one preference now; the window says "Saved." or why it couldn't be saved.
    function save(key, value) {
        var update = {}
        update[key] = value
        prefsController.saveSettings(update)
    }

    // "Last checked 17 Nov 2026 10:42", or "" before the first check.
    function lastChecked() {
        var ms = updateController.lastCheckedMs
        return ms > 0 ? "Last checked " + new Date(ms).toLocaleString(Qt.locale(), Locale.ShortFormat) : ""
    }

    function startSpeedTest() {
        prefsWin._speedTestMessage = ""
        prefsWin._beforeTest = {
            "encryption.read_size": encReadCombo.currentValue,
            "decryption.read_size": decReadCombo.currentValue,
            "encryption.cpu_threads": encThreadsCombo.currentValue,
            "decryption.cpu_threads": decThreadsCombo.currentValue
        }
        prefsController.startReadSizeTest(prefsController.encMode)
    }

    AppDialog {
        id: resetDialog
        title: "Reset all preferences?"
        width: Math.min(420, prefsWin.width - 48)
        standardButtons: Dialog.Reset | Dialog.Cancel
        defaultButton: Dialog.Cancel
        Component.onCompleted: resetDialog.standardButton(Dialog.Reset).text = "Reset"
        Text {
            textFormat: Text.PlainText
            width: parent.width
            text: "Your files are not affected."
            wrapMode: Text.WordWrap
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontBody
            color: Theme.text
        }
        onReset: {
            prefsController.resetDefaults()
            appController.detectTheme()  // the saved theme is now the default one
            resetDialog.close()
        }
    }

    // ── Layout ─────────────────────────────────────────────────────────────

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            // Section navigation (Up/Down to move, Tab to the content), read as a list of page
            // tabs. The Control holds the focus, so the ring shows only when it came from the keyboard.
            Rectangle {
                Layout.fillHeight: true
                Layout.preferredWidth: 210
                // Mica shows behind the sections, as behind the main window's navigation pane.
                color: prefsWin.mica ? "transparent" : Theme.surfaceAlt

                Control {
                    id: navBox
                    anchors.fill: parent
                    padding: Theme.spaceSm
                    focus: true
                    focusPolicy: Qt.TabFocus
                    Accessible.role: Accessible.PageTabList
                    Accessible.name: "Preference sections"
                    // The arrow keys are keyboard use too, so they bring up the ring.
                    Keys.onUpPressed: navBox._move(-1)
                    Keys.onDownPressed: navBox._move(1)

                    function _move(step) {
                        var index = Math.max(0, Math.min(prefsWin.sections.length - 1, nav.currentIndex + step))
                        if (index === nav.currentIndex) return
                        nav.currentIndex = index
                        navBox.focusReason = Qt.TabFocusReason
                        navBox.Accessible.announce(prefsWin.sections[index].name + ", " + (index + 1) + " of "
                                                   + prefsWin.sections.length)
                    }

                    contentItem: ListView {
                        id: nav
                        model: prefsWin.sections
                        spacing: 2
                        interactive: false

                        delegate: ItemDelegate {
                            id: navItem
                            required property var modelData
                            required property int index
                            width: ListView.view.width
                            height: 38
                            hoverEnabled: true
                            focusPolicy: Qt.NoFocus
                            highlighted: ListView.isCurrentItem
                            onClicked: {
                                nav.currentIndex = navItem.index
                                navBox.forceActiveFocus(Qt.MouseFocusReason)
                            }
                            Accessible.role: Accessible.PageTab
                            Accessible.name: navItem.modelData.name
                            Accessible.selected: navItem.highlighted

                            contentItem: RowLayout {
                                spacing: Theme.spaceSm
                                // In the title's color, filled for the chosen section, and answering
                                // the pointer like a button's icon.
                                MotionIcon {
                                    name: navItem.modelData.icon
                                    size: Theme.iconLg
                                    color: Theme.text
                                    selectable: true
                                    selected: navItem.highlighted
                                    hovered: navItem.hovered
                                    down: navItem.down
                                }
                                Text {
                                    textFormat: Text.PlainText
                                    Layout.fillWidth: true
                                    text: navItem.modelData.name
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Theme.fontBody
                                    font.weight: navItem.highlighted ? Font.DemiBold : Font.Normal
                                    color: Theme.text
                                    elide: Text.ElideRight
                                }
                            }
                            // As the main window's navigation pane: the section in view and the one
                            // under the pointer fill lightly, the section in view has the accent
                            // mark, and the keyboard's ring shows on it.
                            background: Rectangle {
                                radius: Theme.radius
                                color: navItem.highlighted || navItem.hovered ? Theme.hoverLayer : "transparent"
                                border.width: Theme.focusRingWidth
                                border.color: navBox.visualFocus && navItem.highlighted ? Theme.focusRing : "transparent"
                                Behavior on color { ColorAnimation { duration: Theme.motionFast; easing.type: Theme.easeOut } }
                                Rectangle {
                                    visible: navItem.highlighted
                                    x: 0
                                    anchors.verticalCenter: parent.verticalCenter
                                    width: 3
                                    height: 16
                                    radius: 1.5
                                    color: Theme.accentFill
                                }
                            }
                        }
                    }
                }
            }

            Rectangle { Layout.fillHeight: true; Layout.preferredWidth: 1; color: Theme.border }

            StackLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                currentIndex: nav.currentIndex

                // General
                PrefsPage {
                    Card {
                        Layout.fillWidth: true
                        title: "Appearance"
                        SettingRow {
                            label: "App theme"
                            fillControl: true
                            StyledComboBox {
                                Layout.fillWidth: true
                                accessibleName: "App theme"
                                model: prefsController.themeOptions
                                value: prefsController.theme
                                onActivated: {
                                    prefsWin.save("theme", currentValue)
                                    appController.detectTheme()
                                }
                            }
                        }
                    }
                    Card {
                        Layout.fillWidth: true
                        title: "Notifications"
                        SettingRow {
                            label: "Notify when finished"
                            hint: "In the background, or after 10 seconds."
                            SettingSwitch {
                                key: "advanced.operation_notifications"
                                saved: prefsController.operationNotifications
                                accessibleName: "Notify when finished"
                            }
                        }
                    }
                }

                // Speed
                PrefsPage {
                    Card {
                        Layout.fillWidth: true
                        title: "Files at a time"
                        SettingRow {
                            label: "When encrypting"
                            enabled: !prefsController.readSizeTestRunning
                            fillControl: true
                            StyledComboBox {
                                id: encThreadsCombo
                                Layout.fillWidth: true
                                accessibleName: "Files encrypted at a time"
                                model: prefsWin.threadOptions
                                value: Math.min(prefsController.encThreads, prefsWin.threadOptions.length)
                                onActivated: prefsWin.save("encryption.cpu_threads", currentValue)
                            }
                        }
                        SettingRow {
                            label: "When decrypting"
                            enabled: !prefsController.readSizeTestRunning
                            fillControl: true
                            StyledComboBox {
                                id: decThreadsCombo
                                Layout.fillWidth: true
                                accessibleName: "Files decrypted at a time"
                                model: prefsWin.threadOptions
                                value: Math.min(prefsController.decThreads, prefsWin.threadOptions.length)
                                onActivated: prefsWin.save("decryption.cpu_threads", currentValue)
                            }
                        }
                        SettingRow {
                            label: "Keep the PC responsive"
                            hint: "Leaves a processor thread free for Windows."
                            SettingSwitch {
                                key: "advanced.clamp_cpu_threads"
                                saved: prefsController.clampThreads
                                accessibleName: "Keep one processor thread free"
                            }
                        }
                    }
                }

                // Vaults
                PrefsPage {
                    Card {
                        Layout.fillWidth: true
                        title: "Opening"
                        description: "Applies at a vault's next unlock."
                        SettingRow {
                            label: "Vaults open"
                            fillControl: true
                            StyledComboBox {
                                Layout.fillWidth: true
                                accessibleName: "Vaults open"
                                model: vaultsController.modeOptions
                                value: prefsController.vaultOpenMode
                                onActivated: prefsWin.save("vaults.open_mode", currentValue)
                            }
                        }
                        Text {
                            textFormat: Text.PlainText
                            Layout.fillWidth: true
                            text: prefsController.vaultOpenMode === "drive"
                                ? "Nothing decrypted is written to the disk. Needs WinFsp."
                                : "Opened files are decrypted into a private folder until the vault locks."
                            font.family: Theme.fontFamilySmall
                            font.pixelSize: Theme.fontCaption
                            color: Theme.textMuted
                            wrapMode: Text.WordWrap
                        }
                        SettingRow {
                            label: "Drive letter"
                            hint: "Or the next free one."
                            StyledComboBox {
                                Layout.preferredWidth: 96
                                accessibleName: "Drive letter"
                                model: prefsController.driveLetterOptions
                                value: prefsController.vaultDriveLetter
                                onActivated: prefsWin.save("vaults.drive_letter", currentValue)
                            }
                        }
                        SettingRow {
                            label: "WinFsp"
                            hint: vaultsController.winfspInstalled ? "Installed" : "Needed to open vaults as drives"
                            AppButton {
                                visible: !vaultsController.winfspInstalled
                                text: vaultsController.winfspBusy ? "Installing..." : "Install WinFsp"
                                iconName: "download"
                                enabled: !vaultsController.winfspBusy
                                onClicked: vaultsController.installWinfsp()
                            }
                        }
                    }
                    Card {
                        Layout.fillWidth: true
                        title: "Locking"
                        SettingRow {
                            label: "Auto-lock"
                            hint: "When no program uses the vault."
                            fillControl: true
                            StyledComboBox {
                                Layout.fillWidth: true
                                accessibleName: "Auto-lock"
                                model: vaultsController.autoLockOptions
                                value: prefsController.vaultAutoLock
                                onActivated: prefsWin.save("vaults.auto_lock_minutes", currentValue)
                            }
                        }
                        SettingRow {
                            label: "Lock with Windows"
                            hint: "When Windows locks, sleeps, or signs out."
                            SettingSwitch {
                                key: "vaults.lock_on_session"
                                saved: prefsController.vaultLockOnSession
                                accessibleName: "Lock vaults when Windows locks, sleeps, or signs out"
                            }
                        }
                    }
                }

                // Logs
                PrefsPage {
                    Card {
                        Layout.fillWidth: true
                        title: "Logs"
                        description: "They list file names, never passwords."
                        SettingRow {
                            label: "Keep logs"
                            SettingSwitch {
                                key: "advanced.enable_logs"
                                saved: prefsController.enableLogs
                                accessibleName: "Keep logs"
                            }
                        }
                        SettingRow {
                            label: "What to log"
                            enabled: prefsController.enableLogs
                            fillControl: true
                            StyledComboBox {
                                Layout.fillWidth: true
                                accessibleName: "What to log"
                                model: prefsController.logLevelOptions
                                value: prefsController.logLevel
                                onActivated: prefsWin.save("advanced.log_level", currentValue)
                            }
                        }
                        RowLayout {
                            spacing: Theme.spaceSm
                            AppButton {
                                text: "Open logs folder"
                                iconName: "folderOpen"
                                onClicked: prefsController.openLogsFolder()
                            }
                            AppButton {
                                kind: "danger"
                                text: "Clear logs"
                                iconName: "delete"
                                onClicked: prefsController.clearLogs()
                            }
                        }
                    }
                }

                // Updates
                PrefsPage {
                    Card {
                        Layout.fillWidth: true
                        title: "Updates"
                        description: updateController.canSelfUpdate ? "Only gfgLock's name and version are sent to GitHub."
                                                                   : "This copy can't update itself. It links to new versions."
                        SettingRow {
                            label: "Check automatically"
                            SettingSwitch {
                                key: "advanced.auto_check_updates"
                                saved: prefsController.autoCheckUpdates
                                accessibleName: "Check for updates automatically"
                            }
                        }
                        SettingRow {
                            visible: updateController.canSelfUpdate
                            label: "Install automatically"
                            hint: updateController.needsApproval ? "When you close gfgLock, after Windows asks for approval."
                                                                 : "When you close gfgLock."
                            SettingSwitch {
                                key: "advanced.auto_install_updates"
                                saved: prefsController.autoInstallUpdates
                                accessibleName: "Install updates automatically"
                            }
                        }
                        SettingRow {
                            visible: updateController.canSelfUpdate
                            label: "Update on metered connections"
                            SettingSwitch {
                                key: "advanced.allow_metered_updates"
                                saved: prefsController.allowMeteredUpdates
                                accessibleName: "Update on metered connections"
                            }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: Theme.spaceMd
                            UpdateButton {
                                id: updateButton
                                controller: updateController
                            }
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 2
                                Text {
                                    textFormat: Text.PlainText
                                    Layout.fillWidth: true
                                    visible: text !== ""
                                    text: [updateController.message, updateButton.waitText].filter(line => line.length > 0).join("\n")
                                    font.family: Theme.fontFamilySmall
                                    font.pixelSize: Theme.fontCaption
                                    color: updateController.status === "error" ? Theme.danger : Theme.text
                                    wrapMode: Text.WordWrap
                                    Accessible.role: Accessible.StaticText
                                    Accessible.name: text
                                }
                                Text {
                                    textFormat: Text.PlainText
                                    Layout.fillWidth: true
                                    visible: text !== ""
                                    text: prefsWin.lastChecked()
                                    font.family: Theme.fontFamilySmall
                                    font.pixelSize: Theme.fontCaption
                                    color: Theme.textMuted
                                    wrapMode: Text.WordWrap
                                }
                            }
                        }
                    }
                }

                // Advanced
                PrefsPage {
                    Card {
                        Layout.fillWidth: true
                        title: "Read size"
                        description: "How much of a file is read at once."
                        SettingRow {
                            label: "When encrypting"
                            enabled: !prefsController.readSizeTestRunning
                            fillControl: true
                            StyledComboBox {
                                id: encReadCombo
                                Layout.fillWidth: true
                                accessibleName: "Read size when encrypting"
                                model: prefsController.readSizeOptions
                                value: prefsController.encReadSize
                                onActivated: prefsWin.save("encryption.read_size", currentValue)
                            }
                        }
                        SettingRow {
                            label: "When decrypting"
                            enabled: !prefsController.readSizeTestRunning
                            fillControl: true
                            StyledComboBox {
                                id: decReadCombo
                                Layout.fillWidth: true
                                accessibleName: "Read size when decrypting"
                                model: prefsController.readSizeOptions
                                value: prefsController.decReadSize
                                onActivated: prefsWin.save("decryption.read_size", currentValue)
                            }
                        }
                    }
                    // The test sets the read sizes above and the files at a time under Speed.
                    Card {
                        Layout.fillWidth: true
                        title: "Best settings for this PC"
                        description: prefsController.readSizeTestRunning
                            ? "Testing... " + Math.round(prefsController.readSizeTestProgress * 100) + "%"
                            : prefsWin._runBusy
                              ? "Available once encrypting or decrypting finishes."
                              : prefsWin._speedTestMessage
                                || "Tests every read size and number of files. Takes about a minute."
                        AppButton {
                            text: prefsController.readSizeTestRunning ? "Stop" : "Optimize for this PC"
                            iconName: prefsController.readSizeTestRunning ? "stop" : "speed"
                            enabled: prefsController.readSizeTestRunning || !prefsWin._runBusy
                            toolTipText: prefsController.readSizeTestRunning ? "The settings stay as they are" : ""
                            onClicked: prefsController.readSizeTestRunning ? prefsController.cancelReadSizeTest()
                                                                           : prefsWin.startSpeedTest()
                        }
                        ProgressBar {
                            Layout.fillWidth: true
                            visible: prefsController.readSizeTestRunning
                            from: 0
                            to: 1
                            value: prefsController.readSizeTestProgress
                            Accessible.role: Accessible.ProgressBar
                            Accessible.name: "Speed test progress"
                        }
                    }
                }
            }
        }

        Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border }

        RowLayout {
            Layout.fillWidth: true
            Layout.margins: Theme.spaceMd
            spacing: Theme.spaceSm

            AppButton {
                kind: "ghost"
                text: "Reset to defaults..."
                onClicked: resetDialog.open()
            }
            Text {
                id: statusText
                textFormat: Text.PlainText
                Layout.fillWidth: true
                text: prefsWin._statusMessage || "Changes are saved as you make them."
                font.family: Theme.fontFamilySmall
                font.pixelSize: Theme.fontCaption
                color: prefsWin._statusIsError && prefsWin._statusMessage ? Theme.danger : Theme.textMuted
                wrapMode: Text.WordWrap
                Accessible.role: Accessible.StaticText
                Accessible.name: text
            }
            AppButton {
                kind: "primary"
                text: "Close"
                onClicked: prefsWin.close()
            }
        }
    }

    // A switch that saves its preference when toggled, then follows the saved value again (so a
    // failed save, or Reset to defaults, shows what is in use).
    component SettingSwitch: AppSwitch {
        id: settingSwitch
        required property string key
        required property bool saved
        checked: settingSwitch.saved
        onToggled: {
            var update = {}
            update[settingSwitch.key] = settingSwitch.checked
            prefsController.saveSettings(update)
            settingSwitch.checked = Qt.binding(() => settingSwitch.saved)
        }
    }

    // A scrollable column of cards for one preferences section.
    component PrefsPage: ScrollView {
        id: page
        default property alias cards: column.data
        contentWidth: availableWidth
        contentHeight: column.implicitHeight + 2 * Theme.spaceLg
        clip: true
        // The app's scroll bar, placed where the style puts its own.
        ScrollBar.vertical: AppScrollBar {
            parent: page
            x: page.mirrored ? 0 : page.width - width
            y: page.topPadding
            height: page.availableHeight
        }

        ColumnLayout {
            id: column
            x: Theme.spaceXl
            y: Theme.spaceLg
            width: page.availableWidth - 2 * Theme.spaceXl
            spacing: Theme.spaceLg
        }
    }
}
