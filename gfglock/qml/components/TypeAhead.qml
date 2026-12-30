import QtQuick
import QtQuick.Templates as T

// Finds an entry of a combo box by the letters typed, as Windows' own lists do: "spa" goes to Spanish.
// Qt looks at the last letter only, so the same keys end on whatever begins with "a". Typing one
// letter again goes on to the next entry that begins with it. The same file is kept in every app.
QtObject {
    id: search

    required property T.ComboBox box
    property string _typed: ""
    readonly property Timer _pause: Timer {
        interval: 1000
        onTriggered: search._typed = ""
    }

    // Uses a key press; false when it isn't part of a search, and the box should have it.
    function take(event) {
        var key = event.text.toLocaleLowerCase()
        if (key.length !== 1 || key < " " || key === "\x7f"
                || event.modifiers & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier))
            return false
        if (key === " " && search._typed.length === 0) return false // opens the list, or picks from it
        search._typed += key
        search._pause.restart()
        var again = search._typed === key.repeat(search._typed.length)
        var wanted = again ? key : search._typed
        var shown = search.box.popup.visible ? search.box.highlightedIndex : search.box.currentIndex
        var from = again ? shown + 1 : Math.max(shown, 0)
        for (let step = 0; step < search.box.count; ++step) {
            const index = (from + step) % search.box.count
            if (search.box.textAt(index).toLocaleLowerCase().startsWith(wanted)) {
                search._show(index)
                break
            }
        }
        return true
    }

    function _show(index) {
        if (!search.box.popup.visible) {
            if (index === search.box.currentIndex) return
            search.box.currentIndex = index
            search.box.activated(index)
            return
        }
        // The highlighted row can only be moved one step at a time.
        for (let left = search.box.count; left > 0 && search.box.highlightedIndex !== index; --left) {
            if (search.box.highlightedIndex < index) search.box.incrementCurrentIndex()
            else search.box.decrementCurrentIndex()
        }
    }
}
