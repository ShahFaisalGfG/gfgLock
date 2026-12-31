// qmllint disable unqualified
pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "components"
import "pages"

AppWindow {
    id: mainWin

    width: 1000
    height: 720
    minimumWidth: 720
    minimumHeight: 520
    visible: true
    title: appController.appName

    // The tab in view: 0 Encrypt, 1 Decrypt, 2 Vaults (the order of `tasks`).
    property int currentTab: 0
    property var _prefsWindow: null
    // Set once the user chose to close during a run; the window closes when both tabs are idle.
    property bool _closeWhenIdle: false
    // Set once the user agreed to lock the open vaults and close.
    property bool _vaultsCloseConfirmed: false
    readonly property bool _anyBusy: encryptController.busy || decryptController.busy

    // The tabs, in order. The navigation pane, the shortcuts (Ctrl+1 to Ctrl+3), and the About text
    // derive from this list.
    readonly property var tasks: [
        { key: "encrypt", label: "Encrypt", icon: "lock", controller: encryptController },
        { key: "decrypt", label: "Decrypt", icon: "unlock", controller: decryptController },
        { key: "vaults", label: "Vaults", icon: "shield", controller: null }
    ]
    readonly property var currentPage: pages.children[mainWin.currentTab]
    readonly property var currentController: mainWin.tasks[mainWin.currentTab].controller

    // quitOnLastWindowClosed is disabled app-wide (see app.py) since it can misfire while a
    // QML window is still open, so closing the main window quits explicitly. During a run it asks
    // first, then stops both tabs and quits once their runs have ended.
    onClosing: function(close) {
        if (mainWin._anyBusy) {
            close.accepted = false
            if (!mainWin._closeWhenIdle) closeDialog.open()
            return
        }
        if (vaultsController.anyOpen() && !mainWin._vaultsCloseConfirmed) {
            close.accepted = false
            vaultsCloseDialog.open()
            return
        }
        Qt.quit()
    }
    on_AnyBusyChanged: if (!mainWin._anyBusy && mainWin._closeWhenIdle) Qt.quit()
    // Keyboard focus starts on Add files, or on the password when Explorer handed over files.
    Component.onCompleted: Qt.callLater(() => mainWin.currentPage.focusStart())

    // Preferences opens from Settings at the foot of the navigation pane.
    titleActions: [
        AppButton {
            kind: "ghost"
            compact: true
            iconName: "info"
            toolTipText: "About " + appController.appName + " (F1)"
            focusPolicy: Qt.TabFocus
            onClicked: aboutDialog.open()
        }
    ]

    function openPreferences() {
        if (!mainWin._prefsWindow) {
            var comp = Qt.createComponent("PreferencesWindow.qml")
            if (comp.status !== Component.Ready) { console.error(comp.errorString()); return }
            mainWin._prefsWindow = comp.createObject(mainWin)
            mainWin._prefsWindow.closing.connect(function() { mainWin._prefsWindow = null })
        }
        mainWin._prefsWindow.show()
        mainWin._prefsWindow.raise()
        mainWin._prefsWindow.requestActivate()
    }

    function bringToFront() {
        if (mainWin.visibility === Window.Minimized) mainWin.showNormal()
        mainWin.raise()
        mainWin.requestActivate()
    }

    function tabIndex(key) {
        return mainWin.tasks.findIndex(t => t.key === key)
    }

    function isEncrypted(url) {
        var name = url.toLowerCase()
        return appController.encryptedExtensions.some(ext => name.endsWith(ext))
    }

    // The local files among dropped URLs; web links and other URLs are left out.
    function fileUrls(urls) {
        return Array.from(urls, url => url.toString()).filter(url => url.startsWith("file:"))
    }

    // Sends each dropped or opened item to the tab it belongs on: encrypted files to Decrypt,
    // other files to Encrypt, folders to the tab in view (or the given one). Switches to the tab
    // that received files when only one did.
    function receive(urls, preferredKey) {
        var encrypted = [], plain = [], folders = []
        for (var i = 0; i < urls.length; i++) {
            var url = urls[i].toString()
            if (appController.isFolder(url)) folders.push(url)
            else if (mainWin.isEncrypted(url)) encrypted.push(url)
            else plain.push(url)
        }
        var folderKey = preferredKey || mainWin.tasks[mainWin.currentTab].key
        if (folderKey === "decrypt") encrypted = encrypted.concat(folders)
        else plain = plain.concat(folders)
        if (plain.length > 0) encryptController.addFiles(plain)
        if (encrypted.length > 0) decryptController.addFiles(encrypted)
        if (plain.length > 0 && encrypted.length === 0) mainWin.currentTab = mainWin.tabIndex("encrypt")
        else if (encrypted.length > 0 && plain.length === 0) mainWin.currentTab = mainWin.tabIndex("decrypt")
        else if (plain.length > 0 && encrypted.length > 0)
            toast.show("Encrypted files went to the Decrypt tab; the rest to the Encrypt tab.")
    }

    Connections {
        target: appController
        function onFilesOpened(mode, paths) {
            mainWin.bringToFront()
            if (mode === "vault") {
                // "vault <id>" unlocks; "vault new" and "vault new-takes-locked-files" create (cli_vaults.py's
                // NEW_VAULT and NEW_VAULT_TAKES_LOCKED_FILES).
                mainWin.currentTab = mainWin.tabIndex("vaults")
                if (paths[0] === "new" || paths[0] === "new-takes-locked-files")
                    vaultsPage.createVault(paths[0] === "new-takes-locked-files")
                else if (paths.length > 0)
                    vaultsPage.unlockById(paths[0])
                return
            }
            mainWin.currentTab = Math.max(0, mainWin.tabIndex(mode))
            mainWin.receive(paths, mode)
        }
        function onActivateRequested() { mainWin.bringToFront() }
        function onNotice(message) { toast.show(message) }
    }

    // The result of Check for updates; Preferences and the About dialog show it in place while open.
    Connections {
        target: updateController
        function onNotice(message) {
            if (!mainWin._prefsWindow && !aboutDialog.visible) toast.show(message)
        }
    }

    // A choice the Encrypt tab saves on its own can fail to save; Preferences shows its own
    // save results while it is open.
    Connections {
        target: prefsController
        function onSaveFinished(success, message) {
            if (!success && !mainWin._prefsWindow) toast.show(message)
        }
    }

    // ── Keyboard shortcuts ─────────────────────────────────────────────────

    // The Encrypt and Decrypt tabs' keys; the Vaults tab has no file list or run of its own.
    Shortcut { sequences: [StandardKey.Open]; enabled: mainWin.currentController !== null; onActivated: mainWin.currentPage.openFiles() }
    Shortcut { sequence: "Ctrl+Shift+O"; enabled: mainWin.currentController !== null; onActivated: mainWin.currentPage.openFolder() }
    Shortcut {
        sequences: ["Ctrl+Return", "Ctrl+Enter", "F5"]
        enabled: mainWin.currentController !== null
        onActivated: mainWin.currentPage.start()
    }
    // Esc stops the run, or else the folder scan, of the tab in view.
    Shortcut {
        sequence: "Escape"
        enabled: mainWin.currentController !== null && (mainWin.currentController.busy || mainWin.currentController.scanning)
        onActivated: mainWin.currentController.busy ? mainWin.currentController.cancel()
                                                    : mainWin.currentController.cancelScan()
    }
    Shortcut { sequence: "Ctrl+,"; onActivated: mainWin.openPreferences() }
    Shortcut { sequence: "F1"; onActivated: aboutDialog.open() }
    Shortcut { sequence: "Ctrl+1"; onActivated: mainWin.currentTab = 0 }
    Shortcut { sequence: "Ctrl+2"; onActivated: mainWin.currentTab = 1 }
    Shortcut { sequence: "Ctrl+3"; onActivated: mainWin.currentTab = 2 }

    // ── Layout ─────────────────────────────────────────────────────────────

    RowLayout {
        anchors.fill: parent
        spacing: 0

        // The tabs down the left; a tab whose run is going turns its arrow while another is in view.
        NavPane {
            id: navPane
            Layout.fillHeight: true
            Layout.preferredWidth: implicitWidth
            current: mainWin.currentTab
            items: mainWin.tasks.map(task => ({ text: task.label, icon: task.icon }))
            busyItems: mainWin.tasks.map(task => task.controller ? task.controller.busy : false)
            onSelected: index => mainWin.currentTab = index

            NavPaneItem {
                Layout.fillWidth: true
                compact: navPane.compact
                text: "Preferences"
                iconName: "settings"
                toolTipText: "Preferences (Ctrl+,)"
                onClicked: mainWin.openPreferences()
            }
        }

        // The page area: a light layer with a rounded top-left corner over the window's Mica, as
        // Windows 11 sets a page apart from its navigation pane.
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true

            Rectangle {
                width: parent.width + radius
                height: parent.height + radius
                radius: Theme.radiusLarge
                color: Theme.layer
                border.width: 1
                border.color: Theme.border
            }

            ColumnLayout {
                anchors.fill: parent
                anchors.topMargin: 1
                anchors.leftMargin: 1
                spacing: 0

                StackLayout {
                    id: pages
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    currentIndex: mainWin.currentTab

                    LockPage {
                        controller: encryptController
                        onNotice: message => toast.show(message)
                    }
                    LockPage {
                        controller: decryptController
                        onNotice: message => toast.show(message)
                    }
                    VaultsPage {
                        id: vaultsPage
                        onNotice: message => toast.show(message)
                    }
                }
            }
        }
    }

    // Drops anywhere in the window; each file goes to the tab it belongs on. Drags without a
    // local file (a web link, text) are refused, so the overlay doesn't promise anything.
    DropArea {
        id: dropArea
        anchors.fill: parent
        onEntered: function(drag) {
            drag.accepted = drag.hasUrls && mainWin.fileUrls(drag.urls).length > 0
        }
        onDropped: function(drop) {
            var files = drop.hasUrls ? mainWin.fileUrls(drop.urls) : []
            if (files.length === 0) return
            mainWin.receive(files, "")
            drop.acceptProposedAction()
        }

        Rectangle {
            anchors.fill: parent
            anchors.margins: Theme.spaceSm
            radius: Theme.radiusLarge
            color: Theme.dropFill
            border.color: Theme.accent
            border.width: 2
            opacity: dropArea.containsDrag ? 1 : 0
            visible: opacity > 0
            Behavior on opacity { NumberAnimation { duration: Theme.motionFast; easing.type: Theme.easeOut } }

            Text {
                textFormat: Text.PlainText
                anchors.centerIn: parent
                width: parent.width - 2 * Theme.spaceXl
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.WordWrap
                text: "Drop to add"
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontSubtitle
                font.weight: Font.DemiBold
                color: Theme.accent
            }
        }
    }

    Toast {
        id: toast
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        anchors.bottomMargin: mainWin.currentPage.runBarHeight + Theme.spaceLg
        z: 50
    }

    // A run finished while the window wasn't in front (or took long enough to look away): a card
    // at the bottom-right of the screen the window is on. A click brings the window forward.
    NotificationCard {
        id: desktopNotice
        anchorWindow: mainWin
        timeoutMs: 20000
        clickable: true
        hideWhenAppActive: true
        onClicked: {
            if (mainWin.visibility === Window.Minimized) mainWin.showNormal()
            else mainWin.show()
            mainWin.raise()
            mainWin.requestActivate()
        }
    }
    Connections {
        target: appController.notifications
        function onPosted(heading, message) { desktopNotice.show(heading, message, "", "") }
    }

    // ── Vault warnings ─────────────────────────────────────────────────────

    // Before a vault's auto-lock: a card above other windows with one more period and Lock now.
    NotificationCard {
        id: vaultCard
        property string vaultId: ""
        iconName: "shield"
        anchorWindow: mainWin
        onPrimaryClicked: vaultsController.extend(vaultCard.vaultId)
        onSecondaryClicked: vaultsController.lockNow(vaultCard.vaultId)
    }
    Connections {
        target: vaultsController
        function onLockWarning(vaultId, name, drive, seconds, extendText) {
            vaultCard.vaultId = vaultId
            var when = seconds >= 90 ? Math.round(seconds / 60) + " minutes" : "a minute"
            vaultCard.show(name + (drive ? " (" + drive + ")" : "") + " locks in " + when,
                           "It hasn't been used for a while.",
                           extendText, "Lock now")
        }
        function onChanged() { if (vaultCard.showing && !vaultsController.isOpen(vaultCard.vaultId)) vaultCard.dismiss() }
    }

    AppDialog {
        id: vaultsCloseDialog
        title: "Lock the open vaults and close?"
        width: Math.min(440, mainWin.width - 48)
        standardButtons: Dialog.Yes | Dialog.No
        defaultButton: Dialog.No
        onAccepted: {
            mainWin._vaultsCloseConfirmed = true
            mainWin.close()
        }
        Text {
            textFormat: Text.PlainText
            width: parent.width
            text: "Files still open from a vault lose unsaved changes."
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontBody
            color: Theme.text
            wrapMode: Text.WordWrap
        }
    }

    // ── Close during a run ─────────────────────────────────────────────────

    AppDialog {
        id: closeDialog
        title: "Stop and close?"
        width: Math.min(440, mainWin.width - 48)
        standardButtons: Dialog.Yes | Dialog.No
        defaultButton: Dialog.No
        Component.onCompleted: {
            closeDialog.standardButton(Dialog.Yes).text = "Stop and close"
            closeDialog.standardButton(Dialog.No).text = "Keep working"
        }
        onAccepted: {
            mainWin._closeWhenIdle = true
            encryptController.cancel()
            decryptController.cancel()
        }

        Text {
            textFormat: Text.PlainText
            width: parent.width
            text: "Files in progress are left unchanged."
            wrapMode: Text.WordWrap
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontBody
            color: Theme.text
        }
    }

    // ── About ──────────────────────────────────────────────────────────────

    AppDialog {
        id: aboutDialog
        title: "About " + appController.appName
        width: Math.min(480, mainWin.width - 48)
        // A short window scrolls the dialog's text instead of cutting it off; the scroll bar sits in
        // the dialog's right margin.
        height: Math.min(implicitHeight, (parent ? parent.height : mainWin.height) - 2 * Theme.spaceSm)
        standardButtons: Dialog.Close
        defaultButton: Dialog.Close

        Flickable {
            id: aboutScroll
            anchors.fill: parent
            anchors.rightMargin: -Theme.scrollLane
            implicitHeight: aboutColumn.implicitHeight
            contentHeight: aboutColumn.implicitHeight
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: AppScrollBar {}

            FocusScroll { flickable: aboutScroll }

            ColumnLayout {
                id: aboutColumn
                width: aboutScroll.width - Theme.scrollLane
                spacing: Theme.spaceMd

                RowLayout {
                    spacing: Theme.spaceLg
                    Image {
                        source: "../assets/icons/Square44x44Logo.targetsize-48.png"
                        Layout.preferredWidth: 48
                        Layout.preferredHeight: 48
                        fillMode: Image.PreserveAspectFit
                        Accessible.ignored: true
                    }
                    ColumnLayout {
                        spacing: 2
                        Text {
                            textFormat: Text.PlainText
                            text: appController.appName + " " + appController.appVersion
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.fontSubtitle
                            font.weight: Font.DemiBold
                            color: Theme.text
                        }
                        Text {
                            textFormat: Text.PlainText
                            text: "By " + appController.appAuthor
                            font.family: Theme.fontFamilySmall
                            font.pixelSize: Theme.fontCaption
                            color: Theme.textMuted
                        }
                    }
                }
                Text {
                    textFormat: Text.PlainText
                    Layout.fillWidth: true
                    text: appController.appDescription + ". Everything runs on this computer; your files and password never leave it."
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontBody
                    color: Theme.text
                    wrapMode: Text.WordWrap
                }
                // Every shortcut, in a two-column table: keys, then what they do.
                GridLayout {
                    Layout.fillWidth: true
                    columns: 2
                    columnSpacing: Theme.spaceLg
                    rowSpacing: 2
                    Accessible.role: Accessible.Table
                    Accessible.name: "Keyboard shortcuts"

                    Repeater {
                        // [text, kind]: a key, what it does, or a heading across both columns.
                        model: [
                            ["Ctrl+O", "key"], ["Add files", "action"],
                            ["Ctrl+Shift+O", "key"], ["Add a folder", "action"],
                            ["Ctrl+Enter or F5", "key"], ["Encrypt or decrypt", "action"],
                            ["Esc", "key"], ["Stop the run or the folder scan", "action"],
                            ["Ctrl+1, Ctrl+2, Ctrl+3", "key"], ["Encrypt, Decrypt, and Vaults tabs", "action"],
                            ["Ctrl+,", "key"], ["Preferences", "action"],
                            ["F1", "key"], ["About", "action"],
                            ["In the file list", "heading"],
                            ["Up, Down, Shift", "key"], ["Move and select", "action"],
                            ["Space", "key"], ["Select or clear a file", "action"],
                            ["Enter", "key"], ["Open a finished file", "action"],
                            ["Ctrl+A, Ctrl+C", "key"], ["Select all, copy the names", "action"],
                            ["Delete", "key"], ["Remove from the list", "action"],
                            ["Shift+F10 or Menu", "key"], ["More actions", "action"],
                            ["In a vault", "heading"],
                            ["Enter, Backspace", "key"], ["Open, up one folder", "action"],
                            ["Ctrl+Space, Ctrl+A", "key"], ["Select one, select all", "action"],
                            ["F2, Delete", "key"], ["Rename, delete", "action"],
                            ["Ctrl+F", "key"], ["Search", "action"]
                        ]
                        delegate: Text {
                            required property var modelData
                            textFormat: Text.PlainText
                            Layout.columnSpan: modelData[1] === "heading" ? 2 : 1
                            Layout.topMargin: modelData[1] === "heading" ? Theme.spaceXs : 0
                            Layout.fillWidth: modelData[1] === "action"
                            text: modelData[0]
                            font.family: Theme.fontFamilySmall
                            font.pixelSize: Theme.fontCaption
                            font.weight: modelData[1] === "action" ? Font.Normal : Font.DemiBold
                            color: modelData[1] === "action" ? Theme.textMuted : Theme.text
                            wrapMode: Text.WordWrap
                        }
                    }
                }
                RowLayout {
                    spacing: Theme.spaceSm
                    AppButton {
                        text: "Check for updates"
                        iconName: "sync"
                        enabled: updateController.status !== "checking" && updateController.status !== "downloading"
                        onClicked: updateController.checkNow()
                    }
                    AppButton {
                        kind: "ghost"
                        text: "Download page"
                        iconName: "openExternal"
                        onClicked: updateController.openDownloadPage()
                    }
                }
                Flow {
                    Layout.fillWidth: true
                    spacing: Theme.spaceXs
                    AppButton {
                        kind: "ghost"
                        compact: true
                        text: "Privacy policy"
                        iconName: "openExternal"
                        onClicked: Qt.openUrlExternally(appController.privacyUrl)
                    }
                    AppButton {
                        kind: "ghost"
                        compact: true
                        text: "Licences"
                        iconName: "openExternal"
                        onClicked: Qt.openUrlExternally(appController.licensesUrl)
                    }
                    AppButton {
                        kind: "ghost"
                        compact: true
                        text: "Report a problem"
                        iconName: "openExternal"
                        onClicked: Qt.openUrlExternally(appController.issuesUrl)
                    }
                }
                Text {
                    textFormat: Text.PlainText
                    Layout.fillWidth: true
                    visible: text !== ""
                    text: updateController.message
                    font.family: Theme.fontFamilySmall
                    font.pixelSize: Theme.fontCaption
                    color: updateController.status === "error" ? Theme.danger : Theme.textMuted
                    wrapMode: Text.WordWrap
                    Accessible.role: Accessible.StaticText
                    Accessible.name: text
                }
            }
        }
    }
}
