# vault_drive.py - making an unlocked vault's files reachable for other programs
#
# The rules are in services/vault_serving.py; Windows is answered by services/vault_winfsp.py and
# Linux by services/vault_fuse.py. Without WinFsp or FUSE, a vault opens files as temporary copies.

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path

from gfglock.core.vault.vault import UnlockedVault
from gfglock.services.vault_access import VaultAccess
from gfglock.services.vault_serving import READ_ACTIVITY_BYTES, DriveError, VaultDrive
from gfglock.system import ON_WINDOWS

if sys.platform == "win32":
    from gfglock.services import vault_winfsp as _side
else:
    from gfglock.services import vault_fuse as _side

NEEDS = "WinFsp" if ON_WINDOWS else "FUSE 3"
HOW_TO_INSTALL = "Install it from Preferences > Vaults." if ON_WINDOWS else "Install the fuse3 package."


def can_mount() -> bool:
    """True when this PC has what serving a vault needs."""
    return _side.available()


def _check() -> None:
    if not can_mount():
        raise DriveError(f"{NEEDS} isn't installed")


def mount(vault: UnlockedVault, preferred_letter: str, on_activity: Callable[[], None] | None = None) -> VaultDrive:
    """Show the vault to every program: on the preferred letter (or the nearest free one), or in the folder
    gfgLock/<name> of the user's own on Linux. DriveError when it can't."""
    _check()
    drive = _side.drive(vault, preferred_letter, on_activity)
    drive.mount()
    return drive


def mount_folder(vault: UnlockedVault, folder: Path, on_activity: Callable[[], None] | None = None) -> VaultDrive:
    """Serve the vault in `folder` instead, closed to other programs but for what its `access` lets through;
    DriveError when it can't."""
    _check()
    drive = _side.folder(vault, folder, VaultAccess(), on_activity)
    drive.mount()
    return drive


__all__ = ["HOW_TO_INSTALL", "NEEDS", "READ_ACTIVITY_BYTES", "DriveError", "VaultDrive", "can_mount", "mount",
           "mount_folder"]
