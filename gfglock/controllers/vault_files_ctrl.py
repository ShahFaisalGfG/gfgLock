# vault_files_ctrl.py - an open vault's files on the Vaults tab: listed, opened, added, saved out, deleted
#
# The vault's index is read here (core/vault/listing.py says what shows), never the drive this process
# serves (services/vault_drive.py). Adding, saving copies, and deleting run on a worker thread, one at a
# time. Small pictures are made as rows come into view, or read from where the vault keeps them. They stay
# in memory through its folders and are forgotten when the vault's files are left.

from __future__ import annotations

import os
import threading
from collections import Counter, OrderedDict
from collections.abc import Callable, Sequence
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from PySide6.QtCore import Property, QObject, QThreadPool, QUrl, Signal, Slot

from gfglock.config.defaults import VaultDefaults
from gfglock.controllers.vaults_ctrl import VaultsController, local_path, sentence
from gfglock.core.vault.index import Entry, VaultPathError
from gfglock.core.vault.listing import MEDIA_KINDS, arrange, child_counts, is_hidden, kind_of, topmost
from gfglock.core.vault.vault import VaultError
from gfglock.models.list_model import DictListModel
from gfglock.services.vault_pictures import Picture, picture_for
from gfglock.services.vault_transfer import Added, add_sources, export_items, on_vault_drive
from gfglock.services.vaults import OpenVault
from gfglock.system.desktop import choose_app, open_apart, open_path
from gfglock.utils.helpers import DOT, format_bytes
from gfglock.utils.logging import reason, write_log
from gfglock.utils.settings import load_settings

ROLES = ("path", "name", "kind", "facts", "place", "dimmed", "picture", "length")
# Pictures made at once, kept in memory, and waiting (the ones asked for last come first).
_WORKERS = 2
_KEPT = 500
_WAITING = 120
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def _count(number: int, one: str = "file") -> str:
    return f"{number:,} {one}{'' if number == 1 else 's'}"


def length_text(seconds: float) -> str:
    """"3:05" or "1:02:07"; "" when the length isn't known."""
    total = round(seconds)
    if total <= 0:
        return ""
    minutes, rest = divmod(total, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{rest:02}" if hours else f"{minutes}:{rest:02}"


def date_text(time_ns: int) -> str:
    """"05 Mar 2026"; "" for a time no calendar has."""
    try:
        when = _EPOCH + timedelta(microseconds=time_ns // 1000)
    except OverflowError:
        return ""
    try:
        when = when.astimezone()
    except (OSError, OverflowError):
        pass  # Windows knows this PC's time zone only from 1970 on
    return when.strftime("%d %b %Y")


def added_text(result: Added, name: str, removed: bool) -> str:
    """What the person hears once files were added to a vault."""
    parts = []
    if result.files or not result.failed:
        moved = removed and not result.kept
        parts.append(f"{'Moved' if moved else 'Added'} {_count(result.files)} to {name}.")
    if result.kept:
        parts.append("The original couldn't be removed." if result.kept == 1 else
                     f"{result.kept} originals couldn't be removed.")
    if len(result.failed) == 1:
        parts.append(result.failed[0])
    elif result.failed:
        parts.append(f"{len(result.failed)} items couldn't be added.")
    if result.stopped:
        parts.append("The vault was locked before the rest was added.")
    return " ".join(parts)


class VaultFilesController(QObject):
    """The files of the open vault being looked at."""

    changed = Signal()  # the vault, folder, filter, or rows
    workChanged = Signal()
    notice = Signal(str)
    _done = Signal(object)  # a callable to run on the UI thread

    def __init__(self, vaults: VaultsController, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._vaults = vaults
        self._service = vaults.service
        self._model = DictListModel(ROLES, "path", self)
        self._vault_id = self._folder = self._kind = self._query = ""
        self._seen: object = None  # what the rows were last made from
        self._done.connect(lambda work: work())
        self._transfer = threading.Lock()
        self._jobs: Counter[str] = Counter()
        self._work_text = ""
        self._pictures: OrderedDict[str, tuple[object, Picture]] = OrderedDict()
        self._wanted: list[str] = []
        self._making: set[str] = set()
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(_WORKERS)
        self._service.changed.connect(self.look)
        vaults.openedHere.connect(self.open)
        self._service.locked.connect(self._locked)

    # ── State ─────────────────────────────────────────────────────────

    @Property(str, notify=changed)
    def vaultId(self) -> str:
        """The vault looked at, "" while the list of vaults shows."""
        return self._vault_id

    @Property(list, notify=changed)
    def trail(self) -> list[str]:
        """The vault's name and the folders down to the one shown."""
        opened = self._opened()
        return [opened.known.name, *(part for part in self._folder.split("/") if part)] if opened else []

    @Property(str, notify=changed)
    def kind(self) -> str:
        """The kind of file shown: "video", "audio", "image", or "" for all."""
        return self._kind

    @Property(str, notify=changed)
    def query(self) -> str:
        return self._query

    @Property(str, notify=workChanged)
    def workText(self) -> str:
        """"Adding 3 of 8..." while files are being added, saved, or deleted; "" otherwise."""
        return self._work_text

    @Property(QObject, constant=True)
    def model(self) -> DictListModel:
        return self._model

    def _opened(self) -> OpenVault | None:
        return self._service.get(self._vault_id) if self._vault_id else None

    # ── Going through folders ─────────────────────────────────────────

    @Slot(str)
    def open(self, vault_id: str) -> None:
        """Show an open vault's files."""
        if self._service.get(vault_id) is None:
            return
        if vault_id != self._vault_id:
            self._forget_pictures()
        self._vault_id, self._kind, self._query = vault_id, "", ""
        self._go("")

    @Slot()
    def close(self) -> None:
        """Back to the list of vaults."""
        self._vault_id = self._folder = self._kind = self._query = ""
        self._forget_pictures()
        self._seen = None
        self._model.reset([])
        self.changed.emit()

    @Slot(int)
    def goTo(self, step: int) -> None:
        """Go to a step of the trail; 0 is the vault itself."""
        self._go("/".join(self._folder.split("/")[:max(step, 0)]))

    @Slot()
    def up(self) -> None:
        """Up one folder, or back to the list of vaults from the top."""
        if self._folder:
            self._go(self._folder.rpartition("/")[0])
        else:
            self.close()

    @Slot(str)
    def setKind(self, kind: str) -> None:
        """Show one kind of file, or everything ("")."""
        self._kind = kind if kind in MEDIA_KINDS else ""
        self.look()

    @Slot(str)
    def setQuery(self, query: str) -> None:
        """Show what has these words in its name, here and in the folders below."""
        if query.strip() != self._query:
            self._query = query.strip()
            self.look()

    def _go(self, folder: str) -> None:
        self._folder, self._query = folder, ""
        self._wanted.clear()  # the rows left behind
        self._seen = None
        self._model.reset([])
        self.look()

    @Slot()
    def look(self) -> None:
        """Make the rows again if the vault, or what is asked of it, changed."""
        opened = self._opened()
        if opened is None:
            return
        view = load_settings()["vaults"]
        seen = (opened.vault.index.revision, opened.known.name, self._folder, self._kind, self._query, view["sort"],
                view["show_hidden"])
        if seen == self._seen:
            return
        index = opened.vault.index
        while self._folder and ((entry := index.get(self._folder)) is None or not entry.is_dir):
            self._folder = self._folder.rpartition("/")[0]  # deleted or renamed meanwhile
        entries = index.entries()
        counts = child_counts(entries, view["show_hidden"])
        shown = arrange(entries, self._folder, self._kind, self._query, view["sort"], view["show_hidden"])
        self._model.sync([self._row(entry, counts) for entry in shown])
        self._seen = seen
        self.changed.emit()

    def _row(self, entry: Entry, counts: Counter[str]) -> dict[str, Any]:
        kind = kind_of(entry)
        facts = [_count(counts[entry.path.casefold()], "item")] if entry.is_dir else \
            [format_bytes(entry.size, strip_zeros=True)]
        if entry.mtime_ns and not entry.is_dir and (date := date_text(entry.mtime_ns)):
            facts.append(date)
        picture = self._picture_for(entry)
        # Among files from several folders, each row says which one it is in.
        place = entry.parent[len(self._folder):].strip("/") if self._kind or self._query else ""
        return {"path": entry.path, "name": entry.name, "kind": kind, "facts": DOT.join(facts),
                "place": place.replace("/", " › "), "dimmed": is_hidden(entry), "picture": picture.source,
                "length": length_text(picture.seconds)}

    def _locked(self, vault_id: str) -> None:
        if vault_id == self._vault_id:
            self.close()

    @Slot(result=list)
    def paths(self) -> list[str]:
        """Every row's path, for Select all."""
        return [row["path"] for row in self._model.rows()]

    # ── Pictures ──────────────────────────────────────────────────────

    @staticmethod
    def _stamp(entry: Entry) -> object:
        return entry.file_id, entry.version

    def _picture_for(self, entry: Entry) -> Picture:
        """The picture already made of this very file."""
        stamp, picture = self._pictures.get(entry.path, (None, Picture()))
        return picture if stamp == self._stamp(entry) else Picture()

    def _forget_pictures(self) -> None:
        self._pictures.clear()
        self._wanted.clear()

    @Slot(str)
    def wantPicture(self, path: str) -> None:
        """A row came into view: make its picture, before the ones asked for earlier."""
        opened = self._opened()
        entry = opened.vault.index.get(path) if opened is not None else None
        if entry is None or kind_of(entry) not in MEDIA_KINDS:
            return
        stamp, _picture = self._pictures.get(path, (None, None))
        if stamp == self._stamp(entry):
            self._pictures.move_to_end(path)
            return
        if path in self._wanted:
            self._wanted.remove(path)
        self._wanted.append(path)
        del self._wanted[:-_WAITING]
        self._make_pictures()

    def _make_pictures(self) -> None:
        opened = self._opened()
        while opened is not None and self._wanted and len(self._making) < _WORKERS:
            path = self._wanted.pop()
            entry = opened.vault.index.get(path)
            if entry is None or path in self._making:
                continue
            self._making.add(path)
            self._pool.start(lambda vault=opened, entry=entry: self._make_picture(vault, entry))

    def _make_picture(self, opened: OpenVault, entry: Entry) -> None:
        """On the pool: one file's picture, kept or new; a damaged or unknown file keeps its icon."""
        try:
            picture = picture_for(opened.vault, entry, kind_of(entry))
        except Exception as error:  # noqa: BLE001 - whatever is in the file, the next one gets its turn
            write_log(f"No picture could be made of a vault file: {reason(error)}", "info")
            picture = Picture()
        self._done.emit(lambda: self._picture_made(opened, entry, picture))

    def _picture_made(self, opened: OpenVault, entry: Entry, picture: Picture) -> None:
        self._making.discard(entry.path)
        if self._opened() is opened:
            self._pictures[entry.path] = (self._stamp(entry), picture)
            self._model.update(entry.path, {"picture": picture.source, "length": length_text(picture.seconds)})
            while len(self._pictures) > _KEPT:
                old, _picture = self._pictures.popitem(last=False)
                self._model.update(old, {"picture": ""})
        self._make_pictures()

    # ── Opening files ─────────────────────────────────────────────────

    @Slot(str)
    def openItem(self, path: str) -> None:
        """Open a folder here, or a file with its usual program: from the drive, or as a temporary copy."""
        # Another process opens it: this one serves the drive and never reads it itself.
        self._open_item(path, open_apart, open_path)

    @Slot(str)
    def openItemWith(self, path: str) -> None:
        """Open a file with an app chosen from the system's list."""
        self._open_item(path, choose_app, choose_app)

    def _open_item(self, path: str, from_drive: Callable[[str], object], from_copy: Callable[[str], object]) -> None:
        opened = self._opened()
        entry = opened.vault.index.get(path) if opened is not None else None
        if opened is None or entry is None:
            return
        if entry.is_dir:
            self._kind = ""
            self._go(entry.path)
            return
        if opened.drive is not None:
            from_drive(opened.drive.share(entry.path))
            return
        copies = opened.copies
        if copies is None:
            return

        def work() -> None:
            try:
                copy = copies.open(entry.path)
            except (VaultError, OSError) as error:
                write_log(f"Opening a vault file failed: {reason(error)}", "critical")
                self._done.emit(lambda: self.notice.emit("That file couldn't be opened."))
                return
            # Locked meanwhile, the copy is gone.
            self._done.emit(lambda: from_copy(str(copy)) if self._service.get(opened.known.vault_id) is opened else None)
        threading.Thread(target=work, name="open-copy", daemon=True).start()

    # ── Changing the vault ────────────────────────────────────────────

    def _run(self, opened: OpenVault, verb: str, work: Callable[[Callable[[int, int], None]], str]) -> None:
        """Run `work` on a thread, one at a time, showing "<verb> 2 of 5..."; its text is the notice after."""
        vault_id = opened.known.vault_id
        self._jobs[vault_id] += 1
        self._vaults.set_working(vault_id, True)

        def show(text: str) -> None:
            self._work_text = text
            self.workChanged.emit()

        def step(done: int, total: int) -> None:
            text = f"{verb} {done + 1:,} of {total:,}..." if total > 1 else f"{verb}..."
            self._done.emit(lambda: show(text))

        def finish(message: str) -> None:
            self._jobs[vault_id] -= 1
            self._vaults.set_working(vault_id, self._jobs[vault_id] > 0)
            show("")
            self.notice.emit(message)
            self.look()

        def body() -> None:
            with self._transfer, opened.work:
                step(0, 1)
                try:
                    message = work(step) if not opened.closing.is_set() else f"{opened.known.name} was locked first."
                except Exception as error:  # noqa: BLE001 - the vault must not stay busy
                    write_log(f"{verb} in vault {opened.known.short_id} failed: {reason(error)}", "critical")
                    message = "Something went wrong. The log has the details."
                self._done.emit(lambda: finish(message))
        threading.Thread(target=body, name="vault-files", daemon=True).start()

    @Slot(list)
    def addFiles(self, urls: Sequence[QUrl | str]) -> None:
        """Encrypt files and folders into the folder shown, and move the originals to the Recycle Bin (the trash on Linux)
        unless Preferences keeps them."""
        self._add(self._opened(), self._folder, urls)

    @Slot(str, list)
    def addTo(self, vault_id: str, urls: Sequence[QUrl | str]) -> None:
        """The same for an open vault on the list, whose files aren't shown."""
        self._add(self._service.get(vault_id), "", urls)

    def _add(self, opened: OpenVault | None, folder: str, urls: Sequence[QUrl | str]) -> None:
        sources = [local_path(str(url.toString() if isinstance(url, QUrl) else url)) for url in urls]
        if opened is None or not sources:
            return
        remove = load_settings()["vaults"].get("remove_originals", VaultDefaults.REMOVE_ORIGINALS)
        drives = self._drives()

        def work(step: Callable[[int, int], None]) -> str:
            result = add_sources(opened.vault, folder, sources, remove, drives, step, opened.touch,
                                 opened.closing.is_set)
            return added_text(result, opened.known.name, remove)
        self._run(opened, "Adding", work)

    def _drives(self) -> list[str]:
        """The drives and folders the open vaults are served in."""
        return [vault.drive.mount_point for vault in self._service.open_vaults() if vault.drive is not None]

    @Slot(list, str)
    def exportItems(self, paths: list[str], folder: str) -> None:
        """Save decrypted copies of files and folders into a folder outside the vault."""
        opened = self._opened()
        if opened is None or not paths:
            return
        dest = local_path(folder)
        if on_vault_drive(dest, self._drives()):
            self.notice.emit("That folder is in an open vault. Choose another one.")
            return

        def work(step: Callable[[int, int], None]) -> str:
            try:
                made, failed = export_items(opened.vault, paths, dest, step, opened.touch, opened.closing.is_set)
            except OSError as error:
                write_log(f"Saving copies from a vault failed: {reason(error)}", "critical")
                return "Nothing could be saved there."
            saved = f"Saved {made[0].name}." if len(made) == 1 else f"Saved {_count(len(made), 'item')}." if made else ""
            return f"{saved} {_count(failed)} couldn't be saved.".strip() if failed else saved
        self._run(opened, "Saving", work)

    @Slot(list)
    def deleteItems(self, paths: list[str]) -> None:
        """Delete files and folders from the vault for good."""
        opened = self._opened()
        if opened is None or not paths:
            return

        def work(step: Callable[[int, int], None]) -> str:
            chosen, removed, failed = topmost(paths), 0, 0
            for number, path in enumerate(chosen):
                if opened.closing.is_set():
                    failed += len(chosen) - number
                    break
                step(number, len(chosen))
                try:
                    removed += opened.vault.remove(path)
                except (VaultError, VaultPathError, OSError) as error:
                    write_log(f"Deleting from a vault failed: {reason(error)}", "critical")
                    failed += 1
            text = f"Deleted {_count(removed)} from {opened.known.name}."
            return f"{text} {_count(failed, 'item')} couldn't be deleted." if failed else text
        self._run(opened, "Deleting", work)

    @Slot(str, result=str)
    def newFolder(self, name: str) -> str:
        """Make a folder in the one shown. Returns "" or why not."""
        path = f"{self._folder}/{name.strip()}" if self._folder else name.strip()
        return self._change(lambda opened: opened.vault.make_folder(opened.vault.index.unique_path(path)))

    @Slot(str, str, result=str)
    def renameItem(self, path: str, name: str) -> str:
        """Rename a file or folder. Returns "" or why not."""
        parent = path.rpartition("/")[0]
        return self._change(lambda opened: opened.vault.rename(path, f"{parent}/{name.strip()}" if parent else name.strip()))

    def _change(self, change: Callable[[OpenVault], object]) -> str:
        opened = self._opened()
        if opened is None:
            return "The vault isn't open any more."
        try:
            change(opened)
        except (VaultError, VaultPathError, OSError) as error:
            return sentence(str(error))
        self.look()
        return ""

    def shutdown(self) -> None:
        """Stop making pictures before the app exits."""
        self._wanted.clear()
        self._pool.waitForDone(2000)
