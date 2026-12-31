"""The app's notifications on Linux, with a stand-in for the desktop that shows them."""

import os
import sys
import time

import pytest

if sys.platform == "win32":
    pytest.skip("Linux only", allow_module_level=True)
if not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
    pytest.skip("needs a D-Bus session (scripts/linux/test.sh starts one)", allow_module_level=True)

from PySide6.QtCore import ClassInfo, QObject, Signal, Slot
from PySide6.QtDBus import QDBusConnection

from gfglock.system.notices_linux import DesktopNotices

_SERVICE, _PATH = "org.freedesktop.Notifications", "/org/freedesktop/Notifications"


@ClassInfo({"D-Bus Interface": _SERVICE})
class FakeDesktop(QObject):
    """Answers as GNOME and KDE do, and lets a test press what it shows."""

    ActionInvoked = Signal("uint", str)
    ActivationToken = Signal("uint", str)
    NotificationClosed = Signal("uint", "uint")

    def __init__(self) -> None:
        super().__init__()
        self.calls: list[tuple] = []
        self.taken_back: list[int] = []

    @Slot(str, "uint", str, str, str, "QStringList", "QVariantMap", int, result="uint")
    def Notify(self, app, replaces, icon, heading, text, actions, hints, duration):
        self.calls.append((app, replaces, icon, heading, text, list(actions), dict(hints), duration))
        return replaces or 40 + len(self.calls)

    @Slot("uint")
    def CloseNotification(self, number):
        self.taken_back.append(number)


@pytest.fixture
def until(qapp):
    def wait(condition, seconds: float = 5) -> None:
        end = time.monotonic() + seconds
        while not condition():
            assert time.monotonic() < end, "it never happened"
            qapp.processEvents()
            time.sleep(0.002)
    return wait


@pytest.fixture
def desktop(qapp):
    bus, fake = QDBusConnection.sessionBus(), FakeDesktop()
    options = QDBusConnection.RegisterOption
    assert bus.registerObject(_PATH, fake, options.ExportAllSlots | options.ExportAllSignals)
    assert bus.registerService(_SERVICE)
    yield fake
    bus.unregisterService(_SERVICE)
    bus.unregisterObject(_PATH)


@pytest.fixture
def notices(qapp):
    made = DesktopNotices("The App", "theapp", "/icons/theapp.png")
    made.heard = []
    made.pressed.connect(lambda *what: made.heard.append(what))
    made.showing.connect(lambda any_left: made.heard.append(any_left))
    made.refused.connect(lambda key: made.heard.append(("refused", key)))
    yield made
    made.stop()


def test_a_notification_arrives_whole(desktop, notices, until):
    assert notices.show("card", "Done \u2713", "a < b & c", "Show in folder", "", True, 8000)
    until(lambda: notices._shown)
    assert desktop.calls == [("The App", 0, "/icons/theapp.png", "Done \u2713", "a &lt; b &amp; c",
                              ["default", "The App", "primary", "Show in folder"], {"desktop-entry": "theapp"}, 8000)]
    assert notices.show("card", "Again", "", "", "", False, 8000)  # takes its place
    until(lambda: len(desktop.calls) == 2)
    assert desktop.calls[1][1] == 41 and desktop.calls[1][5] == []


def test_what_the_user_does_is_told(desktop, notices, until, monkeypatch):
    monkeypatch.delenv("XDG_ACTIVATION_TOKEN", raising=False)
    notices.show("vault", "It locks soon", "", "Keep open", "Lock now", False, 8000)
    until(lambda: notices._shown)
    desktop.ActionInvoked.emit(999, "secondary")  # another program's
    desktop.ActivationToken.emit(41, "token")
    desktop.ActionInvoked.emit(41, "secondary")
    until(lambda: desktop.taken_back)
    assert notices.heard == [True, False, ("vault", "secondary")]
    assert os.environ["XDG_ACTIVATION_TOKEN"] == "token" and desktop.taken_back == [41]


def test_a_closed_notification_is_forgotten(desktop, notices, until):
    notices.show("card", "One", "", "", "", True, 8000)
    until(lambda: notices._shown)
    desktop.NotificationClosed.emit(41, 2)
    until(lambda: not notices._shown)
    notices.dismiss("card")
    notices.show("card", "Two", "", "", "", True, 8000)
    until(lambda: len(desktop.calls) == 2)
    assert desktop.calls[1][1] == 0 and desktop.taken_back == [] and notices.heard == [True, False, True]


def test_one_taken_back_before_it_appeared_is_closed(desktop, notices, until):
    notices.show("card", "Too late", "", "", "", True, 8000)
    notices.dismiss("card")
    until(lambda: desktop.taken_back == [41])
    assert notices.heard == [True, False] and not notices._shown


def test_a_desktop_without_notifications_refuses(notices, until):
    assert notices.show("card", "Hello", "", "", "", True, 8000)
    until(lambda: ("refused", "card") in notices.heard)
    assert notices.heard == [True, False, ("refused", "card")]


def test_without_libdbus_the_app_shows_its_own(notices, monkeypatch):
    monkeypatch.setattr(notices, "_library", None)
    assert notices.show("card", "Hello", "", "", "", True, 8000) is False and notices.heard == []


def test_the_app_ending_takes_its_notifications_along(desktop, notices, until):
    notices.show("card", "Hello", "", "", "", True, 8000)
    until(lambda: notices._shown)
    notices.stop()
    until(lambda: desktop.taken_back == [41])
