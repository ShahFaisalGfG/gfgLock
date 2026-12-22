import QtQuick

// One button for the app's own updates in Preferences, taking each next step as the update notice
// does: Check for updates; once a check finds one, Update to its version (Open the download page for
// a copy that can't update itself); Cancel while it downloads; and Restart to install once it is
// ready, which waits while the app is busy. A disabled button shows no tooltip, so `waitText` holds
// `waitNote` (what it waits for) while it waits, for a caption beside it. The same file in every app.
AppButton {
    id: button

    property var controller: null
    property string waitNote: "Available once the current work finishes"
    readonly property string waitText: button._installable && !button.enabled ? button.waitNote : ""

    readonly property string _status: button.controller ? button.controller.status : "idle"
    readonly property string _version: button.controller ? button.controller.latestVersion : ""
    readonly property bool _canDownload: button.controller ? button.controller.canDownload : false
    // A download that stopped with an error keeps its version, and is tried again; a check that
    // failed has none, and checks again.
    readonly property bool _offered: (button._status === "available" || button._status === "error")
                                     && button._version.length > 0
    readonly property bool _installable: button._status === "ready" || button._status === "failed"

    kind: button._offered || button._installable ? "primary" : "secondary"
    text: button._status === "checking" ? "Checking..."
        : button._status === "downloading" ? "Cancel download"
        : button._installable ? (button._status === "failed" ? "Install now" : "Restart to install")
        : button._offered ? (!button._canDownload ? "Open the download page"
                             : button._status === "error" ? "Try again" : "Update to " + button._version)
        : "Check for updates"
    iconName: button._status === "downloading" ? "close"
        : button._offered && !button._canDownload ? "openExternal"
        : button._offered ? "download"
        : "sync"
    enabled: button.controller !== null && button._status !== "checking"
             && (!button._installable || button.controller.canRestart)
    toolTipText: button._installable ? "Close the app, install the update, and start the new version"
        : button._offered && button._canDownload
            ? "Download the update in the background; it installs when you " + button.controller.exitWord + " the app"
        : ""
    onClicked: {
        if (button._status === "downloading") button.controller.cancel()
        else if (button._installable) button.controller.restartNow()
        else if (button._offered) button.controller.download()
        else button.controller.checkNow()
    }
}
