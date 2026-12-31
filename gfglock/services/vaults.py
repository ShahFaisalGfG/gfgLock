# vaults.py - the vaults gfgLock has open: unlocking, the drive or copies, auto-lock, and locking
#
# One VaultService lives as long as the app. It keeps each unlocked vault with the way it opened (through
# WinFsp, as a drive or in a private folder, or else with temporary copies), checks every few seconds how long each has gone
# without being used, warns before its auto-lock, and locks it when its time is up. Windows
# locking, sleeping, or signing out locks every vault at once (lock_on_session in Preferences), and
# so does quitting gfgLock. Unlocking runs Argon2id, which takes a moment, so it runs off the UI
# thread; everything else is quick and runs where it is called. Adding and saving files run on a thread
# of the Vaults tab, which holds OpenVault.work; locking stops it and waits for it.

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from gfglock.config.defaults import VaultDefaults
from gfglock.core import locks
from gfglock.core.vault.copies import CopiesSession, default_open_root, wipe_after_crash
from gfglock.core.vault.registry import KnownVault, VaultList
from gfglock.core.vault.vault import UnlockedVault, Vault, VaultError
from gfglock.services import vault_drive
from gfglock.services.vault_access import Programs
from gfglock.system import Mark
from gfglock.system.desktop import SessionWatcher
from gfglock.utils.logging import reason, write_log
from gfglock.utils.settings import load_settings

TICK_MS = 5000
# Seconds before an auto-lock that the warning shows; one minute when the period itself is short.
WARN_SECONDS = 120
# How long locking waits for the file being added or saved to stop. After that the vault locks anyway, and
# takes no change from it any more (VaultIndex.close).
STOP_SECONDS = 10
SHORT_WARN_SECONDS = 60


@dataclass
class OpenVault:
    """One unlocked vault and how it is open."""

    known: KnownVault
    vault: UnlockedVault
    mode: str  # "drive" (open to every program), "folder" (one closed to other programs), or "copies" (without WinFsp or FUSE)
    drive: vault_drive.VaultDrive | None = None
    copies: CopiesSession | None = None
    minutes: int = VaultDefaults.AUTO_LOCK_MINUTES
    # When it was unlocked, or last used through the app itself (touch).
    opened_at: float = field(default_factory=time.monotonic)
    # When the vault locks (monotonic seconds). Use moves it to at least one full period away;
    # extend() adds one period to what is left. 0 until the first refresh().
    deadline: float = 0.0
    warned: bool = False
    locking: bool = False  # waiting for files to close before locking
    # The named mutex that tells the command line (and other gfgLock copies) this vault is open.
    mark: Mark | None = None
    # Held while files are added, saved out, or deleted; `closing` tells that work to stop.
    work: threading.Lock = field(default_factory=threading.Lock)
    closing: threading.Event = field(default_factory=threading.Event)
    # The programs it was unlocked for (`gfglock vault unlock --share-with`), and whether anyone else wants it open.
    programs: Programs = field(default_factory=Programs)
    kept: bool = False

    @property
    def last_activity(self) -> float:
        """The last time someone used the vault (the drive's or the copies' own account of it)."""
        used = self.drive.last_activity if self.drive is not None else \
            self.copies.last_activity if self.copies is not None else self.opened_at
        return max(used, self.opened_at)

    @property
    def period(self) -> float:
        return self.minutes * 60.0

    def refresh(self) -> None:
        """Move the deadline out to one full period after the last use, if that is later."""
        if self.minutes > 0:
            self.deadline = max(self.deadline, self.last_activity + self.period)

    def touch(self) -> None:
        """Someone is using the vault through the app itself (adding or saving files)."""
        self.opened_at = time.monotonic()

    def extend(self, now: float) -> None:
        """One more period on top of the time left."""
        self.refresh()
        if self.minutes > 0:
            self.deadline = max(self.deadline, now) + self.period

    def seconds_left(self, now: float) -> float | None:
        """Seconds until the auto-lock, or None when this vault never locks on its own."""
        if self.minutes <= 0:
            return None
        self.refresh()
        return self.deadline - now

    def set_rights(self) -> None:
        """Let the programs its files are opened in change them, or only read them, as its setting says."""
        if self.drive is not None and self.drive.access is not None:
            self.drive.access.changes = self.known.app_changes
        if self.copies is not None:
            self.copies.read_only = not self.known.app_changes

    def open_files(self) -> int:
        if self.drive is not None:
            return self.drive.open_file_count()
        return len(self.copies.left) if self.copies is not None else 0


class VaultService(QObject):
    """The app's open vaults and their timers. Signals carry vault ids."""

    changed = Signal()
    unlocked = Signal(str)
    unlockFailed = Signal(str, str)  # vault id, message for the user
    lockWarning = Signal(str, int)  # vault id, seconds left
    lockWaiting = Signal(str, int)  # vault id, files still open
    locked = Signal(str)
    notice = Signal(str)
    _unlocked_done = Signal(object, object, str)  # OpenVault or None, KnownVault, error message

    def __init__(self, vault_list: VaultList | None = None, open_root: Path | None = None,
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.vault_list = vault_list or VaultList()
        self._open_root = open_root  # where temporary copies go (None: %LOCALAPPDATA%\gfgLock\Open)
        # Where a vault that doesn't show as a drive is served, in a folder named by its id that shows other
        # programs only what they were given (vault_access.py). Never inside
        # the copies' folder, which is wiped.
        self._mount_root = (open_root or default_open_root()).parent / "Mounts"
        self._open: dict[str, OpenVault] = {}
        # Copies sessions of locked vaults whose copies a program still held open; retried each tick.
        self._leftovers: list[CopiesSession] = []
        self._busy: set[str] = set()
        self._timer = QTimer(self)
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self.tick)
        self._session = SessionWatcher(self.lock_all_for_session)
        self._unlocked_done.connect(self._on_unlocked)
        threading.Thread(target=self._wipe_left_copies, name="wipe-copies", daemon=True).start()

    def _wipe_left_copies(self) -> None:
        """Copies a crash left on the disk don't wait for their vault's next unlock."""
        try:
            wipe_after_crash(self._open_root or default_open_root(),
                             lambda vault_id: vault_id in self._busy or vault_id in self._open or _held(vault_id))
        except OSError as error:
            write_log(f"Wiping left temporary copies failed: {reason(error)}", "critical")

    # ── State ─────────────────────────────────────────────────────────

    def known(self) -> list[KnownVault]:
        return self.vault_list.load()

    def is_open(self, vault_id: str) -> bool:
        return vault_id in self._open

    def is_busy(self, vault_id: str) -> bool:
        return vault_id in self._busy

    def get(self, vault_id: str) -> OpenVault | None:
        return self._open.get(vault_id)

    def open_vaults(self) -> list[OpenVault]:
        return list(self._open.values())

    @property
    def idle(self) -> bool:
        """Nothing is open, being unlocked, or waiting to be wiped."""
        return not (self._open or self._busy or self._leftovers)

    def _settings(self) -> dict:
        return load_settings().get("vaults", {})

    def minutes_for(self, known: KnownVault) -> int:
        if known.auto_lock_minutes >= 0:
            return known.auto_lock_minutes
        return int(self._settings().get("auto_lock_minutes", VaultDefaults.AUTO_LOCK_MINUTES))

    # ── Unlocking ─────────────────────────────────────────────────────

    def unlock(self, vault_id: str, password: str = "", recovery_key: str = "") -> None:
        """Unlock in the background; `unlocked` or `unlockFailed` follows."""
        known = next((k for k in self.known() if k.vault_id == vault_id), None)
        if known is None:
            self.unlockFailed.emit(vault_id, "That vault isn't in the list any more.")
            return
        if vault_id in self._open or vault_id in self._busy:
            return
        if _held(vault_id):
            self.unlockFailed.emit(vault_id, "The vault is open in another gfgLock. Lock it there first.")
            return
        self._busy.add(vault_id)
        self.changed.emit()

        def work() -> None:
            try:
                locked = Vault.open(Path(known.folder))
                vault = locked.recover(recovery_key) if recovery_key else locked.unlock(password)
            except VaultError as error:
                self._unlocked_done.emit(None, known, _sentence(str(error)))
                return
            except OSError as error:
                write_log(f"Unlocking vault {known.short_id} failed: {reason(error)}", "critical")
                self._unlocked_done.emit(None, known, "The vault's folder couldn't be read. Check that its drive "
                                                      "is connected.")
                return
            self._unlocked_done.emit(self._open_vault(known, vault), known, "")

        threading.Thread(target=work, name=f"unlock-{vault_id[:8]}", daemon=True).start()

    def adopt(self, vault: UnlockedVault) -> None:
        """Keep a vault that was just created (already unlocked) open, as an unlock would."""
        known = self.vault_list.add(vault.folder, vault.name)
        self._on_unlocked(self._open_vault(known, vault), known, "")

    def _open_vault(self, known: KnownVault, vault: UnlockedVault) -> OpenVault:
        """Check the vault against what this PC saw of it, absorb the inbox, and serve its files; runs on
        the unlocking thread."""
        known = self._check_copy(known, vault)
        added = vault.absorb_inbox()
        opened = OpenVault(known, vault, "drive" if known.show_drive else "folder", minutes=self.minutes_for(known))
        try:
            if known.show_drive:
                opened.drive = vault_drive.mount(vault, self._settings().get("drive_letter", VaultDefaults.DRIVE_LETTER))
            else:
                opened.drive = vault_drive.mount_folder(vault, self._mount_root / known.vault_id)
        except vault_drive.DriveError as error:
            opened.mode = "copies"  # still usable; the notice says why
            if vault_drive.can_mount():
                write_log(f"Vault {known.short_id} opened with temporary copies: {reason(error)}", "critical")
                self.notice.emit("The vault opened with temporary copies. See the log for details.")
            elif known.show_drive:
                self.notice.emit(f"Showing the vault as a drive needs {vault_drive.NEEDS}. {vault_drive.HOW_TO_INSTALL}")
        copies = CopiesSession(vault, self._open_root)
        if opened.mode == "copies":
            copies.sync()  # copies a crash left behind go back into the vault first
            opened.copies = copies
        elif copies.folder.exists():  # the same, from before the vault could be mounted
            if copies.close():
                self._leftovers.append(copies)
            self._tell_unsaved(known.name, copies)
        opened.set_rights()
        if added:
            self.notice.emit(f"{len(added)} file{'s' if len(added) != 1 else ''} added while {known.name} was "
                             "locked joined the vault.")
        return opened

    def _check_copy(self, known: KnownVault, vault: UnlockedVault) -> KnownVault:
        """Warn when the vault is older than the copy last opened here, or when files were put into a
        sealed vault's inbox; then keep its name (sealed in its header) and generation in the list."""
        if vault.index.generation < known.generation:
            write_log(f"Vault {vault.vault_id} has index generation {vault.index.generation}, below the "
                      f"{known.generation} seen before", "critical")
            self.notice.emit(f"{vault.name} is an older copy than the one gfgLock last opened here. If you "
                             "didn't put it back from a backup, its files may have been changed back to earlier "
                             "versions.")
        foreign = vault.foreign_inbox()
        if foreign:
            self.notice.emit(f"{foreign} file{'s were' if foreign != 1 else ' was'} put into {vault.name}'s inbox "
                             "outside gfgLock. The vault is sealed, so nothing was added.")
        try:
            return self.vault_list.update(known.vault_id, name=vault.name,
                                          generation=max(known.generation, vault.index.generation))
        except (OSError, VaultError) as error:
            write_log(f"The list of vaults couldn't be updated: {reason(error)}", "critical")
            return known

    def _on_unlocked(self, opened: OpenVault | None, known: KnownVault, message: str) -> None:
        self._busy.discard(known.vault_id)
        if opened is None:
            self.unlockFailed.emit(known.vault_id, message)
        else:
            opened.mark = locks.hold_vault(known.vault_id)
            self._open[known.vault_id] = opened
            self._session.start()
            self._timer.start()
            self.unlocked.emit(known.vault_id)
        self.changed.emit()

    # ── Locking ───────────────────────────────────────────────────────

    def lock(self, vault_id: str, force: bool = False) -> bool:
        """Lock a vault. Files other programs still have open for writing make it wait (False), unless `force`
        or the vault's own "close open files" closes them."""
        opened = self._open.get(vault_id)
        if opened is None:
            return True
        if not (force or opened.known.close_files) and opened.drive is not None and opened.drive.open_file_count():
            opened.locking = True
            self.lockWaiting.emit(vault_id, opened.drive.open_file_count())
            self.changed.emit()
            return False
        self._close(opened)
        return True

    def _close(self, opened: OpenVault) -> None:
        vault_id = opened.known.vault_id
        self._open.pop(vault_id, None)
        opened.closing.set()
        if opened.work.acquire(timeout=STOP_SECONDS):
            opened.work.release()
        try:
            if opened.drive is not None:
                opened.drive.unmount()
            if opened.copies is not None:
                still = opened.copies.close()
                if still:
                    self._leftovers.append(opened.copies)
                    self.notice.emit(f"{opened.known.name} is locked. {len(still)} temporary "
                                     f"cop{'ies' if len(still) != 1 else 'y'} still open in another program "
                                     "will be wiped once it is closed.")
                self._tell_unsaved(opened.known.name, opened.copies)
        except (OSError, VaultError) as error:
            write_log(f"Locking vault {opened.known.short_id} hit a problem: {reason(error)}", "critical")
        try:
            opened.vault.close()
            self.vault_list.update(vault_id, generation=opened.vault.index.generation)
        except (OSError, VaultError) as error:
            write_log(f"The list of files of vault {opened.known.short_id} couldn't be saved: {reason(error)}", "critical")
        finally:
            opened.programs.release()
            locks.release_vault(opened.mark)
        self.locked.emit(vault_id)
        self.changed.emit()

    def _tell_unsaved(self, name: str, copies: CopiesSession) -> None:
        if copies.unsaved:
            write_log(f"{len(copies.unsaved)} changed copies couldn't be saved into a vault", "critical")
            self.notice.emit(f"Changes to {copies.unsaved[0].rsplit('/', 1)[-1] if len(copies.unsaved) == 1 else 'some files'} "
                             f"couldn't be saved into {name}. gfgLock keeps them and tries again at the next unlock.")

    def lock_abandoned(self) -> None:
        """Lock the vaults that were unlocked only for programs that have ended since."""
        for opened in list(self._open.values()):
            if not opened.kept and not opened.locking and opened.programs.all_ended():
                self.lock(opened.known.vault_id)

    def reread(self) -> None:
        """Take the open vaults' choices from the list again, after one changed there."""
        listed = {known.vault_id: known for known in self.known()}
        for opened in self._open.values():
            opened.known = listed.get(opened.known.vault_id, opened.known)
            opened.set_rights()
            self._set_minutes(opened)
        self.changed.emit()

    def _set_minutes(self, opened: OpenVault) -> None:
        """Give an open vault the auto-lock time it has now."""
        minutes = self.minutes_for(opened.known)
        if minutes != opened.minutes:
            opened.minutes = minutes
            opened.deadline = 0.0  # the new period counts from the last use
            opened.warned = False

    def lock_all(self, force: bool = True) -> None:
        for opened in list(self._open.values()):
            self.lock(opened.known.vault_id, force)

    def lock_all_for_session(self) -> None:
        """The screen locked, the PC slept, or the user signed out."""
        if self._open and self._settings().get("lock_on_session", VaultDefaults.LOCK_ON_SESSION):
            self.lock_all(force=True)

    def extend(self, vault_id: str) -> None:
        """Add one period to the time the vault has left (this time only; the setting stays)."""
        opened = self._open.get(vault_id)
        if opened is not None:
            opened.extend(time.monotonic())
            opened.warned = False
            self.changed.emit()

    # ── The timer ─────────────────────────────────────────────────────

    def tick(self) -> None:
        """Warn, lock idle vaults, finish locks that waited for files, and retry leftover wipes."""
        now = time.monotonic()
        for opened in list(self._open.values()):
            if opened.copies is not None:
                opened.copies.sync()
            self._absorb(opened)
            if opened.locking:
                if opened.known.close_files or opened.open_files() == 0:
                    self._close(opened)
                continue
            self._set_minutes(opened)  # the command line may have changed the setting
            left = opened.seconds_left(now)
            if left is None:
                continue
            warn_at = SHORT_WARN_SECONDS if opened.minutes <= 5 else WARN_SECONDS
            if left <= 0:
                if not self.lock(opened.known.vault_id):
                    continue
            elif left <= warn_at and not opened.warned:
                opened.warned = True
                self.lockWarning.emit(opened.known.vault_id, int(left))
            elif left > warn_at:
                opened.warned = False
        for session in list(self._leftovers):
            if not session.retry_wipe():
                self._leftovers.remove(session)
        if not self._open and not self._leftovers:
            self._timer.stop()
        self.changed.emit()

    def _absorb(self, opened: OpenVault) -> None:
        """Take in files the command line or Media Downloader added while the vault is open."""
        try:
            added = opened.vault.absorb_inbox()
        except (OSError, VaultError) as error:
            write_log(f"Adding new files to vault {opened.known.short_id} failed: {reason(error)}", "critical")
            return
        if added:
            names = added[0].name if len(added) == 1 else f"{len(added)} files"
            self.notice.emit(f"{names} joined {opened.known.name}.")

    def shutdown(self) -> None:
        """Lock everything (gfgLock is quitting)."""
        self.lock_all(force=True)
        self._timer.stop()
        self._session.stop()


def _held(vault_id: str) -> bool:
    """True while another gfgLock has the vault open."""
    return locks.vault_held(vault_id)


def _sentence(text: str) -> str:
    text = text.strip()
    return (text[:1].upper() + text[1:]).rstrip(".") + "." if text else text
