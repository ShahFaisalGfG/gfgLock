import QtQuick

// The rows picked in a list, by id, for actions on several at once. toggle() picks or unpicks one
// and makes it the anchor; addRange() adds the rows from the anchor to another (Shift+click); click()
// does what a click on a row asks for.
// Bindings that call contains() update as the selection changes, since they read `ids`.
QtObject {
    id: selection

    property var ids: []
    // The row index last toggled; a Shift+click range starts here.
    property int anchor: -1
    readonly property int count: selection.ids.length
    // The list's model: once its rows move, their old indexes say nothing.
    property var model: null
    property int _clicked: -1  // the row a plain click was on, while nothing is picked
    onIdsChanged: selection._clicked = -1

    readonly property Connections _moves: Connections {
        target: selection.model
        function onRowsInserted() { selection._forget() }
        function onRowsRemoved() { selection._forget() }
        function onRowsMoved() { selection._forget() }
        function onModelReset() { selection._forget() }
    }

    function _forget() {
        selection.anchor = -1
        selection._clicked = -1
    }

    // A left click on a row, as in File Explorer: Ctrl picks it or lets go of it, along with the row
    // clicked just before when nothing is picked; Shift picks up to it; a plain one is where those start.
    function click(index, modifiers, toggleRow, selectRange) {
        if (modifiers & Qt.ControlModifier) {
            var before = selection._clicked
            if (before >= 0 && before !== index) toggleRow(before)
            toggleRow(index)
        } else if (modifiers & Qt.ShiftModifier) {
            selectRange(index)
            if (selection.anchor < 0) selection.anchor = index
        } else if (selection.count === 0) {
            selection.anchor = index
            selection._clicked = index
        }
    }

    function contains(id) {
        return selection.ids.indexOf(id) >= 0
    }

    function toggle(id, index) {
        var next = selection.ids.slice()
        var at = next.indexOf(id)
        if (at >= 0) next.splice(at, 1)
        else next.push(id)
        selection.ids = next
        selection.anchor = index
    }

    function addRange(rangeIds) {
        var next = selection.ids.slice()
        for (var i = 0; i < rangeIds.length; ++i)
            if (next.indexOf(rangeIds[i]) < 0) next.push(rangeIds[i])
        selection.ids = next
    }

    // Let go of several rows at once (a group's files).
    function drop(dropIds) {
        selection.ids = selection.ids.filter(id => dropIds.indexOf(id) < 0)
    }

    function setAll(allIds) {
        selection.ids = allIds.slice()
    }

    function clear() {
        selection.ids = []
        selection.anchor = -1
    }

    // Drop the picked rows the list no longer has (a download removed elsewhere, say).
    function keep(presentIds) {
        var next = selection.ids.filter(id => presentIds.indexOf(id) >= 0)
        if (next.length === selection.ids.length) return
        selection.ids = next
        selection.anchor = -1  // the rows have moved up
    }
}
