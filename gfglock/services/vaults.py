# vaults.py - the vaults gfgLock has open: unlocking, the drive or copies, auto-lock, and locking
#
# One VaultService lives as long as the app. It keeps each unlocked vault with the way it opened (a
# drive through WinFsp, or temporary copies), checks every few seconds how long each has gone
# without being used, warns before its auto-lock, and locks it when its time is up. Windows
# locking, sleeping, or signing out locks every vault at once (lock_on_session in Preferences), and
# so does quitting gfgLock. Unlocking runs Argon2id, which takes a moment, so it runs off the UI
# thread; everything else is quick and runs where it is called.

from __future__ import annotations

import ctypes
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication, QObject, QTimer, Signal

from gfglock.config.defaults import VaultDefaults
from gfglock.core import locks
from gfglock.core.vault.copies import CopiesSession
from gfglock.core.vault.registry import KnownVault, VaultList
from gfglock.core.vault.vault import UnlockedVault, Vault, VaultError
from gfglock.services import vault_drive
from gfglock.utils.logging import write_log
from gfglock.utils.settings import load_settings

TICK_MS = 5000
# Seconds before an auto-lock that the warning shows; one minute when the period itself is short.
WARN_SECONDS = 120
SHORT_WARN_SECONDS = 60


@dataclass
class OpenVault:
    """One unlocked vault and how it is open."""

    known: KnownVault
    vault: UnlockedVault
    mode: str  # "drive" or "copies"
    drive: vault_drive.VaultDrive | None = None
    copies: CopiesSession | None = None
    minutes: int = VaultDefaults.AUTO_LOCK_MINUTES
    opened_at: float = field(default_factory=time.monotonic)
    # When the vault locks (monotonic seconds). Use moves it to at least one full period away;
    # Keep open adds one period to what is left. 0 until the first refresh().
    deadline: float = 0.0
    warned: bool = False
    locking: bool = False  # waiting for files to close before locking
    # The named mutex that tells the command line (and other gfgLock copies) this vault is open.
    mark: int = 0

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

    def extend(self, now: float) -> None:
        """Keep open: one more period on top of the time left."""
        self.refresh()
        if self.minutes > 0:
            self.deadline = max(self.deadline, now) + self.period

    def seconds_left(self, now: float) -> float | None:
        """Seconds until the auto-lock, or None when this vault never locks on its own."""
        if self.minutes <= 0:
            return None
        self.refresh()
        return self.deadline - now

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
        self._open: dict[str, OpenVault] = {}
        # Copies sessions of locked vaults whose copies a program still held open; retried each tick.
        self._leftovers: list[CopiesSession] = []
        self._busy: set[str] = set()
        self._timer = QTimer(self)
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self.tick)
        self._session = _SessionWatcher(self.lock_all_for_session)
        self._unlocked_done.connect(self._on_unlocked)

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

    def _settings(self) -> dict:
        return load_settings().get("vaults", {})

    def mode_for(self, known: KnownVault) -> str:
        return known.open_mode or self._settings().get("open_mode", VaultDefaults.OPEN_MODE)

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
                write_log(f"Unlocking vault {known.name} failed: {error}", "critical")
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
        """Check the vault against what this PC saw of it, absorb the inbox, and open the drive or the
        copies; runs on the unlocking thread."""
        known = self._check_copy(known, vault)
        added = vault.absorb_inbox()
        mode = self.mode_for(known)
        opened = OpenVault(known, vault, mode, minutes=self.minutes_for(known))
        if mode == "drive":
            try:
                letter = self._settings().get("drive_letter", VaultDefaults.DRIVE_LETTER)
                opened.drive = vault_drive.mount(vault, letter)
            except vault_drive.DriveError as error:
                write_log(f"Vault {known.name} couldn't open as a drive: {error}", "critical")
                opened.mode = "copies"  # still usable; the notice says why
                self.notice.emit(_drive_fallback(str(error)))
        if opened.mode == "copies":
            copies = CopiesSession(vault, self._open_root)
            copies.sync()  # copies a crash left behind go back into the vault first
            opened.copies = copies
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
            write_log(f"The list of vaults couldn't be updated: {error}", "critical")
            return known

    def _on_unlocked(self, opened: OpenVault | None, known: KnownVault, message: str) -> None:
        self._busy.discard(known.vault_id)
        if opened is None:
            self.unlockFailed.emit(known.vault_id, message)
        else:
            opened.mark = locks.hold_vault(known.vault_id) if sys.platform == "win32" else 0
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
            opened.vault.close()
            self.vault_list.update(vault_id, generation=opened.vault.index.generation)
        except (OSError, VaultError) as error:
            write_log(f"Locking vault {opened.known.name} hit a problem: {error}", "critical")
        finally:
            locks.release_vault(opened.mark)
        self.locked.emit(vault_id)
        self.changed.emit()

    def lock_all(self, force: bool = True) -> None:
        for opened in list(self._open.values()):
            self.lock(opened.known.vault_id, force)

    def lock_all_for_session(self) -> None:
        """Windows locked, slept, or signed out."""
        if self._open and self._settings().get("lock_on_session", VaultDefaults.LOCK_ON_SESSION):
            self.lock_all(force=True)

    def extend(self, vault_id: str) -> None:
        """Keep open: add one period to the time the vault has left (this time only; the setting stays)."""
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
            write_log(f"Adding new files to vault {opened.known.name} failed: {error}", "critical")
            return
        if added:
            names = added[0].name if len(added) == 1 else f"{len(added)} files"
            self.notice.emit(f"{names} joined {opened.known.name}.")

    def shutdown(self) -> None:
        """Lock everything (gfgLock is quitting)."""
        self.lock_all(force=True)
        self._session.stop()


def _sentence(text: str) -> str:
    text = text.strip()
    return (text[:1].upper() + text[1:]).rstrip(".") + "." if text else text


def _drive_fallback(reason: str) -> str:
    if "isn't installed" in reason:
        return "The vault opened with temporary copies: opening it as a drive needs WinFsp. Install it from Preferences > Vaults."
    return "The vault opened with temporary copies because the drive couldn't be added. See the log for details."


# ── Windows session events ─────────────────────────────────────────────

_WM_WTSSESSION_CHANGE = 0x02B1
_WM_POWERBROADCAST = 0x0218
_WTS_SESSION_LOGOFF = 0x6
_WTS_SESSION_LOCK = 0x7
_PBT_APMSUSPEND = 0x4


class _MSG(ctypes.Structure):
    _fields_ = [("hwnd", ctypes.c_void_p), ("message", ctypes.c_uint), ("wParam", ctypes.c_size_t),
                ("lParam", ctypes.c_ssize_t), ("time", ctypes.c_uint32), ("pt_x", ctypes.c_long),
                ("pt_y", ctypes.c_long)]


class _SessionWatcher(QAbstractNativeEventFilter):
    """Calls back when Windows locks, signs out, or goes to sleep (while any vault is open)."""

    def __init__(self, on_event) -> None:
        super().__init__()
        self._on_event = on_event
        self._window = None
        self._installed = False

    def start(self) -> None:
        if self._installed or sys.platform != "win32":
            return
        from PySide6.QtGui import QWindow  # the GUI module, only once a vault is open

        self._window = QWindow()  # never shown; it receives the session messages
        self._window.create()
        try:
            ctypes.WinDLL("wtsapi32").WTSRegisterSessionNotification(ctypes.c_void_p(int(self._window.winId())), 0)
        except OSError as error:
            write_log(f"Watching for Windows locking failed: {error}", "critical")
        app = QCoreApplication.instance()
        if app is not None:
            app.installNativeEventFilter(self)
        self._installed = True

    def stop(self) -> None:
        if not self._installed:
            return
        app = QCoreApplication.instance()
        if app is not None:
            app.removeNativeEventFilter(self)
        if self._window is not None:
            try:
                ctypes.WinDLL("wtsapi32").WTSUnRegisterSessionNotification(ctypes.c_void_p(int(self._window.winId())))
            except OSError:
                pass
        self._installed = False

    def nativeEventFilter(self, event_type, message):  # noqa: N802 - Qt's name
        if event_type != b"windows_generic_MSG" and event_type != "windows_generic_MSG":
            return False, 0
        msg = _MSG.from_address(int(message))
        if (msg.message == _WM_WTSSESSION_CHANGE and msg.wParam in (_WTS_SESSION_LOCK, _WTS_SESSION_LOGOFF)) or \
                (msg.message == _WM_POWERBROADCAST and msg.wParam == _PBT_APMSUSPEND):
            QTimer.singleShot(0, self._on_event)
        return False, 0
