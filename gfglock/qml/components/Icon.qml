import QtQuick

// A glyph from the Windows icon font. Decorative by default: screen readers skip it, since the
// control or text next to it carries the accessible name. A selectable icon (a page tab, a
// Preferences section, a chosen segment, a toggle) whose name is in Theme.fluentIcons comes from the
// bundled Fluent System Icons instead: outlined, and filled while `selected`. On Linux, which has no
// icon font of its own, every icon does.
Text {
    id: icon
    textFormat: Text.PlainText

    property string name: ""
    property int size: Theme.iconLg
    property bool selectable: false
    property bool selected: false

    readonly property var _pair: icon.selectable || !Theme.segoeIcons ? (Theme.fluentIcons[icon.name] ?? null) : null
    readonly property bool _fluent: icon._pair !== null && Theme.fluentReady
    // Fluent's glyphs are drawn larger to match Segoe's (Theme.fluentScale); the item keeps its size,
    // so nothing beside it moves.
    readonly property real glyphScale: icon._fluent ? Theme.fluentScale : 1

    text: icon._fluent ? icon._pair[icon.selected ? 1 : 0] : (Theme.icons[icon.name] ?? "")
    font.family: !icon._fluent ? Theme.iconFont : icon.selected ? Theme.fluentFilled : Theme.fluentRegular
    font.pixelSize: icon.size
    color: Theme.text
    horizontalAlignment: Text.AlignHCenter
    verticalAlignment: Text.AlignVCenter
    // Distance-field text keeps a scaled glyph sharp.
    renderType: icon._fluent ? Text.QtRendering : Text.NativeRendering
    scale: icon.glyphScale
    Accessible.ignored: true
}
