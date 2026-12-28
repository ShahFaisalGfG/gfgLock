pragma ComponentBehavior: Bound
import QtQuick

// One choice of two or three in one outlined control (Video | Audio; This video | Whole playlist).
// The chosen one sits on a tinted highlight that slides to a new choice. Screen readers hear radio
// buttons; Left and Right move between them, as in a radio group. `options` holds {label, code,
// icon}, and `name` for one without a label; `activated` fires for a new choice only.
Item {
    id: choice

    property var options: []
    property string value: ""
    property string accessibleName: ""
    // Shorter buttons, for a row of other compact controls.
    property bool compact: false

    signal activated(string code)

    function _choose(index) {
        var count = choice.options.length
        if (count === 0) return
        var wrapped = (index + count) % count
        var button = repeater.itemAt(wrapped) as AppButton
        if (button) button.forceActiveFocus(Qt.TabFocusReason)
        if (choice.options[wrapped].code !== choice.value) choice.activated(choice.options[wrapped].code)
    }

    readonly property int _index: choice.options.findIndex(option => option.code === choice.value)
    readonly property Item _chosen: repeater.count > 0 && choice._index >= 0 ? repeater.itemAt(choice._index) : null
    // The highlight moves only once the buttons are laid out, so it doesn't slide in at start.
    property bool _ready: false

    implicitWidth: row.implicitWidth
    implicitHeight: row.implicitHeight
    Accessible.role: Accessible.Grouping
    Accessible.name: choice.accessibleName
    Component.onCompleted: Qt.callLater(() => choice._ready = true)

    // One outline around every choice, so joined buttons never double their edges.
    Rectangle {
        anchors.fill: parent
        radius: Theme.radius
        color: Theme.surface
        border.width: 1
        border.color: Theme.border
    }
    // The chosen one's highlight, inset from the outline.
    Rectangle {
        readonly property int inset: 3
        x: choice._chosen ? choice._chosen.x + inset : 0
        y: inset
        width: choice._chosen ? choice._chosen.width - 2 * inset : 0
        height: choice.height - 2 * inset
        visible: choice._chosen !== null
        radius: Theme.radius - 2
        color: Theme.accentSoft
        Behavior on x { enabled: choice._ready; NumberAnimation { duration: Theme.motionMedium; easing.type: Theme.easeOut } }
        Behavior on width { enabled: choice._ready; NumberAnimation { duration: Theme.motionMedium; easing.type: Theme.easeOut } }
    }

    Row {
        id: row
        spacing: 0

        Repeater {
            id: repeater
            model: choice.options

            delegate: AppButton {
                id: segment
                required property var modelData
                required property int index

                kind: "ghost"
                compact: choice.compact
                text: segment.modelData.label
                iconName: segment.modelData.icon || ""
                toolTipText: segment.modelData.name || ""
                checked: choice.value === segment.modelData.code
                selectable: true
                // The sliding highlight shows the choice; the button itself only takes the hover.
                checkedTint: "transparent"
                sinks: false
                // Only the chosen button is a Tab stop, as in a radio group.
                activeFocusOnTab: segment.checked || choice.options.every(option => option.code !== choice.value) && segment.index === 0
                Accessible.role: Accessible.RadioButton
                Accessible.checkable: true
                Accessible.checked: segment.checked
                Keys.onLeftPressed: choice._choose(segment.index - 1)
                Keys.onRightPressed: choice._choose(segment.index + 1)
                onClicked: if (!segment.checked) choice.activated(segment.modelData.code)
            }
        }
    }
}
