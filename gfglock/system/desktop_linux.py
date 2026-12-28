# desktop_linux.py - the Linux side of gfglock.system.desktop: xdg-open, D-Bus, and systemd's inhibitors

from __future__ import annotations

import errno
import glob
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import SLOT, QObject, QSocketNotifier, Qt, Slot
from PySide6.QtDBus import QDBusConnection, QDBusInterface, QDBusMessage
from PySide6.QtGui import QGuiApplication

assert sys.platform != "win32"  # tells pyright whose code this is

from gfglock.system.linux import program_environment
from gfglock.utils.logging import write_log

CHOOSES_APPS = False  # no list of apps that every desktop shows

_FILE_MANAGER = "org.freedesktop.FileManager1"
_PORTAL = "org.freedesktop.portal.Desktop"
_LOGIN = "org.freedesktop.login1"
_LOGIN_MANAGER = "org.freedesktop.login1.Manager"
# Each tells when its desktop's lock screen comes and goes.
_SCREEN_SAVERS = ("org.freedesktop.ScreenSaver", "org.gnome.ScreenSaver", "org.cinnamon.ScreenSaver",
                  "org.mate.ScreenSaver", "org.xfce.ScreenSaver")
_ANSWER_MS = 500
_FILE_MANAGER_MS = 10_000
_PRINT_SECONDS = 20


def _start(command: list[str], **more) -> subprocess.Popen:
    """Start a program of the system's own, which outlives this one."""
    return subprocess.Popen(command, env=program_environment(), start_new_session=True, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, **more)


# ── Files ─────────────────────────────────────────────────────────────

def open_path(path: str) -> None:
    """Open a file or folder with its usual program."""
    opener = shutil.which("xdg-open")
    if opener is None:
        raise FileNotFoundError(errno.ENOENT, "xdg-open isn't installed")
    program = _start([opener, path], stdin=subprocess.DEVNULL)
    threading.Thread(target=program.wait, name="xdg-open", daemon=True).start()


open_apart = open_path  # it always runs in a process of its own


def show_in_folder(path: str) -> None:
    """Open the file manager with the file selected, or just its folder where the file manager can't."""
    def ask() -> None:
        call = QDBusMessage.createMethodCall(_FILE_MANAGER, "/org/freedesktop/FileManager1", _FILE_MANAGER, "ShowItems")
        call.setArguments([[Path(path).absolute().as_uri()], ""])
        answer = QDBusConnection.sessionBus().call(call, timeout=_FILE_MANAGER_MS)
        if answer.type() == QDBusMessage.MessageType.ErrorMessage:
            try:
                open_path(os.path.dirname(path))
            except OSError as error:
                write_log(f"Could not open the file manager: {error}", "critical")

    # The first call starts the file manager, which can take seconds.
    threading.Thread(target=ask, name="show-in-folder", daemon=True).start()


def choose_app(path: str) -> None:
    """Without a list of apps, the file's usual program."""
    open_path(path)


def print_file(path: str) -> None:
    """Print a text file on the default printer."""
    try:
        done = subprocess.run(["lp", "--", path], env=program_environment(), capture_output=True, timeout=_PRINT_SECONDS)
    except subprocess.TimeoutExpired as error:
        raise OSError(errno.ETIMEDOUT, "the printer didn't answer") from error
    if done.returncode:
        raise OSError(errno.ENODEV, done.stderr.decode(errors="replace").strip())


# ── What the user set ─────────────────────────────────────────────────

def system_theme() -> str:
    """The desktop's light or dark preference; light when it has none."""
    app = QGuiApplication.instance()
    if not isinstance(app, QGuiApplication):
        return "light"
    return "dark" if app.styleHints().colorScheme() == Qt.ColorScheme.Dark else "light"


def animations_on() -> bool:
    """False when the user turned the desktop's animations off."""
    call = QDBusMessage.createMethodCall(_PORTAL, "/org/freedesktop/portal/desktop", "org.freedesktop.portal.Settings",
                                         "ReadOne")
    call.setArguments(["org.gnome.desktop.interface", "enable-animations"])
    answer = QDBusConnection.sessionBus().call(call, timeout=_ANSWER_MS)
    values = answer.arguments() if answer.type() == QDBusMessage.MessageType.ReplyMessage else []
    return not (values and values[0] is False)


def caps_lock_on() -> bool:
    """Whether a keyboard's Caps Lock light is on: neither Qt nor Wayland tells a program the key's state."""
    for light in glob.glob("/sys/class/leds/*::capslock/brightness"):
        try:
            if Path(light).read_text(encoding="ascii").strip() not in ("", "0"):
                return True
        except OSError:
            continue
    return False


# ── Sleep, and the user's session ─────────────────────────────────────

class _Inhibitor:
    """Holds sleep back while it is on: systemd-inhibit does so as long as the program it runs, which here
    ends with this process's end of a pipe, however this process ends."""

    def __init__(self, what: str, mode: str, why: str) -> None:
        self._options = [f"--what={what}", f"--mode={mode}", "--who=gfgLock", f"--why={why}"]
        self._program: subprocess.Popen | None = None

    def take(self) -> None:
        helper = shutil.which("systemd-inhibit")
        if self._program is None and helper is not None:
            try:
                self._program = _start([helper, *self._options, "cat"], stdin=subprocess.PIPE)
            except OSError as error:
                write_log(f"Sleep can't be held back: {error}", "critical")

    def release(self) -> None:
        program, self._program = self._program, None
        if program is not None:
            if program.stdin is not None:
                program.stdin.close()
            threading.Thread(target=program.wait, name="inhibitor", daemon=True).start()


_run_inhibitor = _Inhibitor("idle:sleep", "block", "Files are being encrypted or decrypted")


def keep_awake(on: bool) -> None:
    """Stop the PC from sleeping, or let it again."""
    if on:
        _run_inhibitor.take()
    else:
        _run_inhibitor.release()


class SessionWatcher(QObject):
    """Calls back when the screen locks or the PC goes to sleep, between `start` and `stop`. Signing out ends
    the app, which locks the vaults itself (app.py). Sleep waits a moment for the call."""

    def __init__(self, on_event: Callable[[], object]) -> None:
        super().__init__()
        self._on_event = on_event
        self._started = False
        self._delay = _Inhibitor("sleep", "delay", "Vaults are being locked")

    def _sources(self) -> list[tuple[QDBusConnection, str, str, str, str, str]]:
        """(bus, service, path, interface, signal, slot) of everything that tells of it."""
        system, session = QDBusConnection.systemBus(), QDBusConnection.sessionBus()
        sources = [(session, "", "", saver, "ActiveChanged", "screenLocked(bool)") for saver in _SCREEN_SAVERS]
        sources.append((system, _LOGIN, "/org/freedesktop/login1", _LOGIN_MANAGER, "PrepareForSleep", "sleeping(bool)"))
        own = QDBusInterface(_LOGIN, "/org/freedesktop/login1/session/auto", "org.freedesktop.login1.Session", system)
        own.setTimeout(_ANSWER_MS)
        # The path signals come from has the session's own id.
        name = own.property("Id") if own.isValid() else None
        if name:
            answer = QDBusInterface(_LOGIN, "/org/freedesktop/login1", _LOGIN_MANAGER, system).call("GetSession", name)
            if answer.type() == QDBusMessage.MessageType.ReplyMessage and answer.arguments():
                path = answer.arguments()[0]
                path = path.path() if hasattr(path, "path") else str(path)
                sources.append((system, _LOGIN, path, "org.freedesktop.login1.Session", "Lock", "locked()"))
        return sources

    def start(self) -> None:
        if self._started:
            return
        self._started = True
        self._delay.take()
        self._connected = self._sources()
        for bus, service, path, interface, name, slot in self._connected:
            bus.connect(service, path, interface, name, self, SLOT(slot))  # pyright: ignore[reportArgumentType]

    def stop(self) -> None:
        if not self._started:
            return
        self._started = False
        for bus, service, path, interface, name, slot in self._connected:
            bus.disconnect(service, path, interface, name, self, SLOT(slot))  # pyright: ignore[reportArgumentType]
        self._delay.release()

    @Slot(bool)
    def screenLocked(self, on: bool) -> None:  # noqa: N802 - named as Qt names slots
        if on:
            self._on_event()

    @Slot(bool)
    def sleeping(self, on: bool) -> None:
        """The PC is about to sleep (True), or has woken up."""
        if on:
            self._on_event()
            self._delay.release()
        elif self._started:
            self._delay.take()

    @Slot()
    def locked(self) -> None:
        self._on_event()


class QuitSignals:
    """Closes the app the usual way, vaults locked, when the system asks it to end (signing out, shutting
    down, Ctrl+C). Python runs a signal's handler only between its own steps, which an idle window never
    takes, so the signal also writes to a socket that Qt watches."""

    _SIGNALS = (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)

    def __init__(self, quit_app: Callable[[], None]) -> None:
        self._quit = quit_app
        self._ours, self._theirs = socket.socketpair()
        for end in (self._ours, self._theirs):
            end.setblocking(False)
        self._before = [(number, signal.signal(number, lambda *_: None)) for number in self._SIGNALS]
        signal.set_wakeup_fd(self._theirs.fileno(), warn_on_full_buffer=False)
        self._watch = QSocketNotifier(self._ours.fileno(), QSocketNotifier.Type.Read)
        self._watch.activated.connect(self._arrived)

    def _arrived(self) -> None:
        try:
            came = self._ours.recv(64)
        except BlockingIOError:
            return
        if any(number in came for number in self._SIGNALS):
            self._quit()

    def close(self) -> None:
        self._watch.setEnabled(False)
        signal.set_wakeup_fd(-1)
        for number, handler in self._before:
            signal.signal(number, handler)
        self._ours.close()
        self._theirs.close()
