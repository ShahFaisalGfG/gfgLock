# index.py - a vault's folders and files: one encrypted index file plus an append-only journal
#
# The index (index.gfgvi) maps each path in the vault to a folder or to a file's blob id, size, and
# times. Unlocking reads it once and keeps it in memory, so listing a folder never touches the
# disk. Each change appends one sealed record to index.gfgvi.journal; `save` folds the journal into
# a new index (written beside the old one, which stays as index.gfgvi.bak) and starts an empty
# journal. Index and journal carry a generation number in their AAD: records left from before a
# save fail to open under the new generation and are skipped, so a crash between the two steps
# can't apply a change twice. A journal cut short by a crash ends at its last whole record.
#
# Paths use "/" between folders and compare without case, as Windows does.

from __future__ import annotations

import json
import os
import re
import struct
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import BinaryIO

from gfglock.core.vault import keys
from gfglock.core.vault.keys import NamedError, VaultKeyError

INDEX_FILE = "index.gfgvi"
BACKUP_FILE = "index.gfgvi.bak"
JOURNAL_FILE = "index.gfgvi.journal"
_INDEX_AAD = b"gfgLock vault index"
_JOURNAL_AAD = b"gfgLock vault journal"
_RECORD_HEAD = struct.Struct(">I")
_MAX_RECORD = 1 << 20
_LONE_SURROGATE = re.compile("[\ud800-\udfff]")  # UTF-8 has no form for one, so it can't be stored
_BAD_CHARS = set('<>:"|?*\\') | {chr(c) for c in range(32)}
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


class VaultPathError(NamedError):
    """A path that can't be used, or an index that can't be read; the message suits the user."""


@dataclass(frozen=True)
class Entry:
    """A folder or a file in the vault."""

    path: str
    kind: str  # "dir" or "file"
    file_id: str = ""  # the blob's id in hex, for files
    size: int = 0
    mtime_ns: int = 0
    ctime_ns: int = 0
    attributes: int = 0  # Windows file attributes the vault keeps (read-only, hidden)
    version: int = 0  # the blob's version when it was last written; an older blob is refused

    @property
    def name(self) -> str:
        return self.path.rsplit("/", 1)[-1]

    @property
    def parent(self) -> str:
        return self.path.rsplit("/", 1)[0] if "/" in self.path else ""

    @property
    def is_dir(self) -> bool:
        return self.kind == "dir"


def clean_path(path: str) -> str:
    """The path in the vault's form ("Folder/name.ext"); VaultPathError for a name Windows can't use."""
    parts = [part for part in path.replace("\\", "/").split("/") if part not in ("", ".")]
    for part in parts:
        if part == ".." or any(c in _BAD_CHARS for c in part) or part.endswith((".", " ")) \
                or part.split(".")[0].upper() in _RESERVED or len(part) > 255 or _LONE_SURROGATE.search(part):
            raise VaultPathError(f"{part!r} can't be used as a name", "a name can't be used")
    return "/".join(parts)


def _key(path: str) -> str:
    return path.casefold()


class VaultIndex:
    """The vault's folder tree in memory, with every change journaled. Thread-safe."""

    def __init__(self, folder: Path, key: bytes, vault_id: bytes) -> None:
        self._folder = folder
        self._key = key
        self._vault_id = vault_id
        self._entries: dict[str, Entry] = {}
        self._generation = 0
        self._sequence = 0
        self._journal: BinaryIO | None = None
        self._lock = threading.RLock()
        self._closed = False
        self._gathering: set[int] = set()  # the threads inside gather()
        self._behind = False  # the journal has changes that weren't pushed to the disk yet
        self.changed_since_save = False
        self.from_backup = False  # the index was damaged, so what changed since the one before it is missing

    @property
    def generation(self) -> int:
        """How many times the index was saved; it only rises, so a lower one means an older copy."""
        return self._generation

    @property
    def revision(self) -> tuple[int, int]:
        """Changes with every change to the vault's files, so a list of them knows when to read them again."""
        return self._generation, self._sequence

    # ── Loading and saving ────────────────────────────────────────────

    def load(self, reading: bool = False) -> None:
        """Read the index (or its backup when the index is missing or damaged) and replay the journal. With
        `reading`, another gfgLock has the vault open: nothing on the disk is touched, now or later."""
        with self._lock:
            self._closed = reading
            for name in (INDEX_FILE, BACKUP_FILE):
                path = self._folder / name
                if not path.is_file():
                    continue
                try:
                    self._read_index(path.read_bytes())
                    self.from_backup = name == BACKUP_FILE and (self._folder / INDEX_FILE).exists()
                    break
                except (VaultKeyError, ValueError, OSError):
                    continue
            else:
                if (self._folder / INDEX_FILE).exists() or (self._folder / BACKUP_FILE).exists():
                    raise VaultPathError("the vault's list of files is damaged; use Repair to rebuild it")
                self._entries, self._generation = {}, 0
            self._replay_journal()

    def _read_index(self, raw: bytes) -> None:
        generation = struct.unpack(">Q", raw[:8])[0] if len(raw) >= 8 else -1
        plain = keys.open_sealed(self._key, raw[8:], _INDEX_AAD + self._vault_id + raw[:8],
                                 "the vault's list of files is damaged")
        data = json.loads(plain.decode("utf-8"))
        self._entries = {_key(item["path"]): Entry(**item) for item in data["entries"]}
        self._generation = generation

    def _replay_journal(self) -> None:
        path = self._folder / JOURNAL_FILE
        self._sequence = 0
        if not path.is_file():
            return
        raw = path.read_bytes()
        offset = 0
        good_end = 0
        while offset + _RECORD_HEAD.size <= len(raw):
            (length,) = _RECORD_HEAD.unpack_from(raw, offset)
            body = raw[offset + _RECORD_HEAD.size:offset + _RECORD_HEAD.size + length]
            if length > _MAX_RECORD or len(body) != length:
                break
            try:
                plain = keys.open_sealed(self._key, body, self._record_aad(self._sequence), "")
            except VaultKeyError:
                break  # a record from before the last save, or one a crash cut short
            self._apply(json.loads(plain.decode("utf-8")))
            self._sequence += 1
            offset += _RECORD_HEAD.size + length
            good_end = offset
        if good_end != len(raw) and not self._closed:
            with open(path, "r+b") as handle:  # drop the unreadable tail so new records follow good ones
                handle.truncate(good_end)
        self.changed_since_save = self._sequence > 0

    def _record_aad(self, sequence: int) -> bytes:
        return _JOURNAL_AAD + self._vault_id + struct.pack(">QQ", self._generation, sequence)

    def save(self) -> None:
        """Write the whole index and start an empty journal."""
        with self._lock:
            generation = self._generation + 1
            head = struct.pack(">Q", generation)
            body = json.dumps({"entries": [asdict(e) for e in self._entries.values()]},
                              ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            sealed = head + keys.seal(self._key, body, _INDEX_AAD + self._vault_id + head)
            temp = self._folder / (INDEX_FILE + ".tmp")
            with open(temp, "wb") as handle:
                handle.write(sealed)
                handle.flush()
                os.fsync(handle.fileno())
            current = self._folder / INDEX_FILE
            if current.exists():
                os.replace(current, self._folder / BACKUP_FILE)
            os.replace(temp, current)
            self._generation, self._sequence = generation, 0
            self.changed_since_save = self._behind = False
            self._close_journal()
            try:
                (self._folder / JOURNAL_FILE).unlink(missing_ok=True)
            except OSError:
                pass  # held by a virus scanner, say: its records are in the index, and the next one clears it

    def close(self) -> None:
        """Save when anything changed, and close the journal. Nothing can change after this: the next
        unlock has the files to itself."""
        with self._lock:
            try:
                if self.changed_since_save and not self._closed:
                    self.save()
            finally:
                self._closed = True
                self._close_journal()

    @contextmanager
    def gather(self) -> Iterator[None]:
        """Push this thread's changes to the disk together at the end, not one by one: for adding many
        files whose originals stay until then. Another thread's changes still go at once. An OSError
        means that the changes may not be on the disk."""
        thread = threading.get_ident()
        self._gathering.add(thread)
        try:
            yield
        finally:
            self._gathering.discard(thread)
            with self._lock:
                if self._behind:
                    if self._journal is None:
                        raise OSError("the vault closed without saving its list of files")
                    self._push()

    def _push(self) -> None:
        if self._journal is not None:
            os.fsync(self._journal.fileno())
        self._behind = False

    def _close_journal(self) -> None:
        if self._journal is not None:
            self._journal.close()
            self._journal = None

    def _record(self, op: dict) -> None:
        if self._closed:
            raise VaultPathError("the vault is locked")
        if self._journal is None:
            # The first record since a save starts the journal over: older ones before it would end the replay.
            self._journal = open(self._folder / JOURNAL_FILE, "ab" if self._sequence else "wb")
        body = keys.seal(self._key, json.dumps(op, ensure_ascii=False).encode("utf-8"), self._record_aad(self._sequence))
        self._journal.write(_RECORD_HEAD.pack(len(body)) + body)
        self._journal.flush()
        if threading.get_ident() in self._gathering:
            self._behind = True
        else:
            self._push()
        self._sequence += 1
        self.changed_since_save = True

    # ── Reading ───────────────────────────────────────────────────────

    def get(self, path: str) -> Entry | None:
        """The entry at this path; the root ("") is a folder."""
        path = clean_path(path)
        if not path:
            return Entry("", "dir")
        with self._lock:
            return self._entries.get(_key(path))

    def children(self, path: str) -> list[Entry]:
        """The folders and files directly inside a folder, folders first, then by name."""
        parent = _key(clean_path(path))
        with self._lock:
            found = [e for e in self._entries.values() if _key(e.parent) == parent]
        return sorted(found, key=lambda e: (not e.is_dir, e.name.casefold()))

    def entries(self) -> list[Entry]:
        """Every folder and file in the vault."""
        with self._lock:
            return list(self._entries.values())

    def files(self) -> list[Entry]:
        """Every file in the vault."""
        with self._lock:
            return [e for e in self._entries.values() if not e.is_dir]

    def totals(self) -> tuple[int, int]:
        """(file count, total content size)."""
        with self._lock:
            files = [e for e in self._entries.values() if not e.is_dir]
        return len(files), sum(e.size for e in files)

    def unique_path(self, path: str) -> str:
        """`path`, or "name (2).ext" and so on when something already has that name."""
        path = clean_path(path)
        if self.get(path) is None:
            return path
        parent, _, name = path.rpartition("/")
        stem, dot, ext = name.rpartition(".") if "." in name.lstrip(".") else (name, "", "")
        for number in range(2, 10_000):
            candidate = f"{stem} ({number}){dot}{ext}"
            full = f"{parent}/{candidate}" if parent else candidate
            if self.get(full) is None:
                return full
        raise VaultPathError("too many files share that name")

    # ── Changing ──────────────────────────────────────────────────────

    def put(self, entry: Entry) -> Entry:
        """Add or replace an entry, adding any missing parent folders."""
        entry = replace(entry, path=clean_path(entry.path))
        if not entry.path:
            raise VaultPathError("the vault's top folder can't be replaced")
        with self._lock:
            parent = entry.parent
            if parent:
                existing = self.get(parent)
                if existing is None:
                    self.put(Entry(parent, "dir", mtime_ns=entry.mtime_ns, ctime_ns=entry.ctime_ns))
                elif not existing.is_dir:
                    raise VaultPathError(f"{existing.name} is a file, not a folder", "a file is where a folder should be")
            self._record({"op": "put", "entry": asdict(entry)})
            self._entries[_key(entry.path)] = entry
        return entry

    def remove(self, path: str) -> list[Entry]:
        """Remove an entry (and everything in it, for a folder); returns what was removed."""
        path = clean_path(path)
        prefix = _key(path) + "/"
        with self._lock:
            gone = [e for k, e in self._entries.items() if k == _key(path) or k.startswith(prefix)]
            if gone:
                self._record({"op": "remove", "path": path})
                for entry in gone:
                    del self._entries[_key(entry.path)]
        return gone

    def rename(self, old: str, new: str) -> Entry:
        """Move or rename an entry (a folder moves with everything in it)."""
        old, new = clean_path(old), clean_path(new)
        with self._lock:
            entry = self.get(old)
            if entry is None or not old:
                raise VaultPathError("that item isn't in the vault any more")
            target = self.get(new)
            if target is not None and _key(old) != _key(new):
                raise VaultPathError(f"{target.name} is already there", "the name is taken")
            if _key(new).startswith(_key(old) + "/"):
                raise VaultPathError("a folder can't go inside itself")
            parent = new.rpartition("/")[0]
            if parent and self.get(parent) is None:
                self.put(Entry(parent, "dir", mtime_ns=entry.mtime_ns, ctime_ns=entry.ctime_ns))
            self._record({"op": "rename", "old": old, "new": new})
            self._move(old, new)
            return self._entries[_key(new)]

    def _move(self, old: str, new: str) -> None:
        prefix = _key(old) + "/"
        moved = [e for k, e in self._entries.items() if k == _key(old) or k.startswith(prefix)]
        for entry in moved:
            del self._entries[_key(entry.path)]
        for entry in moved:
            path = new + entry.path[len(old):]
            self._entries[_key(path)] = replace(entry, path=path)

    def _apply(self, op: dict) -> None:
        """Replay one journal record."""
        if op.get("op") == "put":
            entry = Entry(**op["entry"])
            self._entries[_key(entry.path)] = entry
        elif op.get("op") == "remove":
            prefix = _key(op["path"]) + "/"
            for k in [k for k in self._entries if k == _key(op["path"]) or k.startswith(prefix)]:
                del self._entries[k]
        elif op.get("op") == "rename":
            self._move(op["old"], op["new"])

    def replace_all(self, entries: list[Entry]) -> None:
        """Start over with these entries (Repair), then save."""
        with self._lock:
            self._entries = {_key(e.path): e for e in entries}
            self.save()
