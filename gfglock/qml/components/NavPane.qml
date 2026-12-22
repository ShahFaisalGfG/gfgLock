pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts

// A window's navigation pane, as Windows 11's NavigationView: the pages down the left with an icon
// and a label, an accent mark that slides to the chosen page, and a button at the top that folds the
// pane to its icons (it folds on its own in a narrow window). `items` holds {text, icon}; `selected`
// fires for a click. `busyItems` marks, by index, the pages whose work is still running: a busy
// page's icon becomes a turning sync arrow, and screen readers hear "running" after its name.
// Items placed inside the pane (Smart Mode, Settings) go to its foot.
Item {
    id: pane

    property var items: []
    property int current: 0
    property var busyItems: []
    // Folded to icons: the user's choice, or forced in a window narrower than `foldBelow`.
    property bool folded: false
    property int foldBelow: 960
    readonly property bool compact: pane.folded || (pane.Window.window !== null && pane.Window.window.width < pane.foldBelow)
    default property alias footer: foot.data

    signal selected(int index)

    readonly property Item _chosen: repeater.count > 0 && pane.current >= 0 ? repeater.itemAt(pane.current) : null
    // The mark moves only once the items are laid out, so it doesn't slide in from the top at start.
    property bool _ready: false

    implicitWidth: pane.compact ? 56 : 232
    Behavior on implicitWidth { NumberAnimation { duration: Theme.motionSlow; easing.type: Theme.easeOut } }
    Accessible.role: Accessible.PageTabList
    Component.onCompleted: Qt.callLater(() => pane._ready = true)

    ColumnLayout {
        anchors.fill: parent
        anchors.leftMargin: Theme.spaceXs + 4
        anchors.rightMargin: Theme.spaceXs + 4
        anchors.bottomMargin: Theme.spaceSm
        spacing: 2

        NavPaneItem {
            Layout.fillWidth: true
            compact: true
            iconName: "menu"
            text: pane.compact ? "Show the pane" : "Fold the pane"
            toolTipText: pane.compact ? "Show the page names" : "Show only the icons"
            Accessible.name: text
            onClicked: pane.folded = !pane.compact
        }

        Item {
            id: list
            Layout.fillWidth: true
            Layout.preferredHeight: column.implicitHeight
            Layout.topMargin: Theme.spaceXs

            // The chosen page's accent mark, sliding between items as Windows 11's does.
            Rectangle {
                x: 0
                width: 3
                height: 16
                radius: 1.5
                color: Theme.accentFill
                visible: pane._chosen !== null
                y: pane._chosen ? pane._chosen.y + (pane._chosen.height - height) / 2 : 0
                z: 1
                Behavior on y { enabled: pane._ready; NumberAnimation { duration: Theme.motionMedium; easing.type: Theme.easeOut } }
            }

            Column {
                id: column
                width: parent.width
                spacing: 2

                Repeater {
                    id: repeater
                    model: pane.items

                    delegate: NavPaneItem {
                        id: navItem
                        required property var modelData
                        required property int index
                        readonly property bool busy: pane.busyItems[navItem.index] === true

                        // The busy arrow, turning while the page's work runs.
                        readonly property Component _busyIcon: Component {
                            Icon {
                                id: busyArrow
                                name: "sync"
                                size: Theme.iconLg
                                color: Theme.text
                                // Distance-field text keeps the glyph sharp while it turns.
                                renderType: Text.QtRendering
                                RotationAnimator on rotation {
                                    from: 0
                                    to: 360
                                    duration: 1200
                                    loops: Animation.Infinite
                                    running: Theme.motion
                                    // Turning motion off mid-turn leaves the arrow upright, not tilted.
                                    onStopped: busyArrow.rotation = 0
                                }
                            }
                        }

                        width: column.width
                        compact: pane.compact
                        text: navItem.modelData.text
                        iconName: navItem.modelData.icon || ""
                        iconComponent: navItem.busy ? navItem._busyIcon : null
                        chosen: pane.current === navItem.index
                        Accessible.role: Accessible.PageTab
                        Accessible.name: navItem.modelData.text + (navItem.busy ? ", running" : "")
                        Accessible.checkable: true
                        Accessible.checked: navItem.chosen
                        onClicked: pane.selected(navItem.index)
                    }
                }
            }
        }

        Item { Layout.fillHeight: true }

        ColumnLayout {
            id: foot
            Layout.fillWidth: true
            spacing: 2
        }
    }
}
