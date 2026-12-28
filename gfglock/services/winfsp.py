# winfsp.py - installing WinFsp, the driver that serves an unlocked vault's files to other programs
#
# WinFsp (https://winfsp.dev, GPLv3 with a FLOSS exception; gfgLock's MIT license qualifies) is
# installed once per PC. Its MSI comes from WinFsp's own GitHub release and is checked against the
# SHA-256 pinned here before it runs; installing a driver needs one Windows administrator approval,
# which this asks for through the usual prompt (msiexec started with "runas").

from __future__ import annotations

import ctypes
import hashlib
import os
import sys
import tempfile
import urllib.request
from collections.abc import Callable
from ctypes import wintypes
from pathlib import Path

from gfglock.config.defaults import AppInfo

VERSION = "2.2"
MSI_NAME = "winfsp-2.2.26323.msi"
MSI_URL = f"https://github.com/winfsp/winfsp/releases/download/v{VERSION}/{MSI_NAME}"
MSI_SHA256 = "36ce01f9eedbbe6842b7fb4bedc79d7d4f71983e8aceb6877b46a07b331c7e19"
MSI_SIZE = 2220032
_TIMEOUT_S = 60


class WinFspError(RuntimeError):
    """WinFsp couldn't be downloaded or installed; the message suits the user."""


def download(folder: Path, progress: Callable[[int, int], None] | None = None) -> Path:
    """Download the pinned MSI into `folder` and check it; returns its path."""
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / MSI_NAME
    if target.is_file() and _sha256(target) == MSI_SHA256:
        return target
    request = urllib.request.Request(MSI_URL, headers={"User-Agent": f"{AppInfo.APP_NAME}/{AppInfo.APP_VERSION}"})
    partial = folder / (MSI_NAME + ".part")
    try:
        with urllib.request.urlopen(request, timeout=_TIMEOUT_S) as response, open(partial, "wb") as writer:
            done = 0
            while chunk := response.read(64 * 1024):
                writer.write(chunk)
                done += len(chunk)
                if done > MSI_SIZE * 2:
                    raise WinFspError("The WinFsp download was larger than expected.")
                if progress is not None:
                    progress(done, MSI_SIZE)
    except OSError as error:
        partial.unlink(missing_ok=True)
        raise WinFspError("WinFsp couldn't be downloaded. Check the internet connection, then try again.") from error
    if _sha256(partial) != MSI_SHA256:
        partial.unlink(missing_ok=True)
        raise WinFspError("The WinFsp download didn't match its published checksum, so it wasn't installed.")
    os.replace(partial, target)
    return target


def install(msi: Path) -> None:
    """Run the MSI with one administrator prompt and wait for it; WinFspError when it fails or is declined."""
    if sys.platform != "win32":
        raise WinFspError("WinFsp is for Windows.")
    log = Path(tempfile.gettempdir()) / "gfgLock-winfsp-install.log"
    code = _run_elevated("msiexec.exe", f'/i "{msi}" /qn /norestart /log "{log}"')
    if code == 1223:  # ERROR_CANCELLED: the Windows prompt was declined
        raise WinFspError("WinFsp wasn't installed because the Windows prompt was declined.")
    if code not in (0, 3010):  # 3010: installed, a restart finishes it
        raise WinFspError(f"WinFsp's installer stopped with code {code}. Its log is {log}.")


class _ShellExecuteInfo(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", wintypes.HWND),
                ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
                ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
                ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
                ("dwHotKey", wintypes.DWORD), ("hIconOrMonitor", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]


def _run_elevated(program: str, parameters: str) -> int:
    """Start a program through the Windows administrator prompt, wait, and return its exit code."""
    assert sys.platform == "win32"
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(_ShellExecuteInfo)]
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    info = _ShellExecuteInfo()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = 0x00000040  # SEE_MASK_NOCLOSEPROCESS
    info.lpVerb = "runas"
    info.lpFile = program
    info.lpParameters = parameters
    info.nShow = 0
    if not shell32.ShellExecuteExW(ctypes.byref(info)):
        return ctypes.get_last_error()
    try:
        kernel32.WaitForSingleObject(info.hProcess, 0xFFFFFFFF)
        code = wintypes.DWORD()
        kernel32.GetExitCodeProcess(info.hProcess, ctypes.byref(code))
        return code.value
    finally:
        kernel32.CloseHandle(info.hProcess)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as reader:
        for chunk in iter(lambda: reader.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
