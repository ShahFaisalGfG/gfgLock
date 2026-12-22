"""The desktop notification card (qml/components/NotificationCard.qml): where it sits on screen.

The same file is kept in gfgLock, gfgRoyal Media Downloader, gfgShield, and CC-Gen-Ultimate.
"""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
from typing import cast

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
import shiboken6  # noqa: E402
from PySide6.QtCore import Q_ARG, QCoreApplication, QMetaObject, QObject, QPoint, QRect, Qt, QUrl, Slot  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtQml import QQmlComponent, QQmlEngine  # noqa: E402
from PySide6.QtQuick import QQuickWindow  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
MARGIN = 16  # Theme.spaceLg
HIDDEN_TASKBAR = 48  # kept free when the taskbar hides itself


def _qml_dir() -> pathlib.Path:
    found = [path.parent.parent for path in ROOT.glob("*/qml/components/NotificationCard.qml")
             if (path.parents[2] / "__init__.py").is_file()]
    assert len(found) == 1, found
    return found[0]


class FakeScreens(QObject):
    """appController for the card: the work area of the screen at a point, from a list of screens."""

    def __init__(self, screens: list[tuple[QRect, QRect]] | None = None) -> None:
        super().__init__()
        self.screens = screens  # (screen, work area) pairs; None: the real screens
        self.asked: list[tuple[int, int]] = []

    @Slot(int, int, result=QRect)
    def availableGeometry(self, x: int, y: int) -> QRect:
        self.asked.append((x, y))
        if self.screens is None:
            screen = QGuiApplication.screenAt(QPoint(x, y)) or QGuiApplication.primaryScreen()
            return screen.availableGeometry()
        for screen, work_area in self.screens:
            if screen.contains(QPoint(x, y)):
                return work_area
        return self.screens[0][1]


class Built:
    """A card made from the app's QML, with the engine and root item that keep it alive."""

    def __init__(self, engine: QQmlEngine, root: QObject) -> None:
        self.engine = engine
        self.root = root
        window = root.property("card")
        # QML hands the card back as a plain QWindow; it is a QQuickWindow, which can draw a frame.
        self.card = cast(QQuickWindow, shiboken6.wrapInstance(shiboken6.getCppPointer(window)[0], QQuickWindow))


def make_card(screens: FakeScreens, anchor: QRect | None = None):
    """A NotificationCard from the app's QML, anchored to a stand-in window when `anchor` is given."""
    engine = QQmlEngine()
    qml_dir = _qml_dir()
    engine.addImportPath(str(qml_dir))
    engine.rootContext().setContextProperty("appController", screens)
    anchor_qml = (f"Window {{ id: anchor; x: {anchor.x()}; y: {anchor.y()}; width: {anchor.width()}; "
                  f"height: {anchor.height()} }}" if anchor is not None else "")
    source = ('import QtQuick\nimport QtQuick.Window\nimport "components"\n'
              f"Item {{ property var card: card\n {anchor_qml}\n"
              f" NotificationCard {{ id: card; anchorWindow: {'anchor' if anchor is not None else 'null'} }} }}")
    component = QQmlComponent(engine)
    component.setData(source.encode("utf-8"), QUrl.fromLocalFile(str(qml_dir / "notification_card_test.qml")))
    root = component.create()
    assert root is not None, component.errorString()
    return Built(engine, root)


def settle() -> None:
    for _ in range(20):
        QCoreApplication.processEvents()


def show(card, message: str = "It hasn't been used for a while. Keep it open, or lock it now.") -> QRect:
    """Show the card with two buttons, as the vault warning does, and return where it went."""
    QMetaObject.invokeMethod(card, "show", Q_ARG("QVariant", "Personal (V:) locks in a minute"),
                             Q_ARG("QVariant", message), Q_ARG("QVariant", "Keep open 60 more minutes"),
                             Q_ARG("QVariant", "Lock now"))
    settle()
    card.grabWindow()  # draws a frame, which lays out the wrapped text; the card then places itself again
    settle()
    return QRect(card.x(), card.y(), card.width(), card.height())


def _windowless() -> bool:
    """True when the test run already made a QCoreApplication, in which no window can be made."""
    app = QCoreApplication.instance()
    return app is not None and not isinstance(app, QGuiApplication)


@pytest.fixture(autouse=True)
def qt_app(request):
    """A QApplication for the card; in a windowless run, test_in_its_own_process runs these instead."""
    if _windowless() and request.node.name != "test_in_its_own_process":
        pytest.skip("the run has no window system; test_in_its_own_process runs these tests")
    return QCoreApplication.instance() or QApplication([])


def test_in_its_own_process():
    """Runs this file's tests in a new process when this run's Qt application can't show windows."""
    if not _windowless():
        pytest.skip("the tests ran in this process")
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen"}
    run = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", __file__],
                         env=env, capture_output=True, text=True, timeout=300, cwd=str(ROOT))
    assert run.returncode == 0, run.stdout[-3000:] + run.stderr[-2000:]


def _at_bottom_right(rect: QRect, area: QRect, bottom: int = MARGIN) -> bool:
    return (rect.right() + 1 == area.right() + 1 - MARGIN and rect.bottom() + 1 == area.bottom() + 1 - bottom
            and area.contains(rect))


def test_bottom_right_of_the_work_area_above_the_taskbar():
    screens = FakeScreens([(QRect(0, 0, 1920, 1080), QRect(0, 0, 1920, 1040))])
    built = make_card(screens, QRect(400, 200, 900, 600))
    assert _at_bottom_right(show(built.card), QRect(0, 0, 1920, 1040))


def test_a_taskbar_on_the_left_or_at_the_top_is_left_alone():
    for work_area in (QRect(48, 0, 1872, 1080), QRect(0, 48, 1920, 1032)):
        screens = FakeScreens([(QRect(0, 0, 1920, 1080), work_area)])
        built = make_card(screens, QRect(400, 200, 900, 600))
        assert _at_bottom_right(show(built.card), work_area)


def test_a_taskbar_that_hides_itself_keeps_its_place_free():
    """The work area is then the whole screen, and the taskbar slides in over its bottom."""
    whole = QGuiApplication.primaryScreen().geometry()
    screens = FakeScreens([(whole, whole)])
    built = make_card(screens, QRect(whole.x() + 10, whole.y() + 10, 300, 200))
    assert _at_bottom_right(show(built.card), whole, MARGIN + HIDDEN_TASKBAR)


def test_it_shows_on_the_screen_the_window_is_on():
    """A second monitor to the left of the main one has negative coordinates."""
    left = (QRect(-2560, -200, 2560, 1440), QRect(-2560, -200, 2560, 1392))
    main = (QRect(0, 0, 1920, 1080), QRect(0, 0, 1920, 1040))
    screens = FakeScreens([main, left])
    built = make_card(screens, QRect(-1800, 100, 1000, 700))
    assert _at_bottom_right(show(built.card), left[1])
    assert screens.asked[-1] == (-1300, 450)


def test_without_a_window_it_uses_the_primary_screen():
    screens = FakeScreens([(QRect(0, 0, 1920, 1080), QRect(0, 0, 1920, 1040))])
    built = make_card(screens)
    assert _at_bottom_right(show(built.card), QRect(0, 0, 1920, 1040))


def test_longer_text_moves_it_up_instead_of_off_the_screen():
    screens = FakeScreens([(QRect(0, 0, 1920, 1080), QRect(0, 0, 1920, 1040))])
    built = make_card(screens, QRect(400, 200, 900, 600))
    short = show(built.card, "Short.")
    # Separate lines, since the offscreen platform may have no fonts to wrap text with.
    wrapped = show(built.card, "\n".join(["Saved 3 files.", "Skipped 1 file.",
                                          "One file failed: the drive is full.", "Free up space."]))
    assert wrapped.height() > short.height()
    assert _at_bottom_right(wrapped, QRect(0, 0, 1920, 1040))


def test_it_never_takes_the_keyboard_or_hides_with_the_window():
    screens = FakeScreens([(QRect(0, 0, 1920, 1080), QRect(0, 0, 1920, 1040))])
    built = make_card(screens, QRect(400, 200, 900, 600))
    flags = built.card.flags()
    assert flags & Qt.WindowType.WindowDoesNotAcceptFocus and flags & Qt.WindowType.WindowStaysOnTopHint
    assert built.card.transientParent() is None  # an owned window would hide while its owner is minimized


def _place_on_real_screen() -> dict:
    """Where the card goes on the (offscreen) screen at this process's scale factor."""
    screens = FakeScreens(None)
    built = make_card(screens, QRect(100, 100, 400, 300))
    rect = show(built.card)
    screen = QGuiApplication.primaryScreen()
    area = screen.availableGeometry()
    return {"card": [rect.x(), rect.y(), rect.width(), rect.height()],
            "area": [area.x(), area.y(), area.width(), area.height()],
            "hidden_taskbar": area == screen.geometry()}


@pytest.mark.parametrize("scale", ["1", "1.25", "1.5"])
def test_it_fits_the_screen_at_each_display_scale(scale):
    env = {**os.environ, "QT_SCALE_FACTOR": scale, "QT_QPA_PLATFORM": "offscreen"}
    run = subprocess.run([sys.executable, __file__], env=env, capture_output=True, text=True, timeout=60,
                         cwd=str(ROOT))
    assert run.returncode == 0, run.stderr
    placed = json.loads(run.stdout.strip().splitlines()[-1])
    card, area = QRect(*placed["card"]), QRect(*placed["area"])
    bottom = MARGIN + (HIDDEN_TASKBAR if placed["hidden_taskbar"] else 0)
    assert _at_bottom_right(card, area, bottom), placed


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    app = QApplication(sys.argv)
    print(json.dumps(_place_on_real_screen()))
