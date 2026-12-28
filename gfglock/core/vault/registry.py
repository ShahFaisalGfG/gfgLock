# registry.py - the vaults this Windows user has created or added, with their own opening choices
#
# One list per user in %LOCALAPPDATA%\gfgLock\vaults.json (Linux: ~/.local/share/gfgLock), shared by every copy of gfgLock (the
# installed app, a portable copy, the command line, and Media Downloader through it), so a vault
# made in one shows in all of them. Each vault folder describes itself (vault.gfgv), so the list is
# only a convenience: a vault missing from it can be added again with "Add existing vault".

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from gfglock import system
from gfglock.core.vault.vault import Vault, VaultError

LIST_FILE = "vaults.json"


# gfgLock's folder in the user's profile (room for more than vaults later), and its vaults' folder.
USER_FOLDER = ".gfglock"
VAULTS_FOLDER = "Vaults"


def vaults_root() -> Path:
    r"""Where new vaults go: %USERPROFILE%\.gfglock\Vaults, beside Documents rather than in it.

    Not Documents: OneDrive's folder backup often syncs Documents, which would upload every change to
    a vault (its files stay encrypted, but a vault in use rewrites many of them). The folder is made on
    first use and marked so the system's file search doesn't index it.
    """
    root = Path(os.path.expanduser("~")) / USER_FOLDER / VAULTS_FOLDER
    if not root.exists():
        system.private_folder(str(root.parent))
        root.mkdir(exist_ok=True)
        system.skip_indexing(str(root))
    return root


def free_vault_folder(parent: Path) -> Path:
    """The first "Vault N" folder in `parent` that is missing or empty. Not the vault's name: the header
    keeps the name sealed, and a folder named after it would show it anyway."""
    number = 1
    while (parent / f"Vault {number}").exists() and any((parent / f"Vault {number}").iterdir()):
        number += 1
    return parent / f"Vault {number}"


def default_vault_folder() -> Path:
    """The first free "Vault N" folder under vaults_root()."""
    return free_vault_folder(vaults_root())


def default_list_path() -> Path:
    """vaults.json in the folder for what stays on this PC."""
    return Path(system.local_folder()) / LIST_FILE


@dataclass(frozen=True)
class KnownVault:
    """One vault in the list. -1 `auto_lock_minutes` follows Preferences; with `show_drive`, the vault
    shows as a drive in File Explorer while it is unlocked.

    The vault's header keeps its name sealed, so this list is where a locked vault's name comes
    from; a vault added from its folder shows the folder's name until its first unlock.
    `generation` is the highest index generation seen here: a vault whose index is older was put
    back from an earlier copy. With `close_files`, locking doesn't wait for files open on the drive.
    With `app_changes`, programs a file is opened in may change it; without, they only read it.
    """

    folder: str
    vault_id: str
    name: str
    show_drive: bool = False
    auto_lock_minutes: int = -1
    generation: int = 0
    close_files: bool = False
    app_changes: bool = False

    @property
    def short_id(self) -> str:
        """What the log calls the vault, whose name is private."""
        return self.vault_id[:8]


class VaultList:
    """The user's list of vaults, read and written whole (it is small)."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or default_list_path()

    def load(self) -> list[KnownVault]:
        """The vaults listed, from the copy beside the list when the list is damaged; none when neither can
        be read (each vault folder still describes itself)."""
        try:
            return self._read()
        except OSError:
            return []

    def _read(self) -> list[KnownVault]:
        """As load, but a list that is there and can't be read now is an OSError: it must not be replaced."""
        for path in (self.path, self._copy):
            try:
                return self._parse(json.loads(path.read_text(encoding="utf-8")))
            except (FileNotFoundError, ValueError):
                continue
        return []

    @property
    def _copy(self) -> Path:
        return self.path.with_suffix(".json.bak")

    @staticmethod
    def _parse(data: object) -> list[KnownVault]:
        found = []
        for item in data.get("vaults", []) if isinstance(data, dict) else []:
            try:
                found.append(KnownVault(str(item["folder"]), str(item["vault_id"]), str(item["name"]),
                                        item.get("show_drive") is True, int(item.get("auto_lock_minutes", -1)),
                                        int(item.get("generation", 0)), item.get("close_files") is True,
                                        item.get("app_changes") is True))
            except (KeyError, TypeError, ValueError):
                continue
        return found

    def save(self, vaults: list[KnownVault]) -> None:
        """Write the list, and then the same into the copy beside it."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix(".tmp")
        for path in (self.path, self._copy):
            with open(temp, "w", encoding="utf-8") as handle:
                json.dump({"vaults": [asdict(v) for v in vaults]}, handle, ensure_ascii=False, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp, path)

    def add(self, folder: Path, name: str = "") -> KnownVault:
        """Add a vault folder, or refresh its folder and (when given) its name; VaultError when it isn't
        a vault. Without a name (a locked vault added from its folder) the folder's name stands in."""
        vault = Vault.open(folder)
        vaults = self._read()
        for i, known in enumerate(vaults):
            if known.vault_id == vault.vault_id:
                vaults[i] = replace(known, folder=str(folder), name=name or known.name)
                self.save(vaults)
                return vaults[i]
        known = KnownVault(str(folder), vault.vault_id, name or Path(folder).name)
        self.save(vaults + [known])
        return known

    def remove(self, vault_id: str) -> None:
        """Take a vault off the list; its folder stays as it is."""
        self.save([v for v in self._read() if v.vault_id != vault_id])

    def update(self, vault_id: str, **changes: object) -> KnownVault:
        vaults = self._read()
        for i, known in enumerate(vaults):
            if known.vault_id == vault_id:
                vaults[i] = replace(known, **changes)  # type: ignore[arg-type]
                self.save(vaults)
                return vaults[i]
        raise VaultError("that vault isn't in the list any more")

    def find(self, name_or_folder: str) -> KnownVault:
        """A vault by its name (any case), id, or folder; VaultError when none or several match."""
        vaults = self.load()
        wanted = name_or_folder.strip()
        for known in vaults:
            if known.vault_id == wanted or os.path.normcase(os.path.abspath(known.folder)) == \
                    os.path.normcase(os.path.abspath(wanted)):
                return known
        named = [v for v in vaults if v.name.casefold() == wanted.casefold()]
        if len(named) == 1:
            return named[0]
        if named:
            raise VaultError(f"several vaults are called {wanted}; use the folder instead", "several vaults share a name")
        raise VaultError(f"there is no vault called {wanted}", "no vault has that name")
