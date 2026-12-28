# linux.py - the Linux side of gfglock.system (the standard library only)

from __future__ import annotations

import ctypes
import errno
import fcntl
import os
import re
import select
import stat
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager

assert sys.platform != "win32"  # tells pyright whose code this is

# What a program that was let into a vault reads it with, beside itself (services/vault_access.py).
HELPERS = frozenset({"ffmpeg", "ffprobe"})

_AT_FDCWD = -100
_RENAME_NOREPLACE = 1
_PRIVATE = 0o700
_CLOCK_TICKS = os.sysconf("SC_CLK_TCK")
_libc = ctypes.CDLL(None, use_errno=True)


# ── Files ─────────────────────────────────────────────────────────────

def check_removable(path: str) -> None:
    """Raise the OSError that deleting this file would meet. Linux deletes a file that is open, so what
    counts is the folder: whether it can be changed, and in a shared one whose file this is."""
    folder = os.path.dirname(os.path.abspath(path))
    if not os.access(folder, os.W_OK | os.X_OK):
        raise PermissionError(errno.EACCES, os.strerror(errno.EACCES), path)
    about = os.stat(folder)
    if about.st_mode & stat.S_ISVTX and os.geteuid() not in (0, about.st_uid, os.lstat(path).st_uid):
        raise PermissionError(errno.EPERM, os.strerror(errno.EPERM), path)


def rename_new(source: str, target: str) -> None:
    """Rename a file; FileExistsError when the target is there, which a plain rename would replace."""
    # Absent from a C library older than any gfgLock runs on, and unknown to some file systems (EINVAL).
    result = _libc.renameat2(_AT_FDCWD, os.fsencode(source), _AT_FDCWD, os.fsencode(target), _RENAME_NOREPLACE)
    if result == 0:
        return
    code = ctypes.get_errno()
    if code not in (errno.EINVAL, errno.ENOSYS, errno.ENOTSUP):
        raise OSError(code, os.strerror(code), source, None, target)
    # The name is claimed first: making a file that must be new is atomic everywhere.
    os.close(os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_CLOEXEC, 0o600))
    try:
        os.rename(source, target)
    except OSError:
        os.unlink(target)
        raise


def sync_folder(folder: str) -> None:
    """Write a folder's list of names to the disk: a new name isn't safe from a power cut before."""
    handle = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        os.fsync(handle)
    except OSError as error:
        if error.errno not in (errno.EINVAL, errno.ENOTSUP):  # a file system that has no such thing
            raise
    finally:
        os.close(handle)


def copy_download_mark(_source: str, _target: str) -> None:
    """Linux has no mark that guards a downloaded file."""


def open_unbuffered(path: str) -> None:
    """Drop what the system's cache holds of a file."""
    with open(path, "rb") as reader:
        os.posix_fadvise(reader.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)


def skip_indexing(folder: str) -> None:
    """Keep GNOME's file search out of a folder made here (KDE's leaves folders starting with a dot out)."""
    with open(os.path.join(folder, ".trackerignore"), "a", encoding="ascii"):
        pass


def keep_rights(source: str, target: str) -> None:
    """Give the target the source's permissions (who may read it, and whether it runs), but no set-user bits."""
    os.chmod(target, stat.S_IMODE(os.stat(source).st_mode) & 0o777)


def name_length(name: str) -> int:
    """The length of a file name as the 255 limit counts it: in bytes."""
    return len(os.fsencode(name))


def name_problem(name: str) -> bool:
    """True for a name no file here can have."""
    return "/" in name or "\0" in name


def clean_name(name: str) -> str:
    """A name from another system made fit for Linux."""
    return name.replace("/", "_").replace("\0", "_")


def private_folder(folder: str) -> str:
    """Make a folder closed to other accounts, or close the one that is there."""
    os.makedirs(folder, mode=_PRIVATE, exist_ok=True)
    if stat.S_IMODE(os.stat(folder).st_mode) & 0o077:
        os.chmod(folder, _PRIVATE)
    return folder


def _xdg(variable: str, *default: str) -> str:
    """One of the desktop's standard folders; a relative path in the variable is ignored, as its rules say."""
    value = os.environ.get(variable, "")
    return value if os.path.isabs(value) else os.path.join(os.path.expanduser("~"), *default)


def settings_folder() -> str:
    """~/.config/gfgLock: the app's settings and logs."""
    return os.path.join(_xdg("XDG_CONFIG_HOME", ".config"), "gfgLock")


def local_folder() -> str:
    """~/.local/share/gfgLock: the list of vaults, downloads, and open copies."""
    return os.path.join(_xdg("XDG_DATA_HOME", ".local", "share"), "gfgLock")


def runtime_folder() -> str:
    """This user's folder for what lives only while the PC is on: marks and the window's socket."""
    base = os.environ.get("XDG_RUNTIME_DIR", "")
    if os.path.isabs(base) and os.path.isdir(base) and os.stat(base).st_uid == os.geteuid():
        return private_folder(os.path.join(base, "gfgLock"))
    folder = os.path.join(tempfile.gettempdir(), f"gfgLock-{os.geteuid()}")
    try:
        os.mkdir(folder, _PRIVATE)
    except FileExistsError:
        about = os.lstat(folder)
        # Anyone can make a folder of this name in /tmp.
        if not stat.S_ISDIR(about.st_mode) or about.st_uid != os.geteuid() or about.st_mode & 0o077:
            raise PermissionError(errno.EACCES, "the folder belongs to someone else", folder) from None
    return folder


def program_environment() -> dict[str, str]:
    """The environment for a program of the system: this app's packages change where libraries are found
    (PyInstaller keeps the old value beside it), which another program must not inherit."""
    environment = dict(os.environ)
    for name in ("LD_LIBRARY_PATH", "LD_PRELOAD", "QT_PLUGIN_PATH", "QML2_IMPORT_PATH"):
        original = environment.pop(f"{name}_ORIG", None)
        if getattr(sys, "frozen", False):
            environment.pop(name, None)
            if original:
                environment[name] = original
    for name in ("APPDIR", "APPIMAGE", "ARGV0", "OWD"):  # they name this app's AppImage
        environment.pop(name, None)
    return environment


def drive_of(path: str) -> str:
    """The folder the path's drive is mounted at, such as / or /home."""
    folder = os.path.realpath(path)
    while not os.path.ismount(folder):
        folder = os.path.dirname(folder)
    return folder


def available_memory() -> int | None:
    """Memory in bytes that programs can still have, or None when it can't be read."""
    try:
        with open("/proc/meminfo", encoding="ascii") as reader:
            for line in reader:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    return None


# ── Marks ─────────────────────────────────────────────────────────────

@contextmanager
def _marks_guarded() -> Iterator[str]:
    """The folder of the marks, while nobody else takes or looks at one."""
    folder = private_folder(os.path.join(runtime_folder(), "marks"))
    guard = os.open(os.path.join(folder, "guard"), os.O_CREAT | os.O_RDWR | os.O_CLOEXEC, 0o600)
    try:
        fcntl.flock(guard, fcntl.LOCK_EX)
        yield folder
    finally:
        os.close(guard)


def _file_name(name: str) -> str:
    return name.replace("/", "_")


class Mark:
    """A name held by this process until release(): a lock on a small file, which Linux frees when the
    process ends, however it ends. `first` says that nobody else held it."""

    def __init__(self, name: str) -> None:
        with _marks_guarded() as folder:
            handle = os.open(os.path.join(folder, _file_name(name)), os.O_CREAT | os.O_RDWR | os.O_CLOEXEC, 0o600)
            self.first = _take(handle)
            fcntl.flock(handle, fcntl.LOCK_SH)  # everyone who holds the name shares the lock
        self._handle: int | None = handle

    def release(self) -> None:
        if self._handle is not None:
            os.close(self._handle)
            self._handle = None

    @staticmethod
    def held(name: str) -> bool:
        """True while some process of this user holds the name."""
        with _marks_guarded() as folder:
            try:
                handle = os.open(os.path.join(folder, _file_name(name)), os.O_RDWR | os.O_CLOEXEC)
            except FileNotFoundError:
                return False
            try:
                return not _take(handle)
            finally:
                os.close(handle)


def _take(handle: int) -> bool:
    """Lock a mark's file for this process alone; False when another one holds it."""
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except BlockingIOError:
        return False


def hold_app_marks() -> list[OSError]:
    """Nothing to hold: no installer on Linux waits for the app to close."""
    return []


def release_app_marks() -> None:
    """Nothing was held."""


# ── Processes ─────────────────────────────────────────────────────────

def hold_process(pid: int) -> int:
    """A handle that stays on this running process, whoever gets its id later; 0 when there is none.
    A thread's id stands for its process."""
    if pid <= 0:
        return 0
    try:
        return os.pidfd_open(process_of(pid))
    except OSError:
        return 0


def process_of(pid: int) -> int:
    """The process a thread belongs to (itself for a process); the kernel names threads in its requests."""
    try:
        with open(f"/proc/{pid}/status", encoding="utf-8", errors="replace") as reader:
            for line in reader:
                if line.startswith("Tgid:"):
                    return int(line.split()[1])
    except (OSError, ValueError, IndexError):
        pass
    return pid


def let_go(process: int) -> None:
    os.close(process)


def is_running(process: int) -> bool:
    poller = select.poll()
    poller.register(process, select.POLLIN)  # readable once the process has ended
    return not poller.poll(0)


def pid_of(process: int) -> int:
    """The id of the process a handle is on; 0 once it is gone."""
    try:
        with open(f"/proc/self/fdinfo/{process}", encoding="ascii") as reader:
            for line in reader:
                if line.startswith("Pid:"):
                    return max(0, int(line.split()[1]))
    except (OSError, ValueError, IndexError):
        pass
    return 0


def _stat_fields(process: int) -> list[str]:
    """/proc/<pid>/stat after the program's name, which may hold spaces and brackets itself."""
    pid = pid_of(process)
    try:
        with open(f"/proc/{pid}/stat", encoding="utf-8", errors="replace") as reader:
            fields = reader.read().rpartition(")")[2].split()
    except OSError:
        return []
    return fields if pid_of(process) == pid else []


def started_at(process: int) -> int:
    """When a process started, in 100 ns since the PC did; 0 when unknown."""
    fields = _stat_fields(process)
    return int(fields[19]) * 10_000_000 // _CLOCK_TICKS if len(fields) > 19 else 0


def parent_of(process: int) -> int:
    """The id of the process that started this one; 0 when unknown."""
    fields = _stat_fields(process)
    return int(fields[1]) if len(fields) > 1 else 0


def program_of(process: int) -> str:
    """The name of a process's program file; "" when unknown."""
    try:
        path = os.readlink(f"/proc/{pid_of(process)}/exe")
    except OSError:
        return ""
    return os.path.basename(path.removesuffix(" (deleted)")).casefold()


def window_program(executable: str) -> str:
    """The program that opens the app's window, from the command line's: the AppImage they came in, whose
    folder is gone once this command ends, or gfgLock beside gfglock."""
    return os.environ.get("APPIMAGE") or os.path.join(os.path.dirname(executable), "gfgLock")


def note_program() -> None:
    """Write down where the AppImage is: it can be anywhere, and Media Downloader looks here for it
    (gfgmd/services/gfglock_linux.py). A package's gfglock is on PATH, so it needs no note."""
    program = os.environ.get("APPIMAGE", "")
    if not os.environ.get("APPDIR") or not os.path.isfile(program):
        return
    note = os.path.join(private_folder(local_folder()), "program")
    with open(f"{note}.part", "w", encoding="utf-8", errors="surrogateescape") as writer:
        writer.write(program)
    os.replace(f"{note}.part", note)


def launch_arguments() -> list[str]:
    """The arguments this program was started with."""
    return sys.argv[1:]


# /run and /var are named by their parts: drives and shared documents appear under /run, and some
# distributions keep the home folders in /var/home.
_SYSTEM_FOLDERS = ("/bin", "/boot", "/dev", "/etc", "/lib", "/lib32", "/lib64", "/nix", "/opt", "/proc", "/run/dbus",
                   "/run/lock", "/run/systemd", "/run/udev", "/sbin", "/snap", "/sys", "/usr", "/var/cache",
                   "/var/lib", "/var/log", "/var/spool")
_HOME_FOLDERS = (".cache", ".config", ".gnupg", ".local", ".mozilla", ".pki", ".ssh", ".var", "snap")
_TRASH = re.compile(r"\.Trash(-\d+)?")


def protected_folders() -> list[str]:
    """The system's folders, and where programs keep their settings and keys in the home folder."""
    home = os.path.expanduser("~")
    return [*_SYSTEM_FOLDERS, *(os.path.join(home, name) for name in _HOME_FOLDERS)]


def is_system_file(_info: os.stat_result) -> bool:
    """Linux marks no files as its own."""
    return False


def is_system_folder(name: str, _info: os.stat_result) -> bool:
    """True for a drive's trash folder."""
    return _TRASH.fullmatch(name) is not None
