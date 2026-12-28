# copies.py - opening a vault's files without the drive: temporary decrypted copies, wiped on lock
#
# Opening a file decrypts a copy into %LOCALAPPDATA%\gfgLock\Open\<vault id>\<random>\<name> (a folder
# only this user and administrators can read; ~/.local/share/gfgLock/Open on Linux) and the app
# opens the copy with its usual program. `sync` writes copies that changed back into the vault;
# locking syncs, overwrites each copy with zeros, and deletes it. A copy a program still holds open
# can't be deleted yet: it stays on the `left` list and is retried. copies.json beside the copies
# remembers which vault file each one came from, so after a crash the next unlock of that vault
# still writes changes back before wiping. A changed copy that can't go back into the vault (a full
# disk) stays for the next unlock too. Unchanged copies a crash left need no unlock: wipe_after_crash
# takes them as gfgLock starts.
#
# Copies made while `read_only` is set can't be saved to, and what a program does to one stays out of
# the vault.
#
# The trade-off, which the app states: while a copy is open its decrypted bytes are on the disk,
# and an SSD can't promise that overwritten bytes are gone.

from __future__ import annotations

import json
import os
import shutil
import stat as modes
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from secrets import token_hex

from gfglock import system
from gfglock.core.vault.vault import UnlockedVault, VaultError

MANIFEST = "copies.json"
_WIPE_STEP = 1024 * 1024


def default_open_root() -> Path:
    return Path(system.local_folder()) / "Open"


@dataclass
class _Copy:
    vault_path: str
    size: int
    mtime_ns: int
    read_only: bool = False

    def changed(self, now: os.stat_result) -> bool:
        """True when a program saved into it."""
        return not self.read_only and (now.st_size, now.st_mtime_ns) != (self.size, self.mtime_ns)


class CopiesSession:
    """The temporary copies of one unlocked vault."""

    def __init__(self, vault: UnlockedVault, root: Path | None = None) -> None:
        self._vault = vault
        self.folder = (root or default_open_root()) / vault.vault_id
        self._copies: dict[str, _Copy] = {}
        self.left: list[Path] = []
        self.unsaved: list[str] = []  # vault paths of the changed copies that couldn't go back into the vault
        self.read_only = False
        self.last_activity = time.monotonic()
        self._lock = threading.Lock()  # a file opens on a thread of its own
        self._closed = False
        self._load_manifest()

    def _load_manifest(self) -> None:
        self._copies = _read_manifest(self.folder)

    def _save_manifest(self) -> None:
        _write_manifest(self.folder, self._copies)

    def open(self, vault_path: str) -> Path:
        """Decrypt a copy of a vault file and return its path (the same copy when it is already open);
        a VaultError when the vault locks meanwhile."""
        with self._lock:
            if self._closed:
                raise VaultError("the vault is locked")
            return self._copy_of(vault_path)

    def _copy_of(self, vault_path: str) -> Path:
        for relative, copy in self._copies.items():
            if copy.vault_path.casefold() == vault_path.casefold() and copy.read_only == self.read_only \
                    and (self.folder / relative).exists():
                self.last_activity = time.monotonic()
                return self.folder / relative
        system.private_folder(str(self.folder))
        target_folder = self.folder / token_hex(4)
        target_folder.mkdir(parents=True, exist_ok=True)
        path = self._vault.export(vault_path, target_folder, stop=lambda: self._closed)
        if self.read_only:
            os.chmod(path, modes.S_IREAD)
        stat = path.stat()
        self._copies[path.relative_to(self.folder).as_posix()] = _Copy(vault_path, stat.st_size, stat.st_mtime_ns,
                                                                       self.read_only)
        self._save_manifest()
        self.last_activity = time.monotonic()
        return path

    def sync(self) -> list[str]:
        """Write copies that changed back into the vault; returns their vault paths. While a file is being
        opened it does nothing: the next one does."""
        if not self._lock.acquire(blocking=False):
            return []
        try:
            return self._write_back()
        finally:
            self._lock.release()

    def _write_back(self) -> list[str]:
        changed: list[str] = []
        self.unsaved = []
        for relative, copy in list(self._copies.items()):
            path = self.folder / relative
            try:
                stat = path.stat()
            except FileNotFoundError:
                del self._copies[relative]  # the program deleted or renamed its copy; the vault keeps the file
                continue
            if not copy.changed(stat):
                continue
            try:
                self._vault.replace_file(copy.vault_path, path)
            except (OSError, VaultError):
                if self._vault.index.get(copy.vault_path) is not None:  # not one deleted from the vault meanwhile
                    self.unsaved.append(copy.vault_path)
                continue  # still being written, or the disk is full; the next sync tries again
            copy.size, copy.mtime_ns = stat.st_size, stat.st_mtime_ns
            changed.append(copy.vault_path)
        if changed:
            self.last_activity = time.monotonic()
        self._save_manifest()
        return changed

    def close(self) -> list[Path]:
        """Sync, then wipe every copy; returns the copies still held open by a program. The ones in `unsaved`
        are kept: they go back into the vault at its next unlock."""
        self._closed = True  # a copy being made stops
        with self._lock:
            self._write_back()
            self.left = [self.folder / k for k, v in self._copies.items() if v.vault_path not in self.unsaved]
            return self.retry_wipe()

    def retry_wipe(self) -> list[Path]:
        """Try again to wipe copies a program held open; returns the ones still held."""
        still = []
        for path in self.left:
            if not _wipe(path):
                still.append(path)
        self.left = still
        kept = {p.relative_to(self.folder).as_posix() for p in still}
        self._copies = {k: v for k, v in self._copies.items() if k in kept or v.vault_path in self.unsaved}
        if self._copies:
            self._save_manifest()
        else:
            shutil.rmtree(self.folder, ignore_errors=True)
        return still


def _read_manifest(folder: Path) -> dict[str, _Copy]:
    try:
        data = json.loads((folder / MANIFEST).read_text(encoding="utf-8"))
        return {k: _Copy(**v) for k, v in data.items()}
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def _write_manifest(folder: Path, copies: dict[str, _Copy]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    temp = folder / (MANIFEST + ".tmp")
    temp.write_text(json.dumps({k: asdict(v) for k, v in copies.items()}), encoding="utf-8")
    os.replace(temp, folder / MANIFEST)


def wipe_after_crash(root: Path, is_open: Callable[[str], bool]) -> None:
    """Wipe the copies a crash left in `root`, but for vaults open now, and copies changed since they were
    made: only their vault can take those back, at its next unlock."""
    for folder in [p for p in root.iterdir() if p.is_dir()] if root.is_dir() else []:
        if is_open(folder.name):
            continue
        copies = _read_manifest(folder)
        for relative, copy in list(copies.items()):
            path = folder / relative
            if (not path.exists() or not copy.changed(path.stat())) and _wipe(path):
                del copies[relative]
        for part in folder.glob("*/*.gfgpart"):  # a copy that was still being made
            _wipe(part)
        if copies:
            _write_manifest(folder, copies)
        else:
            shutil.rmtree(folder, ignore_errors=True)


def _wipe(path: Path) -> bool:
    """Overwrite a file with zeros and delete it; False while a program holds it open."""
    try:
        size = path.stat().st_size
        os.chmod(path, modes.S_IREAD | modes.S_IWRITE)  # it may be a read-only copy
        with open(path, "r+b") as handle:
            done = 0
            while done < size:
                step = min(_WIPE_STEP, size - done)
                handle.write(bytes(step))
                done += step
            handle.flush()
            os.fsync(handle.fileno())
        path.unlink()
        if not any(path.parent.iterdir()):
            path.parent.rmdir()
        return True
    except FileNotFoundError:
        return True
    except OSError:
        return False
