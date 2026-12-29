// qmllint disable unqualified
pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts
import "ListMenu.js" as ListMenu

// The open vault's files (vaultFiles): folders as a list or a grid, one kind of media, a search, and
// actions on one or several. Enter opens, Backspace goes up, F2 renames, Delete deletes, Ctrl+A selects
// everything, Ctrl+Space the current item, Esc lets go, and Ctrl+F goes to the search box.
FocusScope {
    id: files

    readonly property bool _grid: prefsController.vaultGrid
    readonly property bool _filtered: vaultFiles.kind.length > 0 || vaultFiles.query.length > 0
    readonly property Item _view: files._grid ? cards : rows

    function _path(index) { return vaultFiles.model.get(index).path || "" }
    // What an action from a row is for: everything selected when the row is, else that row alone.
    function _targets(path) { return selection.count > 0 && selection.contains(path) ? selection.ids : [path] }
    function _open(index) {
        var path = files._path(index)
        if (path) vaultFiles.openItem(path)
    }
    function _toggle(index) { if (files._path(index)) selection.toggle(files._path(index), index) }
    function _range(index) {
        var anchor = selection.anchor < 0 ? index : selection.anchor
        var paths = []
        for (var i = Math.min(anchor, index); i <= Math.max(anchor, index); ++i) paths.push(files._path(i))
        selection.addRange(paths)
    }
    function _openMenu(index, at) {
        var row = vaultFiles.model.get(index)
        if (!row.path) return
        menu.path = row.path
        menu.name = row.name
        menu.folder = row.kind === "folder"
        menu.targets = files._targets(row.path)
        menu.openAt(at)
    }
    function _export(paths) {
        exportPicker.paths = paths
        exportPicker.open()
    }
    function _askDelete(paths) {
        deleteDialog.paths = paths
        deleteDialog.name = paths[0].split("/").pop()
        deleteDialog.open()
    }
    function _remember(sort, grid, showHidden) { prefsController.rememberVaultView(sort, grid, showHidden) }

    function _handleMenuKey(view, position) {
        var index = ListMenu.rowFor(view, position)
        if (index < 0) return
        view.currentIndex = index
        files._openMenu(index, view.currentItem)
    }
    function _handleKey(view, event) {
        var row = vaultFiles.model.get(view.currentIndex)
        if (event.matches(StandardKey.SelectAll)) selection.setAll(vaultFiles.paths())
        else if (event.matches(StandardKey.Find)) search.selectInput()
        else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) files._open(view.currentIndex)
        else if (event.key === Qt.Key_Backspace) vaultFiles.up()
        else if (event.key === Qt.Key_Space && (event.modifiers & Qt.ControlModifier)) files._toggle(view.currentIndex)
        else if (event.key === Qt.Key_Escape && selection.count > 0) selection.clear()
        else if (event.key === Qt.Key_F2 && row.path) nameDialog.openFor(row.path, row.name)
        else if (event.key === Qt.Key_Delete && (selection.count > 0 || row.path))
            files._askDelete(selection.count > 0 ? selection.ids : [row.path])
        else return
        event.accepted = true
    }

    ListSelection { id: selection; model: vaultFiles.model }
    Connections {
        target: vaultFiles
        // What left the list (another folder, a filter, a file deleted) leaves the selection too.
        function onChanged() {
            if (selection.count > 0) selection.keep(vaultFiles.paths())
            if (search.text.trim() !== vaultFiles.query && !searchTimer.running) search.text = vaultFiles.query
        }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: Theme.spaceSm

        // ── Where it is, and adding to it ────────────────────────────────
        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.spaceXs

            AppButton {
                kind: "ghost"
                iconName: "back"
                toolTipText: vaultFiles.trail.length > 1 ? "Up one folder (Backspace)" : "All vaults (Backspace)"
                onClicked: vaultFiles.up()
            }
            Repeater {
                model: vaultFiles.trail
                delegate: AppButton {
                    id: crumb
                    required property string modelData
                    required property int index
                    readonly property bool last: crumb.index === vaultFiles.trail.length - 1
                    Layout.fillWidth: true
                    Layout.maximumWidth: Math.ceil(crumb.implicitWidth)
                    Layout.minimumWidth: Theme.controlCompact
                    kind: "ghost"
                    compact: true
                    text: crumb.modelData
                    iconName: crumb.index === 0 ? "shield" : "chevronRight"
                    onClicked: vaultFiles.goTo(crumb.index)
                }
            }
            Item { Layout.fillWidth: true }
            Spinner {
                running: vaultFiles.workText.length > 0
                visible: running
                size: 18
            }
            Text {
                textFormat: Text.PlainText
                visible: text.length > 0
                text: vaultFiles.workText
                font.family: Theme.fontFamilySmall
                font.pixelSize: Theme.fontCaption
                color: Theme.textMuted
                Accessible.role: Accessible.StaticText
                Accessible.name: text
            }
            AppButton {
                kind: "ghost"
                iconName: "lock"
                toolTipText: "Lock the vault"
                onClicked: vaultsController.lock(vaultFiles.vaultId)
            }
            AppButton {
                kind: "ghost"
                iconName: "newFolder"
                toolTipText: "New folder"
                onClicked: nameDialog.openFor("", "")
            }
            AppButton {
                text: "Add folder"
                iconName: "folder"
                onClicked: addFolderPicker.open()
            }
            AppButton {
                kind: "primary"
                text: "Add files"
                iconName: "add"
                onClicked: addFilesPicker.open()
            }
        }

        // ── What shows and how, or, while items are selected, what to do with them ──
        Item {
            Layout.fillWidth: true
            implicitHeight: Math.max(filters.implicitHeight, selectionBar.implicitHeight)

            RowLayout {
                id: filters
                anchors.left: parent.left
                anchors.right: views.left
                anchors.rightMargin: Theme.spaceSm
                anchors.verticalCenter: parent.verticalCenter
                visible: selection.count === 0
                spacing: Theme.spaceSm

                SegmentedChoice {
                    compact: true
                    accessibleName: "Show"
                    options: [{ label: "All", code: "" }, { label: "Videos", code: "video" },
                              { label: "Music", code: "audio" }, { label: "Pictures", code: "image" }]
                    value: vaultFiles.kind
                    onActivated: function (code) { vaultFiles.setKind(code) }
                }
                StyledTextField {
                    id: search
                    Layout.fillWidth: true
                    Layout.minimumWidth: 90
                    pill: true
                    leadingIcon: "search"
                    placeholderText: "Search"
                    accessibleName: "Search this folder"
                    onTextChanged: searchTimer.restart()
                    Keys.onEscapePressed: {
                        search.text = ""
                        files._view.forceActiveFocus()
                    }
                    Keys.onDownPressed: files._view.forceActiveFocus()
                }
                StyledComboBox {
                    Layout.preferredWidth: 96
                    accessibleName: "Sort by"
                    toolTipText: "Sort by"
                    model: [{ label: "Name", code: "name" }, { label: "Date", code: "date" }, { label: "Size", code: "size" }]
                    value: prefsController.vaultSort
                    onActivated: files._remember(currentValue, files._grid, prefsController.vaultShowHidden)
                }
                AppButton {
                    kind: "ghost"
                    iconName: "view"
                    toolTipText: checked ? "Hide hidden files" : "Show hidden files"
                    checkable: true
                    checked: prefsController.vaultShowHidden
                    onClicked: files._remember(prefsController.vaultSort, files._grid, !prefsController.vaultShowHidden)
                }
            }
            SelectionBar {
                id: selectionBar
                anchors.left: parent.left
                anchors.right: views.left
                anchors.rightMargin: Theme.spaceSm
                anchors.verticalCenter: parent.verticalCenter
                visible: selection.count > 0
                count: selection.count
                total: vaultFiles.model.count
                onSelectAllRequested: selection.setAll(vaultFiles.paths())
                onClearRequested: selection.clear()

                AppButton {
                    kind: "ghost"
                    compact: true
                    text: "Export"
                    iconName: "save"
                    onClicked: files._export(selection.ids)
                }
                AppButton {
                    kind: "danger"
                    compact: true
                    text: "Delete"
                    iconName: "delete"
                    onClicked: files._askDelete(selection.ids)
                }
            }
            SegmentedChoice {
                id: views
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                compact: true
                accessibleName: "View"
                options: [{ label: "", code: "list", icon: "list", name: "List" }, { label: "", code: "grid", icon: "grid", name: "Grid" }]
                value: files._grid ? "grid" : "list"
                onActivated: function (code) { files._remember(prefsController.vaultSort, code === "grid", prefsController.vaultShowHidden) }
            }
        }
        Timer { id: searchTimer; interval: 200; onTriggered: vaultFiles.setQuery(search.text) }

        // ── The files ────────────────────────────────────────────────────
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            ListView {
                id: rows
                anchors.fill: parent
                visible: !files._grid
                focus: !files._grid
                // The one not shown makes no rows, and so asks for no pictures.
                model: rows.visible ? vaultFiles.model : null
                clip: true
                spacing: 2
                reuseItems: true
                cacheBuffer: 600
                boundsBehavior: Flickable.StopAtBounds
                keyNavigationEnabled: true
                activeFocusOnTab: true
                ScrollBar.vertical: AppScrollBar {}
                Accessible.role: Accessible.List
                Accessible.name: "Vault files"
                ContextMenu.onRequested: function (position) { files._handleMenuKey(rows, position) }
                Keys.onPressed: function (event) { files._handleKey(rows, event) }
                delegate: VaultFileItem {
                    id: fileRow
                    width: rows.width - Theme.scrollLane
                    large: vaultFiles.kind.length > 0
                    current: ListView.isCurrentItem
                    selected: selection.contains(fileRow.path)
                    selecting: selection.count > 0
                    onActivated: function (index) { files._open(index) }
                    onMenuRequested: function (index) { files._openMenu(index, null) }
                    onSelectToggled: function (index) { files._toggle(index) }
                    onRowClicked: function (index, modifiers) { selection.click(index, modifiers, files._toggle, files._range) }
                    onPictureWanted: function (path) { vaultFiles.wantPicture(path) }
                }
            }
            CardGrid {
                id: cards
                anchors.fill: parent
                visible: files._grid
                focus: files._grid
                model: cards.visible ? vaultFiles.model : null
                Accessible.name: "Vault files"
                ContextMenu.onRequested: function (position) { files._handleMenuKey(cards, position) }
                Keys.onPressed: function (event) { files._handleKey(cards, event) }
                delegate: VaultFileCard {
                    id: card
                    width: cards.cellWidth
                    height: cards.cellHeight
                    current: GridView.isCurrentItem
                    selected: selection.contains(card.path)
                    selecting: selection.count > 0
                    onActivated: function (index) { files._open(index) }
                    onMenuRequested: function (index) { files._openMenu(index, null) }
                    onSelectToggled: function (index) { files._toggle(index) }
                    onRowClicked: function (index, modifiers) { selection.click(index, modifiers, files._toggle, files._range) }
                    onPictureWanted: function (path) { vaultFiles.wantPicture(path) }
                }
            }
            EmptyState {
                anchors.centerIn: parent
                width: Math.min(parent.width, 520)
                visible: vaultFiles.model.count === 0
                iconName: files._filtered ? "search" : "folderOpen"
                title: files._filtered ? "No files match" : "This folder is empty"
                text: files._filtered ? "" : prefsController.vaultRemoveOriginals
                    ? "Added files move here from their folder." : "Added files are copied here."
            }
        }
    }

    AppMenu {
        id: menu
        property string path: ""
        property string name: ""
        property bool folder: false
        property var targets: []
        readonly property bool one: menu.targets.length === 1

        AppMenuItem { text: "Open"; visible: menu.one; onTriggered: vaultFiles.openItem(menu.path) }
        AppMenuItem {
            text: "Open with..."
            visible: appController.onWindows && menu.one && !menu.folder
            onTriggered: vaultFiles.openItemWith(menu.path)
        }
        AppMenuItem {
            text: menu.one ? "Export..." : "Export " + menu.targets.length + " items..."
            onTriggered: files._export(menu.targets)
        }
        AppMenuItem { text: "Rename..."; visible: menu.one; onTriggered: nameDialog.openFor(menu.path, menu.name) }
        AppMenuItem {
            text: "Select"
            visible: !selection.contains(menu.path)
            onTriggered: selection.toggle(menu.path, vaultFiles.model.rowOf(menu.path))
        }
        AppMenuSeparator {}
        AppMenuItem {
            text: menu.one ? "Delete..." : "Delete " + menu.targets.length + " items..."
            danger: true
            onTriggered: files._askDelete(menu.targets)
        }
    }

    // ── Pickers and dialogs ─────────────────────────────────────────────
    FileDialog {
        id: addFilesPicker
        currentFolder: appController.documentsFolder
        title: "Choose files to add to the vault"
        fileMode: FileDialog.OpenFiles
        onAccepted: vaultFiles.addFiles(selectedFiles)
    }
    FolderDialog {
        id: addFolderPicker
        currentFolder: appController.documentsFolder
        title: "Choose a folder to add to the vault"
        onAccepted: vaultFiles.addFiles([selectedFolder])
    }
    FolderDialog {
        id: exportPicker
        currentFolder: appController.documentsFolder
        property var paths: []
        title: "Export to"
        onAccepted: vaultFiles.exportItems(exportPicker.paths, selectedFolder.toString())
    }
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
            nameDialog.error = nameDialog.itemPath ? vaultFiles.renameItem(nameDialog.itemPath, text)
                                                   : vaultFiles.newFolder(text)
            if (nameDialog.error.length === 0) nameDialog.close()
        }
        title: nameDialog.itemPath ? "Rename" : "New folder"
        width: Math.min(files.width - 2 * Theme.spaceXl, 420)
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
    AppDialog {
        id: deleteDialog
        property var paths: []
        property string name: ""
        title: deleteDialog.paths.length === 1 ? "Delete " + deleteDialog.name + "?" : "Delete " + deleteDialog.paths.length + " items?"
        width: Math.min(files.width - 2 * Theme.spaceXl, 440)
        standardButtons: Dialog.Yes | Dialog.Cancel
        onAccepted: vaultFiles.deleteItems(deleteDialog.paths)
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
}
