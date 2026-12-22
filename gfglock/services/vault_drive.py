# vault_drive.py - an unlocked vault as a drive in File Explorer, through WinFsp
#
# WinFsp (https://winfsp.dev, installed once per PC) lets a program serve a file system from user
# mode. This module loads its DLL with ctypes and answers its callbacks from the vault: names and
# folders come from the vault's index, and file content is read and written through Blob, which
# decrypts and encrypts 64 KiB chunks. Nothing decrypted is written to the disk. The structures
# below mirror WinFsp's fsctl.h and winfsp.h (2.x); their sizes are checked at load.
#
# WinFsp calls back from its own threads. Every callback catches its errors and answers with an
# NTSTATUS, since an exception can't cross back into WinFsp.
#
# Only what a person does keeps the vault awake (its auto-lock deadline): creating, writing,
# renaming, or deleting files, and reading a file's content past READ_ACTIVITY_BYTES. File Explorer
# lists folders, reads details, and makes thumbnails on its own whenever a window shows the drive,
# so folder listings, opens, and short reads don't count.
#
# gfgLock itself never opens files through its own drive: its callbacks need Python's GIL, so a
# handle this process opened on the drive and closed while holding the GIL would wait on itself.
# The app reads and writes a vault through UnlockedVault instead; other programs use the drive.

from __future__ import annotations

import ctypes
import os
import shutil
import sys
import threading
import time
from collections.abc import Callable
from ctypes import POINTER, Structure, c_uint8, c_uint16, c_uint32, c_uint64, c_void_p, c_wchar_p
from dataclasses import replace

from gfglock.core.vault.blob import Blob, BlobError
from gfglock.core.vault.index import Entry, VaultPathError, clean_path
from gfglock.core.vault.vault import UnlockedVault, VaultError
from gfglock.utils.logging import write_log

if sys.platform == "win32":
    import winreg

# ── NTSTATUS codes and flags ──────────────────────────────────────────

STATUS_SUCCESS = 0x00000000
STATUS_BUFFER_OVERFLOW = 0x80000005
STATUS_INVALID_PARAMETER = 0xC000000D
STATUS_END_OF_FILE = 0xC0000011
STATUS_ACCESS_DENIED = 0xC0000022
STATUS_OBJECT_NAME_INVALID = 0xC0000033
STATUS_OBJECT_NAME_NOT_FOUND = 0xC0000034
STATUS_OBJECT_NAME_COLLISION = 0xC0000035
STATUS_OBJECT_PATH_NOT_FOUND = 0xC000003A
STATUS_DATA_ERROR = 0xC000003E
STATUS_INSUFFICIENT_RESOURCES = 0xC000009A
STATUS_FILE_IS_A_DIRECTORY = 0xC00000BA
STATUS_DIRECTORY_NOT_EMPTY = 0xC0000101
STATUS_NOT_A_DIRECTORY = 0xC0000103
STATUS_UNEXPECTED_IO_ERROR = 0xC00000E9

FILE_DIRECTORY_FILE = 0x00000001
FILE_ATTRIBUTE_READONLY = 0x01
FILE_ATTRIBUTE_HIDDEN = 0x02
FILE_ATTRIBUTE_DIRECTORY = 0x10
FILE_ATTRIBUTE_ARCHIVE = 0x20
FILE_ATTRIBUTE_NORMAL = 0x80
INVALID_FILE_ATTRIBUTES = 0xFFFFFFFF
_KEPT_ATTRIBUTES = FILE_ATTRIBUTE_READONLY | FILE_ATTRIBUTE_HIDDEN | FILE_ATTRIBUTE_ARCHIVE
CLEANUP_DELETE = 0x01
CLEANUP_SET_LAST_WRITE_TIME = 0x40

_EPOCH_AS_FILETIME = 116444736000000000
# A handle that has read this much of a file is someone using it (a film playing, a document
# opening); less is Explorer's thumbnails and previews.
READ_ACTIVITY_BYTES = 1024 * 1024
# Access rights that let a handle change a file: locking waits for these handles to close.
_WRITE_ACCESS = 0x0002 | 0x0004 | 0x0010 | 0x0040 | 0x00010000 | 0x40000000  # data, append, EA, attrs, delete, GENERIC_WRITE
_SECTOR = 4096

# ── WinFsp structures ─────────────────────────────────────────────────


class VolumeParams(Structure):
    """FSP_FSCTL_VOLUME_PARAMS (504 bytes)."""

    _fields_ = [
        ("Version", c_uint16), ("SectorSize", c_uint16), ("SectorsPerAllocationUnit", c_uint16),
        ("MaxComponentLength", c_uint16), ("VolumeCreationTime", c_uint64), ("VolumeSerialNumber", c_uint32),
        ("TransactTimeout", c_uint32), ("IrpTimeout", c_uint32), ("IrpCapacity", c_uint32),
        ("FileInfoTimeout", c_uint32),
        ("CaseSensitiveSearch", c_uint32, 1), ("CasePreservedNames", c_uint32, 1), ("UnicodeOnDisk", c_uint32, 1),
        ("PersistentAcls", c_uint32, 1), ("ReparsePoints", c_uint32, 1), ("ReparsePointsAccessCheck", c_uint32, 1),
        ("NamedStreams", c_uint32, 1), ("HardLinks", c_uint32, 1), ("ExtendedAttributes", c_uint32, 1),
        ("ReadOnlyVolume", c_uint32, 1), ("PostCleanupWhenModifiedOnly", c_uint32, 1),
        ("PassQueryDirectoryPattern", c_uint32, 1), ("AlwaysUseDoubleBuffering", c_uint32, 1),
        ("PassQueryDirectoryFileName", c_uint32, 1), ("FlushAndPurgeOnCleanup", c_uint32, 1),
        ("DeviceControl", c_uint32, 1), ("UmFileContextIsUserContext2", c_uint32, 1),
        ("UmFileContextIsFullContext", c_uint32, 1), ("UmNoReparsePointsDirCheck", c_uint32, 1),
        ("UmReservedFlags", c_uint32, 5), ("AllowOpenInKernelMode", c_uint32, 1),
        ("CasePreservedExtendedAttributes", c_uint32, 1), ("WslFeatures", c_uint32, 1),
        ("DirectoryMarkerAsNextOffset", c_uint32, 1), ("RejectIrpPriorToTransact0", c_uint32, 1),
        ("SupportsPosixUnlinkRename", c_uint32, 1), ("PostDispositionWhenNecessaryOnly", c_uint32, 1),
        ("KmReservedFlags", c_uint32, 1),
        ("Prefix", ctypes.c_wchar * 192), ("FileSystemName", ctypes.c_wchar * 16),
        ("TimeoutValidFlags", c_uint32), ("VolumeInfoTimeout", c_uint32), ("DirInfoTimeout", c_uint32),
        ("SecurityTimeout", c_uint32), ("StreamInfoTimeout", c_uint32), ("EaTimeout", c_uint32),
        ("FsextControlCode", c_uint32), ("Reserved32", c_uint32 * 1), ("Reserved64", c_uint64 * 2),
    ]


class VolumeInfo(Structure):
    """FSP_FSCTL_VOLUME_INFO (88 bytes)."""

    _fields_ = [("TotalSize", c_uint64), ("FreeSize", c_uint64), ("VolumeLabelLength", c_uint16),
                ("VolumeLabel", ctypes.c_wchar * 32)]


class FileInfo(Structure):
    """FSP_FSCTL_FILE_INFO (72 bytes)."""

    _fields_ = [("FileAttributes", c_uint32), ("ReparseTag", c_uint32), ("AllocationSize", c_uint64),
                ("FileSize", c_uint64), ("CreationTime", c_uint64), ("LastAccessTime", c_uint64),
                ("LastWriteTime", c_uint64), ("ChangeTime", c_uint64), ("IndexNumber", c_uint64),
                ("HardLinks", c_uint32), ("EaSize", c_uint32)]


class DirInfo(Structure):
    """FSP_FSCTL_DIR_INFO without its trailing name (104 bytes)."""

    _fields_ = [("Size", c_uint16), ("FileInfo", FileInfo), ("Padding", c_uint8 * 24)]


NTSTATUS = c_uint32
PVOID = c_void_p
_FS = c_void_p
_P_FILE_INFO = POINTER(FileInfo)


def _proto(restype, *argtypes):
    return ctypes.CFUNCTYPE(restype, *argtypes)


_CALLBACKS = [
    ("GetVolumeInfo", _proto(NTSTATUS, _FS, POINTER(VolumeInfo))),
    ("SetVolumeLabel", _proto(NTSTATUS, _FS, c_wchar_p, POINTER(VolumeInfo))),
    ("GetSecurityByName", _proto(NTSTATUS, _FS, c_wchar_p, POINTER(c_uint32), PVOID, POINTER(ctypes.c_size_t))),
    ("Create", _proto(NTSTATUS, _FS, c_wchar_p, c_uint32, c_uint32, c_uint32, PVOID, c_uint64, POINTER(PVOID), _P_FILE_INFO)),
    ("Open", _proto(NTSTATUS, _FS, c_wchar_p, c_uint32, c_uint32, POINTER(PVOID), _P_FILE_INFO)),
    ("Overwrite", _proto(NTSTATUS, _FS, PVOID, c_uint32, c_uint8, c_uint64, _P_FILE_INFO)),
    ("Cleanup", _proto(None, _FS, PVOID, c_wchar_p, c_uint32)),
    ("Close", _proto(None, _FS, PVOID)),
    ("Read", _proto(NTSTATUS, _FS, PVOID, PVOID, c_uint64, c_uint32, POINTER(c_uint32))),
    ("Write", _proto(NTSTATUS, _FS, PVOID, PVOID, c_uint64, c_uint32, c_uint8, c_uint8, POINTER(c_uint32), _P_FILE_INFO)),
    ("Flush", _proto(NTSTATUS, _FS, PVOID, _P_FILE_INFO)),
    ("GetFileInfo", _proto(NTSTATUS, _FS, PVOID, _P_FILE_INFO)),
    ("SetBasicInfo", _proto(NTSTATUS, _FS, PVOID, c_uint32, c_uint64, c_uint64, c_uint64, c_uint64, _P_FILE_INFO)),
    ("SetFileSize", _proto(NTSTATUS, _FS, PVOID, c_uint64, c_uint8, _P_FILE_INFO)),
    ("CanDelete", _proto(NTSTATUS, _FS, PVOID, c_wchar_p)),
    ("Rename", _proto(NTSTATUS, _FS, PVOID, c_wchar_p, c_wchar_p, c_uint8)),
    ("GetSecurity", _proto(NTSTATUS, _FS, PVOID, PVOID, POINTER(ctypes.c_size_t))),
    ("SetSecurity", _proto(NTSTATUS, _FS, PVOID, c_uint32, PVOID)),
    ("ReadDirectory", _proto(NTSTATUS, _FS, PVOID, c_wchar_p, c_wchar_p, PVOID, c_uint32, POINTER(c_uint32))),
]


class Interface(Structure):
    """FSP_FILE_SYSTEM_INTERFACE: 64 function pointers, the ones this file system answers named."""

    _fields_ = [(name, proto) for name, proto in _CALLBACKS] + [("Unused", c_void_p * (64 - len(_CALLBACKS)))]


def _check_layout() -> None:
    sizes = {VolumeParams: 504, VolumeInfo: 88, FileInfo: 72, DirInfo: 104, Interface: 64 * 8}
    for struct_type, size in sizes.items():
        if ctypes.sizeof(struct_type) != size:
            raise AssertionError(f"{struct_type.__name__} is {ctypes.sizeof(struct_type)} bytes, not {size}")


# ── Finding WinFsp ────────────────────────────────────────────────────

class DriveError(RuntimeError):
    """The drive couldn't be mounted; the message suits the user."""


def winfsp_dll() -> str:
    """The path of WinFsp's DLL, or "" when WinFsp isn't installed."""
    if sys.platform != "win32":
        return ""
    for view in (winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WinFsp", 0, winreg.KEY_READ | view) as key:
                folder, _ = winreg.QueryValueEx(key, "InstallDir")
        except OSError:
            continue
        path = os.path.join(str(folder), "bin", "winfsp-x64.dll")
        if os.path.isfile(path):
            return path
    return ""


def winfsp_installed() -> bool:
    return bool(winfsp_dll())


_dll = None
_dll_lock = threading.Lock()


def _load() -> ctypes.CDLL:
    global _dll
    with _dll_lock:
        if _dll is None:
            path = winfsp_dll()
            if not path:
                raise DriveError("WinFsp isn't installed")
            _check_layout()
            dll = ctypes.CDLL(path)
            dll.FspFileSystemCreate.argtypes = [c_wchar_p, POINTER(VolumeParams), POINTER(Interface), POINTER(_FS)]
            dll.FspFileSystemCreate.restype = NTSTATUS
            dll.FspFileSystemSetMountPoint.argtypes = [_FS, c_wchar_p]
            dll.FspFileSystemSetMountPoint.restype = NTSTATUS
            dll.FspFileSystemStartDispatcher.argtypes = [_FS, c_uint32]
            dll.FspFileSystemStartDispatcher.restype = NTSTATUS
            dll.FspFileSystemStopDispatcher.argtypes = [_FS]
            dll.FspFileSystemStopDispatcher.restype = None
            dll.FspFileSystemDelete.argtypes = [_FS]
            dll.FspFileSystemDelete.restype = None
            dll.FspFileSystemAddDirInfo.argtypes = [PVOID, PVOID, c_uint32, POINTER(c_uint32)]
            dll.FspFileSystemAddDirInfo.restype = c_uint8
            _dll = dll
        return _dll


def free_letter(preferred: str) -> str:
    """The preferred drive letter when it is free, else the free letter nearest after it (then before)."""
    used = ctypes.windll.kernel32.GetLogicalDrives() if sys.platform == "win32" else 0
    letters = [chr(c) for c in range(ord("D"), ord("Z") + 1)]
    start = letters.index(preferred.upper()) if preferred.upper() in letters else len(letters) - 1
    for letter in letters[start:] + letters[:start][::-1]:
        if not used & (1 << (ord(letter) - ord("A"))):
            return letter
    raise DriveError("no drive letter is free")


def _filetime(ns: int) -> int:
    return max(0, ns // 100 + _EPOCH_AS_FILETIME)


def _ns(filetime: int) -> int:
    return (filetime - _EPOCH_AS_FILETIME) * 100


def _current_user_sid() -> str:
    """This process's user SID as text (S-1-5-21-...)."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel.GetCurrentProcess.restype = c_void_p
    kernel.CloseHandle.argtypes = [c_void_p]
    kernel.LocalFree.argtypes = [c_void_p]
    advapi.OpenProcessToken.argtypes = [c_void_p, c_uint32, POINTER(c_void_p)]
    advapi.GetTokenInformation.argtypes = [c_void_p, ctypes.c_int, c_void_p, c_uint32, POINTER(c_uint32)]
    advapi.ConvertSidToStringSidW.argtypes = [c_void_p, POINTER(c_wchar_p)]
    token = c_void_p()
    if not advapi.OpenProcessToken(kernel.GetCurrentProcess(), 0x0008, ctypes.byref(token)):  # TOKEN_QUERY
        raise DriveError("the drive's permissions couldn't be set up")
    try:
        size = c_uint32()
        advapi.GetTokenInformation(token, 1, None, 0, ctypes.byref(size))  # TokenUser: asks for the size
        buffer = ctypes.create_string_buffer(size.value)
        if not advapi.GetTokenInformation(token, 1, buffer, size, ctypes.byref(size)):
            raise DriveError("the drive's permissions couldn't be set up")
    finally:
        kernel.CloseHandle(token)
    text = c_wchar_p()
    if not advapi.ConvertSidToStringSidW(c_void_p.from_buffer(buffer).value, ctypes.byref(text)):  # TOKEN_USER.Sid
        raise DriveError("the drive's permissions couldn't be set up")
    sid = str(text.value)
    kernel.LocalFree(text)
    return sid


def _security_descriptor() -> bytes:
    """A self-relative descriptor giving this user, SYSTEM, and Administrators full control."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel.LocalFree.argtypes = [c_void_p]
    advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [c_wchar_p, c_uint32, POINTER(c_void_p),
                                                                            POINTER(c_uint32)]
    sid = _current_user_sid()
    sddl = f"O:{sid}G:{sid}D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;FA;;;{sid})"
    descriptor = c_void_p()
    length = c_uint32()
    if not advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl, 1, ctypes.byref(descriptor),
                                                                       ctypes.byref(length)):
        raise DriveError("the drive's permissions couldn't be set up")
    data = ctypes.string_at(descriptor, length.value)
    kernel.LocalFree(descriptor)
    return data


# ── The file system ───────────────────────────────────────────────────

class _Open:
    """One open handle: a folder, or a file with the blob every handle to that file shares."""

    def __init__(self, path: str, is_dir: bool, blob: Blob | None, file_id: str = "", writable: bool = False) -> None:
        self.path = path
        self.is_dir = is_dir
        self.blob = blob
        self.file_id = file_id
        self.writable = writable  # opened with a right to change the file
        self.read_bytes = 0
        self.modified = False
        # Set at Cleanup, which comes when a program closes a handle that changed the file; a handle
        # that only read leaves at Close, once Windows' cache lets go of the file.
        self.cleaned_up = False


class VaultDrive:
    """Serves one unlocked vault as a drive letter until `unmount`."""

    def __init__(self, vault: UnlockedVault, letter: str, on_activity: Callable[[], None] | None = None) -> None:
        self.vault = vault
        self.letter = letter.upper()
        self._on_activity = on_activity or (lambda: None)
        self._opens: dict[int, _Open] = {}
        # One Blob per open file, shared by its handles so each sees the others' writes: id -> [blob, handles]
        self._blobs: dict[str, list] = {}
        self._next = 1
        self._lock = threading.RLock()
        self._fs = _FS()
        self._interface = Interface()
        self._descriptor = b""
        self._mounted = False
        self.last_activity = time.monotonic()

    @property
    def mount_point(self) -> str:
        return f"{self.letter}:"

    def open_file_count(self) -> int:
        """Files programs hold open on the drive with the right to change them; locking waits for these,
        since closing the drive under them could lose unsaved work. A file only being read doesn't count."""
        with self._lock:
            return sum(1 for item in self._opens.values()
                       if not item.is_dir and item.writable and not item.cleaned_up)

    # ── Mounting ──────────────────────────────────────────────────────

    def mount(self) -> None:
        dll = _load()
        self._descriptor = _security_descriptor()
        for name, proto in _CALLBACKS:
            setattr(self._interface, name, proto(self._guard(name, getattr(self, "_" + name))))
        params = VolumeParams()
        params.Version = ctypes.sizeof(VolumeParams)
        params.SectorSize = _SECTOR
        params.SectorsPerAllocationUnit = 1
        params.MaxComponentLength = 255
        params.VolumeCreationTime = _filetime(time.time_ns())
        params.VolumeSerialNumber = int(self.vault.vault_id[:8], 16)
        params.FileInfoTimeout = 1000
        # WinFsp's shortest wait for a request this process never answers; after it Windows gets an
        # error back instead of waiting on the drive.
        params.IrpTimeout = 60000
        params.CaseSensitiveSearch = 0
        params.CasePreservedNames = 1
        params.UnicodeOnDisk = 1
        params.PersistentAcls = 1
        # Cleanup only for handles that changed something. Posting it for every handle would deadlock
        # this process the moment its own Python closes a handle on the drive while holding the GIL
        # (os.listdir's FindClose does): the callback answering that close needs the GIL too.
        params.PostCleanupWhenModifiedOnly = 1
        params.UmFileContextIsUserContext2 = 1
        params.FileSystemName = "gfgLock"
        status = dll.FspFileSystemCreate("WinFsp.Disk", ctypes.byref(params), ctypes.byref(self._interface),
                                         ctypes.byref(self._fs))
        if status != STATUS_SUCCESS:
            raise DriveError(f"WinFsp couldn't create the drive (0x{status:08X})")
        status = dll.FspFileSystemSetMountPoint(self._fs, self.mount_point)
        if status != STATUS_SUCCESS:
            dll.FspFileSystemDelete(self._fs)
            raise DriveError(f"drive {self.mount_point} couldn't be used (0x{status:08X})")
        status = dll.FspFileSystemStartDispatcher(self._fs, 0)
        if status != STATUS_SUCCESS:
            dll.FspFileSystemDelete(self._fs)
            raise DriveError(f"the drive couldn't start (0x{status:08X})")
        self._mounted = True

    def unmount(self) -> None:
        """Remove the drive, close every file, and save the vault's index."""
        if self._mounted:
            dll = _load()
            dll.FspFileSystemStopDispatcher(self._fs)
            dll.FspFileSystemDelete(self._fs)
            self._mounted = False
        with self._lock:
            for item in self._opens.values():
                self._finish(item)
            for blob, _count in self._blobs.values():
                blob.close()
            self._opens.clear()
            self._blobs.clear()

    def _guard(self, name: str, method: Callable) -> Callable:
        silent = name in ("Cleanup", "Close")

        def call(*args):
            try:
                return method(*args)
            except (VaultError, VaultPathError) as error:
                return None if silent else _status_for(error)
            except BlobError as error:  # damaged, or an older copy put in a file's place
                write_log(f"Vault drive {name}: {error}", "critical")
                return None if silent else STATUS_DATA_ERROR
            except MemoryError:
                return None if silent else STATUS_INSUFFICIENT_RESOURCES
            except Exception:  # noqa: BLE001 - nothing may cross back into WinFsp
                return None if silent else STATUS_UNEXPECTED_IO_ERROR
        return call

    def _used(self) -> None:
        """Someone used the vault: its auto-lock deadline moves out (see the module comment)."""
        self.last_activity = time.monotonic()
        self._on_activity()

    # ── Helpers ───────────────────────────────────────────────────────

    @staticmethod
    def _path(file_name: str) -> str:
        return clean_path(file_name or "")

    def _entry(self, path: str) -> Entry | None:
        return self.vault.index.get(path)

    def _context(self, context: int) -> _Open:
        with self._lock:
            return self._opens[context]

    def _remember(self, item: _Open) -> int:
        with self._lock:
            handle = self._next
            self._next += 1
            self._opens[handle] = item
            return handle

    def _acquire(self, entry: Entry, blob: Blob | None = None) -> Blob:
        """The shared blob of an open file (opened on first use), counting one more handle."""
        with self._lock:
            held = self._blobs.get(entry.file_id)
            if held is None:
                held = self._blobs[entry.file_id] = [blob or self.vault.open_file(entry.path, writable=True), 0]
            held[1] += 1
            return held[0]

    def _release(self, item: _Open) -> None:
        """One handle less on a file; its blob closes with the last one."""
        with self._lock:
            held = self._blobs.get(item.file_id)
            item.blob = None
            if held is None:
                return
            held[1] -= 1
            if held[1] <= 0:
                held[0].close()
                del self._blobs[item.file_id]

    def _fill(self, info: FileInfo, entry: Entry, size: int | None = None) -> None:
        if entry.is_dir:
            info.FileAttributes = FILE_ATTRIBUTE_DIRECTORY | (entry.attributes & FILE_ATTRIBUTE_HIDDEN)
            info.FileSize = info.AllocationSize = 0
        else:
            info.FileAttributes = (entry.attributes & _KEPT_ATTRIBUTES) or FILE_ATTRIBUTE_NORMAL
            info.FileSize = entry.size if size is None else size
            info.AllocationSize = -(-info.FileSize // _SECTOR) * _SECTOR
        info.ReparseTag = 0
        info.CreationTime = _filetime(entry.ctime_ns)
        info.LastAccessTime = info.LastWriteTime = info.ChangeTime = _filetime(entry.mtime_ns)
        info.IndexNumber = int(entry.file_id[:15], 16) if entry.file_id else 0
        info.HardLinks = info.EaSize = 0

    def _fill_open(self, info_pointer, item: _Open) -> None:
        entry = self._entry(item.path)
        if entry is None:
            raise VaultError("that item isn't in the vault any more")
        self._fill(info_pointer.contents, entry, item.blob.size if item.blob is not None else None)

    def _finish(self, item: _Open) -> None:
        """Record a modified file's new size and time in the index."""
        if item.modified and item.blob is not None:
            entry = self._entry(item.path)
            if entry is not None:
                item.blob.flush()
                self.vault.set_entry(replace(entry, size=item.blob.size, version=item.blob.version,
                                             mtime_ns=time.time_ns()))
            item.modified = False

    def _copy_descriptor(self, buffer, size_pointer) -> int:
        if size_pointer:
            needed = len(self._descriptor)
            room = size_pointer[0]
            size_pointer[0] = needed
            if buffer:
                if room < needed:
                    return STATUS_BUFFER_OVERFLOW
                ctypes.memmove(buffer, self._descriptor, needed)
        return STATUS_SUCCESS

    # ── Callbacks ─────────────────────────────────────────────────────

    def _GetVolumeInfo(self, _fs, info_pointer):
        usage = shutil.disk_usage(self.vault.folder)
        info = info_pointer.contents
        info.TotalSize, info.FreeSize = usage.total, usage.free
        label = self.vault.name[:32]
        info.VolumeLabel = label
        info.VolumeLabelLength = len(label.encode("utf-16-le"))
        return STATUS_SUCCESS

    def _SetVolumeLabel(self, _fs, _label, info_pointer):
        return self._GetVolumeInfo(_fs, info_pointer)

    def _GetSecurityByName(self, _fs, file_name, attributes_pointer, descriptor, size_pointer):
        path = self._path(file_name)
        entry = self._entry(path)
        if entry is None:
            parent = self._entry(path.rpartition("/")[0])
            return STATUS_OBJECT_NAME_NOT_FOUND if parent is not None and parent.is_dir else STATUS_OBJECT_PATH_NOT_FOUND
        if attributes_pointer:
            info = FileInfo()
            self._fill(info, entry)
            attributes_pointer[0] = info.FileAttributes
        return self._copy_descriptor(descriptor, size_pointer)

    def _Create(self, _fs, file_name, create_options, _access, attributes, _descriptor, _allocation, context_pointer,
                info_pointer):
        self._used()
        path = self._path(file_name)
        if not path:
            return STATUS_OBJECT_NAME_COLLISION
        if self._entry(path) is not None:
            return STATUS_OBJECT_NAME_COLLISION
        parent = self._entry(path.rpartition("/")[0])
        if parent is None:
            return STATUS_OBJECT_PATH_NOT_FOUND
        if not parent.is_dir:
            return STATUS_NOT_A_DIRECTORY
        if create_options & FILE_DIRECTORY_FILE:
            entry = self.vault.make_folder(path)
            item = _Open(entry.path, True, None)
        else:
            entry, blob = self.vault.create_file(path, attributes & _KEPT_ATTRIBUTES)
            item = _Open(entry.path, False, self._acquire(entry, blob), entry.file_id, writable=True)
        context_pointer[0] = self._remember(item)
        self._fill(info_pointer.contents, entry)
        return STATUS_SUCCESS

    def _Open(self, _fs, file_name, create_options, access, context_pointer, info_pointer):
        path = self._path(file_name)
        entry = self._entry(path)
        if entry is None:
            return STATUS_OBJECT_NAME_NOT_FOUND
        if create_options & FILE_DIRECTORY_FILE and not entry.is_dir:
            return STATUS_NOT_A_DIRECTORY
        blob = None if entry.is_dir else self._acquire(entry)
        context_pointer[0] = self._remember(_Open(entry.path, entry.is_dir, blob, entry.file_id,
                                                  writable=bool(access & _WRITE_ACCESS)))
        self._fill(info_pointer.contents, entry, blob.size if blob is not None else None)
        return STATUS_SUCCESS

    def _Overwrite(self, _fs, context, attributes, replace_attributes, _allocation, info_pointer):
        self._used()
        item = self._context(context)
        if item.blob is None:
            return STATUS_FILE_IS_A_DIRECTORY
        item.blob.truncate(0)
        item.modified = True
        entry = self._entry(item.path)
        if entry is not None:
            kept = attributes & _KEPT_ATTRIBUTES
            new_attributes = kept if replace_attributes else (entry.attributes | kept)
            self.vault.set_entry(replace(entry, size=0, version=item.blob.version, mtime_ns=time.time_ns(),
                                         attributes=new_attributes))
        self._fill_open(info_pointer, item)
        return STATUS_SUCCESS

    def _Cleanup(self, _fs, context, _file_name, flags):
        item = self._context(context)
        item.cleaned_up = True
        if flags & CLEANUP_DELETE:
            self._used()
            # Windows deletes on the last handle's cleanup; the blob must be closed before its file goes.
            with self._lock:
                held = self._blobs.pop(item.file_id, None)
                if held is not None:
                    held[0].close()
                for other in self._opens.values():
                    if other.file_id and other.file_id == item.file_id:
                        other.blob = None
            item.modified = False
            self.vault.remove(item.path)
            return None
        if flags & CLEANUP_SET_LAST_WRITE_TIME:
            item.modified = item.modified or item.blob is not None
        self._finish(item)
        return None

    def _Close(self, _fs, context):
        with self._lock:
            item = self._opens.pop(context, None)
        if item is not None:
            self._finish(item)
            self._release(item)
        return None

    def _Read(self, _fs, context, buffer, offset, length, transferred_pointer):
        item = self._context(context)
        if item.blob is None:
            return STATUS_FILE_IS_A_DIRECTORY
        if offset >= item.blob.size:
            transferred_pointer[0] = 0
            return STATUS_END_OF_FILE
        data = item.blob.read(offset, length)
        ctypes.memmove(buffer, data, len(data))
        transferred_pointer[0] = len(data)
        item.read_bytes += len(data)
        if item.read_bytes >= READ_ACTIVITY_BYTES:
            self._used()
        return STATUS_SUCCESS

    def _Write(self, _fs, context, buffer, offset, length, to_end, constrained, transferred_pointer, info_pointer):
        self._used()
        item = self._context(context)
        if item.blob is None:
            return STATUS_FILE_IS_A_DIRECTORY
        size = item.blob.size
        if constrained:
            if offset >= size:
                transferred_pointer[0] = 0
                self._fill_open(info_pointer, item)
                return STATUS_SUCCESS
            length = min(length, size - offset)
        if to_end:
            offset = size
        item.blob.write(offset, ctypes.string_at(buffer, length))
        item.modified = True
        transferred_pointer[0] = length
        self._fill_open(info_pointer, item)
        return STATUS_SUCCESS

    def _Flush(self, _fs, context, info_pointer):
        if not context:
            return STATUS_SUCCESS  # the whole volume: each file flushes as it closes
        item = self._context(context)
        self._finish(item)
        if info_pointer:
            self._fill_open(info_pointer, item)
        return STATUS_SUCCESS

    def _GetFileInfo(self, _fs, context, info_pointer):
        self._fill_open(info_pointer, self._context(context))
        return STATUS_SUCCESS

    def _SetBasicInfo(self, _fs, context, attributes, creation, _access, write, _change, info_pointer):
        item = self._context(context)
        entry = self._entry(item.path)
        if entry is None:
            return STATUS_OBJECT_NAME_NOT_FOUND
        if attributes != INVALID_FILE_ATTRIBUTES:
            entry = replace(entry, attributes=attributes & _KEPT_ATTRIBUTES)
        if creation:
            entry = replace(entry, ctime_ns=_ns(creation))
        if write:
            entry = replace(entry, mtime_ns=_ns(write))
        self.vault.set_entry(entry)
        self._fill_open(info_pointer, item)
        return STATUS_SUCCESS

    def _SetFileSize(self, _fs, context, new_size, allocation_only, info_pointer):
        self._used()
        item = self._context(context)
        if item.blob is None:
            return STATUS_FILE_IS_A_DIRECTORY
        if not allocation_only or new_size < item.blob.size:
            item.blob.truncate(new_size)
            item.modified = True
        self._fill_open(info_pointer, item)
        return STATUS_SUCCESS

    def _CanDelete(self, _fs, context, _file_name):
        item = self._context(context)
        if not item.path:
            return STATUS_ACCESS_DENIED
        if item.is_dir and self.vault.index.children(item.path):
            return STATUS_DIRECTORY_NOT_EMPTY
        return STATUS_SUCCESS

    def _Rename(self, _fs, context, _file_name, new_file_name, replace_if_exists):
        self._used()
        item = self._context(context)
        new_path = self._path(new_file_name)
        existing = self._entry(new_path)
        if existing is not None and existing.path.casefold() != item.path.casefold():
            if not replace_if_exists or existing.is_dir:
                return STATUS_ACCESS_DENIED if existing.is_dir else STATUS_OBJECT_NAME_COLLISION
            self.vault.remove(existing.path)
        old_path = item.path
        self.vault.rename(old_path, new_path)
        with self._lock:  # other handles to the moved item (or to things inside a moved folder) follow it
            for other in self._opens.values():
                if other.path.casefold() == old_path.casefold():
                    other.path = new_path
                elif other.path.casefold().startswith(old_path.casefold() + "/"):
                    other.path = new_path + other.path[len(old_path):]
        return STATUS_SUCCESS

    def _GetSecurity(self, _fs, _context, descriptor, size_pointer):
        return self._copy_descriptor(descriptor, size_pointer)

    def _SetSecurity(self, _fs, _context, _information, _descriptor):
        return STATUS_SUCCESS  # the vault keeps one descriptor for everything; programs may still ask

    def _ReadDirectory(self, _fs, context, _pattern, marker, buffer, length, transferred_pointer):
        item = self._context(context)
        if not item.is_dir:
            return STATUS_NOT_A_DIRECTORY
        dll = _load()
        entries: list[tuple[str, Entry]] = []
        if item.path:
            here = self._entry(item.path) or Entry(item.path, "dir")
            parent = self._entry(item.path.rpartition("/")[0]) or Entry("", "dir")
            entries += [(".", here), ("..", parent)]
        entries += [(child.name, child) for child in self.vault.index.children(item.path)]
        entries.sort(key=lambda pair: (pair[0] not in (".", ".."), pair[0].casefold()))
        if marker:
            after = marker.casefold()
            special = marker in (".", "..")
            entries = [pair for pair in entries
                       if (special and (pair[0] not in (".", "..") or (marker == "." and pair[0] == "..")))
                       or (not special and pair[0] not in (".", "..") and pair[0].casefold() > after)]
        for name, entry in entries:
            encoded = name.encode("utf-16-le")
            raw = ctypes.create_string_buffer(ctypes.sizeof(DirInfo) + len(encoded))
            info = DirInfo.from_buffer(raw)
            info.Size = ctypes.sizeof(DirInfo) + len(encoded)
            self._fill(info.FileInfo, entry)
            ctypes.memmove(ctypes.addressof(raw) + ctypes.sizeof(DirInfo), encoded, len(encoded))
            if not dll.FspFileSystemAddDirInfo(raw, buffer, length, transferred_pointer):
                return STATUS_SUCCESS  # the buffer is full; WinFsp asks again from the last name
        dll.FspFileSystemAddDirInfo(None, buffer, length, transferred_pointer)
        return STATUS_SUCCESS


def _status_for(error: Exception) -> int:
    text = str(error)
    if "isn't in the vault" in text:
        return STATUS_OBJECT_NAME_NOT_FOUND
    if "already there" in text:
        return STATUS_OBJECT_NAME_COLLISION
    if "can't be used as a name" in text:
        return STATUS_OBJECT_NAME_INVALID
    if "inside itself" in text:
        return STATUS_INVALID_PARAMETER
    return STATUS_ACCESS_DENIED


def mount(vault: UnlockedVault, preferred_letter: str, on_activity: Callable[[], None] | None = None) -> VaultDrive:
    """Mount the vault on the preferred letter (or the nearest free one); DriveError when it can't."""
    if not winfsp_installed():
        raise DriveError("WinFsp isn't installed")
    drive = VaultDrive(vault, free_letter(preferred_letter), on_activity)
    drive.mount()
    return drive


__all__ = ["DriveError", "VaultDrive", "free_letter", "mount", "winfsp_dll", "winfsp_installed"]
