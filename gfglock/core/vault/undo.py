# undo.py - the old parts of a vault file while a program saves over it
#
# A blob is changed in place, so a save cut off halfway (a power cut, a crash) would leave a file that
# is neither the old one nor the new. Before a chunk of the last finished save is overwritten, its
# stored bytes go into undo\<id> beside the vault's data and onto the disk. A finished save empties
# the file; one that isn't empty when the vault is unlocked is put back (Blob.recover).
#
# Layout (integers big-endian): magic "GFGVUNDO" (8) | file id (16) | the blob's state record (44),
# then for each chunk: index u64 | length u32 | the chunk as it was stored. Everything in it was
# encrypted already. A record a crash cut short fails to decrypt; its chunk was still untouched.

from __future__ import annotations

import os
import struct
from collections.abc import Iterator
from pathlib import Path
from typing import BinaryIO

MAGIC = b"GFGVUNDO"
UNDO_FOLDER = "undo"
_HEAD = struct.Struct(">8s16s44s")
_RECORD = struct.Struct(">QI")


class UndoFile:
    """The undo file of one open blob; it is made with the first chunk saved."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._handle: BinaryIO | None = None
        self.saved: set[int] = set()

    def save(self, file_id: bytes, state: bytes, chunks: list[tuple[int, bytes]]) -> None:
        """Put these chunks' stored bytes on the disk; `state` is the blob's state record to go back to."""
        if self._handle is None:
            self._path.parent.mkdir(exist_ok=True)
            self._handle = open(self._path, "w+b")
        head = b"" if self.saved else _HEAD.pack(MAGIC, file_id, state)
        end = self._handle.seek(0, os.SEEK_END)
        try:
            self._handle.write(head + b"".join(_RECORD.pack(index, len(data)) + data for index, data in chunks))
            self._to_disk()
        except OSError:
            self._drop_from(end)
            raise
        self.saved.update(index for index, _data in chunks)

    def _drop_from(self, end: int) -> None:
        """Take back a save the full disk refused, with what is still waiting in the buffer."""
        assert self._handle is not None
        try:
            self._handle.close()
        except OSError:
            pass  # the buffer couldn't be written either
        os.truncate(self._path, end)
        self._handle = open(self._path, "r+b")

    def clear(self) -> None:
        """The blob's save is finished: there is nothing to go back to."""
        if self._handle is not None and self.saved:
            self._handle.truncate(0)
            self._to_disk()
            self.saved.clear()

    def close(self) -> None:
        """Let go of the file, and delete it when it is empty."""
        if self._handle is not None:
            self._handle.close()
            self._handle = None
            if not self.saved:
                self._path.unlink(missing_ok=True)

    def _to_disk(self) -> None:
        assert self._handle is not None
        self._handle.flush()
        os.fsync(self._handle.fileno())


def read_undo(handle: BinaryIO) -> tuple[bytes, bytes, Iterator[tuple[int, bytes]]] | None:
    """(file id, state record, chunks) of an undo file; None for one that was emptied or never finished."""
    head = handle.read(_HEAD.size)
    if len(head) < _HEAD.size or not head.startswith(MAGIC):
        return None
    _magic, file_id, state = _HEAD.unpack(head)
    return file_id, state, _records(handle)


def _records(handle: BinaryIO) -> Iterator[tuple[int, bytes]]:
    while len(head := handle.read(_RECORD.size)) == _RECORD.size:
        index, length = _RECORD.unpack(head)
        yield index, handle.read(min(length, 1 << 20))


__all__ = ["UNDO_FOLDER", "UndoFile", "read_undo"]
