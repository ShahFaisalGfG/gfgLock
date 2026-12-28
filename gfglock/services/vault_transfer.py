# vault_transfer.py - files into an open vault and out of it: adding (and removing the originals), exporting
#
# An original goes to the Recycle Bin only once all of it is in the vault: its encrypted copy is on the
# disk (UnlockedVault.add_file returns after that), and the original is still what was read. A folder
# counts as one original. A folder with links in it, or one that holds a vault, stays.

from __future__ import annotations

import os
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from gfglock.core.vault.index import VaultPathError
from gfglock.core.vault.listing import topmost, under
from gfglock.core.vault.vault import UnlockedVault, VaultError, is_vault
from gfglock.services import recycle
from gfglock.utils.logging import write_log

Step = Callable[[int, int], None]
Stop = Callable[[], bool]
_Snapshot = dict[str, tuple[int, int]]


@dataclass
class Added:
    """What came of adding: files in the vault, what couldn't be added, and originals still in place."""

    files: int = 0
    failed: list[str] = field(default_factory=list)  # a sentence for each
    kept: int = 0
    stopped: bool = False  # the vault locked before everything was in it


def _is_link(path: Path) -> bool:
    return path.is_symlink() or path.is_junction()


def _snapshot(source: Path) -> _Snapshot | None:
    """Each file's size and time, by its path inside `source`; None when `source` must not be removed."""
    if _is_link(source) or source.parent == source:
        return None
    if source.is_file():
        stat = source.stat()
        return {"": (stat.st_size, stat.st_mtime_ns)}
    if is_vault(source):
        return None
    unreadable: list[OSError] = []
    files: _Snapshot = {}
    for root, folders, names in os.walk(source, onerror=unreadable.append):
        if any(_is_link(Path(root, name)) or is_vault(Path(root, name)) for name in folders):
            return None
        for name in names:
            path = Path(root, name)
            if _is_link(path):
                return None
            stat = path.stat()
            files[path.relative_to(source).as_posix()] = (stat.st_size, stat.st_mtime_ns)
    return None if unreadable else files


def on_vault_drive(path: Path, drives: Sequence[str]) -> bool:
    """Whether a path is on the drive, or in the private folder, of an open vault, told by its name alone:
    gfgLock never reads what it serves (services/vault_drive.py)."""
    name = os.path.normcase(path)
    return any(name == drive or name.startswith(drive + os.sep) for drive in (os.path.normcase(d).rstrip("\\/") for d in drives))


def _refusal(source: Path, vault_folder: Path, drives: Sequence[str]) -> str:
    """Why a file or folder can't be added at all, or ""."""
    if on_vault_drive(source, drives):
        return f"{source.name} is already in an open vault."
    if _is_link(source):
        return f"{source.name} is a link. Add what it leads to."
    if not source.exists():
        return f"{source.name} isn't there any more."
    own, item = vault_folder.resolve(), source.resolve()
    if own == item or own in item.parents or item in own.parents:
        return f"{source.name} holds this vault's own encrypted files."
    return ""


def add_sources(vault: UnlockedVault, folder: str, sources: Sequence[Path], remove_originals: bool,
                drives: Sequence[str] = (), step: Step | None = None, used: Callable[[], None] | None = None,
                stop: Stop = lambda: False) -> Added:
    """Encrypt files and folders into a vault's folder, then move the originals to the Recycle Bin if
    asked. `step(done, total)` is told of each source, and `used` that the vault is in use. Once `stop`
    says so (the vault is locking), the file being added and those after it stay as they are."""
    result = Added()
    finished: list[tuple[Path, _Snapshot]] = []
    try:
        with vault.index.gather():  # one push to the disk for the whole list, before any original goes
            _add_each(vault, folder, sources, remove_originals, drives, step, used, stop, result, finished)
    except OSError as error:
        write_log(f"A vault's list of files couldn't be put on the disk, so the originals stay: {error}", "critical")
        result.failed.append("The vault's drive didn't save everything. The originals are still there.")
        return result
    # One that changed while the others were added stays too.
    unchanged = [source for source, before in finished if _is_still(source, before)]
    result.kept += len(finished) - len(unchanged) + len(recycle.recycle(unchanged))
    return result


def _add_each(vault: UnlockedVault, folder: str, sources: Sequence[Path], remove_originals: bool, drives: Sequence[str],
              step: Step | None, used: Callable[[], None] | None, stop: Stop, result: Added,
              finished: list[tuple[Path, _Snapshot]]) -> None:
    """Encrypt each source, noting how it went in `result`, and in `finished` the originals that can go."""
    for number, source in enumerate(sources):
        if stop():
            result.stopped = True
            break
        if step is not None:
            step(number, len(sources))
        try:
            problem = _refusal(source, vault.folder, drives)
            if problem:
                result.failed.append(problem)
                continue
            before = _snapshot(source) if remove_originals else None
            dest = f"{folder}/{source.name}" if folder else source.name
            progress = (lambda _done, _total: used()) if used is not None else None
            if source.is_dir():
                added = len(vault.add_folder(source, dest, progress, stop))
            else:
                vault.add_file(source, dest, progress, stop)
                added = 1
            result.files += added
            if remove_originals:
                if before is not None and len(before) == added and _snapshot(source) == before:
                    finished.append((source, before))
                else:
                    write_log(f"{source} is in the vault, and its original stays: it changed meanwhile, or it "
                              "holds links or a vault", "critical")
                    result.kept += 1
        except (VaultError, VaultPathError, OSError) as error:
            if stop():
                result.stopped = True
                break
            write_log(f"Adding {source} to a vault failed: {error}", "critical")
            result.failed.append(f"{source.name} couldn't be added.")


def _is_still(source: Path, before: _Snapshot) -> bool:
    try:
        return _snapshot(source) == before
    except OSError:
        return False


def export_items(vault: UnlockedVault, paths: Sequence[str], dest: Path, step: Step | None = None,
                 used: Callable[[], None] | None = None, stop: Stop = lambda: False) -> tuple[list[Path], int]:
    """Save decrypted copies of files and folders (with everything in them) into `dest`; returns the new
    files and folders, and how many files failed (those left when `stop` says so, too)."""
    jobs: list[tuple[str, Path]] = []
    made: list[Path] = []
    failed = 0
    for path in topmost(paths):
        entry = vault.index.get(path)
        if entry is None:
            failed += 1
            continue
        if not entry.is_dir:
            jobs.append((entry.path, dest))
            continue
        target = _free_folder(dest / entry.name)
        target.mkdir(parents=True)
        made.append(target)
        for item in vault.index.entries():
            if not under(item.path, entry.path):
                continue
            place = target.joinpath(*item.path[len(entry.path) + 1:].split("/"))
            (place if item.is_dir else place.parent).mkdir(parents=True, exist_ok=True)
            if not item.is_dir:
                jobs.append((item.path, place.parent))
    progress = (lambda _done, _total: used()) if used is not None else None
    for number, (path, target) in enumerate(jobs):
        if stop():
            return made, failed + len(jobs) - number
        if step is not None:
            step(number, len(jobs))
        try:
            saved = vault.export(path, target, progress, stop)
            if target == dest:
                made.append(saved)
        except (VaultError, OSError) as error:
            write_log(f"Exporting from a vault failed: {error}", "critical")
            failed += 1
    return made, failed


def _free_folder(path: Path) -> Path:
    """`path`, or "name (2)" and so on when something has that name."""
    number, free = 2, path
    while free.exists():
        free, number = path.with_name(f"{path.name} ({number})"), number + 1
    return free
