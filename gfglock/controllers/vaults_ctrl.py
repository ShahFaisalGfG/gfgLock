# vaults_ctrl.py - the Vaults tab: the list of vaults, creating, unlocking, and locking them
#
# The heavy parts live elsewhere: core/vault (the format), services/vaults.py (open vaults and their
# timers), services/vault_drive.py (the drive), and services/winfsp.py (installing WinFsp). An open
# vault's files are vault_files_ctrl.py's. This controller turns the rest into properties and slots for
# QML. Work that can take a while (creating a vault runs Argon2id) runs on a worker thread and reports
# back through a queued signal.

from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

from PySide6.QtCore import Property, QObject, QStandardPaths, QUrl, Signal, Slot

from gfglock.config.defaults import VaultDefaults
from gfglock.core import locks, passwords
from gfglock.core.vault.registry import KnownVault, default_vault_folder, free_vault_folder
from gfglock.core.vault.vault import Vault, VaultError, is_vault
from gfglock.services import recycle, vault_drive, winfsp
from gfglock.services.vaults import VaultService
from gfglock.system import FILE_MANAGER, SYSTEM_NAME, TRASH
from gfglock.system.desktop import open_apart, print_file, show_in_folder
from gfglock.utils import paths
from gfglock.utils.helpers import DOT, format_bytes
from gfglock.utils.logging import reason, write_log
from gfglock.utils.secret_clipboard import SecretClipboard

_RECOVERY_TEXT = """gfgLock recovery key

Vault: {name}
Vault id: {vault_id}
Saved: {saved}

Recovery key:
{key}

If you forget this vault's password, open gfgLock, choose the vault's More actions > Recover access,
and type the key above. You then choose a new password.

Anyone who has this key can open the vault. Keep a copy off this PC: print it, or move it to a USB
drive or a password manager, and delete this file once it is safe elsewhere.
"""


# How many messages a gfgLock without a window keeps for the next program that asks.
_MOST_UNHEARD = 20


def local_path(url_or_path: str) -> Path:
    return Path(QUrl(url_or_path).toLocalFile() or url_or_path)


class VaultsController(QObject):
    """Everything the Vaults tab shows and does."""

    changed = Signal()
    notice = Signal(str)
    unlockFailed = Signal(str, str)
    openedHere = Signal(str)  # a vault opened from this window, not for a command or another app
    created = Signal(str, str)  # vault id, recovery key text
    createFailed = Signal(str)
    recoveryKeyShown = Signal(str, str)  # vault id, a new recovery key (after recovering)
    lockWarning = Signal(str, str, str, int, str)  # vault id, name, where its drive is or "", seconds left, what extending it is called
    vaultSupportChanged = Signal()
    _done = Signal(object)  # a callable to run on the UI thread

    def __init__(self, service: VaultService | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._service = service or VaultService(parent=self)
        self._service.changed.connect(self.changed)
        self._service.notice.connect(self.notice)
        self._service.unlockFailed.connect(self.unlockFailed)
        self._service.unlocked.connect(self._on_unlocked)
        self._service.lockWarning.connect(self._on_warning)
        self._service.lockWaiting.connect(self._on_waiting)
        self._done.connect(lambda work: work())
        self._working: set[str] = set()
        self._winfsp_busy = False
        self._pending_key: dict[str, str] = {}  # vault id -> recovery key shown at creation, until Finish
        self._clipboard = SecretClipboard(self)
        self._recovering = ""  # the vault being unlocked with its recovery key
        self._typed: set[str] = set()  # those being unlocked with a password typed in the window
        # Command-line unlocks waiting for their answer: vault id -> the replies to send
        self._waiting_replies: dict[str, list] = {}
        self._service.unlockFailed.connect(self._answer_failed)
        # Without a window (hold_quietly), what it would have said goes with the next answer instead.
        self._unheard: list[str] | None = None
        self.notice.connect(self._keep_notice)

    def hold_quietly(self, on: bool) -> None:
        """Whether gfgLock runs without a window, holding vaults open for other programs."""
        self._unheard = [] if on else None

    def _keep_notice(self, message: str) -> None:
        if self._unheard is not None:
            self._unheard = [*self._unheard, message][-_MOST_UNHEARD:]

    def _take_unheard(self) -> list[str]:
        if not self._unheard:
            return []
        messages, self._unheard = self._unheard, []
        return messages

    @property
    def idle(self) -> bool:
        """No vault is open or being worked on, and nobody waits for an answer."""
        return self._service.idle and not self._working and not self._waiting_replies

    @property
    def service(self) -> VaultService:
        return self._service

    def set_working(self, vault_id: str, on: bool) -> None:
        """Show a vault as busy while its files are added, saved, or deleted (vault_files_ctrl.py)."""
        if on:
            self._working.add(vault_id)
        else:
            self._working.discard(vault_id)
        self.changed.emit()

    def _later(self, work) -> None:
        """Run `work` on the UI thread (from a worker)."""
        self._done.emit(work)

    def _thread(self, name: str, work) -> None:
        threading.Thread(target=work, name=name, daemon=True).start()

    # ── The list ──────────────────────────────────────────────────────

    @Property(list, notify=changed)
    def vaults(self) -> list[dict[str, Any]]:
        """One map per vault for the list, in the order they were added."""
        rows = []
        now = time.monotonic()
        for known in self._service.known():
            opened = self._service.get(known.vault_id)
            missing = not is_vault(Path(known.folder))
            row: dict[str, Any] = {
                "vaultId": known.vault_id, "name": known.name, "folder": known.folder,
                "state": "missing" if missing else "busy" if self._service.is_busy(known.vault_id)
                or known.vault_id in self._working else "open" if opened else "locked",
                "mode": opened.mode if opened else "", "showDrive": known.show_drive, "ownMinutes": known.auto_lock_minutes,
                "closeFiles": known.close_files,
                "appChanges": known.app_changes,
                "drive": opened.drive.shown_at if opened and opened.drive else "",
                "canDelete": not missing,  # its folder holds a vault header (readable by this gfgLock or not)
                "detail": "", "locksIn": "", "extendText": "",
                # Sealed: nothing can be added without the password. Otherwise apps (Media Downloader)
                # add files while it is locked.
                "sealed": True,
            }
            if opened:
                row["sealed"] = not opened.vault.takes_locked_files
                files, size = opened.vault.index.totals()
                row["detail"] = f"{files} file{'s' if files != 1 else ''}{DOT}{format_bytes(size, strip_zeros=True)}"
                left = opened.seconds_left(now)
                row["locksIn"] = "" if left is None else _locks_in(left, opened.locking)
                row["extendText"] = "" if left is None else extend_text(opened.minutes)
            elif missing:
                row["detail"] = "Its folder isn't there; connect its drive, or remove it from the list"
            else:
                try:
                    locked = Vault.open(Path(known.folder))
                except (VaultError, OSError) as error:
                    # A header this gfgLock can't read (damaged, or from an early test version): the row
                    # says why and offers only removing it from the list.
                    row["state"] = "missing"
                    row["detail"] = sentence(str(error)) if isinstance(error, VaultError) else "Its folder can't be read"
                    rows.append(row)
                    continue
                row["sealed"] = not locked.takes_locked_files
                pending = locked.pending_inbox()
                row["detail"] = f"{pending} new file{'s' if pending != 1 else ''} waiting for the next unlock" \
                    if pending else "Locked"
            rows.append(row)
        return rows

    @Property(bool, notify=vaultSupportChanged)
    def vaultSupportInstalled(self) -> bool:
        return vault_drive.can_mount()

    @Property(str, constant=True)
    def vaultSupportName(self) -> str:
        """What opening a vault without temporary copies needs on this system."""
        return vault_drive.NEEDS

    @Property(bool, notify=vaultSupportChanged)
    def vaultSupportBusy(self) -> bool:
        return self._winfsp_busy

    @Property(list, constant=True)
    def autoLockOptions(self) -> list[dict[str, Any]]:
        return [{"label": f"After {m} minutes" if m else "Never", "code": m} for m in VaultDefaults.AUTO_LOCK_CHOICES]

    # ── Creating and adding ───────────────────────────────────────────

    @Slot(str, str, bool, result=str)
    def passwordBlocker(self, password: str, confirm: str, confirm_finished: bool) -> str:
        """What is still wrong with a new vault password, or "" (the Encrypt tab's rules)."""
        return passwords.blocker("encrypt", password, confirm, confirm_finished)

    @Slot(str, str, bool, result=bool)
    def passwordMismatch(self, password: str, confirm: str, confirm_finished: bool) -> bool:
        return passwords.mismatch(password, confirm, confirm_finished)

    @Slot(result=str)
    def defaultFolder(self) -> str:
        r"""The first free %USERPROFILE%\.gfglock\Vaults\Vault N (core/vault/registry.py)."""
        try:
            return str(default_vault_folder())
        except OSError as error:
            write_log(f"The vaults folder couldn't be made: {reason(error)}", "critical")
            return ""

    @Slot(str, result=str)
    def folderInside(self, parent_url: str) -> str:
        """The new vault's folder in the chosen folder: its first free "Vault N"."""
        return str(free_vault_folder(local_path(parent_url)))

    @Slot(str, str, str, bool)
    def createVault(self, name: str, folder: str, password: str, takes_locked_files: bool) -> None:
        """Make a vault and open it; `created` carries its recovery key for the next step. A vault made
        for Media Downloader takes files while locked; one made here is sealed."""
        target = local_path(folder)

        def work() -> None:
            try:
                unlocked, key = Vault.create(target, name, password, takes_locked_files=takes_locked_files)
            except (VaultError, OSError) as error:
                message = sentence(str(error)) if isinstance(error, VaultError) else \
                    "The vault's folder couldn't be created there. Choose another folder."
                self._later(lambda: self.createFailed.emit(message))
                return

            def finish() -> None:
                self._service.adopt(unlocked)
                self._pending_key[unlocked.vault_id] = key
                self.created.emit(unlocked.vault_id, key)
            self._later(finish)
        self._thread("create-vault", work)

    @Slot(str, result=str)
    def saveRecoveryKey(self, vault_id: str) -> str:
        """Write the recovery key into Documents and show it in File Explorer; returns the file's path."""
        key = self._pending_key.get(vault_id, "")
        known = self._known(vault_id)
        if not key or known is None:
            return ""
        documents = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation))
        stem = f"gfgLock recovery key - {_safe_name(known.name) or 'vault'} - {date.today().isoformat()}"
        target = documents / f"{stem}.txt"
        number = 2
        while target.exists():
            target = documents / f"{stem} ({number}).txt"
            number += 1
        try:
            target.write_text(_RECOVERY_TEXT.format(name=known.name, vault_id=vault_id, key=key,
                                                    saved=date.today().isoformat()), encoding="utf-8")
        except OSError as error:
            write_log(f"Saving a recovery key failed: {reason(error)}", "critical")
            self.notice.emit("The recovery key couldn't be saved in Documents. Copy it, or print it, instead.")
            return ""
        try:
            show_in_folder(str(target))
        except OSError as error:
            write_log(f"Showing a saved recovery key failed: {reason(error)}", "critical")
        return str(target)

    @Slot(str)
    def printRecoveryKey(self, vault_id: str) -> None:
        """Print the saved key file."""
        path = self.saveRecoveryKey(vault_id)
        if path:
            try:
                print_file(path)
            except OSError:
                self.notice.emit(f"Printing needs a printer set up in {SYSTEM_NAME}. The key is saved in Documents.")

    @Slot(str)
    def copyRecoveryKey(self, vault_id: str) -> None:
        key = self._pending_key.get(vault_id, "")
        if key:
            self._clipboard.copy(key)
            self.notice.emit("Recovery key copied. It leaves the clipboard in 2 minutes.")

    @Slot(str)
    def finishRecoveryKey(self, vault_id: str) -> None:
        """The user saved the key: forget it here."""
        self._pending_key.pop(vault_id, None)

    @Slot(str, result=bool)
    def documentsSynced(self, _vault_id: str) -> bool:
        """True when Documents sits in a OneDrive folder, so a saved key syncs too."""
        documents = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
        return "onedrive" in documents.casefold()

    @Slot(str)
    def addExisting(self, folder: str) -> None:
        try:
            known = self._service.vault_list.add(local_path(folder))
        except VaultError as error:
            self.notice.emit(sentence(str(error)))
            return
        except OSError:
            self.notice.emit("That folder couldn't be read.")
            return
        self.notice.emit(f"{known.name} is in the list. Its own name shows once it is unlocked.")
        self.changed.emit()

    @Slot(str)
    def removeFromList(self, vault_id: str) -> None:
        self._service.lock(vault_id, force=True)
        self._service.vault_list.remove(vault_id)
        self.notice.emit("Removed from the list. The vault's folder is untouched; Add existing vault brings it back.")
        self.changed.emit()

    @Slot(str)
    def deleteVault(self, vault_id: str) -> None:
        """Lock the vault, move its encrypted folder to the Recycle Bin, and take it off the list."""
        known = self._known(vault_id)
        if known is None:
            return
        folder = Path(known.folder)
        # Only a folder holding a vault header is ever moved: the list is a file anyone can edit.
        if not is_vault(folder) or folder.parent == folder:
            self.notice.emit("That folder isn't a vault, so it wasn't deleted. Remove it from the list instead.")
            return
        self._service.lock(vault_id, force=True)
        if locks.vault_held(vault_id):
            self.notice.emit(f"{known.name} is open in another copy of gfgLock. Lock it there first.")
            return
        self._working.add(vault_id)
        self.changed.emit()

        def work() -> None:
            moved = recycle.to_recycle_bin(folder.resolve())

            def finish() -> None:
                self._working.discard(vault_id)
                if moved:
                    self._service.vault_list.remove(vault_id)
                    self.notice.emit(f"{known.name} is in the {TRASH}. Empty the {TRASH} to delete it for good.")
                else:
                    self.notice.emit(f"{known.name} couldn't be moved to the {TRASH}. Close any program using its "
                                     "folder, then try again.")
                self.changed.emit()
            self._later(finish)
        self._thread("delete-vault", work)

    # ── Unlocking and locking ─────────────────────────────────────────

    @Slot(str, str)
    def unlock(self, vault_id: str, password: str) -> None:
        """Unlock a vault with the password typed in the window; one that shows as a drive opens in File Explorer too."""
        self._typed.add(vault_id)
        self._service.unlock(vault_id, password=password)

    @Slot(str, str)
    def recover(self, vault_id: str, recovery_key: str) -> None:
        self._recovering = vault_id
        self._service.unlock(vault_id, recovery_key=recovery_key)

    @Slot(str, str, result=str)
    def setPasswordAfterRecovery(self, vault_id: str, password: str) -> str:
        """After a recovery unlock: set the new password and replace the seen recovery key. Returns "" or why not."""
        opened = self._service.get(vault_id)
        if opened is None:
            return "The vault isn't open any more."
        try:
            opened.vault.change_password(password)
            key = opened.vault.new_recovery_key()
        except (VaultError, OSError) as error:
            return sentence(str(error))
        self._pending_key[vault_id] = key
        self.recoveryKeyShown.emit(vault_id, key)
        return ""

    @Slot(str, str, str, result=str)
    def changePassword(self, vault_id: str, current: str, new: str) -> str:
        """Change an open vault's password after checking the current one. Returns "" or why not."""
        problem = self._change_password(vault_id, current, new)
        if not problem and (opened := self._service.get(vault_id)) is not None:
            self.notice.emit(f"{opened.known.name}'s password changed.")
        return problem

    def _change_password(self, vault_id: str, current: str, new: str) -> str:
        """The same without the notice, for another program: its answer says so already."""
        opened = self._service.get(vault_id)
        if opened is None:
            return "Unlock the vault first."
        try:
            if not Vault.open(Path(opened.known.folder)).check_password(current):
                return "The current password is wrong."
            opened.vault.change_password(new)
        except (VaultError, OSError) as error:
            return sentence(str(error))
        return ""

    @Slot(str)
    def lock(self, vault_id: str) -> None:
        self._service.lock(vault_id)

    @Slot()
    def lockAll(self) -> None:
        """Lock every open vault, as each one's Lock does."""
        for known in self._service.known():
            if self._service.get(known.vault_id) is not None:
                self._service.lock(known.vault_id)

    @Slot(str)
    def lockNow(self, vault_id: str) -> None:
        self._service.lock(vault_id, force=True)

    @Slot(str)
    def extend(self, vault_id: str) -> None:
        self._service.extend(vault_id)

    @Slot(str)
    def openDrive(self, vault_id: str) -> None:
        """Show a vault in File Explorer, when it is open as a drive."""
        opened = self._service.get(vault_id)
        if opened is not None and opened.drive is not None and opened.drive.shows_everything:
            self._show(opened.drive.root)

    @Slot(str)
    def revealFolder(self, vault_id: str) -> None:
        known = self._known(vault_id)
        if known is not None:
            self._show(known.folder)

    def _show(self, folder: str) -> None:
        try:
            open_apart(folder)
        except OSError as error:
            write_log(f"Opening a vault's folder failed: {reason(error)}", "critical")
            self.notice.emit(f"Couldn't open {FILE_MANAGER}.")

    @Slot(str, bool)
    def setTakesLockedFiles(self, vault_id: str, on: bool) -> None:
        self._change_kind(vault_id, on, lambda _worked, message: self.notice.emit(message))

    def _change_kind(self, vault_id: str, on: bool, tell: Callable[[bool, str], None]) -> None:
        """Let apps add files to an open vault while it is locked, or seal it again; `tell` hears how it went."""
        opened = self._service.get(vault_id)
        if opened is None:
            tell(False, "Unlock the vault first.")
            return
        self._working.add(vault_id)
        self.changed.emit()

        def work() -> None:
            worked = True
            try:
                opened.vault.set_takes_locked_files(on)
                message = (f"{opened.known.name} now accepts files while it is locked; they join it at the next unlock."
                           if on else
                           f"{opened.known.name} is sealed: nothing can be added to it without its password.")
            except (VaultError, OSError) as error:
                write_log(f"Changing whether vault {vault_id} takes files while locked failed: {reason(error)}", "critical")
                worked, message = False, "That couldn't be changed. Check that the vault's folder can be written."

            def finish() -> None:
                self._working.discard(vault_id)
                tell(worked, message)
                self.changed.emit()
            self._later(finish)
        self._thread("vault-kind", work)

    @Slot(str, bool)
    def setShowDrive(self, vault_id: str, on: bool) -> None:
        """Whether this vault shows as a drive in File Explorer while it is unlocked, from its next unlock."""
        self._service.vault_list.update(vault_id, show_drive=on)
        opened = self._service.get(vault_id)
        if opened is not None and (opened.mode == "drive") != on:
            self.notice.emit(f"{opened.known.name} {'shows' if on else 'stops showing'} as a drive from its next unlock.")
        self.changed.emit()

    @Slot(str, int)
    def setAutoLock(self, vault_id: str, minutes: int) -> None:
        """This vault's own auto-lock (-1 follows Preferences)."""
        self._service.vault_list.update(vault_id, auto_lock_minutes=minutes)
        self._service.reread()

    @Slot(str, bool)
    def setCloseFiles(self, vault_id: str, on: bool) -> None:
        """Whether locking this vault closes the files open on its drive instead of waiting for them."""
        self._service.vault_list.update(vault_id, close_files=on)
        self._service.reread()

    @Slot(str, bool)
    def setAppChanges(self, vault_id: str, on: bool) -> None:
        """Whether the programs this vault's files are opened in may change them (a drive always lets them)."""
        self._service.vault_list.update(vault_id, app_changes=on)
        self._service.reread()

    # ── Requests from the command line (gfglock vault unlock/lock) ────────

    def handle_request(self, request: dict, reply) -> None:
        """Answer a vault request that came over the pipe (see cli_vaults.py)."""
        action = str(request.get("action", ""))
        vault_id = str(request.get("vault_id", ""))
        asker = _whole(request.get("asker"))
        if action == "status":
            reply({"ok": True, "vaults": [self._state_of(v.known.vault_id, asker) for v in self._service.open_vaults()],
                   "window": self._unheard is None, "notices": self._take_unheard()})
            return
        if action == "reread":
            self._service.reread()
            reply({"ok": True, "message": "Done."})
            return
        if action == "extend":
            self._service.extend(vault_id)
            state = self._state_of(vault_id, asker)
            reply({"ok": state["open"], **state, "message": "Extended." if state["open"] else "That vault isn't open."})
            return
        if action in ("kind", "password"):
            # Only for a program that sees the vault's files, as anyone at the window does.
            if self._service.is_open(vault_id) and not self._sees_all(vault_id, asker):
                reply({"ok": False, "error": "not_allowed",
                       "message": "Only a program given the vault's password can change that while it is open."})
            elif action == "kind":
                self._change_kind(vault_id, request.get("on") is True,
                                  lambda worked, message: reply({"ok": worked, "message": message}))
            else:
                problem = self._change_password(vault_id, str(request.get("password", "")), str(request.get("new_password", "")))
                reply({"ok": not problem, "message": problem or "The password changed."})
            return
        if action == "share":
            reply(self._share(vault_id, str(request.get("item", "")), asker))
            return
        if action == "lock":
            ids = [v.known.vault_id for v in self._service.open_vaults()] if vault_id == "all" else [vault_id]
            unheard = self._unheard
            waiting = [i for i in ids if self._service.is_open(i) and not self._service.lock(i, bool(request.get("force")))]
            if waiting:
                self._unheard = unheard  # the answer says that it waits
            reply({"ok": True, "locked": [i for i in ids if not self._service.is_open(i)], "waiting": waiting,
                   "message": "Locks once its files are closed." if waiting else "Locked."})
            return
        if action != "unlock":
            reply({"ok": False, "error": "unknown_request", "message": "gfgLock didn't understand the request."})
            return
        if self._known(vault_id) is None:
            # Added from the command line before this window read the list.
            reply({"ok": False, "error": "not_found", "message": "That vault isn't in gfgLock's list."})
            return
        guest = _whole(request.get("share_with"))
        if self._service.is_open(vault_id):
            self._answer_if_password(vault_id, str(request.get("password", "")), guest, reply)
            return
        self._unlock_for(vault_id, str(request.get("password", "")), guest, reply)

    def _unlock_for(self, vault_id: str, password: str, guest: int, reply) -> None:
        self._waiting_replies.setdefault(vault_id, []).append((reply, guest))
        self._service.unlock(vault_id, password=password)

    def _share(self, vault_id: str, item: str, asker: int) -> dict:
        """Let any program open one file of an open vault, for a program that sees them all itself."""
        opened = self._service.get(vault_id)
        if opened is None or opened.drive is None:
            return {"ok": False, "error": "not_open", "message": "That vault isn't open."}
        if not self._sees_all(vault_id, asker):
            return {"ok": False, "error": "not_allowed", "message": "Only a program given the vault's password can share its files."}
        entry = opened.vault.index.get(item)
        if entry is None or entry.is_dir:
            return {"ok": False, "error": "not_found", "message": "That file isn't in the vault."}
        return {"ok": True, "path": opened.drive.share(entry.path), "message": f"Other programs can open {entry.name}."}

    def _sees_all(self, vault_id: str, pid: int) -> bool:
        """True when the process may ask for any file of the open vault: it is a drive, or the process was let in
        or started by one that was."""
        opened = self._service.get(vault_id)
        if opened is None or opened.drive is None:
            return False
        return opened.drive.access is None or opened.drive.access.speaks_for_guest(pid)

    def _let_in(self, vault_id: str, pid: int) -> dict:
        """The state for a program that gave the password: the process it named (0 for none) sees the files."""
        opened = self._service.get(vault_id)
        if opened is not None:
            if pid:
                opened.programs.add(pid)
            else:
                opened.kept = True
            if pid and opened.drive is not None and opened.drive.access is not None:
                opened.drive.access.let_in(pid)
        return {**self._state_of(vault_id, pid), "notices": self._take_unheard()}

    def _answer_if_password(self, vault_id: str, password: str, guest: int, reply) -> None:
        """An already open vault: answer with its state only for the right password (checked off the UI thread)."""
        known = self._known(vault_id)
        if known is None:
            reply({"ok": False, "error": "not_found", "message": "That vault isn't in gfgLock's list."})
            return

        def work() -> None:
            try:
                right = Vault.open(Path(known.folder)).check_password(password)
            except (VaultError, OSError):
                right = False

            def finish() -> None:
                if right and not self._service.is_open(vault_id):
                    self._unlock_for(vault_id, password, guest, reply)  # it locked while the password was checked
                elif right:
                    reply({"ok": True, **self._let_in(vault_id, guest), "message": "It was already open."})
                else:
                    reply({"ok": False, "error": "wrong_password", "message": "Wrong password."})
            self._later(finish)
        self._thread("vault-check", work)

    def _state_of(self, vault_id: str, pid: int) -> dict:
        """An open vault as the command line tells it; "path" only for a process that sees the files there."""
        opened = self._service.get(vault_id)
        if opened is None:
            return {"vault_id": vault_id, "open": False}
        files, size = opened.vault.index.totals()
        left = opened.seconds_left(time.monotonic())
        return {"vault_id": vault_id, "open": True, "name": opened.known.name, "mode": opened.mode,
                "files": files, "size": size, "minutes": opened.minutes, "locking": opened.locking,
                "seconds_left": None if left is None else max(0, int(left)),
                "drive": opened.drive.shown_at if opened.drive is not None else "",
                "path": opened.drive.root if opened.drive is not None and self._sees_all(vault_id, pid) else ""}

    def _answer_failed(self, vault_id: str, message: str) -> None:
        self._typed.discard(vault_id)
        for reply, _guest in self._waiting_replies.pop(vault_id, []):
            error = "wrong_password" if message == "Wrong password." else "unlock_failed"
            reply({"ok": False, "error": error, "message": message})

    def _on_unlocked(self, vault_id: str) -> None:
        replies = self._waiting_replies.pop(vault_id, [])
        for reply, guest in replies:
            state = self._let_in(vault_id, guest)
            if state.get("mode") == "drive":
                message = f"Open as {state['drive']}"
            elif state.get("mode") == "folder":
                message = "Open"
            else:
                message = "Open with temporary copies" + ("" if vault_drive.can_mount() else f", without {vault_drive.NEEDS}")
            reply({"ok": True, **state, "message": message})
        if not replies or vault_id in self._typed or self._recovering == vault_id:
            self.openedHere.emit(vault_id)
        if vault_id in self._typed:
            self._typed.discard(vault_id)
            self.openDrive(vault_id)
        if self._recovering == vault_id:
            self._recovering = ""
            self.recoveryKeyShown.emit(vault_id, "")  # QML asks for a new password next

    def _on_warning(self, vault_id: str, seconds: int) -> None:
        opened = self._service.get(vault_id)
        if opened is not None:
            drive = opened.drive.shown_at if opened.drive is not None else ""
            self.lockWarning.emit(vault_id, opened.known.name, drive, seconds, extend_text(opened.minutes))

    def _on_waiting(self, vault_id: str, files: int) -> None:
        opened = self._service.get(vault_id)
        if opened is not None:
            where = (opened.drive.shown_at if opened.drive is not None else "") or opened.known.name
            self.notice.emit(f"{where} locks when you close the {files} file{'s' if files != 1 else ''} open from it.")

    # ── WinFsp ────────────────────────────────────────────────────────

    @Slot()
    def installVaultSupport(self) -> None:
        if self._winfsp_busy:
            return
        self._winfsp_busy = True
        self.vaultSupportChanged.emit()

        def work() -> None:
            try:
                msi = winfsp.download(Path(paths.updates_dir()))
                winfsp.install(msi)
                message = "WinFsp is installed."
            except winfsp.WinFspError as error:
                message = str(error)

            def finish() -> None:
                self._winfsp_busy = False
                self.vaultSupportChanged.emit()
                self.notice.emit(message)
            self._later(finish)
        self._thread("winfsp-install", work)

    # ── Shared ────────────────────────────────────────────────────────

    def _known(self, vault_id: str) -> KnownVault | None:
        return next((k for k in self._service.known() if k.vault_id == vault_id), None)

    @Slot(str, result=bool)
    def isOpen(self, vault_id: str) -> bool:
        return self._service.is_open(vault_id)

    @Slot(result=bool)
    def anyOpen(self) -> bool:
        return bool(self._service.open_vaults())

    def shutdown(self) -> None:
        self._clipboard.clear()
        self._service.shutdown()


def _whole(value: object) -> int:
    """A process id from a request; 0 for anything else."""
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


def duration(seconds: float) -> str:
    """A time left in words: "1 h 59 min", "59 min", "less than a minute"."""
    minutes = max(0, int(seconds // 60))
    if minutes >= 60:
        return f"{minutes // 60} h {minutes % 60} min" if minutes % 60 else f"{minutes // 60} h"
    return f"{minutes} min" if minutes else "less than a minute"


def extend_text(minutes: int) -> str:
    """What adding one more auto-lock period is called: "Extend by 1 hour", "Extend by 15 minutes"."""
    if minutes % 60 == 0 and minutes >= 60:
        return "Extend by 1 hour" if minutes == 60 else f"Extend by {minutes // 60} hours"
    return f"Extend by {minutes} minutes"


def _locks_in(seconds: float, waiting: bool) -> str:
    if waiting:
        return "Locks once its files are closed"
    return f"Locks in {duration(seconds)}"


def _safe_name(name: str) -> str:
    return "".join(c for c in name.strip() if c not in '<>:"/\\|?*' and ord(c) >= 32).strip(" .")


def sentence(text: str) -> str:
    text = text.strip()
    return (text[:1].upper() + text[1:]).rstrip(".") + "." if text else text


