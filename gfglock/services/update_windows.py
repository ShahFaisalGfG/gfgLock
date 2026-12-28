# update_windows.py - the Windows side of update_install.py
#
# Shared by the gfgRoyal apps: keep the copies identical apart from the package name in the imports.

from __future__ import annotations

import ctypes
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from ctypes import wintypes
from typing import Any

assert sys.platform == "win32"  # tells pyright whose code this is

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_shell32 = ctypes.WinDLL("shell32")
_GENERIC_READ = 0x80000000
_FILE_SHARE_READ = 0x1
_FILE_SHARE_DELETE = 0x4
_OPEN_EXISTING = 3
_FILE_FLAG_SEQUENTIAL_SCAN = 0x08000000
_INVALID_HANDLE = wintypes.HANDLE(-1).value
_THREAD_MODE_BACKGROUND_BEGIN = 0x00010000
_THREAD_MODE_BACKGROUND_END = 0x00020000
_COST_FIXED, _COST_VARIABLE = 2, 3


def _api(dll: ctypes.WinDLL, name: str, restype: Any, *argtypes: Any) -> Any:
    function = getattr(dll, name)
    function.restype = restype
    function.argtypes = list(argtypes)
    return function


_CreateFileW = _api(_kernel32, "CreateFileW", wintypes.HANDLE, wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                    wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
_ReadFile = _api(_kernel32, "ReadFile", wintypes.BOOL, wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD,
                 ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID)
_CloseHandle = _api(_kernel32, "CloseHandle", wintypes.BOOL, wintypes.HANDLE)
_GetCurrentThread = _api(_kernel32, "GetCurrentThread", wintypes.HANDLE)
_SetThreadPriority = _api(_kernel32, "SetThreadPriority", wintypes.BOOL, wintypes.HANDLE, ctypes.c_int)
_IsUserAnAdmin = _api(_shell32, "IsUserAnAdmin", wintypes.BOOL)


class _ConnectivityHint(ctypes.Structure):
    _fields_ = [("level", ctypes.c_int), ("cost", ctypes.c_int), ("approaching_limit", ctypes.c_ubyte),
                ("over_limit", ctypes.c_ubyte), ("roaming", ctypes.c_ubyte)]


def program_path() -> str:
    """The portable program is this process's own exe."""
    return ""


def is_elevated() -> bool:
    """True when this process runs as administrator."""
    return bool(_IsUserAnAdmin())


def is_metered() -> bool:
    """True on a metered or roaming connection (Windows 10 2004 and later report this), else False."""
    try:
        hint_api = _api(ctypes.WinDLL("iphlpapi"), "GetNetworkConnectivityHint", wintypes.DWORD,
                        ctypes.POINTER(_ConnectivityHint))
    except (OSError, AttributeError):
        return False
    hint = _ConnectivityHint()
    if hint_api(ctypes.byref(hint)) != 0:
        return False
    return hint.cost in (_COST_FIXED, _COST_VARIABLE) or bool(hint.over_limit or hint.roaming)


@contextmanager
def background_priority() -> Iterator[None]:
    """Run the block at background CPU, disk, and memory priority, so a download never slows the PC."""
    thread = _GetCurrentThread()
    lowered = bool(_SetThreadPriority(thread, _THREAD_MODE_BACKGROUND_BEGIN))
    try:
        yield
    finally:
        if lowered:
            _SetThreadPriority(thread, _THREAD_MODE_BACKGROUND_END)


class HeldFile:
    """A file opened so no other program can change it; others may still read it (an installer reads
    itself). allow_rename also lets this process move it (the portable exe's swap)."""

    def __init__(self, path: str, allow_rename: bool = False) -> None:
        share = _FILE_SHARE_READ | (_FILE_SHARE_DELETE if allow_rename else 0)
        handle = _CreateFileW(path, _GENERIC_READ, share, None, _OPEN_EXISTING, _FILE_FLAG_SEQUENTIAL_SCAN, None)
        if handle in (None, _INVALID_HANDLE):
            raise ctypes.WinError(ctypes.get_last_error())
        self._handle = handle

    def read(self, length: int) -> bytes:
        buffer = ctypes.create_string_buffer(length)
        read = wintypes.DWORD()
        if not _ReadFile(self._handle, buffer, length, ctypes.byref(read), None):
            raise ctypes.WinError(ctypes.get_last_error())
        return buffer.raw[:read.value]

    def close(self) -> None:
        _CloseHandle(self._handle)


def make_runnable(_path: str) -> None:
    """Every exe runs."""


def run_installer(installer: str, arguments: str) -> None:
    os.startfile(installer, "open", arguments)


def run_program(path: str) -> None:
    os.startfile(path)
