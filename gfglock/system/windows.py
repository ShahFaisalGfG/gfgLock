# windows.py - the Windows side of gfglock.system (ctypes and the standard library only)

from __future__ import annotations

import ctypes
import os
import stat
import sys
from ctypes import wintypes
from typing import Any

from gfglock.system.windows_names import clean_name, name_length, name_problem  # noqa: F401 - part of this side
from gfglock.utils.console import safe_print

assert sys.platform == "win32"  # tells pyright whose code this is

# What a program that was let into a vault reads it with, beside itself (services/vault_access.py).
HELPERS = frozenset({"ffmpeg.exe", "ffprobe.exe"})

_ZONE_STREAM = ":Zone.Identifier"
_DELETE = 0x00010000
_GENERIC_READ = 0x80000000
_SHARE_ALL = 0x00000007  # read, write, and delete
_OPEN_EXISTING = 3
_FLAG_OPEN_REPARSE_POINT = 0x00200000
_FLAG_NO_BUFFERING = 0x20000000
_INVALID_HANDLE = wintypes.HANDLE(-1).value
_NOT_CONTENT_INDEXED = 0x2000
_INVALID_ATTRIBUTES = 0xFFFFFFFF
_QUERY = 0x1000  # PROCESS_QUERY_LIMITED_INFORMATION
_SYNCHRONIZE = 0x00100000
_WAIT_TIMEOUT = 0x102
_ERROR_ALREADY_EXISTS = 183

# Inno Setup's AppMutex waits while either exists, so the installers never replace a running copy.
APP_MUTEXES = ("gfgLockAppMutex", "Global\\gfgLockAppMutex")
# Everyone may open the installers' mutexes to wait on them (SYNCHRONIZE) and nothing more, so an
# installer running in another session or as another account still sees a running copy.
_APP_MUTEX_SDDL = "D:(A;;0x00100000;;;WD)"
_SDDL_REVISION_1 = 1

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
_ntdll = ctypes.WinDLL("ntdll")


def api(dll: ctypes.WinDLL, name: str, restype: Any, *argtypes: Any) -> Any:
    """A function of dll with its result and argument types declared."""
    function = getattr(dll, name)
    function.restype = restype
    function.argtypes = argtypes
    return function


class _MemoryStatus(ctypes.Structure):
    """MEMORYSTATUSEX, the only Windows source of the memory free right now."""

    _fields_ = [("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD)] + [
        (name, ctypes.c_ulonglong) for name in (
            "ullTotalPhys", "ullAvailPhys", "ullTotalPageFile", "ullAvailPageFile", "ullTotalVirtual",
            "ullAvailVirtual", "ullAvailExtendedVirtual")]


class _SecurityAttributes(ctypes.Structure):
    """SECURITY_ATTRIBUTES for CreateMutexExW."""

    _fields_ = [("nLength", wintypes.DWORD), ("lpSecurityDescriptor", wintypes.LPVOID),
                ("bInheritHandle", wintypes.BOOL)]


class _BasicInformation(ctypes.Structure):
    """PROCESS_BASIC_INFORMATION; `parent` is the id of the process that started this one."""

    _fields_ = [("status", ctypes.c_ssize_t), ("peb", ctypes.c_void_p), ("affinity", ctypes.c_size_t),
                ("priority", ctypes.c_ssize_t), ("pid", ctypes.c_size_t), ("parent", ctypes.c_size_t)]


_CloseHandle = api(_kernel32, "CloseHandle", wintypes.BOOL, wintypes.HANDLE)
_CreateFileW = api(_kernel32, "CreateFileW", wintypes.HANDLE, wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                   wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
_GetFileAttributesW = api(_kernel32, "GetFileAttributesW", wintypes.DWORD, wintypes.LPCWSTR)
_SetFileAttributesW = api(_kernel32, "SetFileAttributesW", wintypes.BOOL, wintypes.LPCWSTR, wintypes.DWORD)
_GlobalMemoryStatusEx = api(_kernel32, "GlobalMemoryStatusEx", wintypes.BOOL, ctypes.POINTER(_MemoryStatus))
_LocalFree = api(_kernel32, "LocalFree", wintypes.HLOCAL, wintypes.HLOCAL)
_CreateMutexW = api(_kernel32, "CreateMutexW", wintypes.HANDLE, wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
_OpenMutexW = api(_kernel32, "OpenMutexW", wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)
_CreateMutexExW = api(_kernel32, "CreateMutexExW", wintypes.HANDLE,
                      wintypes.LPVOID, wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD)
_ConvertSddl = api(_advapi32, "ConvertStringSecurityDescriptorToSecurityDescriptorW", wintypes.BOOL,
                   wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(wintypes.LPVOID), ctypes.POINTER(wintypes.ULONG))
_OpenProcess = api(_kernel32, "OpenProcess", wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
_WaitForSingleObject = api(_kernel32, "WaitForSingleObject", wintypes.DWORD, wintypes.HANDLE, wintypes.DWORD)
_GetProcessTimes = api(_kernel32, "GetProcessTimes", wintypes.BOOL, wintypes.HANDLE,
                       *[ctypes.POINTER(wintypes.FILETIME)] * 4)
_QueryFullProcessImageNameW = api(_kernel32, "QueryFullProcessImageNameW", wintypes.BOOL, wintypes.HANDLE,
                                  wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD))
_NtQueryInformationProcess = api(_ntdll, "NtQueryInformationProcess", ctypes.c_long, wintypes.HANDLE, ctypes.c_int,
                                 ctypes.c_void_p, wintypes.ULONG, ctypes.c_void_p)


def last_error() -> OSError:
    """The error of the Windows call that just failed."""
    return ctypes.WinError(ctypes.get_last_error())


# ── Files ─────────────────────────────────────────────────────────────

def check_removable(path: str) -> None:
    """Raise the OSError that deleting this file would meet: it is open in a program that doesn't let
    others delete it (Word, a video player), or access is denied. The file is left alone."""
    handle = _CreateFileW(path, _DELETE, _SHARE_ALL, None, _OPEN_EXISTING, _FLAG_OPEN_REPARSE_POINT, None)
    if handle in (None, 0, _INVALID_HANDLE):
        raise last_error()
    _CloseHandle(handle)


def rename_new(source: str, target: str) -> None:
    """Rename a file; FileExistsError when the target is there (Windows never replaces it)."""
    os.rename(source, target)


def sync_folder(_folder: str) -> None:
    """Windows has no call for this: a rename is in its journal once the file itself was flushed."""


def copy_download_mark(source: str, target: str) -> None:
    """Copy the source's Mark of the Web (its Zone.Identifier stream), so a downloaded file stays marked."""
    try:
        with open(source + _ZONE_STREAM, "rb") as fh:
            mark = fh.read()
    except FileNotFoundError:  # the usual case: the file was not downloaded
        return
    except OSError as error:
        safe_print(f"Could not read the Zone.Identifier stream of {source}: {error}")
        return
    try:
        with open(target + _ZONE_STREAM, "wb") as fh:
            fh.write(mark)
    except OSError as error:
        safe_print(f"Could not copy the Zone.Identifier stream to {target}: {error}")


def open_unbuffered(path: str) -> None:
    """Open and close a file without Windows' cache, which drops what the cache holds of it."""
    handle = _CreateFileW(path, _GENERIC_READ, _SHARE_ALL, None, _OPEN_EXISTING, _FLAG_NO_BUFFERING, None)
    if handle in (None, 0, _INVALID_HANDLE):
        raise last_error()
    _CloseHandle(handle)


def skip_indexing(folder: str) -> None:
    """Keep Windows Search out of a folder made here."""
    attributes = _GetFileAttributesW(folder)
    if attributes != _INVALID_ATTRIBUTES:
        _SetFileAttributesW(folder, attributes | _NOT_CONTENT_INDEXED)


def keep_rights(_source: str, _target: str) -> None:
    """A file on Windows takes its permissions from its folder."""


def private_folder(folder: str) -> str:
    """Make a folder of this user's own; Windows' profile folders are closed to other accounts already."""
    os.makedirs(folder, exist_ok=True)
    return folder


def settings_folder() -> str:
    """%APPDATA%\\gfgLock: the installed app's settings and logs."""
    return os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "gfgLock")


def local_folder() -> str:
    """%LOCALAPPDATA%\\gfgLock: what stays on this PC (the list of vaults, downloads, open copies)."""
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
    return os.path.join(base, "gfgLock")


def program_environment() -> dict[str, str]:
    """The environment for another program: this process's own."""
    return dict(os.environ)


def process_of(pid: int) -> int:
    """Windows names the process itself in what it passes on."""
    return pid


def drive_of(path: str) -> str:
    """The drive or network share of a path: 'D:' or '\\\\server\\share'."""
    return os.path.splitdrive(os.path.abspath(path))[0].upper() or os.path.abspath(path)


def available_memory() -> int | None:
    """Free physical memory in bytes, or None when Windows can't report it."""
    status = _MemoryStatus()
    status.dwLength = ctypes.sizeof(_MemoryStatus)
    return int(status.ullAvailPhys) if _GlobalMemoryStatusEx(ctypes.byref(status)) else None


# ── Marks ─────────────────────────────────────────────────────────────

class Mark:
    """A name held by this process until release(): a named mutex of this sign-in session, which Windows
    frees when the process ends, however it ends. `first` says that nobody else held it."""

    def __init__(self, name: str) -> None:
        ctypes.set_last_error(0)
        handle = _CreateMutexW(None, False, f"Local\\{name}")
        error = ctypes.get_last_error()
        if not handle:
            raise ctypes.WinError(error)
        self._handle: int | None = handle
        self.first = error != _ERROR_ALREADY_EXISTS

    def release(self) -> None:
        if self._handle is not None:
            _CloseHandle(self._handle)
            self._handle = None

    @staticmethod
    def held(name: str) -> bool:
        """True while some process of this session holds the name."""
        handle = _OpenMutexW(_SYNCHRONIZE, False, f"Local\\{name}")
        if handle:
            _CloseHandle(handle)
        return bool(handle)


# Handles of APP_MUTEXES, open until the process exits or release_app_marks().
_app_mutexes: list[int] = []


def note_program() -> None:
    """Nothing to write: the installers note where gfgLock is in the registry."""


def hold_app_marks() -> list[OSError]:
    """Create the mutexes the installers check (AppMutex) and keep them until this process exits; returns
    what went wrong.

    Creating the Global one can be refused in some sessions; the installers then see the other one.
    """
    problems = []
    descriptor = wintypes.LPVOID()
    if not _ConvertSddl(_APP_MUTEX_SDDL, _SDDL_REVISION_1, ctypes.byref(descriptor), None):
        problems.append(last_error())
    attributes = _SecurityAttributes(ctypes.sizeof(_SecurityAttributes), descriptor, False)
    security = ctypes.cast(ctypes.pointer(attributes), wintypes.LPVOID) if descriptor else None
    try:
        for name in APP_MUTEXES:
            # Asking only for SYNCHRONIZE (all the access rules grant) also opens one that another
            # gfgLock window or session made; CreateMutexW would ask for full access and be refused.
            handle = _CreateMutexExW(security, name, 0, _SYNCHRONIZE)
            if handle:
                _app_mutexes.append(handle)
            else:
                problems.append(last_error())
    finally:
        if descriptor:
            _LocalFree(descriptor)
    return problems


def release_app_marks() -> None:
    """Let go of the installer mutexes early: an update's installer waits for them as gfgLock exits."""
    while _app_mutexes:
        _CloseHandle(_app_mutexes.pop())


# ── Processes ─────────────────────────────────────────────────────────

def hold_process(pid: int) -> int:
    """A handle on a running process, which keeps its id from being given to another; 0 when there is none."""
    return _OpenProcess(_QUERY | _SYNCHRONIZE, False, pid) or 0 if pid > 0 else 0


def let_go(process: int) -> None:
    _CloseHandle(process)


def is_running(process: int) -> bool:
    return _WaitForSingleObject(process, 0) == _WAIT_TIMEOUT


def started_at(process: int) -> int:
    """When a process started, in 100 ns; 0 when unknown."""
    created, *rest = (wintypes.FILETIME() for _ in range(4))
    if not _GetProcessTimes(process, ctypes.byref(created), *map(ctypes.byref, rest)):
        return 0
    return created.dwHighDateTime << 32 | created.dwLowDateTime


def parent_of(process: int) -> int:
    """The id of the process that started this one; 0 when unknown."""
    about = _BasicInformation()
    failed = _NtQueryInformationProcess(process, 0, ctypes.byref(about), ctypes.sizeof(about), None)
    return 0 if failed else int(about.parent)


def program_of(process: int) -> str:
    """The name of a process's exe file; "" when unknown."""
    length = wintypes.DWORD(32768)
    path = ctypes.create_unicode_buffer(length.value)
    if not _QueryFullProcessImageNameW(process, 0, path, ctypes.byref(length)):
        return ""
    return path.value.rpartition("\\")[2].casefold()


def window_program(executable: str) -> str:
    """The program that opens the app's window, from the command line's: gfgLock.exe one folder above
    bin\\gfglock.exe, or the one exe of a portable copy, which is both."""
    folder, name = os.path.split(executable)
    if os.path.basename(folder).lower() != "bin":
        return executable
    return os.path.join(os.path.dirname(folder), "gfgLock" + os.path.splitext(name)[1])


def launch_arguments() -> list[str]:
    """The arguments this program was started with, from Windows' own Unicode command line."""
    get_command_line = ctypes.WinDLL("kernel32").GetCommandLineW
    get_command_line.argtypes = []
    get_command_line.restype = wintypes.LPCWSTR
    split = ctypes.WinDLL("shell32", use_last_error=True).CommandLineToArgvW
    split.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_int)]
    split.restype = ctypes.POINTER(wintypes.LPWSTR)
    free = ctypes.WinDLL("kernel32").LocalFree
    free.argtypes = [ctypes.c_void_p]
    free.restype = ctypes.c_void_p
    count = ctypes.c_int()
    argv = split(get_command_line(), ctypes.byref(count))
    if not argv:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return [str(argv[i]) for i in range(1, count.value)]
    finally:
        free(argv)


_HIDDEN_SYSTEM = stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM


def protected_folders() -> list[str]:
    """Windows, the program folders, ProgramData, and the profile's AppData."""
    folders = [os.environ.get(name, "") for name in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramData")]
    profile = os.environ.get("USERPROFILE", "")
    if profile:
        folders.append(os.path.join(profile, "AppData"))
    return folders


def is_system_file(info: os.stat_result) -> bool:
    """True for a file marked System."""
    return bool(info.st_file_attributes & stat.FILE_ATTRIBUTE_SYSTEM)


def is_system_folder(_name: str, info: os.stat_result) -> bool:
    """True for a folder marked Hidden and System, such as a drive's Recycle Bin."""
    return info.st_file_attributes & _HIDDEN_SYSTEM == _HIDDEN_SYSTEM
