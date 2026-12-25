# vaults_ctrl.py - the Vaults tab: the list of vaults, creating and unlocking them, and their files
#
# The heavy parts live elsewhere: core/vault (the format), services/vaults.py (open vaults and their
# timers), services/vault_drive.py (the drive), and services/winfsp.py (installing WinFsp). This
# controller turns them into properties and slots for QML. Work that can take a while (creating a
# vault runs Argon2id; adding or exporting files streams them) runs on a worker thread and reports
# back through a queued signal.

from __future__ import annotations

import os
import subprocess
import threading
import time
from datetime import date
from pathlib import Path
from typing import Any

from PySide6.QtCore import Property, QObject, QStandardPaths, QUrl, Signal, Slot
from PySide6.QtGui import QGuiApplication

from gfglock.config.defaults import VaultDefaults
from gfglock.core import locks, passwords
from gfglock.core.vault.index import VaultPathError
from gfglock.core.vault.registry import KnownVault, default_vault_folder, free_vault_folder
from gfglock.core.vault.vault import Vault, VaultError, is_vault
from gfglock.services import recycle, vault_drive, winfsp
from gfglock.services.vaults import VaultService
from gfglock.utils import paths
from gfglock.utils.helpers import format_bytes
from gfglock.utils.logging import write_log

_RECOVERY_TEXT = """gfgLock recovery key

Vault: {name}
Vault id: {vault_id}
Saved: {saved}

Recovery key:
{key}

If you forget this vault's password, open gfgLock, choose the vault's More actions > Recover with
the recovery key, and type the key above. You then choose a new password.

Anyone who has this key can open the vault. Keep a copy off this PC: print it, or move it to a USB
drive or a password manager, and delete this file once it is safe elsewhere.
"""


def _local(url_or_path: str) -> Path:
    return Path(QUrl(url_or_path).toLocalFile() or url_or_path)


class VaultsController(QObject):
    """Everything the Vaults tab shows and does."""

    changed = Signal()
    browseChanged = Signal()
    notice = Signal(str)
    unlockFailed = Signal(str, str)
    created = Signal(str, str)  # vault id, recovery key text
    createFailed = Signal(str)
    recoveryKeyShown = Signal(str, str)  # vault id, a new recovery key (after recovering)
    lockWarning = Signal(str, str, str, int, str)  # vault id, name, drive letter or "", seconds left, Keep open's label
    winfspChanged = Signal()
    _done = Signal(object)  # a callable to run on the UI thread

    def __init__(self, service: VaultService | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._service = service or VaultService(parent=self)
        self._service.changed.connect(self.changed)
        self._service.notice.connect(self.notice)
        self._service.unlockFailed.connect(self.unlockFailed)
        self._service.unlocked.connect(self._on_unlocked)
        self._service.locked.connect(self._on_locked)
        self._service.lockWarning.connect(self._on_warning)
        self._service.lockWaiting.connect(self._on_waiting)
        self._done.connect(lambda work: work())
        self._browse_id = ""
        self._browse_folder = ""
        self._working: set[str] = set()
        self._winfsp_busy = False
        self._pending_key: dict[str, str] = {}  # vault id -> recovery key shown at creation, until Finish
        self._recovering = ""  # the vault being unlocked with its recovery key
        # Command-line unlocks waiting for their answer: vault id -> the replies to send
        self._waiting_replies: dict[str, list] = {}
        self._service.unlockFailed.connect(self._answer_failed)

    @property
    def service(self) -> VaultService:
        return self._service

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
                "mode": opened.mode if opened else self._service.mode_for(known),
                "ownMode": known.open_mode, "ownMinutes": known.auto_lock_minutes,
                "closeFiles": known.close_files,
                "letter": opened.drive.letter if opened and opened.drive else "",
                "canDelete": not missing,  # its folder holds a vault header (readable by this gfgLock or not)
                "detail": "", "locksIn": "", "extendText": "",
                # Sealed: nothing can be added without the password. Otherwise apps (Media Downloader)
                # add files while it is locked.
                "sealed": True,
            }
            if opened:
                row["sealed"] = not opened.vault.takes_locked_files
                files, size = opened.vault.index.totals()
                row["detail"] = f"{files} file{'s' if files != 1 else ''} · {format_bytes(size, strip_zeros=True)}"
                left = opened.seconds_left(now)
                row["locksIn"] = "" if left is None else _locks_in(left, opened.locking)
                row["extendText"] = "" if left is None else extend_text(opened.minutes, left)
            elif missing:
                row["detail"] = "Its folder isn't there; connect its drive, or remove it from the list"
            else:
                try:
                    locked = Vault.open(Path(known.folder))
                except (VaultError, OSError) as error:
                    # A header this gfgLock can't read (damaged, or from an early test version): the row
                    # says why and offers only removing it from the list.
                    row["state"] = "missing"
                    row["detail"] = _sentence(str(error)) if isinstance(error, VaultError) else "Its folder can't be read"
                    rows.append(row)
                    continue
                row["sealed"] = not locked.takes_locked_files
                pending = locked.pending_inbox()
                row["detail"] = f"{pending} new file{'s' if pending != 1 else ''} waiting for the next unlock" \
                    if pending else "Locked"
            rows.append(row)
        return rows

    @Property(bool, notify=winfspChanged)
    def winfspInstalled(self) -> bool:
        return vault_drive.winfsp_installed()

    @Property(bool, notify=winfspChanged)
    def winfspBusy(self) -> bool:
        return self._winfsp_busy

    @Property(list, constant=True)
    def autoLockOptions(self) -> list[dict[str, Any]]:
        return [{"label": f"After {m} minutes" if m else "Never", "code": m} for m in VaultDefaults.AUTO_LOCK_CHOICES]

    @Property(list, constant=True)
    def modeOptions(self) -> list[dict[str, str]]:
        return [{"label": "As a drive (recommended)", "code": "drive"},
                {"label": "With temporary copies", "code": "copies"}]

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
            write_log(f"The vaults folder couldn't be made: {error}", "critical")
            return ""

    @Slot(str, result=str)
    def folderInside(self, parent_url: str) -> str:
        """The new vault's folder in the chosen folder: its first free "Vault N"."""
        return str(free_vault_folder(_local(parent_url)))

    @Slot(str, str, str, bool)
    def createVault(self, name: str, folder: str, password: str, takes_locked_files: bool) -> None:
        """Make a vault and open it; `created` carries its recovery key for the next step. A vault made
        for Media Downloader takes files while locked; one made here is sealed."""
        target = _local(folder)

        def work() -> None:
            try:
                unlocked, key = Vault.create(target, name, password, takes_locked_files=takes_locked_files)
            except (VaultError, OSError) as error:
                message = _sentence(str(error)) if isinstance(error, VaultError) else \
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
            write_log(f"Saving a recovery key failed: {error}", "critical")
            self.notice.emit("The recovery key couldn't be saved in Documents. Copy it, or print it, instead.")
            return ""
        subprocess.Popen(["explorer.exe", "/select,", str(target)])
        return str(target)

    @Slot(str)
    def printRecoveryKey(self, vault_id: str) -> None:
        """Print the saved key file with Windows' default printer program (Notepad)."""
        path = self.saveRecoveryKey(vault_id)
        if path:
            try:
                os.startfile(path, "print")  # type: ignore[attr-defined]  # Windows only
            except OSError:
                self.notice.emit("Printing needs a printer set up in Windows. The key is saved in Documents.")

    @Slot(str)
    def copyRecoveryKey(self, vault_id: str) -> None:
        key = self._pending_key.get(vault_id, "")
        if key:
            QGuiApplication.clipboard().setText(key)
            self.notice.emit("Recovery key copied. Paste it somewhere safe, then clear the clipboard.")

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
            known = self._service.vault_list.add(_local(folder))
        except VaultError as error:
            self.notice.emit(_sentence(str(error)))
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
            moved = recycle.to_recycle_bin(folder)

            def finish() -> None:
                self._working.discard(vault_id)
                if moved:
                    self._service.vault_list.remove(vault_id)
                    self.notice.emit(f"{known.name} is in the Recycle Bin. Empty the Recycle Bin to delete it for good.")
                else:
                    self.notice.emit(f"{known.name} couldn't be moved to the Recycle Bin. Close any program using its "
                                     "folder, then try again.")
                self.changed.emit()
            self._later(finish)
        self._thread("delete-vault", work)

    # ── Unlocking and locking ─────────────────────────────────────────

    @Slot(str, str)
    def unlock(self, vault_id: str, password: str) -> None:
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
            return _sentence(str(error))
        self._pending_key[vault_id] = key
        self.recoveryKeyShown.emit(vault_id, key)
        return ""

    @Slot(str, str, str, result=str)
    def changePassword(self, vault_id: str, current: str, new: str) -> str:
        """Change an open vault's password after checking the current one. Returns "" or why not."""
        opened = self._service.get(vault_id)
        if opened is None:
            return "Unlock the vault first."
        try:
            Vault.open(Path(opened.known.folder)).unlock(current).close()
        except VaultError:
            return "The current password is wrong."
        try:
            opened.vault.change_password(new)
        except (VaultError, OSError) as error:
            return _sentence(str(error))
        self.notice.emit(f"{opened.known.name}'s password changed.")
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
        opened = self._service.get(vault_id)
        if opened is not None and opened.drive is not None:
            subprocess.Popen(["explorer.exe", opened.drive.mount_point + "\\"])

    @Slot(str)
    def revealFolder(self, vault_id: str) -> None:
        known = self._known(vault_id)
        if known is not None:
            subprocess.Popen(["explorer.exe", known.folder])

    @Slot(str, bool)
    def setTakesLockedFiles(self, vault_id: str, on: bool) -> None:
        """Let apps add files to an open vault while it is locked, or seal it again."""
        opened = self._service.get(vault_id)
        if opened is None:
            return
        self._working.add(vault_id)
        self.changed.emit()

        def work() -> None:
            try:
                opened.vault.set_takes_locked_files(on)
                message = (f"{opened.known.name} now takes files while it is locked; they join it at the next unlock."
                           if on else
                           f"{opened.known.name} is sealed: nothing can be added to it without its password.")
            except (VaultError, OSError) as error:
                write_log(f"Changing whether vault {vault_id} takes files while locked failed: {error}", "critical")
                message = "That couldn't be changed. Check that the vault's folder can be written."

            def finish() -> None:
                self._working.discard(vault_id)
                self.notice.emit(message)
                self.changed.emit()
            self._later(finish)
        self._thread("vault-kind", work)

    @Slot(str, str)
    def setMode(self, vault_id: str, mode: str) -> None:
        """This vault's own opening mode ("" follows Preferences); takes effect at its next unlock."""
        self._service.vault_list.update(vault_id, open_mode=mode if mode in VaultDefaults.OPEN_MODES else "")
        if self._service.is_open(vault_id):
            self.notice.emit("The new way of opening applies the next time the vault is unlocked.")
        self.changed.emit()

    @Slot(str, int)
    def setAutoLock(self, vault_id: str, minutes: int) -> None:
        """This vault's own auto-lock (-1 follows Preferences)."""
        self._service.vault_list.update(vault_id, auto_lock_minutes=minutes)
        opened = self._service.get(vault_id)
        known = self._known(vault_id)
        if opened is not None and known is not None:
            opened.known = known
            opened.minutes = self._service.minutes_for(known)
            opened.deadline = 0.0  # the new period counts from the last use
            opened.warned = False
        self.changed.emit()

    @Slot(str, bool)
    def setCloseFiles(self, vault_id: str, on: bool) -> None:
        """Whether locking this vault closes the files open on its drive instead of waiting for them."""
        self._service.vault_list.update(vault_id, close_files=on)
        opened = self._service.get(vault_id)
        known = self._known(vault_id)
        if opened is not None and known is not None:
            opened.known = known
        self.changed.emit()

    # ── Requests from the command line (gfglock vault unlock/lock) ────────

    def handle_request(self, request: dict, reply) -> None:
        """Answer a vault request that came over the pipe: unlock, lock, or status (see cli_vaults.py)."""
        action = str(request.get("action", ""))
        vault_id = str(request.get("vault_id", ""))
        if action == "status":
            reply({"ok": True, "vaults": [self._state_of(v.known.vault_id) for v in self._service.open_vaults()]})
            return
        if action == "lock":
            ids = [v.known.vault_id for v in self._service.open_vaults()] if vault_id == "all" else [vault_id]
            waiting = [i for i in ids if self._service.is_open(i) and not self._service.lock(i, bool(request.get("force")))]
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
        if self._service.is_open(vault_id):
            self._answer_if_password(vault_id, str(request.get("password", "")), reply)
            return
        self._waiting_replies.setdefault(vault_id, []).append(reply)
        self._service.unlock(vault_id, password=str(request.get("password", "")))

    def _answer_if_password(self, vault_id: str, password: str, reply) -> None:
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
                if right:
                    reply({"ok": True, **self._state_of(vault_id), "message": "It was already open."})
                else:
                    reply({"ok": False, "error": "wrong_password", "message": "Wrong password."})
            self._later(finish)
        self._thread("vault-check", work)

    def _state_of(self, vault_id: str) -> dict:
        opened = self._service.get(vault_id)
        if opened is None:
            return {"vault_id": vault_id, "open": False}
        return {"vault_id": vault_id, "open": True, "name": opened.known.name, "mode": opened.mode,
                "drive": f"{opened.drive.letter}:" if opened.drive is not None else ""}

    def _answer_failed(self, vault_id: str, message: str) -> None:
        for reply in self._waiting_replies.pop(vault_id, []):
            error = "wrong_password" if message == "Wrong password." else "unlock_failed"
            reply({"ok": False, "error": error, "message": message})

    def _on_unlocked(self, vault_id: str) -> None:
        for reply in self._waiting_replies.pop(vault_id, []):
            state = self._state_of(vault_id)
            if state.get("drive"):
                message = f"Open as {state['drive']}"
            elif not vault_drive.winfsp_installed():
                message = "Open with temporary copies: opening it as a drive needs WinFsp"
            else:
                message = "Open with temporary copies"
            reply({"ok": True, **state, "message": message})
        if self._recovering == vault_id:
            self._recovering = ""
            self.recoveryKeyShown.emit(vault_id, "")  # QML asks for a new password next
        opened = self._service.get(vault_id)
        if opened is not None and opened.mode == "copies":
            self.browse(vault_id, "")

    def _on_locked(self, vault_id: str) -> None:
        if self._browse_id == vault_id:
            self._browse_id, self._browse_folder = "", ""
            self.browseChanged.emit()

    def _on_warning(self, vault_id: str, seconds: int) -> None:
        opened = self._service.get(vault_id)
        if opened is not None:
            letter = opened.drive.letter if opened.drive is not None else ""
            self.lockWarning.emit(vault_id, opened.known.name, letter, seconds, extend_text(opened.minutes, seconds))

    def _on_waiting(self, vault_id: str, files: int) -> None:
        opened = self._service.get(vault_id)
        if opened is not None:
            where = f"{opened.drive.letter}:" if opened.drive is not None else opened.known.name
            self.notice.emit(f"{where} locks when you close the {files} file{'s' if files != 1 else ''} open from it.")

    # ── Browsing an open vault ────────────────────────────────────────

    @Property(str, notify=browseChanged)
    def browseVault(self) -> str:
        return self._browse_id

    @Property(str, notify=browseChanged)
    def browseFolder(self) -> str:
        return self._browse_folder

    @Property(list, notify=browseChanged)
    def browseItems(self) -> list[dict[str, Any]]:
        opened = self._service.get(self._browse_id)
        if opened is None:
            return []
        return [{"path": e.path, "name": e.name, "isDir": e.is_dir,
                 "detail": "Folder" if e.is_dir else format_bytes(e.size, strip_zeros=True)}
                for e in opened.vault.index.children(self._browse_folder)]

    @Slot(str, str)
    def browse(self, vault_id: str, folder: str) -> None:
        self._browse_id, self._browse_folder = vault_id, folder
        self.browseChanged.emit()

    @Slot()
    def browseUp(self) -> None:
        self._browse_folder = self._browse_folder.rpartition("/")[0]
        self.browseChanged.emit()

    @Slot()
    def closeBrowser(self) -> None:
        self._browse_id, self._browse_folder = "", ""
        self.browseChanged.emit()

    @Slot(str)
    def openItem(self, path: str) -> None:
        """Open a file: from the drive, or as a temporary copy."""
        opened = self._service.get(self._browse_id)
        if opened is None:
            return
        entry = opened.vault.index.get(path)
        if entry is None:
            return
        if entry.is_dir:
            self.browse(self._browse_id, entry.path)
            return
        if opened.drive is not None:
            # File Explorer opens it with its usual program: this process serves the drive and never
            # reads it itself (services/vault_drive.py).
            subprocess.Popen(["explorer.exe", opened.drive.mount_point + "\\" + entry.path.replace("/", "\\")])
            return
        copies = opened.copies
        if copies is None:
            return

        def work() -> None:
            try:
                copy = copies.open(entry.path)
            except (VaultError, OSError) as error:
                write_log(f"Opening a vault file failed: {error}", "critical")
                self._later(lambda: self.notice.emit("That file couldn't be opened."))
                return
            self._later(lambda: os.startfile(str(copy)))  # type: ignore[attr-defined]
        self._thread("open-copy", work)

    @Slot(list)
    def addFiles(self, urls: list) -> None:
        """Encrypt files and folders into the folder being browsed."""
        opened = self._service.get(self._browse_id)
        if opened is None:
            return
        vault, folder, vault_id = opened.vault, self._browse_folder, self._browse_id
        sources = [_local(str(url)) for url in urls]
        self._working.add(vault_id)
        self.changed.emit()

        def work() -> None:
            added, failed = 0, 0
            for source in sources:
                dest = f"{folder}/{source.name}" if folder else source.name
                try:
                    if source.is_dir():
                        added += len(vault.add_folder(source, dest))
                    else:
                        vault.add_file(source, dest)
                        added += 1
                except (VaultError, VaultPathError, OSError) as error:
                    write_log(f"Adding {source} to a vault failed: {error}", "critical")
                    failed += 1

            def finish() -> None:
                self._working.discard(vault_id)
                message = f"Added {added} file{'s' if added != 1 else ''} to the vault."
                if failed:
                    message += f" {failed} couldn't be added; see the log."
                self.notice.emit(message)
                self.browseChanged.emit()
                self.changed.emit()
            self._later(finish)
        self._thread("vault-add", work)

    @Slot(str, str)
    def exportItem(self, path: str, folder: str) -> None:
        opened = self._service.get(self._browse_id)
        if opened is None:
            return
        vault, target = opened.vault, _local(folder)

        def work() -> None:
            try:
                out = vault.export(path, target)
                message = f"Saved a decrypted copy as {out.name}."
            except (VaultError, OSError) as error:
                write_log(f"Exporting from a vault failed: {error}", "critical")
                message = "That file couldn't be saved there."
            self._later(lambda: self.notice.emit(message))
        self._thread("vault-export", work)

    @Slot(str)
    def deleteItem(self, path: str) -> None:
        opened = self._service.get(self._browse_id)
        if opened is None:
            return
        try:
            count = opened.vault.remove(path)
        except (VaultError, VaultPathError, OSError) as error:
            self.notice.emit(_sentence(str(error)))
            return
        self.notice.emit(f"Deleted from the vault ({count} file{'s' if count != 1 else ''}).")
        self.browseChanged.emit()
        self.changed.emit()

    @Slot(str, result=str)
    def newFolder(self, name: str) -> str:
        opened = self._service.get(self._browse_id)
        if opened is None:
            return "The vault isn't open any more."
        path = f"{self._browse_folder}/{name.strip()}" if self._browse_folder else name.strip()
        try:
            opened.vault.make_folder(opened.vault.index.unique_path(path))
        except (VaultError, VaultPathError) as error:
            return _sentence(str(error))
        self.browseChanged.emit()
        return ""

    @Slot(str, str, result=str)
    def renameItem(self, path: str, name: str) -> str:
        opened = self._service.get(self._browse_id)
        if opened is None:
            return "The vault isn't open any more."
        parent = path.rpartition("/")[0]
        try:
            opened.vault.rename(path, f"{parent}/{name.strip()}" if parent else name.strip())
        except (VaultError, VaultPathError) as error:
            return _sentence(str(error))
        self.browseChanged.emit()
        return ""

    # ── WinFsp ────────────────────────────────────────────────────────

    @Slot()
    def installWinfsp(self) -> None:
        if self._winfsp_busy:
            return
        self._winfsp_busy = True
        self.winfspChanged.emit()

        def work() -> None:
            try:
                msi = winfsp.download(Path(paths.updates_dir()))
                winfsp.install(msi)
                message = "WinFsp is installed: vaults can open as drives."
            except winfsp.WinFspError as error:
                message = str(error)

            def finish() -> None:
                self._winfsp_busy = False
                self.winfspChanged.emit()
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
        self._service.shutdown()


def duration(seconds: float) -> str:
    """A time left in words: "1 h 59 min", "59 min", "less than a minute"."""
    minutes = max(0, int(seconds // 60))
    if minutes >= 60:
        return f"{minutes // 60} h {minutes % 60} min" if minutes % 60 else f"{minutes // 60} h"
    return f"{minutes} min" if minutes else "less than a minute"


def period_text(minutes: int) -> str:
    """An auto-lock period in words: "60 more minutes", "2 more hours"."""
    if minutes % 60 == 0 and minutes >= 60:
        hours = minutes // 60
        return "1 more hour" if hours == 1 else f"{hours} more hours"
    return f"{minutes} more minutes"


def extend_text(minutes: int, seconds_left: float) -> str:
    """Keep open's label: what it adds and when the vault then locks ("... (locks in 1 h 59 min)")."""
    return f"Keep open {period_text(minutes)} (locks in {duration(max(0.0, seconds_left) + minutes * 60)})"


def _locks_in(seconds: float, waiting: bool) -> str:
    if waiting:
        return "Locks once its files are closed"
    return f"Locks in {duration(seconds)}"


def _safe_name(name: str) -> str:
    return "".join(c for c in name.strip() if c not in '<>:"/\\|?*' and ord(c) >= 32).strip(" .")


def _sentence(text: str) -> str:
    text = text.strip()
    return (text[:1].upper() + text[1:]).rstrip(".") + "." if text else text


