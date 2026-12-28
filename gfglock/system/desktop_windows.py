# desktop_windows.py - the Windows side of gfglock.system.desktop

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import winreg
from collections.abc import Callable
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication, QTimer

from gfglock.utils.logging import reason, write_log

assert sys.platform == "win32"  # tells pyright whose code this is

CHOOSES_APPS = True

_VK_CAPITAL = 0x14
# SystemParametersInfoW: whether Windows animates (Settings > Accessibility > Visual effects >
# Animation effects).
_SPI_GETCLIENTAREAANIMATION = 0x1042
_ES_CONTINUOUS = 0x80000000
_ES_SYSTEM_REQUIRED = 0x00000001

_user32 = ctypes.WinDLL("user32")
_GetKeyState = _user32.GetKeyState
_GetKeyState.argtypes = [ctypes.c_int]
_GetKeyState.restype = ctypes.c_short
_SystemParametersInfoW = _user32.SystemParametersInfoW
_SystemParametersInfoW.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint]
_SystemParametersInfoW.restype = ctypes.c_int
_shell32 = ctypes.WinDLL("shell32")
_shell32.ILCreateFromPathW.argtypes = [wintypes.LPCWSTR]
_shell32.ILCreateFromPathW.restype = ctypes.c_void_p
_shell32.SHOpenFolderAndSelectItems.argtypes = [ctypes.c_void_p, wintypes.UINT, ctypes.c_void_p, wintypes.DWORD]
_shell32.SHOpenFolderAndSelectItems.restype = ctypes.HRESULT  # raises OSError for a failure code
_shell32.ILFree.argtypes = [ctypes.c_void_p]
_shell32.ILFree.restype = None


# ── Files ─────────────────────────────────────────────────────────────

def open_path(path: str) -> None:
    """Open a file or folder with its usual program."""
    os.startfile(path)


def open_apart(path: str) -> None:
    """Have File Explorer open it: a process that serves a drive never reads it itself."""
    subprocess.Popen(["explorer.exe", path])


def show_in_folder(path: str) -> None:
    """Open File Explorer at the file's folder with the file selected; raises OSError on failure.

    The shell call needs COM, which Qt has already initialised on the GUI thread.
    """
    item = _shell32.ILCreateFromPathW(os.path.normpath(path))
    if not item:
        raise OSError(f"File Explorer can't find {path}")
    try:
        _shell32.SHOpenFolderAndSelectItems(item, 0, None, 0)
    finally:
        _shell32.ILFree(item)


def choose_app(path: str) -> None:
    """Show Windows' own list of apps to open a file with; raises OSError when it can't start.

    It runs in a process of its own: this one serves the vaults' drive, so it must never wait for a file there.
    The path goes unquoted, as the shell function takes the rest of the line for it.
    """
    system = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
    subprocess.Popen(f'"{os.path.join(system, "rundll32.exe")}" shell32.dll,OpenAs_RunDLL {path}')


def print_file(path: str) -> None:
    """Print a text file with Windows' default program for it (Notepad)."""
    os.startfile(path, "print")


# ── What the user set ─────────────────────────────────────────────────

def system_theme() -> str:
    """Windows' light or dark mode for apps."""
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as key:
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
        return "light" if value == 1 else "dark"
    except OSError:  # the value is missing on some Windows editions; light is Windows' default
        return "light"


def animations_on() -> bool:
    """False while Windows' Animation effects setting is off; the app's controls then don't move."""
    enabled = ctypes.c_int(1)
    if not _SystemParametersInfoW(_SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(enabled), 0):
        return True
    return bool(enabled.value)


def caps_lock_on() -> bool:
    return bool(_GetKeyState(_VK_CAPITAL) & 1)


# ── Sleep, and the user's session ─────────────────────────────────────

def keep_awake(on: bool) -> None:
    """Stop Windows from sleeping on its own, or let it again."""
    flags = _ES_CONTINUOUS | (_ES_SYSTEM_REQUIRED if on else 0)
    ctypes.windll.kernel32.SetThreadExecutionState(ctypes.c_uint(flags))


_WM_WTSSESSION_CHANGE = 0x02B1
_WM_POWERBROADCAST = 0x0218
_WTS_SESSION_LOGOFF = 0x6
_WTS_SESSION_LOCK = 0x7
_PBT_APMSUSPEND = 0x4


class _MSG(ctypes.Structure):
    _fields_ = [("hwnd", ctypes.c_void_p), ("message", ctypes.c_uint), ("wParam", ctypes.c_size_t),
                ("lParam", ctypes.c_ssize_t), ("time", ctypes.c_uint32), ("pt_x", ctypes.c_long),
                ("pt_y", ctypes.c_long)]


class SessionWatcher(QAbstractNativeEventFilter):
    """Calls back when Windows locks, signs out, or goes to sleep, between `start` and `stop`."""

    def __init__(self, on_event: Callable[[], object]) -> None:
        super().__init__()
        self._on_event = on_event
        self._window = None
        self._installed = False

    def start(self) -> None:
        if self._installed:
            return
        from PySide6.QtGui import QWindow  # the GUI module, only once a vault is open

        self._window = QWindow()  # never shown; it receives the session messages
        self._window.create()
        try:
            ctypes.WinDLL("wtsapi32").WTSRegisterSessionNotification(ctypes.c_void_p(int(self._window.winId())), 0)
        except OSError as error:
            write_log(f"Watching for Windows locking failed: {reason(error)}", "critical")
        app = QCoreApplication.instance()
        if app is not None:
            app.installNativeEventFilter(self)
        self._installed = True

    def stop(self) -> None:
        if not self._installed:
            return
        app = QCoreApplication.instance()
        if app is not None:
            app.removeNativeEventFilter(self)
        if self._window is not None:
            try:
                ctypes.WinDLL("wtsapi32").WTSUnRegisterSessionNotification(ctypes.c_void_p(int(self._window.winId())))
            except OSError:
                pass
        self._installed = False

    def nativeEventFilter(self, event_type, message):  # noqa: N802 - Qt's name
        if event_type != b"windows_generic_MSG" and event_type != "windows_generic_MSG":
            return False, 0
        msg = _MSG.from_address(int(message))
        if (msg.message == _WM_WTSSESSION_CHANGE and msg.wParam in (_WTS_SESSION_LOCK, _WTS_SESSION_LOGOFF)) or \
                (msg.message == _WM_POWERBROADCAST and msg.wParam == _PBT_APMSUSPEND):
            QTimer.singleShot(0, self._on_event)
        return False, 0


class QuitSignals:
    """Windows tells a window that the user signs out; there is no signal to wait for."""

    def __init__(self, quit_app: Callable[[], None]) -> None:  # noqa: ARG002
        pass

    def close(self) -> None:
        pass
