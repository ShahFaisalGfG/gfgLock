"""The Windows 11 frame (ui/window_chrome.py): what each point of a window is to Windows, and that the
frame stays off where it can't be used (Qt's offscreen platform, which these tests run on)."""

import os
import sys
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
import shiboken6  # noqa: E402
from PySide6.QtCore import QRectF  # noqa: E402
from PySide6.QtGui import QWindow  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from gfglock.ui import window_chrome  # noqa: E402
from gfglock.ui.window_chrome import RESIZE_BORDER, WindowChrome, hit_test  # noqa: E402

WIDTH, HEIGHT, CAPTION = 900.0, 600.0, 40.0
BUTTONS = [QRectF(700, 0, 60, 39), QRectF(854, 0, 46, 39)]  # title actions, Close
MAXIMIZE = QRectF(808, 0, 46, 39)


@pytest.fixture
def qapp():
    """The session's QApplication: the other Qt tests share one, so a bare QCoreApplication is never left behind."""
    return QApplication.instance() or QApplication([])


def at(x: float, y: float, resizable: bool = True) -> int:
    return hit_test(x, y, WIDTH, HEIGHT, resizable, CAPTION, BUTTONS, MAXIMIZE)


@pytest.mark.parametrize(("x", "y", "expected"), [
    (1, 1, 13), (WIDTH - 1, 1, 14), (1, HEIGHT - 1, 16), (WIDTH - 1, HEIGHT - 1, 17),  # corners
    (1, 300, 10), (WIDTH - 1, 300, 11), (400, 1, 12), (400, HEIGHT - 1, 15),  # edges
])
def test_a_resizable_windows_edges_and_corners_resize_it(x, y, expected):
    assert at(x, y) == expected


def test_the_title_bar_drags_except_on_its_buttons_and_maximize_shows_snap_layouts():
    assert at(300, 20) == 2  # HTCAPTION: Windows moves the window, double-click maximizes
    assert at(720, 20) == 1 and at(870, 20) == 1  # a title action and Close stay the window's own
    assert at(830, 20) == 9  # HTMAXBUTTON: Windows 11's Snap Layouts
    assert at(300, CAPTION + 5) == 1  # the page under the title bar


def test_a_maximized_or_fixed_size_window_has_no_resize_edges():
    assert at(1, 300, resizable=False) == 1
    assert at(400, 1, resizable=False) == 2  # the top edge is the caption then
    assert at(RESIZE_BORDER + 1, 300) == 1


def test_the_frame_stays_off_offscreen_and_attaching_does_nothing(qapp):
    chrome = WindowChrome()
    assert not window_chrome.supported() and not window_chrome.mica_available()
    assert chrome.active is False and chrome.mica is False
    window = QWindow()
    chrome.attach(window)
    chrome.setTitleBar(window, CAPTION, BUTTONS, MAXIMIZE)
    chrome.setDark(window, True)
    chrome.toggleMaximize(window)
    assert chrome._frames == {}


@pytest.mark.skipif(sys.platform != "win32", reason="the frame is Windows' own")
def test_a_window_that_opens_again_keeps_its_place_in_the_frame(qapp, monkeypatch):
    """Closing a window ends its native one; the next has a new handle, and needs the frame again."""
    monkeypatch.setattr(window_chrome, "supported", lambda: True)
    chrome = WindowChrome()
    qapp.removeNativeEventFilter(chrome)
    styles: dict[int, int] = {}
    chrome._user32 = SimpleNamespace(
        GetWindowLongPtrW=lambda hwnd, _index: styles.get(hwnd, 0), SetWindowPos=lambda *_args: 1,
        SetWindowLongPtrW=lambda hwnd, _index, style: styles.update({hwnd: style}))
    handles = iter((11, 11, 22, 33))
    owner = QWindow()

    class Window(QWindow):
        def winId(self) -> int:
            return next(handles)

        def transientParent(self) -> QWindow:
            raise AssertionError("called from Python, this ties the owner's object to this window's life")

    window = Window()
    chrome.attach(window)
    chrome.setTitleBar(window, CAPTION, BUTTONS, MAXIMIZE)
    chrome.attach(window)
    assert list(chrome._frames) == [22] and chrome._frames[22].caption == CAPTION
    assert styles[22] & 0x00040000 and styles[22] & 0x00020000
    window.setTransientParent(owner)
    chrome.attach(window)
    assert not styles[33] & 0x00020000  # one that belongs to another can't be minimized
    shiboken6.delete(window)
    assert chrome._frames == {}
