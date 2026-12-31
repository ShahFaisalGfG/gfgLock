"""Which file dialogs the app asks Qt for on Linux, with a stand-in for the desktop portal."""

import os
import sys

import pytest

if sys.platform == "win32":
    pytest.skip("Linux only", allow_module_level=True)
if not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
    pytest.skip("needs a D-Bus session (scripts/linux/test.sh starts one)", allow_module_level=True)

import subprocess

from PySide6.QtCore import QLibraryInfo

from gfglock.system.dialogs_linux import dialog_arguments

# A program of its own, as the app asks before it can answer anything itself.
_PORTAL = """
import sys
from PySide6.QtCore import ClassInfo, Property, QCoreApplication, QObject
from PySide6.QtDBus import QDBusConnection

@ClassInfo({"D-Bus Interface": "org.freedesktop.portal.FileChooser"})
class Portal(QObject):
    version = Property("uint", lambda self: int(sys.argv[1]))

app, portal, bus = QCoreApplication(sys.argv), Portal(), QDBusConnection.sessionBus()
assert bus.registerObject("/org/freedesktop/portal/desktop", portal, QDBusConnection.RegisterOption.ExportAllProperties)
assert bus.registerService("org.freedesktop.portal.Desktop")
print("ready", flush=True)
app.exec()
"""


@pytest.fixture
def portal():
    started = []

    def start(version: int) -> None:
        program = subprocess.Popen([sys.executable, "-c", _PORTAL, str(version)], stdout=subprocess.PIPE, text=True)
        started.append(program)
        assert program.stdout is not None and program.stdout.readline() == "ready\n"
    yield start
    for program in started:
        program.kill()
        program.communicate()


def test_the_desktop_opens_the_dialogs_when_it_can(portal):
    portal(4)
    assert dialog_arguments() == ["-platformtheme", "xdgdesktopportal"]
    plugins = QLibraryInfo.path(QLibraryInfo.LibraryPath.PluginsPath)
    assert os.path.exists(f"{plugins}/platformthemes/libqxdgdesktopportal.so")


@pytest.mark.parametrize("version", [None, 2])
def test_qt_keeps_its_own_without_a_portal_that_chooses_folders(portal, version):
    if version:
        portal(version)
    assert dialog_arguments() == []
