# vault_fuse.py - an unlocked vault served to other programs through FUSE, on Linux
#
# The kernel passes what programs ask of the mounted folder to this process through /dev/fuse, and
# this module answers by the rules of services/vault_serving.py. It speaks the kernel's own protocol
# (linux/fuse.h, version 7.31) instead of loading libfuse, whose library differs between
# distributions; the one thing it needs from the fuse3 package is fusermount3, which mounts for a
# program that isn't root. Without its allow_other option, the kernel turns every other user away,
# root included.
#
# An item the kernel knows has a number (_Node), and requests name items by it. In a vault that shows
# programs different things, the kernel may keep no names or details from one answer to the next: it
# would show one program's to another. The vault treats upper and lower case as one name; a lookup
# here must match the spelling, as programs on Linux expect, and a second spelling can't be made.
#
# A file deleted while a program has it open stays readable there until it is closed, as on any
# Linux file system.

from __future__ import annotations

import errno
import os
import select
import shutil
import socket
import stat
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from struct import Struct

from gfglock import system
from gfglock.core.vault.blob import Blob, BlobError
from gfglock.core.vault.index import Entry, VaultPathError, clean_path
from gfglock.core.vault.vault import UnlockedVault, VaultError
from gfglock.services.vault_access import VaultAccess
from gfglock.services.vault_serving import (FILE_ATTRIBUTE_READONLY, READ_ACTIVITY_BYTES, DriveError, OpenItem,
                                            VaultDrive)
from gfglock.utils.logging import reason, write_log

assert sys.platform != "win32"  # tells pyright whose code this is

# ── The kernel's protocol (linux/fuse.h) ──────────────────────────────

_MAJOR, _MINOR = 7, 31
_DEVICE = "/dev/fuse"
_IN_HEADER = Struct("=IIQQIIIHH")  # length, opcode, request, node, uid, gid, pid, extensions, padding
_OUT_HEADER = Struct("=IiQ")  # length, error, request
_INIT_IN = Struct("=4I")
_INIT_OUT = Struct("=4I2H2I2H8I")
_ATTR = Struct("=6Q10I")
_ENTRY = Struct("=4Q2I")
_ATTR_OUT = Struct("=Q2I")
_GETATTR_IN = Struct("=2IQ")
_SETATTR_IN = Struct("=2I6Q8I")
_OPEN_IN = Struct("=2I")
_OPEN_OUT = Struct("=Q2I")
_CREATE_IN = Struct("=4I")
_MKDIR_IN = Struct("=2I")
_MKNOD_IN = Struct("=4I")
_RENAME_IN = Struct("=Q")
_RENAME2_IN = Struct("=Q2I")
_READ_IN = Struct("=2Q2IQ2I")
_WRITE_IN = Struct("=2Q2IQ2I")
_WRITE_OUT = Struct("=2I")
_RELEASE_IN = Struct("=Q2IQ")
_HANDLE_IN = Struct("=Q")  # how a flush and an fsync begin
_FORGET_IN = Struct("=Q")
_FORGET_MANY = Struct("=2I")
_FORGET_ONE = Struct("=2Q")
_STATFS_OUT = Struct("=5Q4I24x")
_DIRENT = Struct("=2Q2I")

_WANTED_FLAGS = 1 | 1 << 5 | 1 << 18 | 1 << 22  # reads side by side, big writes, folders side by side, MAX_PAGES
_MAX_PAGES_FLAG = 1 << 22
_PAGE = 4096
_BUFFER_HEAD = 8192  # room for a request's headers beside the data of a write
_ROOT = 1
_SET_MODE, _SET_UID, _SET_GID, _SET_SIZE, _SET_MTIME, _SET_HANDLE, _SET_MTIME_NOW = 1, 2, 4, 8, 32, 64, 256
_RENAME_NOREPLACE = 1
_FORGET, _INIT, _DESTROY, _INTERRUPT, _BATCH_FORGET = 2, 26, 38, 36, 42

_WORKERS = 4
_KEPT_FOR_S = 1  # how long the kernel may keep names and details of a vault that shows everything
_HELPER = "fusermount3"
_HELPER_SECONDS = 20
_SUDDEN_ENDS = (errno.ENODEV, errno.ENOTCONN, errno.EBADF)


def _helper() -> str:
    return shutil.which(_HELPER) or ""


def available() -> bool:
    """True when this PC has FUSE 3 and lets this user reach it."""
    return bool(_helper()) and os.access(_DEVICE, os.R_OK | os.W_OK)


class _Node:
    """An item the kernel holds a number for, until it has forgotten each time it was told of it."""

    def __init__(self, path: str, entry: Entry) -> None:
        self.path = path
        self.entry = entry  # as last seen: what an open file still shows once it is deleted
        self.lookups = 0
        self.gone = False


class FuseDrive(VaultDrive):
    """Serves a vault in a folder, which is made for it and goes with it."""

    def __init__(self, vault: UnlockedVault, place: str, on_activity: Callable[[], None] | None = None,
                 access: VaultAccess | None = None) -> None:
        super().__init__(vault, place, on_activity, access)
        self._device = -1
        self._keeper: socket.socket | None = None
        self._wake = (-1, -1)
        self._threads: list[threading.Thread] = []
        self._request = threading.local()
        self._nodes: dict[int, _Node] = {_ROOT: _Node("", Entry("", "dir"))}
        self._numbers: dict[str, int] = {"": _ROOT}  # path -> number, of the items still in the vault
        self._next_node = _ROOT + 1
        self._user, self._group = os.geteuid(), os.getegid()
        self._valid_s = _KEPT_FOR_S if access is None else 0
        self._most = 32 * _PAGE
        self._since = time.time_ns()  # the date of the vault's own folder, which has none
        self._answers: dict[int, Callable[[int, memoryview], bytes | None]] = {
            1: self._lookup, 3: self._getattr, 4: self._setattr, 8: self._mknod, 9: self._mkdir, 10: self._unlink,
            11: self._rmdir, 12: self._rename, 14: self._open, 15: self._read, 16: self._write, 17: self._statfs,
            18: self._close, 20: self._fsync, 25: self._flush, 27: self._opendir, 28: self._readdir,
            29: self._close, 30: self._fsync, 34: self._ask, 35: self._create, 45: self._rename2,
        }

    # ── Mounting ──────────────────────────────────────────────────────

    def mount(self) -> None:
        helper = _helper()
        ours, theirs = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
        # auto_unmount: the helper stays, and takes the mount away if this process ends without doing so.
        options = "rw,nosuid,nodev,noatime,fsname=gfgLock,subtype=gfglock,auto_unmount"
        try:
            with theirs:
                done = subprocess.Popen([helper, "-o", options, "--", self.mount_point], stdin=subprocess.DEVNULL,
                                        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, pass_fds=(theirs.fileno(),),
                                        env=system.program_environment() | {"_FUSE_COMMFD": str(theirs.fileno())})
            ours.settimeout(_HELPER_SECONDS)
            _message, handles, _flags, _address = socket.recv_fds(ours, 1, 1)
        except OSError as error:
            ours.close()
            raise DriveError(f"{_HELPER} couldn't be used: {error}") from error
        if not handles:
            ours.close()
            _out, said = done.communicate(timeout=_HELPER_SECONDS)
            raise DriveError(f"{self.mount_point} couldn't be mounted: {said.decode(errors='replace').strip()}")
        threading.Thread(target=done.communicate, name="fuse-helper", daemon=True).start()  # it ends with the mount
        self._device, self._keeper = handles[0], ours
        os.set_inheritable(self._device, False)
        os.set_blocking(self._device, False)
        self._wake = os.pipe2(os.O_CLOEXEC | os.O_NONBLOCK)
        self._mounted = True
        started = threading.Event()
        self._threads = [threading.Thread(target=self._serve, args=(started,), name=f"vault-fuse-{number}", daemon=True)
                         for number in range(_WORKERS)]
        self._threads[0].start()  # answers the kernel's greeting, which says how much a request may hold
        if not started.wait(_HELPER_SECONDS):
            self.unmount()
            raise DriveError(f"{self.mount_point} couldn't start")
        for thread in self._threads[1:]:
            thread.start()

    def _stop(self) -> None:
        self._unmount_now()
        os.write(self._wake[1], b"x")  # stays readable: every worker sees it
        for thread in self._threads:
            if thread.ident is not None:
                thread.join(_HELPER_SECONDS)
        # The last handle on the device: programs that still have files open get an error from now on.
        os.close(self._device)
        if self._keeper is not None:
            self._keeper.close()
        for end in self._wake:
            os.close(end)
        _remove_empty(self.mount_point)

    def _unmount_now(self) -> None:
        """Take the folder away at once, even if a program is in it (-z)."""
        _take_away(self.mount_point)

    # ── Requests ──────────────────────────────────────────────────────

    def _serve(self, started: threading.Event) -> None:
        """Answer requests until the drive stops; several threads do."""
        room = bytearray(_BUFFER_HEAD + 256 * _PAGE)
        with select.epoll() as waiting:
            # Each request wakes one of the threads: woken together, they would hold each other up.
            waiting.register(self._device, select.EPOLLIN | select.EPOLLEXCLUSIVE)
            waiting.register(self._wake[0], select.EPOLLIN)
            while self._wake[0] not in dict(waiting.poll()):
                if not self._take(room, started):
                    return

    def _take(self, room: bytearray, started: threading.Event) -> bool:
        """Answer the requests that wait, one after the other; False once the kernel sends no more."""
        while True:
            try:
                length = os.readv(self._device, [room])
            except BlockingIOError:  # none is left, or another thread has it
                return True
            except (InterruptedError, FileNotFoundError):  # it was taken back
                continue
            except OSError as error:
                if error.errno not in _SUDDEN_ENDS:
                    write_log(f"Vault drive: the kernel's requests ended: {reason(error)}", "critical")
                return False
            self._handle(memoryview(room)[:length], started)

    def _handle(self, request: memoryview, started: threading.Event) -> None:
        _length, opcode, number, node, _uid, _gid, pid, _extensions, _padding = _IN_HEADER.unpack_from(request)
        body = request[_IN_HEADER.size:]
        if opcode == _FORGET:
            self._forget(node, _FORGET_IN.unpack_from(body)[0])
        elif opcode == _BATCH_FORGET:
            count, _ = _FORGET_MANY.unpack_from(body)
            for index in range(count):
                self._forget(*_FORGET_ONE.unpack_from(body, _FORGET_MANY.size + index * _FORGET_ONE.size))
        elif opcode == _INIT:
            self._reply(number, 0, self._greet(body))
            started.set()
        elif opcode == _DESTROY:
            self._reply(number, 0)
        elif opcode != _INTERRUPT:  # no answer here takes long enough to be interrupted
            self._request.pid = pid
            code, answer = self._answer(opcode, node, body)
            self._reply(number, code, answer)

    def _reply(self, number: int, code: int, answer: bytes = b"") -> None:
        try:
            os.writev(self._device, [_OUT_HEADER.pack(_OUT_HEADER.size + len(answer), -code, number), answer])
        except OSError as error:
            if error.errno not in (errno.ENOENT, *_SUDDEN_ENDS):  # ENOENT: the program stopped waiting
                write_log(f"Vault drive: an answer was refused: {reason(error)}", "critical")

    def _answer(self, opcode: int, node: int, body: memoryview) -> tuple[int, bytes]:
        """(error number, answer) for one request."""
        method = self._answers.get(opcode)
        if method is None:
            return errno.ENOSYS, b""
        try:
            return 0, method(node, body) or b""
        except _Refused as refusal:
            return refusal.code, b""
        except (VaultError, VaultPathError) as error:
            return _code_for(error), b""
        except BlobError as error:  # damaged, or an older copy put in a file's place
            write_log(f"Vault drive request {opcode}: {reason(error)}", "critical")
        except MemoryError:
            return errno.ENOMEM, b""
        except OSError as error:
            write_log(f"Vault drive request {opcode}: {reason(error)}", "critical")
            if error.errno in (errno.ENOSPC, errno.EDQUOT, errno.EROFS):
                return error.errno, b""
        except Exception as error:  # noqa: BLE001 - every request gets an answer, or its program would hang
            write_log(f"Vault drive request {opcode}: {type(error).__name__}", "critical")
        return errno.EIO, b""

    def _greet(self, body: memoryview) -> bytes:
        major, _minor, readahead, offered = _INIT_IN.unpack_from(body)
        if major != _MAJOR:
            write_log(f"Vault drive: the kernel speaks FUSE {major}", "critical")
        flags = offered & _WANTED_FLAGS
        pages = 256 if flags & _MAX_PAGES_FLAG else 32
        self._most = pages * _PAGE
        return _INIT_OUT.pack(_MAJOR, _MINOR, readahead, flags, 16, 12, self._most, 1, pages, 0, *(0,) * 8)

    def _acquire(self, entry: Entry, blob: Blob | None = None) -> Blob:
        # Programs often write 4 KB at a time. A close tells them when the disk was full (_flush).
        held = super()._acquire(entry, blob)
        held.gather_writes()
        return held

    def _asker(self) -> int:
        return system.process_of(self._request.pid)

    # ── Items by number ───────────────────────────────────────────────

    def _node(self, number: int) -> _Node:
        with self._lock:
            node = self._nodes.get(number)
        if node is None:
            raise _Refused(errno.ESTALE)
        return node

    def _place(self, number: int) -> str:
        """The path of an item that is still in the vault."""
        node = self._node(number)
        if node.gone:
            raise _Refused(errno.ENOENT)
        return node.path

    def _child(self, number: int, raw: bytes) -> str:
        """The path a name in a folder stands for; the vault takes only names every system can use."""
        folder = self._place(number)
        try:
            name = raw.decode("utf-8")
        except UnicodeDecodeError:
            raise _Refused(errno.EINVAL) from None
        path = f"{folder}/{name}" if folder else name
        if "\\" in name or clean_path(path) != path:
            raise _Refused(errno.EINVAL)
        return path

    def _find(self, path: str) -> Entry:
        """The entry of exactly this spelling, if the asking program sees it."""
        entry = self._entry(path)
        if entry is None or entry.path != path or not self._sees(path):
            raise _Refused(errno.ENOENT)
        return entry

    def _told(self, entry: Entry) -> bytes:
        """What the kernel is told of an item it looked up, and will forget again."""
        with self._lock:
            number = self._numbers.get(entry.path)
            if number is None:
                number, self._next_node = self._next_node, self._next_node + 1
                self._numbers[entry.path] = number
                self._nodes[number] = _Node(entry.path, entry)
            node = self._nodes[number]
            node.lookups += 1
        return _ENTRY.pack(number, 0, self._valid_s, self._valid_s, 0, 0) + self._attributes(number, entry)

    def _forget(self, number: int, times: int) -> None:
        with self._lock:
            node = self._nodes.get(number)
            if node is None or number == _ROOT:
                return
            node.lookups -= times
            if node.lookups <= 0:
                del self._nodes[number]
                if self._numbers.get(node.path) == number:
                    del self._numbers[node.path]

    def _attributes(self, number: int, entry: Entry, links: int = 1) -> bytes:
        with self._lock:
            held = self._blobs.get(entry.file_id) if entry.file_id else None
            size = 0 if entry.is_dir else held[0].size if held is not None else entry.size
        # What the asking program may do shows in the item's rights, which some programs go by.
        changes = self.access is None or self.access.changes or self._is_trusted()
        rights = 0o500 if entry.is_dir else 0o400
        if changes and not (entry.attributes & FILE_ATTRIBUTE_READONLY and not entry.is_dir):
            rights |= 0o200
        kind = stat.S_IFDIR if entry.is_dir else stat.S_IFREG
        seconds, rest = divmod(max(0, entry.mtime_ns) or self._since, 10**9)
        return _ATTR.pack(_file_number(number, entry), size, -(-size // 512), seconds, seconds, seconds, rest, rest, rest,
                          kind | rights, links, self._user, self._group, 0, _PAGE, 0)

    def _drop(self, entry: Entry) -> None:
        """Delete an item from the vault; what has it open keeps its content until it closes it."""
        with self._lock:
            number = self._numbers.pop(entry.path, None)
            if number is not None:
                self._nodes[number].gone = True
                self._nodes[number].entry = entry
            for item in self._opens.values():
                if entry.file_id and item.file_id == entry.file_id:
                    item.modified = False
            held = self._blobs.get(entry.file_id) if entry.file_id else None
            if held is not None:
                held[0].forget_undo()
            self.vault.remove(entry.path)

    # ── Answers ───────────────────────────────────────────────────────

    def _lookup(self, node: int, body: memoryview) -> bytes:
        return self._told(self._find(self._child(node, _name(body))))

    def _getattr(self, node: int, _body: memoryview) -> bytes:
        return self._details(node)

    def _details(self, number: int) -> bytes:
        node = self._node(number)
        entry = node.entry if node.gone else self._entry(node.path)
        if entry is None:
            raise _Refused(errno.ENOENT)
        return _ATTR_OUT.pack(0 if node.gone else self._valid_s, 0, 0) + self._attributes(number, entry, 0 if node.gone else 1)

    def _setattr(self, number: int, body: memoryview) -> bytes:
        fields = _SETATTR_IN.unpack_from(body)
        valid, handle, size, mtime, mtime_rest, mode, uid, gid = (
            fields[0], fields[2], fields[3], fields[6], fields[9], fields[11], fields[13], fields[14])
        if valid & _SET_UID and uid != self._user or valid & _SET_GID and gid != self._group:
            raise _Refused(errno.EPERM)
        node = self._node(number)
        held = self._context(handle) if valid & _SET_HANDLE else None
        if node.gone:
            if valid & _SET_SIZE and held is not None and held.blob is not None:
                held.blob.truncate(size)
            return self._details(number)
        entry = self._find(node.path) if held is None else self._entry(node.path)
        if entry is None:
            raise _Refused(errno.ENOENT)
        asked = held or OpenItem(entry.path, entry.is_dir, None, entry.file_id, trusted=self._is_trusted())
        if not self._may_change(asked):
            raise _Refused(errno.EACCES)
        if valid & _SET_SIZE:
            self._resize(entry, asked, size)
        if valid & _SET_MODE and not entry.is_dir and (entry := self._entry(node.path)) is not None:
            kept = entry.attributes & ~FILE_ATTRIBUTE_READONLY
            wanted = kept if mode & 0o200 else kept | FILE_ATTRIBUTE_READONLY
            if wanted != entry.attributes:
                self.vault.set_entry(replace(entry, attributes=wanted))
        if valid & (_SET_MTIME | _SET_MTIME_NOW):
            self._set_times(node.path, time.time_ns() if valid & _SET_MTIME_NOW else mtime * 10**9 + mtime_rest)
        return self._details(number)

    def _resize(self, entry: Entry, item: OpenItem, size: int) -> None:
        self._used()
        if entry.is_dir:
            raise _Refused(errno.EISDIR)
        if item.blob is not None:
            item.blob.truncate(size)
            self._wrote(item)
            return
        item.blob = self._acquire(entry)  # a program that changes the size without opening the file
        try:
            item.blob.truncate(size)
            self._wrote(item)
            self._finish(item)
        finally:
            self._release(item)

    def _new(self, number: int, raw: bytes) -> tuple[str, bool]:
        """(path, whether the program is trusted) for something a program wants to make."""
        self._used()
        path = self._child(number, raw)
        folder, _, name = path.rpartition("/")
        trusted = self._is_trusted()
        # Without a trash folder at the top of a drive, file managers delete for good, and say so first.
        if not self._may_make(path, folder, trusted) or (not folder and name.startswith(".Trash")):
            raise _Refused(errno.EACCES)
        if self._entry(path) is not None:
            raise _Refused(errno.EEXIST)
        return path, trusted

    def _made(self, entry: Entry, trusted: bool) -> None:
        if not trusted and self.access is not None:
            self.access.made(entry.path)  # an editor's new file, which it opens again

    def _mkdir(self, number: int, body: memoryview) -> bytes:
        path, trusted = self._new(number, _name(body[_MKDIR_IN.size:]))
        entry = self.vault.make_folder(path)
        self._made(entry, trusted)
        return self._told(entry)

    def _create(self, number: int, body: memoryview) -> bytes:
        _flags, mode, _umask, _more = _CREATE_IN.unpack_from(body)
        path, trusted = self._new(number, _name(body[_CREATE_IN.size:]))
        entry, blob = self.vault.create_file(path, 0 if mode & 0o200 else FILE_ATTRIBUTE_READONLY)
        item = OpenItem(entry.path, False, self._acquire(entry, blob), entry.file_id, writable=True,
                        sees_all=self._is_guest(), trusted=trusted)
        self._made(entry, trusted)
        return self._told(entry) + _OPEN_OUT.pack(self._remember(item), 0, 0)

    def _mknod(self, number: int, body: memoryview) -> bytes:
        mode, _device, _umask, _padding = _MKNOD_IN.unpack_from(body)
        if not stat.S_ISREG(mode):
            raise _Refused(errno.EPERM)
        path, trusted = self._new(number, _name(body[_MKNOD_IN.size:]))
        entry, blob = self.vault.create_file(path, 0 if mode & 0o200 else FILE_ATTRIBUTE_READONLY)
        blob.close()
        self._made(entry, trusted)
        return self._told(entry)

    def _deletable(self, number: int, raw: bytes) -> Entry:
        self._used()
        entry = self._find(self._child(number, raw))
        if not self._may_delete(OpenItem(entry.path, entry.is_dir, None, entry.file_id, trusted=self._is_trusted())):
            raise _Refused(errno.EACCES)
        return entry

    def _unlink(self, number: int, body: memoryview) -> None:
        entry = self._deletable(number, _name(body))
        if entry.is_dir:
            raise _Refused(errno.EISDIR)
        self._drop(entry)

    def _rmdir(self, number: int, body: memoryview) -> None:
        entry = self._deletable(number, _name(body))
        if not entry.is_dir:
            raise _Refused(errno.ENOTDIR)
        if self.vault.index.children(entry.path):
            raise _Refused(errno.ENOTEMPTY)
        self._drop(entry)

    def _rename(self, number: int, body: memoryview) -> None:
        self._rename_to(number, _RENAME_IN.unpack_from(body)[0], body[_RENAME_IN.size:], 0)

    def _rename2(self, number: int, body: memoryview) -> None:
        folder, flags, _padding = _RENAME2_IN.unpack_from(body)
        self._rename_to(number, folder, body[_RENAME2_IN.size:], flags)

    def _rename_to(self, number: int, folder_number: int, names: memoryview, flags: int) -> None:
        self._used()
        if flags & ~_RENAME_NOREPLACE:
            raise _Refused(errno.EINVAL)
        old_name, new_name = bytes(names).split(b"\0")[:2]
        entry = self._find(self._child(number, old_name))
        new_path = self._child(folder_number, new_name)
        existing = self._entry(new_path)
        replaced = existing if existing is not None and existing.path.casefold() != entry.path.casefold() else None
        item = OpenItem(entry.path, entry.is_dir, None, entry.file_id, trusted=self._is_trusted())
        if not self._may_move(item, new_path.rpartition("/")[0], replaced):
            raise _Refused(errno.EACCES)
        if replaced is not None:
            # One in another spelling isn't what the program means to replace.
            if flags & _RENAME_NOREPLACE or replaced.path != new_path:
                raise _Refused(errno.EEXIST)
            if replaced.is_dir != entry.is_dir:
                raise _Refused(errno.EISDIR if replaced.is_dir else errno.ENOTDIR)
            if replaced.is_dir and self.vault.index.children(replaced.path):
                raise _Refused(errno.ENOTEMPTY)
        with self._lock:
            if replaced is not None:
                self._drop(replaced)
            old_path = entry.path
            self._move(item, new_path)
            for known in [path for path in self._numbers if path == old_path or path.startswith(old_path + "/")]:
                moved = self._numbers.pop(known)
                self._nodes[moved].path = new_path + known[len(old_path):]
                self._numbers[self._nodes[moved].path] = moved

    def _open(self, number: int, body: memoryview) -> bytes:
        flags, _more = _OPEN_IN.unpack_from(body)
        entry = self._find(self._place(number))
        writable = flags & os.O_ACCMODE != os.O_RDONLY
        item = OpenItem(entry.path, False, None, entry.file_id, writable, self._is_guest(), self._is_trusted())
        if writable and (not self._may_change(item) or entry.attributes & FILE_ATTRIBUTE_READONLY):
            raise _Refused(errno.EACCES)
        item.blob = self._acquire(entry)
        return _OPEN_OUT.pack(self._remember(item), 0, 0)

    def _opendir(self, number: int, _body: memoryview) -> bytes:
        entry = self._find(self._place(number))
        item = OpenItem(entry.path, True, None, sees_all=self._is_guest(), trusted=self._is_trusted())
        return _OPEN_OUT.pack(self._remember(item), 0, 0)

    def _readdir(self, number: int, body: memoryview) -> bytes:
        handle, offset, room = _READ_IN.unpack_from(body)[:3]
        item = self._context(handle)
        here = Entry(item.path, "dir")
        if not offset or item.listing is None:  # one listing per reading of the folder, so no name comes twice
            item.listing = [(".", here), ("..", here)] + [
                (child.name, child) for child in self.vault.index.children(item.path)
                if item.sees_all or self.access is None or self.access.shows(child.path)]
        answer = bytearray()
        for index, (name, entry) in enumerate(item.listing[offset:], offset + 1):
            raw = name.encode("utf-8")
            length = _DIRENT.size + len(raw)
            padded = -(-length // 8) * 8
            if len(answer) + padded > room:
                break
            with self._lock:
                known = number if name in (".", "..") else self._numbers.get(entry.path, 0)
            kind = stat.S_IFDIR if entry.is_dir else stat.S_IFREG
            answer += _DIRENT.pack(_file_number(known, entry), index, len(raw), kind >> 12) + raw + bytes(padded - length)
        return bytes(answer)

    def _read(self, _number: int, body: memoryview) -> bytes:
        handle, offset, length = _READ_IN.unpack_from(body)[:3]
        item = self._context(handle)
        if item.blob is None:
            raise _Refused(errno.EISDIR)
        data = item.blob.read(offset, length) if offset < item.blob.size else b""
        item.read_bytes += len(data)
        if item.read_bytes >= READ_ACTIVITY_BYTES:
            self._used()
        return data

    def _write(self, _number: int, body: memoryview) -> bytes:
        handle, offset, length, _write_flags, _owner, flags, _padding = _WRITE_IN.unpack_from(body)
        self._used()
        item = self._context(handle)
        if item.blob is None:
            raise _Refused(errno.EBADF)
        if not self._may_change(item):
            raise _Refused(errno.EACCES)
        data = bytes(body[_WRITE_IN.size:_WRITE_IN.size + length])
        with self._lock if flags & os.O_APPEND else threading.Lock():
            item.blob.write(item.blob.size if flags & os.O_APPEND else offset, data)
        self._wrote(item)
        return _WRITE_OUT.pack(length, 0)

    def _flush(self, _number: int, body: memoryview) -> None:
        """A program closes a file: what it wrote is in the vault's list before its close returns."""
        self._finish(self._context(_HANDLE_IN.unpack_from(body)[0]))

    def _fsync(self, _number: int, body: memoryview) -> None:
        item = self._context(_HANDLE_IN.unpack_from(body)[0])
        self._finish(item)
        if item.blob is not None:
            item.blob.flush()

    def _close(self, _number: int, body: memoryview) -> None:
        with self._lock:
            item = self._opens.pop(_RELEASE_IN.unpack_from(body)[0], None)
        if item is not None:
            self._finish(item)
            self._release(item)

    def _ask(self, number: int, body: memoryview) -> None:
        """Whether a program may read, write, or enter an item (access, and chdir)."""
        wanted = _OPEN_IN.unpack_from(body)[0]
        entry = self._find(self._place(number))
        if entry.is_dir:
            allowed = self.access is None or self.access.changes or self._is_trusted()
        else:
            item = OpenItem(entry.path, False, None, entry.file_id, trusted=self._is_trusted())
            allowed = self._may_change(item) and not entry.attributes & FILE_ATTRIBUTE_READONLY
        if wanted & os.W_OK and not allowed or wanted & os.X_OK and not entry.is_dir:
            raise _Refused(errno.EACCES)

    def _statfs(self, _number: int, _body: memoryview) -> bytes:
        usage = shutil.disk_usage(self.vault.folder)
        free = usage.free // _PAGE
        return _STATFS_OUT.pack(usage.total // _PAGE, free, free, 0, 0, _PAGE, 255, _PAGE, 0)


class _Refused(Exception):
    """A request that gets an error number for an answer."""

    def __init__(self, code: int) -> None:
        super().__init__(code)
        self.code = code


def _name(raw: memoryview) -> bytes:
    """The name a request holds, which ends at its first zero byte."""
    return bytes(raw).split(b"\0", 1)[0]


def _file_number(number: int, entry: Entry) -> int:
    """The number programs see for an item: a file's own, so that it stays the same in every listing."""
    return int(entry.file_id[:15], 16) | 1 << 60 if entry.file_id else number or 0xFFFFFFFF


def _code_for(error: Exception) -> int:
    text = str(error)
    if "isn't in the vault" in text:
        return errno.ENOENT
    if "already there" in text:
        return errno.EEXIST
    if "can't be used as a name" in text or "inside itself" in text:
        return errno.EINVAL
    return errno.EACCES


# ── Places ────────────────────────────────────────────────────────────

def _take_away(place: str) -> None:
    done = subprocess.run([_helper() or _HELPER, "-u", "-z", "-q", "--", place], capture_output=True,
                          timeout=_HELPER_SECONDS, env=system.program_environment())
    if done.returncode:
        write_log(f"Vault drive: {_HELPER} said {done.returncode} on unmounting", "warning")


def _remove_empty(place: str) -> None:
    try:
        os.rmdir(place)
    except OSError:
        pass  # something was put there since, or the mount is still going


def _clear(place: Path) -> None:
    """Make way for a mount: an empty folder, or a mount whose gfgLock ended by force, goes. DriveError
    for anything else."""
    try:
        os.lstat(place)
    except FileNotFoundError:
        return
    except OSError as error:
        if error.errno != errno.ENOTCONN:
            raise DriveError(f"{place} couldn't be used: {error}") from error
        _take_away(str(place))
    try:
        os.rmdir(place)
    except OSError as error:
        raise DriveError(f"{place} couldn't be used: {error}") from error


def _drives_folder() -> Path:
    """Where vaults set to show as a drive appear: a folder of the user's own, easy to find."""
    return Path.home() / "gfgLock"


def drive(vault: UnlockedVault, _letter: str, on_activity: Callable[[], None] | None = None) -> VaultDrive:
    """The vault in the folder gfgLock/<its name>, not mounted yet. Linux has no drive letters."""
    name = vault.name.replace("/", "_").replace("\0", "_").strip().lstrip(".") or "Vault"
    for number in range(1, 100):
        place = _drives_folder() / (name if number == 1 else f"{name} ({number})")
        try:
            _clear(place)
        except DriveError:
            continue  # a folder with something in it, or another vault of this name
        _make(place)
        return FuseDrive(vault, str(place), on_activity)
    raise DriveError(f"no folder is free in {_drives_folder()}")


def folder(vault: UnlockedVault, place: Path, access: VaultAccess,
           on_activity: Callable[[], None] | None = None) -> VaultDrive:
    """The vault in a folder that is made for it, not mounted yet. The folder is there only while the
    vault is open."""
    _clear(place)
    _make(place)
    return FuseDrive(vault, str(place), on_activity, access)


def _make(place: Path) -> None:
    try:
        system.private_folder(str(place))
    except OSError as error:
        raise DriveError(f"{place} couldn't be made: {error}") from error


__all__ = ["FuseDrive", "available", "drive", "folder"]
