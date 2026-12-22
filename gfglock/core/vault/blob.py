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
# The metadata holds the file's path in the vault and its times, so a lost index can be rebuilt
# from the blobs alone. Key kind 1 is a file added while the vault was locked (sealed to the
# vault's public key); unlocking re-wraps its key with the master key and sets kind 0.

from __future__ import annotations

import json
import os
import struct
import threading
from dataclasses import dataclass
from pathlib import Path
from secrets import token_bytes
from typing import BinaryIO

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from gfglock.core.vault import keys
from gfglock.core.vault.keys import KEY_SIZE, NONCE_SIZE, TAG_SIZE, VaultKeyError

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


class BlobError(ValueError):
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
            return BlobMeta(str(data["path"]), int(data["mtime"]), int(data["ctime"]))
        except (ValueError, KeyError, TypeError) as error:
            raise BlobError("a vault file's details are damaged") from error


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
    the vault was locked, with the vault's private key).
    """

    def __init__(self, handle: BinaryIO, prefix: bytes, file_key: bytes, writable: bool) -> None:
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
        self._padded = True  # the length on disk matches the size

    # ── Making and opening ────────────────────────────────────────────

    @staticmethod
    def create(path: Path, master: bytes, meta: BlobMeta, file_id: bytes | None = None) -> Blob:
        """A new, empty blob at `path` whose key is wrapped with the master key."""
        file_id = file_id or token_bytes(ID_SIZE)
        file_key = keys.new_key()
        prefix = _PREFIX.pack(MAGIC, VERSION, KIND_MASTER, file_id)
        key_section = keys.seal(master, file_key, prefix).ljust(KEY_SECTION, b"\0")
        return Blob._write_new(path, prefix, key_section, file_key, meta)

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
    def _write_new(path: Path, prefix: bytes, key_section: bytes, file_key: bytes, meta: BlobMeta) -> Blob:
        if len(key_section) != KEY_SECTION:
            raise AssertionError("key section size")
        path.parent.mkdir(parents=True, exist_ok=True)
        handle = open(path, "x+b")
        try:
            handle.write(prefix + key_section + bytes(STATE_OFFSET - len(prefix) - KEY_SECTION))
            handle.write(_seal_state(file_key, prefix, 0, 1) + bytes(META_OFFSET - STATE_OFFSET - _STATE_SIZE))
            handle.write(keys.seal(file_key, meta.pack(), prefix + b"meta"))
            handle.flush()
            blob = Blob(handle, prefix, file_key, True)
            blob._written = True  # version 1 is this first write
            blob._padded = False
            return blob
        except BaseException:
            handle.close()
            path.unlink(missing_ok=True)
            raise

    @staticmethod
    def open(path: Path, master: bytes, writable: bool = False, private_key: bytes | None = None) -> Blob:
        """Open a blob; a sealed one needs the vault's private key as well."""
        handle = open(path, "r+b" if writable else "rb")
        try:
            prefix, key_section = Blob._read_prefix(handle)
            kind = _PREFIX.unpack(prefix)[2]
            file_key = Blob._unwrap_key(kind, prefix, key_section, master, private_key)
            return Blob(handle, prefix, file_key, writable)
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
    def rewrap(path: Path, master: bytes, private_key: bytes) -> None:
        """Turn a sealed blob (added while locked) into one opened by the master key, in place."""
        with open(path, "r+b") as handle:
            prefix, key_section = Blob._read_prefix(handle)
            _magic, version, kind, file_id = _PREFIX.unpack(prefix)
            if kind == KIND_MASTER:
                return
            file_key = Blob._unwrap_key(kind, prefix, key_section, master, private_key)
            handle.seek(STATE_OFFSET)
            state = keys.open_sealed(file_key, handle.read(_STATE_SIZE), prefix + b"state", "")
            handle.seek(META_OFFSET)
            meta = keys.open_sealed(file_key, handle.read(META_SIZE), prefix + b"meta", "")
            new_prefix = _PREFIX.pack(MAGIC, version, KIND_MASTER, file_id)
            new_section = keys.seal(master, file_key, new_prefix).ljust(KEY_SECTION, b"\0")
            handle.seek(0)
            handle.write(new_prefix + new_section)
            handle.seek(STATE_OFFSET)
            handle.write(keys.seal(file_key, state, new_prefix + b"state"))
            handle.seek(META_OFFSET)
            handle.write(keys.seal(file_key, meta, new_prefix + b"meta"))
            handle.flush()
            os.fsync(handle.fileno())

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
                plain = self._read_chunk(index)
                start = index * CHUNK_SIZE
                parts.append(plain[max(0, offset - start):end - start])
            return b"".join(parts)

    def write(self, offset: int, data: bytes) -> None:
        """Write `data` at `offset`, growing the file (with zeros before it) when it ends past the end."""
        if not data:
            return
        with self._lock:
            self._begin_write()
            end = offset + len(data)
            new_size = max(self._size, end)
            first = offset // CHUNK_SIZE
            if offset > self._size:
                first = self._size // CHUNK_SIZE  # the gap from the old end fills with zeros
            old_chunks = chunk_count(self._size)
            for index in range(first, (end - 1) // CHUNK_SIZE + 1):
                start = index * CHUNK_SIZE
                plain = bytearray(self._read_chunk(index) if index < old_chunks else b"")
                chunk_end = min(new_size, start + CHUNK_SIZE)
                plain.extend(bytes(chunk_end - start - len(plain)))
                lo, hi = max(offset, start), min(end, chunk_end)
                if lo < hi:
                    plain[lo - start:hi - start] = data[lo - offset:hi - offset]
                self._write_chunk(index, bytes(plain))
            if new_size != self._size:
                self._size = new_size
                self._padded = False

    def truncate(self, size: int) -> None:
        """Set the content size: shorter cuts the end off, longer adds zeros."""
        with self._lock:
            self._begin_write()
            if size > self._size:
                self._grow(size)
                return
            if size < self._size and size % CHUNK_SIZE:
                last = size // CHUNK_SIZE
                self._write_chunk(last, self._read_chunk(last)[:size - last * CHUNK_SIZE])
            self._size = size
            self._padded = False

    def _grow(self, size: int) -> None:
        """Add zeros up to `size`, a few chunks at a time so a large size never sits in memory."""
        step = CHUNK_SIZE * 16
        while self._size < size:
            self.write(self._size, bytes(min(step, size - self._size)))

    def set_meta(self, meta: BlobMeta) -> None:
        """Rewrite the path and times stored in the blob."""
        with self._lock:
            self._check_writable()
            self._handle.seek(META_OFFSET)
            self._handle.write(keys.seal(self._file_key, meta.pack(), self._prefix + b"meta"))

    def flush(self) -> None:
        """Pad the blob to its new length, record its size, and push it all to the disk."""
        with self._lock:
            if self._writable:
                self._settle()
                self._handle.flush()
                os.fsync(self._handle.fileno())

    def close(self) -> None:
        """Pad and record the size as flush does, and close the file."""
        with self._lock:
            if not self._handle.closed:
                if self._writable:
                    self._settle()
                    self._handle.flush()
                self._handle.close()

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
        if not self._written:
            self._written = True
            self._version += 1
            self._write_state()
            self._handle.flush()
            os.fsync(self._handle.fileno())

    def _settle(self) -> None:
        """Bring the length on disk to the padded length for the size, with random bytes past the
        chunks, and record the size."""
        if self._padded:
            return
        target = padded_length(stored_size(self._size))
        self._handle.seek(0, os.SEEK_END)
        length = self._handle.tell()
        if length > target:
            self._handle.truncate(target)
        while length < target:
            step = min(_FILL_STEP, target - length)
            self._handle.write(os.urandom(step))
            length += step
        self._write_state()
        self._padded = True

    def _read_state(self) -> tuple[int, int]:
        self._handle.seek(STATE_OFFSET)
        try:
            plain = keys.open_sealed(self._file_key, self._handle.read(_STATE_SIZE), self._prefix + b"state", "")
        except VaultKeyError as error:
            raise BlobError("a vault file is damaged or was changed outside gfgLock") from error
        size, version = _STATE.unpack(plain)
        return size, version

    def _write_state(self) -> None:
        self._handle.seek(STATE_OFFSET)
        self._handle.write(_seal_state(self._file_key, self._prefix, self._size, self._version))

    def _read_chunk(self, index: int) -> bytes:
        length = min(CHUNK_SIZE, self._size - index * CHUNK_SIZE) + CHUNK_OVERHEAD
        self._handle.seek(HEADER_SIZE + index * STORED_CHUNK)
        stored = self._handle.read(length)
        if len(stored) != length:
            raise BlobError("a vault file was cut short")
        try:
            return self._aead.decrypt(stored[:NONCE_SIZE], stored[NONCE_SIZE:], _chunk_aad(self.file_id, index))
        except InvalidTag as error:
            raise BlobError("a vault file is damaged or was changed outside gfgLock") from error

    def _write_chunk(self, index: int, plain: bytes) -> None:
        nonce = token_bytes(NONCE_SIZE)
        self._handle.seek(HEADER_SIZE + index * STORED_CHUNK)
        self._handle.write(nonce + self._aead.encrypt(nonce, plain, _chunk_aad(self.file_id, index)))


def _seal_state(file_key: bytes, prefix: bytes, size: int, version: int) -> bytes:
    return keys.seal(file_key, _STATE.pack(size, version), prefix + b"state")


def blob_path(folder: Path, file_id: bytes) -> Path:
    """Where a blob with this id lives under the vault's data folder (two-level fan-out)."""
    name = file_id.hex()
    return folder / "data" / name[:2] / name


__all__ = ["Blob", "BlobError", "BlobMeta", "CHUNK_SIZE", "HEADER_SIZE", "KEY_SIZE", "MIN_PADDED", "blob_path",
           "chunk_count", "padded_length", "stored_size"]
