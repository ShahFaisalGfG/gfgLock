# copies.py - opening a vault's files without the drive: temporary decrypted copies, wiped on lock
#
# Opening a file decrypts a copy into %LOCALAPPDATA%\gfgLock\Open\<vault id>\<random>\<name> (a folder
# only this Windows user and administrators can read, as everything under AppData) and the app
# opens the copy with its usual program. `sync` writes copies that changed back into the vault;
# locking syncs, overwrites each copy with zeros, and deletes it. A copy a program still holds open
# can't be deleted yet: it stays on the `left` list and is retried. copies.json beside the copies
# remembers which vault file each one came from, so after a crash the next unlock of that vault
# still writes changes back before wiping.
#
# The trade-off, which the app states: while a copy is open its decrypted bytes are on the disk,
# and an SSD can't promise that overwritten bytes are gone.

from __future__ import annotations

import json
import os
import shutil
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from secrets import token_hex

from gfglock.core.vault.vault import UnlockedVault, VaultError

MANIFEST = "copies.json"
_WIPE_STEP = 1024 * 1024


def default_open_root() -> Path:
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return Path(base) / "gfgLock" / "Open"


@dataclass
class _Copy:
    vault_path: str
    size: int
    mtime_ns: int


class CopiesSession:
    """The temporary copies of one unlocked vault."""

    def __init__(self, vault: UnlockedVault, root: Path | None = None) -> None:
        self._vault = vault
        self.folder = (root or default_open_root()) / vault.vault_id
        self._copies: dict[str, _Copy] = {}
        self.left: list[Path] = []
        self.last_activity = time.monotonic()
        self._load_manifest()

    def _load_manifest(self) -> None:
        try:
            data = json.loads((self.folder / MANIFEST).read_text(encoding="utf-8"))
            self._copies = {k: _Copy(**v) for k, v in data.items()}
        except (OSError, ValueError, TypeError):
            self._copies = {}

    def _save_manifest(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / MANIFEST).write_text(json.dumps({k: asdict(v) for k, v in self._copies.items()}),
                                            encoding="utf-8")

    def open(self, vault_path: str) -> Path:
        """Decrypt a copy of a vault file and return its path (the same copy when it is already open)."""
        for relative, copy in self._copies.items():
            if copy.vault_path.casefold() == vault_path.casefold() and (self.folder / relative).exists():
                self.last_activity = time.monotonic()
                return self.folder / relative
        target_folder = self.folder / token_hex(4)
        target_folder.mkdir(parents=True, exist_ok=True)
        path = self._vault.export(vault_path, target_folder)
        stat = path.stat()
        self._copies[path.relative_to(self.folder).as_posix()] = _Copy(vault_path, stat.st_size, stat.st_mtime_ns)
        self._save_manifest()
        self.last_activity = time.monotonic()
        return path

    def sync(self) -> list[str]:
        """Write copies that changed back into the vault; returns their vault paths."""
        changed = []
        for relative, copy in list(self._copies.items()):
            path = self.folder / relative
            try:
                stat = path.stat()
            except FileNotFoundError:
                del self._copies[relative]  # the program deleted or renamed its copy; the vault keeps the file
                continue
            if (stat.st_size, stat.st_mtime_ns) == (copy.size, copy.mtime_ns):
                continue
            try:
                self._vault.replace_file(copy.vault_path, path)
            except (OSError, VaultError):
                continue  # still being written; the next sync tries again
            copy.size, copy.mtime_ns = stat.st_size, stat.st_mtime_ns
            changed.append(copy.vault_path)
        if changed:
            self.last_activity = time.monotonic()
        self._save_manifest()
        return changed

    def close(self) -> list[Path]:
        """Sync, then wipe every copy; returns the copies still held open by a program."""
        self.sync()
        self.left = [self.folder / relative for relative in self._copies]
        return self.retry_wipe()

    def retry_wipe(self) -> list[Path]:
        """Try again to wipe copies a program held open; returns the ones still held."""
        still = []
        for path in self.left:
            if not _wipe(path):
                still.append(path)
        self.left = still
        if not still:
            shutil.rmtree(self.folder, ignore_errors=True)
            self._copies = {}
        else:
            kept = {p.relative_to(self.folder).as_posix() for p in still}
            self._copies = {k: v for k, v in self._copies.items() if k in kept}
            self._save_manifest()
        return still


def _wipe(path: Path) -> bool:
    """Overwrite a file with zeros and delete it; False while a program holds it open."""
    try:
        size = path.stat().st_size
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
