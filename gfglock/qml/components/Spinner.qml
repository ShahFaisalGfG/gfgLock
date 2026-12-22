import QtQuick
import QtQuick.Shapes

// Something is working: a turning arc in the accent colour on a faint ring, sized like an icon.
// Qt's BusyIndicator pads its ring inside its size, which leaves a dot at icon sizes; this draws to
// its edges. The same file is kept in every gfgRoyal app.
Item {
    id: spinner

    property bool running: true
    property int size: 20
    property color color: Theme.accent
    readonly property real _line: Math.max(2, Math.round(spinner.size / 9))

    implicitWidth: spinner.size
    implicitHeight: spinner.size
    visible: spinner.running
    Accessible.role: Accessible.Animation
    Accessible.name: "Working"

    Shape {
        id: ring
        anchors.fill: parent
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            strokeColor: Qt.alpha(spinner.color, 0.18)
            strokeWidth: spinner._line
            fillColor: "transparent"
            PathAngleArc {
                centerX: spinner.width / 2
                centerY: spinner.height / 2
                radiusX: (spinner.width - spinner._line) / 2
                radiusY: (spinner.height - spinner._line) / 2
                startAngle: 0
                sweepAngle: 360
            }
        }
        ShapePath {
            strokeColor: spinner.color
            strokeWidth: spinner._line
            fillColor: "transparent"
            capStyle: ShapePath.RoundCap
            PathAngleArc {
                centerX: spinner.width / 2
                centerY: spinner.height / 2
                radiusX: (spinner.width - spinner._line) / 2
                radiusY: (spinner.height - spinner._line) / 2
                startAngle: -90
                sweepAngle: 100
            }
        }
        RotationAnimator on rotation {
            from: 0
            to: 360
            duration: 900
            loops: Animation.Infinite
            running: spinner.running && spinner.visible
        }
    }
}
