import QtQuick
import QtQuick.Effects

// A picture with rounded corners (thumbnails, covers), masked on the GPU so its corners follow the
// frame around it instead of poking out square. Where Qt draws without a GPU (its software
// renderer), the mask can't run, so the picture shows as it is, square-cornered. `image` reaches the
// Image itself (its status and natural size).
Item {
    id: frame

    property alias source: picture.source
    property alias fillMode: picture.fillMode
    property alias sourceSize: picture.sourceSize
    property real radius: Theme.radius
    readonly property alias image: picture
    readonly property bool _masked: frame.GraphicsInfo.api !== GraphicsInfo.Software

    Image {
        id: picture
        anchors.fill: parent
        visible: !frame._masked
        asynchronous: true
        smooth: true
        Accessible.ignored: true
    }
    Rectangle {
        id: mask
        anchors.fill: parent
        radius: frame.radius
        antialiasing: true
        visible: false
        layer.enabled: true
    }
    MultiEffect {
        anchors.fill: parent
        source: picture
        visible: frame._masked && picture.status === Image.Ready
        maskEnabled: true
        maskSource: mask
        // A soft step at the mask's edge keeps the rounded corners smooth.
        maskThresholdMin: 0.5
        maskSpreadAtMin: 1.0
        // Fades in once loaded, so a list of thumbnails doesn't pop as it fills.
        opacity: visible ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: Theme.motionMedium } }
    }
}
