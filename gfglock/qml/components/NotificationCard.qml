// qmllint disable unqualified
import QtQuick
import QtQuick.Layouts
import QtQuick.Window

// The app's desktop notification: a card at the bottom-right of the work area (the screen without
// its taskbar) of the screen the app's window is on, above other windows, that never takes the
// keyboard from what the user is doing. Windows' tray messages can't hold buttons or follow the
// app's theme, so every gfgRoyal app shows its notifications with this card. On Linux the desktop
// shows them instead (system/notices_linux.py), with the same buttons: Wayland doesn't let a program
// place its windows. The card is then only for a desktop without notifications.
// show() fills it in; it slides in, and hides itself after `timeoutMs` (held while the pointer is
// over it), when a button or its close button is pressed, or, with `hideWhenAppActive`, once the
// user is back in the app. The same file is kept in every gfgRoyal app.
Window {
    id: card

    property string heading: ""
    property string message: ""
    property string primaryText: ""
    property string secondaryText: ""
    property string iconName: "info"
    property int timeoutMs: 110000
    // A click on the card itself (not one of its buttons) emits clicked() and hides it.
    property bool clickable: false
    // Hide once one of the app's windows is active again: the user has seen what it was about.
    property bool hideWhenAppActive: false
    // The window whose screen the card appears on; without one, the primary screen.
    property var anchorWindow: null
    // The desktop's notifications (null on Windows), and what this card's are called there.
    readonly property var _desktop: appController.desktopNotices || null
    readonly property string _key: String(card)
    // Until it was dismissed or its time was up, wherever it shows.
    readonly property bool showing: card.visible || hideTimer.running

    signal primaryClicked()
    signal secondaryClicked()
    signal clicked()

    function show(headingText, messageText, primary, secondary) {
        card.heading = headingText
        card.message = messageText
        card.primaryText = primary || ""
        card.secondaryText = secondary || ""
        // Also for the desktop's: KDE keeps one that expired in its history, and doesn't tell.
        hideTimer.restart()
        if (!card._desktop || !card._desktop.show(card._key, card.heading, card.message, card.primaryText,
                                                  card.secondaryText, card.clickable, card.timeoutMs))
            card._showCard()
    }

    function _showCard() {
        body.opacity = 0
        body.anchors.topMargin = Theme.spaceLg
        card.visible = true
        card.place()
        slideIn.restart()
        announcer.Accessible.announce(card.heading + ". " + card.message)
    }

    function dismiss() {
        hideTimer.stop()
        card.visible = false
        if (card._desktop) card._desktop.dismiss(card._key)
    }

    // Bottom-right of the work area of the anchor window's screen, a margin in from each edge. Runs
    // again whenever the card's size changes, since wrapped text settles after show().
    function place() {
        var w = card.anchorWindow
        var area = appController.availableGeometry(w ? Math.round(w.x + w.width / 2) : 0,
                                                   w ? Math.round(w.y + w.height / 2) : 0)
        var margin = Theme.spaceLg
        var bottom = margin
        // With the taskbar set to hide itself, the work area is the whole screen: stay clear of
        // where the taskbar slides in (Windows 11 keeps it at the bottom).
        var screens = Application.screens
        for (var i = 0; i < screens.length; i++) {
            var s = screens[i]
            if (s.virtualX === area.x && s.virtualY === area.y && s.width === area.width && s.height === area.height) {
                bottom += card._hiddenTaskbar
                break
            }
        }
        card.x = area.x + Math.max(0, area.width - card.width - margin)
        card.y = area.y + Math.max(0, area.height - card.height - bottom)
    }

    // Not owned by the app's window: an owned window hides while its owner is minimized.
    transientParent: null
    flags: Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus
    color: "transparent"
    width: 380 + 2 * card._shadow
    height: body.implicitHeight + 2 * card._shadow
    visible: false
    title: card.heading

    // Room around the card for its soft edge.
    readonly property int _shadow: 3
    // The height of Windows 11's taskbar, kept free when the taskbar hides itself.
    readonly property int _hiddenTaskbar: 48

    onHeightChanged: if (card.visible) card.place()
    onWidthChanged: if (card.visible) card.place()

    Connections {
        target: Application
        function onStateChanged() {
            if (card.hideWhenAppActive && Application.state === Qt.ApplicationActive)
                card.dismiss()
        }
    }

    Connections {
        target: card._desktop
        function onPressed(key, button) {
            if (key !== card._key) return
            card.dismiss()
            if (button === "primary") card.primaryClicked()
            else if (button === "secondary") card.secondaryClicked()
            else card.clicked()
        }
        function onRefused(key) { if (key === card._key) card._showCard() }
    }

    Timer {
        id: hideTimer
        interval: card.timeoutMs
        onTriggered: card.dismiss()
    }

    ParallelAnimation {
        id: slideIn
        NumberAnimation { target: body; property: "opacity"; to: 1; duration: Theme.motionMedium; easing.type: Theme.easeOut }
        NumberAnimation { target: body.anchors; property: "topMargin"; to: card._shadow; duration: Theme.motionMedium; easing.type: Theme.easeOut }
    }

    // A soft edge under the card, so it lifts off whatever it covers (as the app's tooltips do).
    Rectangle {
        anchors.fill: body
        anchors.topMargin: 1
        anchors.bottomMargin: -2
        anchors.leftMargin: -1
        anchors.rightMargin: -1
        radius: Theme.radiusLarge + 1
        color: Theme.toolTipShadow
        opacity: body.opacity
    }

    Rectangle {
        id: body
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.leftMargin: card._shadow
        anchors.rightMargin: card._shadow
        anchors.topMargin: card._shadow
        implicitHeight: content.implicitHeight + 2 * Theme.spaceMd
        radius: Theme.radiusLarge
        color: Theme.surface
        border.width: 1
        border.color: Theme.borderStrong
        Accessible.role: Accessible.AlertMessage
        Accessible.name: card.heading
        Accessible.description: card.message

        HoverHandler {
            onHoveredChanged: if (hovered) hideTimer.stop(); else if (card.visible) hideTimer.restart()
        }

        MouseArea {
            anchors.fill: parent
            enabled: card.clickable
            cursorShape: card.clickable ? Qt.PointingHandCursor : Qt.ArrowCursor
            onClicked: { card.dismiss(); card.clicked() }
        }

        ColumnLayout {
            id: content
            anchors.fill: parent
            anchors.margins: Theme.spaceMd
            spacing: Theme.spaceSm

            RowLayout {
                spacing: Theme.spaceSm
                Icon {
                    name: card.iconName
                    selectable: true
                    selected: true
                    size: Theme.iconMd
                    color: Theme.accent
                }
                Text {
                    id: announcer
                    textFormat: Text.PlainText
                    Layout.fillWidth: true
                    text: card.heading
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontBody
                    font.weight: Font.DemiBold
                    color: Theme.text
                    elide: Text.ElideRight
                }
                AppButton {
                    kind: "ghost"
                    compact: true
                    iconName: "close"
                    toolTipText: "Hide this notice"
                    onClicked: card.dismiss()
                }
            }
            Text {
                textFormat: Text.PlainText
                Layout.fillWidth: true
                text: card.message
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontBody
                color: Theme.textMuted
                wrapMode: Text.WordWrap
                maximumLineCount: 6
                elide: Text.ElideRight
            }
            RowLayout {
                Layout.fillWidth: true
                visible: card.primaryText.length > 0 || card.secondaryText.length > 0
                spacing: Theme.spaceSm
                Item { Layout.fillWidth: true }
                AppButton {
                    visible: card.secondaryText.length > 0
                    text: card.secondaryText
                    onClicked: { card.dismiss(); card.secondaryClicked() }
                }
                AppButton {
                    kind: "primary"
                    visible: card.primaryText.length > 0
                    text: card.primaryText
                    onClicked: { card.dismiss(); card.primaryClicked() }
                }
            }
        }
    }
}
