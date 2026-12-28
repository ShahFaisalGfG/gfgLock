# vault_access.py - which programs see the files of a vault that doesn't show as a drive
#
# WinFsp (FUSE on Linux) serves such a vault in a folder of the user's own, where any program of the account could look.
# So the folder shows a program only the files the user opened in another app from gfgLock (`share`),
# and shows all of them to a program that gave the vault's password (`let_in`: Media Downloader's
# Library) and to the helpers it starts: its own program again, or FFmpeg. Another program it starts, such
# as a player, sees only what was opened in it. All of it ends when the vault locks. A program is known by
# its process: its handle is kept, so the system can't give its id to another one meanwhile.
#
# Seeing isn't changing: only the program that gave the password may change anything it likes, not those
# it starts (a player it opens a video in is one of them). Every other program reads, unless the vault lets
# apps change files (`changes`).
#
# With that on, a program may save a shared file but not delete it from the vault. Editors save by
# moving the old file aside, putting a new one in its place, and deleting the old one, so what counts is
# the file's place: the old file may go only once something stands there again.

from __future__ import annotations

import threading
from collections.abc import Callable

from gfglock.system import HELPERS, hold_process, is_running, let_go, parent_of, program_of, started_at

# How far up the programs that started one another are followed.
_GENERATIONS = 8
_ITSELF = "itself"


class Programs:
    """The running programs a vault was opened for, kept by their handles until `release`."""

    def __init__(self) -> None:
        self._handles: dict[int, int] = {}

    def add(self, pid: int) -> None:
        if pid not in self._handles and (process := hold_process(pid)):
            self._handles[pid] = process

    def all_ended(self) -> bool:
        """True once every one of them has ended; False when there never was one."""
        return bool(self._handles) and not any(map(is_running, self._handles.values()))

    def release(self) -> None:
        for process in self._handles.values():
            let_go(process)
        self._handles.clear()


class VaultAccess:
    """What the folder of one open vault shows, and to which programs. Paths are the vault's own, with /."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.changes = False  # programs may change the files shared with them
        self._shared: frozenset[str] = frozenset()
        self._places: set[str] = set()  # where the files opened from gfgLock belong
        self._aside: dict[str, tuple[str, str]] = {}  # one moved off its place -> its path now, its place
        self._guests: dict[int, int] = {}  # process id -> its handle

    # ── Files opened in other apps ────────────────────────────────────

    def share(self, *paths: str) -> None:
        """Show these files of the vault to every program until it locks."""
        with self._lock:
            self._shared |= {path.casefold() for path in paths}
            self._places |= {path.casefold() for path in paths}

    def made(self, path: str) -> None:
        """Show a file or folder that another program made here, which is its own to delete."""
        with self._lock:
            self._shared |= {path.casefold()}

    def may_delete(self, path: str, exists: Callable[[str], object]) -> bool:
        """True when a program that sees only shared files may delete this one; `exists` looks a path up."""
        key = path.casefold()
        with self._lock:
            if key not in self._shared or key in self._places:
                return False
            return key not in self._aside or bool(exists(self._aside[key][1]))

    def may_replace(self, path: str, by: str, exists: Callable[[str], object]) -> bool:
        """True when such a program may put the file `by` in the place of the file `path`: a new version of it,
        or the old one going back."""
        old, new = path.casefold(), by.casefold()
        with self._lock:
            if old in self._places:
                return new not in self._places and (new not in self._aside or self._aside[new][1].casefold() == old)
        return self.may_delete(path, exists)

    def moved(self, old: str, new: str) -> None:
        """Such a program moved a shared file; where the file belongs stays the same."""
        source, target = old.casefold(), new.casefold()
        with self._lock:
            self._shared |= {target}
            if source == target:
                return
            place = self._aside.pop(source, ("", ""))[1] or (old if source in self._places else "")
            self._aside.pop(target, None)
            if place and place.casefold() != target:
                self._aside[target] = (new, place)

    def moved_aside(self) -> list[tuple[str, str]]:
        """The files moved off their places: where each is, and where it belongs."""
        with self._lock:
            return list(self._aside.values())

    def is_shared(self, path: str) -> bool:
        return path.casefold() in self._shared

    def shows(self, path: str) -> bool:
        """True for a shared file, and for the folders on the way to one."""
        key = path.casefold()
        return not key or key in self._shared or any(shared.startswith(key + "/") for shared in self._shared)

    def takes_new(self, folder: str) -> bool:
        """True where a program may make a file: beside a shared one, as editors do when they save."""
        key = folder.casefold()
        return (bool(key) and key in self._shared) or any(shared.rpartition("/")[0] == key for shared in self._shared)

    # ── Programs that gave the password ───────────────────────────────

    def let_in(self, pid: int) -> bool:
        """Show every file to this running process and its helpers; False when it can't be found."""
        with self._lock:
            if pid in self._guests and is_running(self._guests[pid]):
                return True
            process = hold_process(pid)
            if not process:
                return False
            if pid in self._guests:  # an ended program's id, given to this one
                let_go(self._guests[pid])
            self._guests[pid] = process
            return True

    def is_trusted(self, pid: int) -> bool:
        """True for a running process that was let in itself."""
        with self._lock:
            return pid in self._guests and is_running(self._guests[pid])

    def is_guest(self, pid: int) -> bool:
        """True for a process that sees the whole vault: one let in, or a helper it started."""
        with self._lock:
            return self._reads_as(pid) in HELPERS | {_ITSELF}

    def speaks_for_guest(self, pid: int) -> bool:
        """True for a process that was let in, or any that it started: gfgLock's command line, when it asks."""
        with self._lock:
            return bool(self._reads_as(pid))

    def _reads_as(self, pid: int) -> str:
        """`_ITSELF` for a process let in (or the same program, started by it), the program's name for another one
        that a guest (still running) started, "" for the rest."""
        if not self._guests:
            return ""
        child_born, name = 0, ""
        for _generation in range(_GENERATIONS):
            if pid in self._guests:
                # The program that started this one is a guest only if it was there first: an id that
                # belonged to an older process can name a guest that came after it.
                guest = self._guests[pid]
                if not is_running(guest) or (child_born and started_at(guest) > child_born):
                    return ""
                return _ITSELF if not child_born or name == program_of(guest) else name
            process = hold_process(pid)
            if not process:
                return ""
            try:
                born, pid = started_at(process), parent_of(process)
                name = name or program_of(process) or "unknown"
            finally:
                let_go(process)
            if not born or (child_born and born > child_born):
                return ""
            child_born = born
        return ""

    def close(self) -> None:
        """Nobody is let in any more."""
        with self._lock:
            for process in self._guests.values():
                let_go(process)
            self._guests.clear()
            self._shared = frozenset()
            self._places.clear()
            self._aside.clear()


__all__ = ["Programs", "VaultAccess"]
