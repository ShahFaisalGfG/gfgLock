import QtQuick
import QtQuick.Controls

// A grid of cards that share the width evenly, as many in a row as fit: files (VaultFileCard), unless
// `cardWidth` and `cellHeight` say otherwise.
GridView {
    id: grid

    property int cardWidth: Theme.cardWidth
    readonly property int _columns: Math.max(1, Math.floor((grid.width - Theme.scrollLane) / grid.cardWidth))

    cellWidth: Math.floor((grid.width - Theme.scrollLane) / grid._columns)
    // The picture, two lines of name, the facts, and the gaps between them.
    cellHeight: Math.round((grid.cellWidth - 3 * Theme.spaceSm) * 9 / 16) + 2 * Math.ceil(Theme.fontBody * 1.4)
        + Theme.controlCompact + 3 * Theme.spaceSm + 3 * Theme.spaceXs
    clip: true
    reuseItems: true
    cacheBuffer: 600
    boundsBehavior: Flickable.StopAtBounds
    keyNavigationEnabled: true
    activeFocusOnTab: true
    ScrollBar.vertical: AppScrollBar {}
    Accessible.role: Accessible.List
}
