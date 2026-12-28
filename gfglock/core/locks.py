# locks.py - names shared by gfgLock's window and its command line (stdlib only).
#
# The installers wait while gfgLockAppMutex exists (Inno Setup's AppMutex), so the window and a
# running gfglock command both hold it, and an install never replaces files that are in use.
# A run also claims every folder it writes temp files in. The sweep of the temp files an
# interrupted run left behind deletes only in folders no other run had claimed, in this process or
# any other gfgLock process of the session, so the window and the command line (or two commands)
# never delete each other's .gfgpart files. A claim is a name that some run holds (system.Mark);
# the system frees the names of a process that crashed, which frees its folders for the next
# run's sweep.

from __future__ import annotations

import hashlib
import os
from collections.abc import Iterable, Iterator
from contextlib import contextmanager

from gfglock import system
from gfglock.system import Mark
from gfglock.utils.logging import write_log

# One per claimed folder, in this logon session's namespace (the window and the commands a user runs).
FOLDER_CLAIM_PREFIX = "gfgLock-folder-"
# One per unlocked vault, held by the gfgLock that has it open; the command line reads it before
# changing a vault, so a vault never has two writers.
VAULT_OPEN_PREFIX = "gfgLock-vault-"


def hold_app_mutexes() -> None:
    """Hold what the installers check (AppMutex) until this process exits."""
    for error in system.hold_app_marks():
        write_log(f"Could not hold a name the installers wait for: {error}", "critical")


def release_app_mutexes() -> None:
    """Let go of the installers' names early: an update's installer waits for them as gfgLock exits."""
    system.release_app_marks()


def hold_vault(vault_id: str) -> Mark | None:
    """Mark a vault as open in this process until release_vault(mark); None when the mark couldn't be made."""
    try:
        return Mark(VAULT_OPEN_PREFIX + vault_id)
    except OSError as error:
        write_log(f"Could not mark vault {vault_id[:8]} as open: {error}", "critical")
        return None


def release_vault(mark: Mark | None) -> None:
    if mark is not None:
        mark.release()


def vault_held(vault_id: str) -> bool:
    """True while some gfgLock of this session has the vault unlocked."""
    return Mark.held(VAULT_OPEN_PREFIX + vault_id)


def folder_claim_name(folder: str) -> str:
    """The name that claims a folder: the same for every spelling the system treats as one path."""
    key = os.path.normcase(os.path.abspath(folder)).encode("utf-8", "surrogatepass")
    return FOLDER_CLAIM_PREFIX + hashlib.sha256(key).hexdigest()[:40]


@contextmanager
def claim_folders(folders: Iterable[str]) -> Iterator[list[str]]:
    """Claim the run's folders while it runs; yields those no other run had claimed, which are the
    ones safe to clear of leftover temp files. A folder whose claim can't be made is never cleared."""
    marks: list[Mark] = []
    free: list[str] = []
    try:
        for folder in dict.fromkeys(folders):
            try:
                mark = Mark(folder_claim_name(folder))
            except OSError as error:
                write_log(f"Could not claim {folder} for this run: {error}", "critical")
                continue
            marks.append(mark)
            if mark.first:
                free.append(folder)
        yield free
    finally:
        for mark in marks:
            mark.release()
