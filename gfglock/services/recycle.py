# recycle.py - move files and folders to the Recycle Bin (gfgLock never deletes them for good itself)
#
# Windows' shell does the move, as File Explorer's Delete does. A folder too big for the Recycle Bin
# would be deleted for good instead; FOF_WANTNUKEWARNING makes Windows ask first in that case. Linux
# has its trash (recycle_linux.py).

from __future__ import annotations

import ctypes
import os
import sys
from collections.abc import Sequence
from ctypes import wintypes
from pathlib import Path

from gfglock.utils.logging import write_log

if sys.platform != "win32":
    from gfglock.services import recycle_linux

_FO_DELETE = 0x0003
_FOF_SILENT = 0x0004
_FOF_NOCONFIRMATION = 0x0010
_FOF_ALLOWUNDO = 0x0040
_FOF_NOERRORUI = 0x0400
_FOF_WANTNUKEWARNING = 0x4000


class _FileOp(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("wFunc", wintypes.UINT),
        ("pFrom", wintypes.LPCWSTR),
        ("pTo", wintypes.LPCWSTR),
        ("fFlags", ctypes.c_ushort),
        ("fAnyOperationsAborted", wintypes.BOOL),
        ("hNameMappings", wintypes.LPVOID),
        ("lpszProgressTitle", wintypes.LPCWSTR),
    ]


def to_recycle_bin(path: Path) -> bool:
    """Move a file or folder to the Recycle Bin; True when Windows did it (False when it is in use,
    or when the user declined deleting for good something too big for the Recycle Bin)."""
    return not recycle([path])


def recycle(paths: Sequence[Path]) -> list[Path]:
    """Move files and folders to the Recycle Bin in one go, so Windows asks at most once; returns the ones
    it didn't move."""
    if sys.platform != "win32":
        return recycle_linux.recycle(paths)
    there = [path for path in paths if path.exists()]
    if not there:
        return list(paths)
    operation = _FileOp()
    operation.wFunc = _FO_DELETE
    operation.pFrom = "".join(os.path.abspath(path) + "\0" for path in there) + "\0"
    operation.fFlags = _FOF_ALLOWUNDO | _FOF_NOCONFIRMATION | _FOF_SILENT | _FOF_NOERRORUI | _FOF_WANTNUKEWARNING
    result = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(operation))
    left = [path for path in paths if path not in there or path.exists()]
    if left:
        # The code is Windows' reason, for the log (0x20, a sharing violation, means something is open).
        write_log(f"Windows couldn't move {', '.join(map(str, left))} to the Recycle Bin (code {result:#x})", "critical")
    return left
