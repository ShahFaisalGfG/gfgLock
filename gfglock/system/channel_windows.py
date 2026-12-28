# channel_windows.py - the Windows side of gfglock.system.channel: a named pipe of this sign-in session
#
# gfglock.exe ships without Qt, so a Connection talks to the pipe through the Windows API. The window
# can learn who asks but can't act as them (SECURITY_IDENTIFICATION).

from __future__ import annotations

import ctypes
import os
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from ctypes import wintypes
from typing import Any

assert sys.platform == "win32"  # tells pyright whose code this is

from gfglock.system.windows import api, last_error

_PIPES = "\\\\.\\pipe\\"
_TOKEN_QUERY = 0x0008
_TOKEN_USER = 1
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_GENERIC_READ_WRITE = 0xC0000000
_OPEN_EXISTING = 3
_FILE_FLAG_OVERLAPPED = 0x40000000
_SECURITY_IDENTIFICATION = 0x00110000  # with SECURITY_SQOS_PRESENT
_INVALID_HANDLE = ctypes.c_void_p(-1).value
_ERROR_PIPE_BUSY = 231
_ERROR_IO_PENDING = 997
_WAIT_OBJECT_0 = 0x0
_WAIT_ABANDONED = 0x80
_ASFW_ANY = 0xFFFFFFFF


class _Overlapped(ctypes.Structure):
    _fields_ = [("Internal", ctypes.c_size_t), ("InternalHigh", ctypes.c_size_t), ("Offset", wintypes.DWORD),
                ("OffsetHigh", wintypes.DWORD), ("hEvent", wintypes.HANDLE)]


_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
_user32 = ctypes.WinDLL("user32", use_last_error=True)

_GetCurrentProcess = api(_kernel32, "GetCurrentProcess", wintypes.HANDLE)
_GetCurrentProcessId = api(_kernel32, "GetCurrentProcessId", wintypes.DWORD)
_ProcessIdToSessionId = api(_kernel32, "ProcessIdToSessionId", wintypes.BOOL,
                            wintypes.DWORD, ctypes.POINTER(wintypes.DWORD))
_OpenProcess = api(_kernel32, "OpenProcess", wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
_CloseHandle = api(_kernel32, "CloseHandle", wintypes.BOOL, wintypes.HANDLE)
_LocalFree = api(_kernel32, "LocalFree", wintypes.HLOCAL, wintypes.HLOCAL)
_GetNamedPipeServerProcessId = api(_kernel32, "GetNamedPipeServerProcessId", wintypes.BOOL,
                                   wintypes.HANDLE, ctypes.POINTER(wintypes.ULONG))
_GetNamedPipeClientProcessId = api(_kernel32, "GetNamedPipeClientProcessId", wintypes.BOOL,
                                   wintypes.HANDLE, ctypes.POINTER(wintypes.ULONG))
_CreateFileW = api(_kernel32, "CreateFileW", wintypes.HANDLE, wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                   wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
_WaitNamedPipeW = api(_kernel32, "WaitNamedPipeW", wintypes.BOOL, wintypes.LPCWSTR, wintypes.DWORD)
_PeekNamedPipe = api(_kernel32, "PeekNamedPipe", wintypes.BOOL, wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD,
                     wintypes.LPVOID, wintypes.LPVOID, wintypes.LPVOID)
_ReadFile = api(_kernel32, "ReadFile", wintypes.BOOL, wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD,
                wintypes.LPVOID, ctypes.POINTER(_Overlapped))
_WriteFile = api(_kernel32, "WriteFile", wintypes.BOOL, wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD,
                 wintypes.LPVOID, ctypes.POINTER(_Overlapped))
_GetOverlappedResultEx = api(_kernel32, "GetOverlappedResultEx", wintypes.BOOL, wintypes.HANDLE,
                             ctypes.POINTER(_Overlapped), ctypes.POINTER(wintypes.DWORD), wintypes.DWORD, wintypes.BOOL)
_CancelIoEx = api(_kernel32, "CancelIoEx", wintypes.BOOL, wintypes.HANDLE, ctypes.POINTER(_Overlapped))
_CreateMutexW = api(_kernel32, "CreateMutexW", wintypes.HANDLE, wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
_WaitForSingleObject = api(_kernel32, "WaitForSingleObject", wintypes.DWORD, wintypes.HANDLE, wintypes.DWORD)
_ReleaseMutex = api(_kernel32, "ReleaseMutex", wintypes.BOOL, wintypes.HANDLE)
_OpenProcessToken = api(_advapi32, "OpenProcessToken", wintypes.BOOL,
                        wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE))
_GetTokenInformation = api(_advapi32, "GetTokenInformation", wintypes.BOOL, wintypes.HANDLE, ctypes.c_int,
                           wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD))
_ConvertSidToStringSidW = api(_advapi32, "ConvertSidToStringSidW", wintypes.BOOL,
                              wintypes.LPVOID, ctypes.POINTER(wintypes.LPWSTR))
_AllowSetForegroundWindow = api(_user32, "AllowSetForegroundWindow", wintypes.BOOL, wintypes.DWORD)


def address(prefix: str) -> str:
    """The pipe of this account's window in this Windows session."""
    return f"{prefix}-{_account_name()}-{_session_id()}"


def _account_name() -> str:
    try:
        return own_account()
    except OSError:
        return os.environ.get("USERNAME", "user")


def own_account() -> str:
    """The SID of the account this process runs as; raises OSError when it can't be read."""
    return _process_sid(_GetCurrentProcess())


def _session_id() -> int:
    """This process's Windows session id (0 if it can't be read)."""
    session = wintypes.DWORD()
    return session.value if _ProcessIdToSessionId(_GetCurrentProcessId(), ctypes.byref(session)) else 0


def peer_account(handle: int) -> str:
    """The SID of the account whose process serves a pipe, or "" if unknown."""
    pid = wintypes.ULONG()
    if not _GetNamedPipeServerProcessId(handle, ctypes.byref(pid)):
        return ""
    process = _OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not process:
        return ""
    try:
        return _process_sid(process)
    except OSError:
        return ""
    finally:
        _CloseHandle(process)


def peer_process(handle: int) -> int:
    """The id of the process at the other end of a pipe served here, or 0 if unknown."""
    pid = wintypes.ULONG()
    return pid.value if _GetNamedPipeClientProcessId(handle, ctypes.byref(pid)) else 0


def peer_waits(handle: int) -> bool:
    """True while the other end, whose data has all been read, is still connected."""
    return bool(_PeekNamedPipe(handle, None, 0, None, None, None))


def _process_sid(process: int) -> str:
    """The string SID ("S-1-5-21-...") of the account a process runs as; raises OSError on failure."""
    token = wintypes.HANDLE()
    if not _OpenProcessToken(process, _TOKEN_QUERY, ctypes.byref(token)):
        raise last_error()
    try:
        size = wintypes.DWORD()
        _GetTokenInformation(token, _TOKEN_USER, None, 0, ctypes.byref(size))
        buffer = ctypes.create_string_buffer(size.value)
        if not _GetTokenInformation(token, _TOKEN_USER, buffer, size, ctypes.byref(size)):
            raise last_error()
        sid = ctypes.cast(buffer, ctypes.POINTER(wintypes.LPVOID))[0]  # TOKEN_USER starts with the SID pointer
        text = wintypes.LPWSTR()
        if not _ConvertSidToStringSidW(sid, ctypes.byref(text)):
            raise last_error()
        try:
            return text.value or ""
        finally:
            _LocalFree(ctypes.cast(text, wintypes.HLOCAL))
    finally:
        _CloseHandle(token)


def _left_ms(deadline: float) -> int:
    return max(0, int((deadline - time.monotonic()) * 1000))


class Connection:
    """This end of a connection to the window's pipe."""

    def __init__(self, pipe: int) -> None:
        self._pipe = pipe

    def owner(self) -> str:
        """The account whose process serves it."""
        return peer_account(self._pipe)

    def send(self, data: bytes, deadline: float) -> bool:
        """Send all of it before the deadline (time.monotonic()); False when that didn't work."""
        sent = 0
        while sent < len(data):
            step = self._transfer(_WriteFile, ctypes.create_string_buffer(data[sent:], len(data) - sent), deadline)
            if not step:
                return False
            sent += step
        return True

    def receive(self, limit: int, deadline: float) -> bytes:
        """What comes next, at most `limit` bytes; b"" when the other end closed or time ran out."""
        buffer = ctypes.create_string_buffer(limit)
        moved = self._transfer(_ReadFile, buffer, deadline)
        return buffer.raw[:moved]

    def _transfer(self, call: Any, buffer: Any, deadline: float) -> int:
        """Read into or write from the whole buffer; the bytes moved, 0 when the pipe closed or time ran out."""
        pending = _Overlapped()
        if not call(self._pipe, buffer, len(buffer), None, ctypes.byref(pending)) \
                and ctypes.get_last_error() != _ERROR_IO_PENDING:
            return 0
        moved = wintypes.DWORD()
        if _GetOverlappedResultEx(self._pipe, ctypes.byref(pending), ctypes.byref(moved), _left_ms(deadline), False):
            return moved.value
        # Windows may still use the buffer until the cancelled call has ended.
        _CancelIoEx(self._pipe, ctypes.byref(pending))
        _GetOverlappedResultEx(self._pipe, ctypes.byref(pending), ctypes.byref(moved), 0xFFFFFFFF, False)
        return 0

    def close(self) -> None:
        _CloseHandle(self._pipe)


def connect(name: str, timeout_ms: int) -> Connection | None:
    """A connection to the pipe, or None when nobody serves it or it stays busy."""
    path = _PIPES + name
    deadline = time.monotonic() + timeout_ms / 1000
    while True:
        handle = _CreateFileW(path, _GENERIC_READ_WRITE, 0, None, _OPEN_EXISTING,
                              _FILE_FLAG_OVERLAPPED | _SECURITY_IDENTIFICATION, None)
        if handle not in (None, _INVALID_HANDLE):
            return Connection(handle)
        left = _left_ms(deadline)
        if ctypes.get_last_error() != _ERROR_PIPE_BUSY or not left:
            return None
        _WaitNamedPipeW(path, left)


@contextmanager
def alone(name: str, timeout_ms: int) -> Iterator[bool]:
    """Hold a name nobody else of this user holds meanwhile, waiting for whoever has it; False when the wait
    was too long."""
    handle = _CreateMutexW(None, False, f"Local\\{name}-{_account_name()}")
    owned = bool(handle) and _WaitForSingleObject(handle, timeout_ms) in (_WAIT_OBJECT_0, _WAIT_ABANDONED)
    try:
        yield owned
    finally:
        if owned:
            _ReleaseMutex(handle)
        if handle:
            _CloseHandle(handle)


def clear_address(_name: str) -> None:
    """A pipe goes with the process that served it."""


def may_come_forward() -> None:
    """Let another window of gfgLock come to the front: Windows allows it only with the leave of the one
    the user is in."""
    _AllowSetForegroundWindow(_ASFW_ANY)
