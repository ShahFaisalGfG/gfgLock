// qmllint disable unqualified
pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Window

// The title bar drawn into every window: its title, optional action buttons (`actions`), and the
// window controls. With Windows' own frame (`nativeFrame`, see ui/window_chrome.py) Windows moves,
// maximizes, and snaps the window, so this reports where its buttons are and shows Maximize's hover
// and press, which Windows owns for Snap Layouts. Without it (tests) it moves and maximizes the
// window itself.
Rectangle {
    id: titleBar

    required property Window window
    // A function returning the rect Maximize fills: the free area (no taskbar) of the screen
    // the window is on. AppWindow provides it.
    required property var maximizedArea
    property string title: ""
    property bool showMinimize: true
    property bool showMaximize: false
    property bool nativeFrame: false
    property bool mica: false
    property alias actions: actionRow.data
    readonly property bool maximized: titleBar.nativeFrame ? titleBar.window.visibility === Window.Maximized
                                                           : titleBar._maximized

    property bool _maximized: false
    property rect _savedGeometry: Qt.rect(0, 0, 0, 0)

    implicitHeight: 40
    color: titleBar.mica ? "transparent" : Theme.titleBar

    function toggleMaximize() {
        if (!titleBar.showMaximize) return
        if (titleBar.nativeFrame) {
            windowChrome.toggleMaximize(titleBar.window)
            return
        }
        var win = titleBar.window
        if (titleBar._maximized) {
            win.x = titleBar._savedGeometry.x
            win.y = titleBar._savedGeometry.y
            win.width = titleBar._savedGeometry.width
            win.height = titleBar._savedGeometry.height
            titleBar._maximized = false
        } else {
            var area = titleBar.maximizedArea()
            titleBar._savedGeometry = Qt.rect(win.x, win.y, win.width, win.height)
            win.x = area.x
            win.y = area.y
            win.width = area.width
            win.height = area.height
            titleBar._maximized = true
        }
    }

    // Where the caption is clicked rather than dragged, for Windows' hit-testing (window pixels).
    function _report() {
        if (!titleBar.nativeFrame) return
        var buttons = []
        for (const item of [actionRow, minimizeButton, closeButton]) {
            if (item.visible && item.width > 0) {
                var at = item.mapToItem(null, 0, 0)
                buttons.push(Qt.rect(at.x, at.y, item.width, item.height))
            }
        }
        var maximize = Qt.rect(0, 0, 0, 0)
        if (maximizeButton.visible) {
            var m = maximizeButton.mapToItem(null, 0, 0)
            maximize = Qt.rect(m.x, m.y, maximizeButton.width, maximizeButton.height)
        }
        windowChrome.setTitleBar(titleBar.window, titleBar.height, buttons, maximize)
    }
    onWidthChanged: Qt.callLater(titleBar._report)
    onHeightChanged: Qt.callLater(titleBar._report)
    Component.onCompleted: Qt.callLater(titleBar._report)

    Connections {
        target: titleBar.nativeFrame ? windowChrome : null
        function onMaximizeButton(window, hovered, pressed) {
            if (window !== titleBar.window) return
            maximizeButton.nativeHovered = hovered
            maximizeButton.nativePressed = pressed
        }
    }

    DragHandler {
        target: null
        enabled: !titleBar.nativeFrame && !titleBar._maximized
        grabPermissions: PointerHandler.CanTakeOverFromItems
        onActiveChanged: if (active) titleBar.window.startSystemMove()
    }

    TapHandler {
        enabled: !titleBar.nativeFrame
        onDoubleTapped: titleBar.toggleMaximize()
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: Theme.spaceMd
        spacing: Theme.spaceSm

        Image {
            Layout.preferredWidth: 18
            Layout.preferredHeight: 18
            source: "../../assets/icons/Square44x44Logo.targetsize-24.png"
            fillMode: Image.PreserveAspectFit
            smooth: true
            visible: status === Image.Ready
            Accessible.ignored: true
        }

        Text {
            textFormat: Text.PlainText
            Layout.fillWidth: true
            text: titleBar.title
            color: Theme.text
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontBody
            font.weight: Font.DemiBold
            elide: Text.ElideRight
            Accessible.role: Accessible.TitleBar
            Accessible.name: titleBar.title
        }

        RowLayout {
            id: actionRow
            spacing: 2
            Layout.rightMargin: Theme.spaceSm
            onWidthChanged: Qt.callLater(titleBar._report)
            onVisibleChanged: Qt.callLater(titleBar._report)
        }

        Row {
            Layout.fillHeight: true

            WindowButton {
                id: minimizeButton
                visible: titleBar.showMinimize
                iconName: "minimize"
                label: "Minimize"
                onClicked: titleBar.window.showMinimized()
            }
            WindowButton {
                id: maximizeButton
                visible: titleBar.showMaximize
                iconName: titleBar.maximized ? "restore" : "maximize"
                label: titleBar.maximized ? "Restore" : "Maximize"
                onClicked: titleBar.toggleMaximize()
            }
            WindowButton {
                id: closeButton
                iconName: "close"
                label: "Close"
                closeStyle: true
                onClicked: titleBar.window.close()
            }
        }
    }

    Rectangle {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: 1
        visible: !titleBar.mica
        color: Theme.border
    }

    component WindowButton: AbstractButton {
        id: button
        property string iconName: ""
        property string label: ""
        property bool closeStyle: false
        // Maximize's hover and press while Windows owns it (Snap Layouts); see the Connections above.
        property bool nativeHovered: false
        property bool nativePressed: false
        readonly property bool lit: button.hovered || button.nativeHovered
        readonly property bool held: button.down || button.nativePressed

        width: 46
        height: titleBar.height - 1
        hoverEnabled: true
        focusPolicy: Qt.NoFocus
        Accessible.role: Accessible.Button
        Accessible.name: button.label
        ToolTip.visible: button.hovered
        ToolTip.text: button.label
        ToolTip.delay: 800

        contentItem: MotionIcon {
            name: button.iconName
            size: Theme.iconXs
            color: button.closeStyle && (button.lit || button.held) ? Theme.closeHoverText : Theme.text
            hovered: button.lit
            down: button.held
            Behavior on color { ColorAnimation { duration: Theme.motionFast } }
        }
        // Windows' own buttons: the hover fill, and a deeper one while pressed (the close button's red
        // dims, the others darken).
        background: Rectangle {
            color: !button.lit && !button.held ? "transparent"
                : button.closeStyle ? Theme.closeHover : Theme.surfaceHover
            opacity: button.closeStyle && button.held ? 0.8 : 1
            Behavior on color { ColorAnimation { duration: Theme.motionFast; easing.type: Theme.easeOut } }
            Rectangle {
                anchors.fill: parent
                visible: !button.closeStyle
                color: button.held ? Theme.pressLayer : "transparent"
                Behavior on color { ColorAnimation { duration: Theme.motionFast } }
            }
        }
    }
}
