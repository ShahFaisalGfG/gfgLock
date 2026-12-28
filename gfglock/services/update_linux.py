# update_linux.py - the Linux side of update_install.py
#
# Shared by the gfgRoyal apps: keep the copies identical apart from the package name in the imports.
# On Linux the AppImage is the portable program, and replaces itself. A package installed by the
# system's package manager doesn't update itself; the app says when a new version is out.

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager

from PySide6.QtDBus import QDBusConnection, QDBusInterface

assert sys.platform != "win32"  # tells pyright whose code this is

_NETWORK_MANAGER = "org.freedesktop.NetworkManager"
_METERED = (1, 3)  # NM_METERED_YES, NM_METERED_GUESS_YES
_ANSWER_MS = 500
# What the AppImage's start sets for this program only.
_OWN_VARIABLES = ("APPDIR", "APPIMAGE", "ARGV0", "OWD", "LD_LIBRARY_PATH", "LD_LIBRARY_PATH_ORIG")


def program_path() -> str:
    """The AppImage this program runs from, or "" for any other kind."""
    path = os.environ.get("APPIMAGE", "")
    return path if path and os.environ.get("APPDIR") and os.path.isfile(path) else ""


def is_elevated() -> bool:
    return os.geteuid() == 0


def is_metered() -> bool:
    """True on a connection NetworkManager knows or guesses to be metered, else False."""
    manager = QDBusInterface(_NETWORK_MANAGER, "/org/freedesktop/NetworkManager", _NETWORK_MANAGER,
                             QDBusConnection.systemBus())
    manager.setTimeout(_ANSWER_MS)
    return manager.isValid() and manager.property("Metered") in _METERED


@contextmanager
def background_priority() -> Iterator[None]:
    """Linux lets a thread lower its priority but not raise it again, so the block runs as it is."""
    yield


class HeldFile:
    """A file kept open while it is checked: what is read stays the file that was opened. `allow_rename` is
    for Windows, where an open file can't be moved otherwise."""

    def __init__(self, path: str, allow_rename: bool = False) -> None:  # noqa: ARG002
        self._handle = os.open(path, os.O_RDONLY | os.O_CLOEXEC)

    def read(self, length: int) -> bytes:
        return os.read(self._handle, length)

    def close(self) -> None:
        os.close(self._handle)


def make_runnable(path: str) -> None:
    os.chmod(path, 0o755)


def run_installer(installer: str, arguments: str) -> None:
    """There is no installer on Linux."""
    raise OSError("no installer runs on Linux")


def run_program(path: str) -> None:
    """Start a program that outlives this one, as the user would."""
    environment = {name: value for name, value in os.environ.items() if name not in _OWN_VARIABLES}
    subprocess.Popen([path], env=environment, start_new_session=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
