# recycle.py - move a file or folder to the Recycle Bin (gfgLock never deletes a vault for good itself)
#
# Windows' shell does the move, as File Explorer's Delete does. A folder too big for the Recycle Bin
# would be deleted for good instead; FOF_WANTNUKEWARNING makes Windows ask first in that case.

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes
from pathlib import Path

from gfglock.utils.logging import write_log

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
    if sys.platform != "win32" or not path.exists():
        return False
    operation = _FileOp()
    operation.wFunc = _FO_DELETE
    operation.pFrom = str(path.resolve()) + "\0\0"
    operation.fFlags = _FOF_ALLOWUNDO | _FOF_NOCONFIRMATION | _FOF_SILENT | _FOF_NOERRORUI | _FOF_WANTNUKEWARNING
    result = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(operation))
    if result != 0 or operation.fAnyOperationsAborted or path.exists():
        # The code is Windows' reason, for the log (0x20, a sharing violation, means something is open).
        write_log(f"Windows couldn't move {path} to the Recycle Bin (code {result:#x})", "critical")
        return False
    return True
