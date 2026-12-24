import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// The foot of an AppDialog whose buttons aren't its standard buttons (one that waits for a choice,
// a text button at the start): the buttons in a row on AppDialog's band of the window's background,
// as Windows 11's ContentDialog lays them out. Set it as the dialog's `footer`.
Control {
    id: foot

    default property alias buttons: row.data

    leftPadding: Theme.spaceXl
    rightPadding: Theme.spaceXl
    topPadding: Theme.spaceXl
    bottomPadding: Theme.spaceXl

    background: Rectangle {
        color: Theme.background
        bottomLeftRadius: Theme.radiusLarge
        bottomRightRadius: Theme.radiusLarge
        Rectangle { width: parent.width; height: 1; color: Theme.border }
    }

    contentItem: RowLayout {
        id: row
        spacing: Theme.spaceSm
    }
}
