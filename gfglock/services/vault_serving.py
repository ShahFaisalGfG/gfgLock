# vault_serving.py - the rules by which an unlocked vault is served to other programs, on every system
#
# A vault set to show as a drive is open to every program. Any other is served in a folder that shows a
# program only the files the user opened in it, and all of them only to one that gave the vault's
# password (services/vault_access.py). The system says which process asks.
#
# VaultDrive holds what doesn't depend on the system: the open files, who may do what, and how a change
# reaches the vault. services/vault_winfsp.py answers Windows through WinFsp, services/vault_fuse.py
# answers Linux through FUSE, and services/vault_drive.py picks one. Names and folders come from the
# vault's index, and file content is read and written through Blob, which decrypts and encrypts 64 KiB
# chunks. Nothing decrypted is written to the disk.
#
# Only what a person does keeps the vault awake (its auto-lock deadline): creating, writing,
# renaming, or deleting files, and reading a file's content past READ_ACTIVITY_BYTES. A file manager
# lists folders, reads details, and makes thumbnails on its own whenever a window shows the vault,
# so folder listings, opens, and short reads don't count.
#
# gfgLock itself never opens files through its own drive: answering needs Python's GIL, so a call of
# this process that waits for the drive while holding the GIL would wait on itself. The app reads and
# writes a vault through UnlockedVault instead; other programs use the drive.

from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable
from dataclasses import replace

from gfglock.core.vault.blob import Blob
from gfglock.core.vault.index import Entry, VaultPathError
from gfglock.core.vault.vault import UnlockedVault, VaultError
from gfglock.services.vault_access import VaultAccess
from gfglock.utils.logging import reason, write_log

# A handle that has read this much of a file is someone using it (a film playing, a document
# opening); less is a file manager's thumbnails and previews.
READ_ACTIVITY_BYTES = 1024 * 1024
FILE_ATTRIBUTE_READONLY = 0x01


class DriveError(RuntimeError):
    """The vault couldn't be served; the message suits the user."""


class OpenItem:
    """One open handle: a folder, or a file with the blob every handle to that file shares."""

    def __init__(self, path: str, is_dir: bool, blob: Blob | None, file_id: str = "", writable: bool = False,
                 sees_all: bool = True, trusted: bool = True) -> None:
        self.path = path
        self.is_dir = is_dir
        self.blob = blob
        self.file_id = file_id
        self.writable = writable  # opened with a right to change the file
        self.sees_all = sees_all  # opened by a program that sees the whole vault
        self.trusted = trusted  # and by one that may change all of it
        self.read_bytes = 0
        self.listing: list[tuple[str, Entry]] | None = None  # what a program is reading a folder from
        self.modified = False
        self.wrote_ns = 0  # when it last wrote; 0 once a program has set the file's time itself
        # Set once the program has let go of a file it changed, when the system says so before Close.
        self.cleaned_up = False


class VaultDrive:
    """Serves one unlocked vault at `mount_point` until `unmount`. With `access`, that says what the folder
    shows, and to which programs; without it, every program of this user sees the whole vault."""

    def __init__(self, vault: UnlockedVault, mount_point: str, on_activity: Callable[[], None] | None = None,
                 access: VaultAccess | None = None) -> None:
        self.vault = vault
        self.mount_point = mount_point
        self.letter = ""  # the drive letter, where there are any
        self.access = access
        self._on_activity = on_activity or (lambda: None)
        self._opens: dict[int, OpenItem] = {}
        # One Blob per open file, shared by its handles so each sees the others' writes: id -> [blob, handles]
        self._blobs: dict[str, list] = {}
        self._next = 1
        self._lock = threading.RLock()
        self._mounted = False
        self.last_activity = time.monotonic()

    # ── What each system does its own way ─────────────────────────────

    def mount(self) -> None:
        """Start serving; DriveError when it can't."""
        raise NotImplementedError

    def _stop(self) -> None:
        """Take the drive away and return once no request is being answered."""
        raise NotImplementedError

    def _asker(self) -> int:
        """The id of the process behind the request being answered."""
        raise NotImplementedError

    # ── For the app ───────────────────────────────────────────────────

    @property
    def root(self) -> str:
        """The folder a file manager opens."""
        return self.mount_point + os.sep

    @property
    def shown_at(self) -> str:
        """What the user knows a drive by: its letter ("V:") or its folder. "" for a vault that isn't one."""
        if not self.shows_everything:
            return ""
        if self.letter:
            return f"{self.letter}:"
        home = os.path.expanduser("~") + os.sep
        return "~" + os.sep + self.mount_point[len(home):] if self.mount_point.startswith(home) else self.mount_point

    @property
    def shows_everything(self) -> bool:
        """True when the vault stands open to every program, as a drive."""
        return self.access is None

    def open_file_count(self) -> int:
        """Files programs hold open on the drive with the right to change them; locking waits for these,
        since closing the drive under them could lose unsaved work. A file only being read doesn't count."""
        with self._lock:
            return sum(1 for item in self._opens.values()
                       if not item.is_dir and item.writable and not item.cleaned_up)

    def share(self, path: str) -> str:
        """The path other programs open this file at, shown to them from now on (with its captions and the like:
        files beside it of the same name). A folder isn't shared."""
        entry = self._entry(path)
        if self.access is not None and entry is not None and not entry.is_dir:
            folder, _, name = entry.path.rpartition("/")
            stem = name.rpartition(".")[0].casefold() or name.casefold()
            self.access.share(entry.path, *(child.path for child in self.vault.index.children(folder)
                                            if not child.is_dir and child.name.casefold().startswith(stem + ".")))
        return self.root + path.replace("/", os.sep)

    def unmount(self) -> None:
        """Remove the drive, close every file, and save the vault's index."""
        if self._mounted:
            self._stop()
            self._mounted = False
        with self._lock:
            for item in self._opens.values():
                self._finish(item)
            for blob, _count in self._blobs.values():
                blob.close()
            self._opens.clear()
            self._blobs.clear()
        if self.access is not None:
            self._put_back(self.access.moved_aside())
            self.access.close()

    def _put_back(self, aside: list[tuple[str, str]]) -> None:
        """Give a file another program renamed, and put nothing in the place of, its own name again."""
        for path, place in aside:
            if self._entry(path) is None or self._entry(place) is not None:
                continue
            try:
                self.vault.rename(path, place)
            except (OSError, VaultError, VaultPathError) as error:  # it stays in the vault under the other name
                write_log(f"Vault: a file another program renamed keeps that name: {reason(error)}", "warning")

    def _used(self) -> None:
        """Someone used the vault: its auto-lock deadline moves out (see the module comment)."""
        self.last_activity = time.monotonic()
        self._on_activity()

    # ── Who sees what ─────────────────────────────────────────────────

    def _is_guest(self) -> bool:
        """True when the program behind the request being answered sees the whole vault."""
        return self.access is None or self.access.is_guest(self._asker())

    def _is_trusted(self) -> bool:
        """True when the program behind the request being answered may change the whole vault."""
        return self.access is None or self.access.is_trusted(self._asker())

    def _may_change(self, item: OpenItem) -> bool:
        return self.access is None or item.trusted or (self.access.changes and self.access.is_shared(item.path))

    def _may_delete(self, item: OpenItem) -> bool:
        """False for a file of the vault that was only opened in the program that wants it gone."""
        return self.access is None or item.trusted or (
            self.access.changes and self.access.may_delete(item.path, self._entry))

    def _may_make(self, path: str, folder: str, trusted: bool) -> bool:
        """True when a program may make something at `path` in `folder`."""
        return trusted or self.access is None or (
            self.access.changes and self.access.takes_new(folder)
            and (self._entry(path) is None or self.access.shows(path)))

    def _may_move(self, item: OpenItem, folder: str, replaced: Entry | None) -> bool:
        """True when a program may move the item into `folder`, in the place of `replaced`."""
        if self.access is None or item.trusted:
            return True
        return self._may_change(item) and self.access.takes_new(folder) and (
            replaced is None or self.access.may_replace(replaced.path, item.path, self._entry))

    def _sees(self, path: str) -> bool:
        return self.access is None or self.access.shows(path) or self._is_guest()

    # ── Open files ────────────────────────────────────────────────────

    def _entry(self, path: str) -> Entry | None:
        return self.vault.index.get(path)

    def _context(self, context: int) -> OpenItem:
        with self._lock:
            return self._opens[context]

    def _remember(self, item: OpenItem) -> int:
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

    def _release(self, item: OpenItem) -> None:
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

    def _wrote(self, item: OpenItem) -> None:
        item.modified = True
        item.wrote_ns = time.time_ns()

    def _finish(self, item: OpenItem) -> None:
        """Record a modified file's new size and time in the index."""
        if item.modified and item.blob is not None:
            entry = self._entry(item.path)
            if entry is not None and entry.file_id == item.file_id:  # not one that took a deleted file's name
                item.blob.flush()
                self.vault.set_entry(replace(entry, size=item.blob.size, version=item.blob.version,
                                             mtime_ns=item.wrote_ns or entry.mtime_ns))
            item.modified = False

    def _set_times(self, path: str, mtime_ns: int, ctime_ns: int = 0) -> None:
        """A program sets a file's times, as one does that copies it here; what it wrote before no longer counts."""
        entry = self._entry(path)
        if entry is None:
            raise VaultError("that item isn't in the vault any more")
        with self._lock:
            for item in self._opens.values():
                if mtime_ns and entry.file_id and item.file_id == entry.file_id:
                    item.wrote_ns = 0
        self.vault.set_entry(replace(entry, mtime_ns=mtime_ns or entry.mtime_ns, ctime_ns=ctime_ns or entry.ctime_ns))

    def _move(self, item: OpenItem, new_path: str) -> None:
        """Move an item, and what other handles have open of it or in it, to its new path."""
        old_path = item.path
        self.vault.rename(old_path, new_path)
        if self.access is not None and not item.trusted:
            self.access.moved(old_path, new_path)
        with self._lock:
            for other in {id(other): other for other in (item, *self._opens.values())}.values():
                if other.path.casefold() == old_path.casefold():
                    other.path = new_path
                elif other.path.casefold().startswith(old_path.casefold() + "/"):
                    other.path = new_path + other.path[len(old_path):]


__all__ = ["FILE_ATTRIBUTE_READONLY", "READ_ACTIVITY_BYTES", "DriveError", "OpenItem", "VaultDrive"]
