# blob.py - one file inside a vault: a fixed header, then its content in encrypted 64 KiB chunks
#
# Layout (integers big-endian; HEADER_SIZE bytes before the first chunk):
#   0    magic "GFGVBLOB" (8) | version u8 (2) | key kind u8 | file id (16)
#   26   key section (92): kind 0 = nonce | file key sealed with the master key | tag | 32 zero bytes
#                          kind 1 = ephemeral X25519 public key | nonce | sealed file key | tag
#   118  zero (10)
#   128  state (44): nonce | AES-256-GCM of (content size u64 | version u64) | tag
#   172  zero (20)
#   192  metadata (4096): nonce | AES-256-GCM of (u16 length | JSON | zero padding) | tag
#   4288 chunks: nonce(12) | AES-256-GCM of up to CHUNK_SIZE bytes | tag(16)
#   then random bytes up to the padded length
#
# The content size lives in the encrypted state record, not in the blob's length: the blob is padded
# with random bytes to a length that only says roughly how big the file is (padded_length), so a
# locked vault doesn't show its files' exact sizes. An empty file has no chunks.
#
# Every chunk takes a fresh random nonce each time it is written, so any chunk can be rewritten in
# place (an app saving into the middle of a file). Its AAD is the file id and its index, so chunks
# can't be swapped between files or positions; a file cut short fails on its missing chunks.
#
# The version counts the times the file was written: it rises once each time the blob is opened and
# written, and the vault's index records it. A blob older than its index entry (an earlier copy of
# the file put back in its place) is refused. The state record is written as the version rises, so
# after a crash the blob is never older than the index.
#
# A save that a crash cuts off is undone at the next unlock: see undo.py.
#
# The metadata holds the file's path in the vault and its times, so a lost index can be rebuilt
# from the blobs alone. Key kind 1 is a file added while the vault was locked (sealed to the
# vault's public key); unlocking re-wraps its key with the master key and sets kind 0. The new header
# is first written whole after the end of the blob, where it looks like padding, and only then over
# the old one, so a power cut leaves one of the two complete.

from __future__ import annotations

import errno
import json
import os
import struct
import threading
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from secrets import token_bytes
from typing import BinaryIO

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from gfglock.core.vault import keys
from gfglock.core.vault.keys import KEY_SIZE, NONCE_SIZE, TAG_SIZE, NamedError, VaultKeyError
from gfglock.core.vault.undo import UNDO_FOLDER, UndoFile, read_undo

MAGIC = b"GFGVBLOB"
VERSION = 2
KIND_MASTER = 0
KIND_SEALED = 1
ID_SIZE = 16
CHUNK_SIZE = 64 * 1024
CHUNK_OVERHEAD = NONCE_SIZE + TAG_SIZE
STORED_CHUNK = CHUNK_SIZE + CHUNK_OVERHEAD
KEY_SECTION = 92
STATE_OFFSET = 128
META_OFFSET = 192
META_SIZE = 4096
HEADER_SIZE = META_OFFSET + META_SIZE
# The smallest padded length: blobs of files up to about 12 KB all look the same size.
MIN_PADDED = 16 * 1024
_META_PLAIN = META_SIZE - CHUNK_OVERHEAD
_PREFIX = struct.Struct(">8sBB16s")
_STATE = struct.Struct(">QQ")
_STATE_SIZE = NONCE_SIZE + _STATE.size + TAG_SIZE
_CHUNK_AAD = struct.Struct(">16sQ")
_SEALED_LABEL = b"gfgLock vault inbox file key"
_FILL_STEP = 1024 * 1024
# A program overwriting a file from front to back has this many chunks saved ahead, at most.
_MOST_AHEAD = 128


class BlobError(NamedError):
    """A blob that is damaged, changed, or not a vault file; the message suits the user."""


@dataclass
class BlobMeta:
    """What a blob says about itself: its path in the vault (with / between folders) and its times."""

    path: str
    mtime_ns: int
    ctime_ns: int

    def pack(self) -> bytes:
        """The metadata JSON padded to its fixed size; a path too long to fit keeps only its name."""
        for path in (self.path, self.path.rsplit("/", 1)[-1]):
            body = json.dumps({"path": path, "mtime": self.mtime_ns, "ctime": self.ctime_ns},
                              ensure_ascii=False).encode("utf-8")
            if len(body) + 2 <= _META_PLAIN:
                return struct.pack(">H", len(body)) + body + bytes(_META_PLAIN - 2 - len(body))
        raise BlobError("the file name is too long for a vault")

    @staticmethod
    def unpack(raw: bytes) -> BlobMeta:
        (length,) = struct.unpack_from(">H", raw)
        try:
            data = json.loads(raw[2:2 + length].decode("utf-8"))
            return BlobMeta(str(data["path"]), _time(data["mtime"]), _time(data["ctime"]))
        except (ValueError, KeyError, TypeError, OverflowError, RecursionError) as error:
            raise BlobError("a vault file's details are damaged") from error


def _time(value: object) -> int:
    """A time in nanoseconds that fits 64 bits, as Android and Windows need it."""
    return max(-(2**63), min(int(value), 2**63 - 1))  # type: ignore[call-overload]


def chunk_count(size: int) -> int:
    """How many chunks hold `size` bytes (an empty file has none)."""
    return -(-size // CHUNK_SIZE)


def stored_size(size: int) -> int:
    """The length of the header and the chunks that hold `size` bytes of content."""
    return HEADER_SIZE + size + chunk_count(size) * CHUNK_OVERHEAD


def padded_length(length: int) -> int:
    """`length` rounded up so it shows only about how big a file is (Padmé: at most 12% more, and
    fewer distinct lengths the bigger the file), and never less than MIN_PADDED."""
    length = max(length, MIN_PADDED)
    exponent = length.bit_length() - 1
    mask = (1 << (exponent - exponent.bit_length())) - 1
    return (length + mask) & ~mask


def _chunk_aad(file_id: bytes, index: int) -> bytes:
    return _CHUNK_AAD.pack(file_id, index)


class Blob:
    """An open vault file: random-access reads and writes of its content, thread-safe.

    `create` makes a new blob; `open` opens one with the master key (or, for a file added while
    the vault was locked, with the vault's private key). With an `undo` path, a save that is cut off
    can be undone.
    """

    def __init__(self, handle: BinaryIO, prefix: bytes, file_key: bytes, writable: bool, undo: Path | None = None) -> None:
        self._handle = handle
        self._prefix = prefix
        self.file_id = _PREFIX.unpack(prefix)[3]
        self._aead = AESGCM(file_key)
        self._file_key = file_key
        self._writable = writable
        self._lock = threading.RLock()
        self._size, self._version = self._read_state()
        handle.seek(0, os.SEEK_END)
        if handle.tell() < stored_size(self._size):
            raise BlobError("a vault file was cut short")
        self._written = False  # written since it was opened (the version rose)
        self._unsaved = False  # changed since the last finished save
        self._saved_size = self._size  # what a cut-off save goes back to
        self._undo = UndoFile(undo) if undo is not None and writable else None
        self._ahead = 0
        self._gathers = False
        self._held: _Held | None = None

    # ── Making and opening ────────────────────────────────────────────

    @staticmethod
    def create(path: Path, master: bytes, meta: BlobMeta, file_id: bytes | None = None,
               undo: Path | None = None) -> Blob:
        """A new, empty blob at `path` whose key is wrapped with the master key."""
        file_id = file_id or token_bytes(ID_SIZE)
        file_key = keys.new_key()
        prefix = _PREFIX.pack(MAGIC, VERSION, KIND_MASTER, file_id)
        key_section = keys.seal(master, file_key, prefix).ljust(KEY_SECTION, b"\0")
        return Blob._write_new(path, prefix, key_section, file_key, meta, undo)

    @staticmethod
    def create_sealed(path: Path, public_key: bytes, meta: BlobMeta) -> Blob:
        """A new, empty blob that only the vault's private key opens (for a locked vault)."""
        file_id = token_bytes(ID_SIZE)
        file_key = keys.new_key()
        prefix = _PREFIX.pack(MAGIC, VERSION, KIND_SEALED, file_id)
        ephemeral, wrap_key = keys.seal_to(public_key, _SEALED_LABEL)
        key_section = ephemeral + keys.seal(wrap_key, file_key, prefix)
        return Blob._write_new(path, prefix, key_section, file_key, meta)

    @staticmethod
    def _write_new(path: Path, prefix: bytes, key_section: bytes, file_key: bytes, meta: BlobMeta,
                   undo: Path | None = None) -> Blob:
        if len(key_section) != KEY_SECTION:
            raise AssertionError("key section size")
        path.parent.mkdir(parents=True, exist_ok=True)
        handle = open(path, "x+b", 0)
        try:
            head = (prefix + key_section).ljust(STATE_OFFSET, b"\0") + _seal_state(file_key, prefix, 0, 1)
            _write_at(handle, 0, head.ljust(META_OFFSET, b"\0") + keys.seal(file_key, meta.pack(), prefix + b"meta"))
            blob = Blob(handle, prefix, file_key, True, undo)
            blob._written = blob._unsaved = True  # version 1 is this first write
            return blob
        except BaseException:
            handle.close()
            path.unlink(missing_ok=True)
            raise

    @staticmethod
    def open(path: Path, master: bytes, writable: bool = False, private_key: bytes | None = None,
             undo: Path | None = None) -> Blob:
        """Open a blob; a sealed one needs the vault's private key as well."""
        handle = open(path, "r+b" if writable else "rb", 0)
        try:
            prefix, key_section = Blob._read_prefix(handle)
            kind = _PREFIX.unpack(prefix)[2]
            file_key = Blob._unwrap_key(kind, prefix, key_section, master, private_key)
            return Blob(handle, prefix, file_key, writable, undo)
        except BaseException:
            handle.close()
            raise

    @staticmethod
    def read_meta(path: Path, master: bytes, private_key: bytes | None = None) -> tuple[bytes, int, BlobMeta]:
        """(file id, key kind, metadata) without opening the content."""
        with open(path, "rb") as handle:
            prefix, key_section = Blob._read_prefix(handle)
            _magic, _version, kind, file_id = _PREFIX.unpack(prefix)
            file_key = Blob._unwrap_key(kind, prefix, key_section, master, private_key)
            handle.seek(META_OFFSET)
            sealed = handle.read(META_SIZE)
        try:
            meta = keys.open_sealed(file_key, sealed, prefix + b"meta", "")
        except VaultKeyError as error:
            raise BlobError("a vault file's details are damaged") from error
        return file_id, kind, BlobMeta.unpack(meta)

    @staticmethod
    def read_id(path: Path) -> tuple[bytes, int]:
        """A blob's (file id, kind) as its start says, before anything about it is checked."""
        with open(path, "rb") as handle:
            _magic, _version, kind, file_id = _PREFIX.unpack(Blob._read_prefix(handle)[0])
        return file_id, kind

    @staticmethod
    def rewrap(path: Path, master: bytes, private_key: bytes) -> None:
        """Turn a sealed blob (added while locked) into one opened by the master key, in place. One that a
        power cut stopped is finished."""
        with open(path, "r+b") as handle:
            length = handle.seek(0, os.SEEK_END)
            header = Blob._spare_header(handle, length, master)
            if header:
                length -= HEADER_SIZE
            else:
                handle.seek(0)
                prefix, key_section = Blob._read_prefix(handle)
                if _PREFIX.unpack(prefix)[2] == KIND_MASTER:
                    return
                header = Blob._master_header(handle, prefix, key_section, master, private_key)
                handle.seek(length)
                handle.write(header)
                _to_disk(handle)
            handle.seek(0)
            handle.write(header)
            _to_disk(handle)
            handle.truncate(length)
            _to_disk(handle)

    @staticmethod
    def recover(path: Path, undo: Path, master: bytes) -> tuple[int, int] | None:
        """Undo a save that was cut off, and delete its undo file. Returns the file's size and version, or
        None when there was nothing to undo."""
        done = None
        with open(undo, "rb") as saved:
            found = read_undo(saved)
            if found is not None and path.is_file():
                done = Blob._put_back(path, master, *found)
        undo.unlink(missing_ok=True)
        return done

    @staticmethod
    def _put_back(path: Path, master: bytes, file_id: bytes, state: bytes,
                  chunks: Iterable[tuple[int, bytes]]) -> tuple[int, int] | None:
        with open(path, "r+b", 0) as handle:
            prefix, key_section = Blob._read_prefix(handle)
            _magic, _version, kind, own_id = _PREFIX.unpack(prefix)
            file_key = Blob._unwrap_key(kind, prefix, key_section, master, None)
            handle.seek(STATE_OFFSET)
            now = handle.read(_STATE_SIZE)
            try:
                size, version = _STATE.unpack(keys.open_sealed(file_key, state, prefix + b"state", ""))
            except VaultKeyError:
                return None  # the undo file was cut short itself, before anything was overwritten
            try:
                newer = _STATE.unpack(keys.open_sealed(file_key, now, prefix + b"state", ""))[1] > version
            except VaultKeyError:
                newer = False
            if own_id != file_id or newer:
                return None
            aead = AESGCM(file_key)
            for index, stored in chunks:
                if index >= chunk_count(size) or len(stored) != _stored_length(index, size):
                    break
                try:
                    aead.decrypt(stored[:NONCE_SIZE], stored[NONCE_SIZE:], _chunk_aad(file_id, index))
                except InvalidTag:
                    break  # cut short: this chunk and the ones after it weren't overwritten
                _write_at(handle, HEADER_SIZE + index * STORED_CHUNK, stored)
            _write_at(handle, STATE_OFFSET, state)
            _to_disk(handle)
            return size, version

    @staticmethod
    def _master_header(handle: BinaryIO, prefix: bytes, key_section: bytes, master: bytes, private_key: bytes) -> bytes:
        """A sealed blob's whole header as it reads once the master key opens it."""
        _magic, version, kind, file_id = _PREFIX.unpack(prefix)
        file_key = Blob._unwrap_key(kind, prefix, key_section, master, private_key)
        handle.seek(STATE_OFFSET)
        state = keys.open_sealed(file_key, handle.read(_STATE_SIZE), prefix + b"state", "")
        handle.seek(META_OFFSET)
        meta = keys.open_sealed(file_key, handle.read(META_SIZE), prefix + b"meta", "")
        new_prefix = _PREFIX.pack(MAGIC, version, KIND_MASTER, file_id)
        head = (new_prefix + keys.seal(master, file_key, new_prefix)).ljust(STATE_OFFSET, b"\0")
        head += keys.seal(file_key, state, new_prefix + b"state")
        return head.ljust(META_OFFSET, b"\0") + keys.seal(file_key, meta, new_prefix + b"meta")

    @staticmethod
    def _spare_header(handle: BinaryIO, length: int, master: bytes) -> bytes:
        """The whole new header an interrupted rewrap left at the end of the blob, or b""."""
        if length < 2 * HEADER_SIZE:
            return b""
        handle.seek(0)
        first = handle.read(_PREFIX.size)
        handle.seek(length - HEADER_SIZE)
        header = handle.read(HEADER_SIZE)
        prefix = header[:_PREFIX.size]
        _magic, _version, _kind, file_id = _PREFIX.unpack(first)
        if prefix != _PREFIX.pack(MAGIC, VERSION, KIND_MASTER, file_id):
            return b""
        try:
            file_key = Blob._unwrap_key(KIND_MASTER, prefix, header[_PREFIX.size:STATE_OFFSET], master, None)
            keys.open_sealed(file_key, header[STATE_OFFSET:STATE_OFFSET + _STATE_SIZE], prefix + b"state", "")
            keys.open_sealed(file_key, header[META_OFFSET:], prefix + b"meta", "")
        except VaultKeyError:
            return b""  # cut short itself, so the header at the start is still the old, whole one
        return header

    @staticmethod
    def _read_prefix(handle: BinaryIO) -> tuple[bytes, bytes]:
        head = handle.read(_PREFIX.size + KEY_SECTION)
        if len(head) < _PREFIX.size + KEY_SECTION or head[:len(MAGIC)] != MAGIC:
            raise BlobError("this isn't a vault file")
        if head[len(MAGIC)] != VERSION:
            raise BlobError("this vault file needs a newer gfgLock")
        return head[:_PREFIX.size], head[_PREFIX.size:]

    @staticmethod
    def _unwrap_key(kind: int, prefix: bytes, key_section: bytes, master: bytes, private_key: bytes | None) -> bytes:
        damaged = "a vault file's key is damaged, or it belongs to another vault"
        if kind == KIND_MASTER:
            return keys.open_sealed(master, key_section[:keys.WRAPPED_SIZE], prefix, damaged)
        if kind == KIND_SEALED and private_key is not None:
            ephemeral = key_section[:keys.PUBLIC_KEY_SIZE]
            wrap_key = keys.unseal_key(private_key, ephemeral, _SEALED_LABEL)
            return keys.open_sealed(wrap_key, key_section[keys.PUBLIC_KEY_SIZE:], prefix, damaged)
        raise BlobError(damaged)

    # ── Content ───────────────────────────────────────────────────────

    @property
    def size(self) -> int:
        """The content size in bytes."""
        return self._size

    @property
    def version(self) -> int:
        """How many times the file was written (the vault's index keeps the same number)."""
        return self._version

    def read(self, offset: int, length: int) -> bytes:
        """Up to `length` bytes from `offset` (fewer at the end of the file)."""
        with self._lock:
            end = min(self._size, offset + length)
            if offset >= end:
                return b""
            parts = []
            for index in range(offset // CHUNK_SIZE, (end - 1) // CHUNK_SIZE + 1):
                plain = self._plain(index)
                start = index * CHUNK_SIZE
                parts.append(plain[max(0, offset - start):end - start])
            return b"".join(parts)

    def gather_writes(self) -> None:
        """Hold the chunk that small writes are filling in memory, and put it on the disk once they move on
        or the file is saved. For callers whose programs learn of an error when they save or close: a full
        disk may show only then."""
        self._gathers = True

    def write(self, offset: int, data: bytes) -> None:
        """Write `data` at `offset`, growing the file (with zeros before it) when it ends past the end."""
        if not data:
            return
        with self._lock:
            self._begin_write()
            end = offset + len(data)
            if self._gathers and offset // CHUNK_SIZE == (end - 1) // CHUNK_SIZE and end % CHUNK_SIZE and offset <= self._size:
                self._hold(offset, data)
                return
            self._settle()
            new_size = max(self._size, end)
            first = offset // CHUNK_SIZE
            if offset > self._size:
                first = self._size // CHUNK_SIZE  # the gap from the old end fills with zeros
            last = (end - 1) // CHUNK_SIZE
            old_chunks = chunk_count(self._size)
            self._keep_old(first, last)
            # The last chunk so far grows: should the disk fill up, it goes back to the size on record.
            growing = old_chunks - 1 if new_size > self._size and first < old_chunks and self._size % CHUNK_SIZE else -1
            before = self._stored_chunk(growing, self._size) if growing >= 0 else b""
            chunks = []
            for index in range(first, last + 1):
                start = index * CHUNK_SIZE
                chunk_end = min(new_size, start + CHUNK_SIZE)
                lo, hi = max(offset, start), min(end, chunk_end)
                if lo == start and hi == chunk_end:  # all of it is new
                    chunks.append(data[lo - offset:hi - offset])
                    continue
                plain = bytearray(self._plain(index) if index < old_chunks else b"")
                plain.extend(bytes(chunk_end - start - len(plain)))
                if lo < hi:
                    plain[lo - start:hi - start] = data[lo - offset:hi - offset]
                chunks.append(bytes(plain))
            self._held = None
            try:
                self._write_chunks(first, chunks)
            except OSError:
                if before:
                    _write_at(self._handle, HEADER_SIZE + growing * STORED_CHUNK, before)
                raise
            self._size = new_size

    def _hold(self, offset: int, data: bytes) -> None:
        """Put a write that stays within one chunk, and doesn't reach its end, into the chunk held in memory."""
        index = offset // CHUNK_SIZE
        if self._held is None or self._held.index != index:
            self._settle()
        self._keep_old(index, index)
        held = self._held
        if held is None or held.index != index:
            held = self._held = _Held(index, bytearray(self._plain(index) if index < chunk_count(self._size) else b""))
        if not held.changed:
            held.size_before = self._size
            grows = offset + len(data) > self._size
            held.before = self._stored_chunk(index, self._size) if grows and held.plain else b""
            held.changed = True
        start = offset - index * CHUNK_SIZE
        held.plain[start:start + len(data)] = data
        self._size = max(self._size, offset + len(data))

    def _settle(self) -> None:
        """Put the held chunk on the disk. When a full disk refuses it, the file goes back to its size and
        content from before that chunk was held."""
        held = self._held
        if held is None or not held.changed:
            return
        try:
            self._write_chunks(held.index, [bytes(held.plain)])
        except OSError:
            self._held = None
            if self._size > held.size_before:
                self._size = held.size_before
                if held.before:
                    _write_at(self._handle, HEADER_SIZE + held.index * STORED_CHUNK, held.before)
            raise
        held.changed = False

    def truncate(self, size: int) -> None:
        """Set the content size: shorter cuts the end off, longer adds zeros."""
        with self._lock:
            self._begin_write()
            self._settle()
            self._held = None
            if size > self._size:
                self._grow(size)
                return
            if size < self._size and size % CHUNK_SIZE:
                last = size // CHUNK_SIZE
                self._keep_old(last, last)
                self._write_chunk(last, self._read_chunk(last)[:size - last * CHUNK_SIZE])
            self._size = size

    def _grow(self, size: int) -> None:
        """Add zeros up to `size`, a few chunks at a time so a large size never sits in memory."""
        step = CHUNK_SIZE * 16
        while self._size < size:
            self.write(self._size, bytes(min(step, size - self._size)))

    def set_meta(self, meta: BlobMeta) -> None:
        """Rewrite the path and times stored in the blob."""
        with self._lock:
            self._check_writable()
            _write_at(self._handle, META_OFFSET, keys.seal(self._file_key, meta.pack(), self._prefix + b"meta"))

    def flush(self) -> None:
        """Pad the blob to its new length, record its size, and push it all to the disk."""
        with self._lock:
            if self._writable and not self._finish_save():
                _to_disk(self._handle)

    def close(self) -> None:
        """Pad and record the size as flush does, and close the file."""
        with self._lock:
            if self._handle.closed:
                return
            try:
                if self._writable:
                    self._finish_save()
            finally:
                self._handle.close()
                if self._undo is not None:
                    self._undo.close()

    def forget_undo(self) -> None:
        """The file was deleted while it is open: what is still written to it needs no way back."""
        with self._lock:
            if self._undo is not None:
                self._undo.saved.clear()
                self._undo.close()
                self._undo = None

    def __enter__(self) -> Blob:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def _check_writable(self) -> None:
        if not self._writable:
            raise BlobError("this vault file was opened for reading")

    def _begin_write(self) -> None:
        """The first write since opening raises the version, recorded at once so that after a crash
        the blob is never older than the index entry written later."""
        self._check_writable()
        self._unsaved = True
        if not self._written:
            self._written = True
            self._version += 1
            self._write_state()
            _to_disk(self._handle)

    def _keep_old(self, first: int, last: int) -> None:
        """Before these chunks are overwritten, put the ones of the last finished save in the undo file."""
        if self._undo is None:
            return
        saved = self._undo.saved
        self._ahead = min(_MOST_AHEAD, self._ahead * 2 + 1) if first - 1 in saved else 0
        chunks = chunk_count(self._saved_size)
        if all(index in saved for index in range(first, min(last + 1, chunks))):
            return
        wanted = [index for index in range(first, min(last + 1 + self._ahead, chunks)) if index not in saved]
        self._undo.save(self.file_id, _seal_state(self._file_key, self._prefix, self._saved_size, self._version),
                        [(index, self._stored_chunk(index, self._saved_size)) for index in wanted])

    def _finish_save(self) -> bool:
        """Make what was written since the last save the file: its content onto the disk, then its size,
        and only then drop the old parts. The length on disk becomes the padded length for the size.
        True when all of it is on the disk already, so that a flush needn't ask for that again."""
        if not self._unsaved:
            return False
        self._settle()
        resized = self._size != self._saved_size
        on_disk = resized or bool(self._saved_size)
        target = padded_length(stored_size(self._size))
        length = self._handle.seek(0, os.SEEK_END)
        self._pad(length, target)
        if self._saved_size:
            _to_disk(self._handle)
        if resized:
            self._write_state()
            _to_disk(self._handle)
        if self._undo is not None:
            self._undo.clear()
        if length > target:
            self._handle.truncate(target)
            on_disk = False
        self._saved_size = self._size
        self._unsaved = False
        return on_disk

    def _pad(self, length: int, target: int) -> None:
        """Random bytes past the chunks up to the padded length. A full disk leaves them out: the file
        itself is complete, and only its size shows more exactly."""
        try:
            while length < target:
                step = min(_FILL_STEP, target - length)
                _write_at(self._handle, length, os.urandom(step))
                length += step
        except OSError as error:
            if error.errno != errno.ENOSPC:
                raise

    def _read_state(self) -> tuple[int, int]:
        self._handle.seek(STATE_OFFSET)
        try:
            plain = keys.open_sealed(self._file_key, self._handle.read(_STATE_SIZE), self._prefix + b"state", "")
        except VaultKeyError as error:
            raise BlobError("a vault file is damaged or was changed outside gfgLock") from error
        size, version = _STATE.unpack(plain)
        return size, version

    def _write_state(self) -> None:
        _write_at(self._handle, STATE_OFFSET, _seal_state(self._file_key, self._prefix, self._size, self._version))

    def _plain(self, index: int) -> bytes | bytearray:
        """A chunk's content, from memory when it is the one held there."""
        if self._held is not None and self._held.index == index:
            return self._held.plain
        return self._read_chunk(index)

    def _read_chunk(self, index: int) -> bytes:
        stored = self._stored_chunk(index, self._size)
        try:
            return self._aead.decrypt(stored[:NONCE_SIZE], stored[NONCE_SIZE:], _chunk_aad(self.file_id, index))
        except InvalidTag as error:
            raise BlobError("a vault file is damaged or was changed outside gfgLock") from error

    def _stored_chunk(self, index: int, size: int) -> bytes:
        """A chunk as it is on the disk, in a file of this size."""
        length = _stored_length(index, size)
        self._handle.seek(HEADER_SIZE + index * STORED_CHUNK)
        stored = self._handle.read(length)
        if len(stored) != length:
            raise BlobError("a vault file was cut short")
        return stored

    def _write_chunk(self, index: int, plain: bytes) -> None:
        self._write_chunks(index, [plain])

    def _write_chunks(self, first: int, plains: list[bytes]) -> None:
        """Encrypt chunks that follow each other, and write them in one go."""
        stored = []
        for index, plain in enumerate(plains, first):
            nonce = token_bytes(NONCE_SIZE)
            stored += nonce, self._aead.encrypt(nonce, plain, _chunk_aad(self.file_id, index))
        _write_at(self._handle, HEADER_SIZE + first * STORED_CHUNK, b"".join(stored))


@dataclass
class _Held:
    """A chunk that small writes are filling in memory, and what the disk has in its place until then."""

    index: int
    plain: bytearray
    changed: bool = False
    size_before: int = 0  # the file's size before the first write that isn't on the disk yet
    before: bytes = b""  # the chunk as stored then, when a write made it longer


def _stored_length(index: int, size: int) -> int:
    """How many bytes a chunk takes on the disk, in a file of this size."""
    return min(CHUNK_SIZE, size - index * CHUNK_SIZE) + CHUNK_OVERHEAD


def _write_at(handle: BinaryIO, offset: int, data: bytes) -> None:
    """Write all of `data`; the handles have no buffer, so one call may take only a part."""
    handle.seek(offset)
    view = memoryview(data)
    while view:
        view = view[handle.write(view):]


def _to_disk(handle: BinaryIO) -> None:
    handle.flush()
    os.fsync(handle.fileno())


def _seal_state(file_key: bytes, prefix: bytes, size: int, version: int) -> bytes:
    return keys.seal(file_key, _STATE.pack(size, version), prefix + b"state")


def undo_path(folder: Path, file_id: bytes) -> Path:
    """Where the undo file of a blob with this id lives while a program saves into it."""
    return folder / UNDO_FOLDER / file_id.hex()


def blob_path(folder: Path, file_id: bytes) -> Path:
    """Where a blob with this id lives under the vault's data folder (two-level fan-out)."""
    name = file_id.hex()
    return folder / "data" / name[:2] / name


__all__ = ["Blob", "BlobError", "BlobMeta", "CHUNK_SIZE", "HEADER_SIZE", "KEY_SIZE", "MIN_PADDED", "blob_path",
           "chunk_count", "padded_length", "stored_size", "undo_path"]
