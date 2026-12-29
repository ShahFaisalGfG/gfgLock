# previews.py - the small pictures of a vault's photos, videos, and songs, kept encrypted in the vault
#
# Making a video's picture means decrypting and decoding a part of it, so each is made once and kept in
# previews\<name>, beside data\. It isn't in the index: no list, drive, or export shows it. The key comes
# from the master key, so the pictures open only with the vault, and a new password changes nothing here.
#
#   name    HMAC-SHA256 of the file's id, cut to 128 bits: a locked vault doesn't say which file has one
#   sealed  format version, the file's version, length in seconds, kind of picture, its size, the
#           picture, and zeros up to a padded length
#
# A picture of an earlier version of its file isn't used, and one that is lost, damaged, or can't be
# written is made again, so nothing here may stop anything else.

from __future__ import annotations

import hashlib
import hmac
import os
import struct
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from secrets import token_hex

from gfglock.core.vault import keys
from gfglock.core.vault.blob import padded_length

PREVIEW_FOLDER = "previews"
# Raised when pictures are made another way, so the ones kept are made again.
FORMAT = 1
KINDS = ("", "jpeg", "png")
_HEAD = struct.Struct(">BQdBI")
_KEY = b"gfgLock vault preview key"
_NAMES_KEY = b"gfgLock vault preview names"
_AAD = b"gfgLock vault preview"
_MOST_BYTES = 8 * 1024 * 1024


@dataclass(frozen=True)
class Preview:
    """A file's small picture (`kind` "" for none) and its length in seconds (0 for none)."""

    kind: str = ""
    data: bytes = b""
    seconds: float = 0.0


class PreviewStore:
    """The pictures kept in one unlocked vault."""

    def __init__(self, vault_folder: Path, master: bytes, vault_id: bytes) -> None:
        self._folder = vault_folder / PREVIEW_FOLDER
        self._key = keys.subkey(master, _KEY)
        self._names_key = keys.subkey(master, _NAMES_KEY)
        self._aad = _AAD + vault_id

    def _name(self, file_id: str) -> str:
        return hmac.new(self._names_key, bytes.fromhex(file_id), hashlib.sha256).hexdigest()[:32]

    def load(self, file_id: str, version: int) -> Preview | None:
        """The picture kept of this version of a file; None when it has to be made."""
        path = self._folder / self._name(file_id)
        try:
            if path.stat().st_size > _MOST_BYTES:
                return None
            plain = keys.open_sealed(self._key, path.read_bytes(), self._aad + bytes.fromhex(file_id), "damaged")
            made_as, made_of, seconds, kind, size = _HEAD.unpack_from(plain)
        except (OSError, keys.VaultKeyError, struct.error):
            return None
        if (made_as, made_of) != (FORMAT, version) or kind >= len(KINDS):
            return None
        return Preview(KINDS[kind], plain[_HEAD.size:_HEAD.size + size], seconds)

    def save(self, file_id: str, version: int, preview: Preview) -> None:
        """Keep a file's picture, in the place of an earlier one. Raises OSError when it can't be written."""
        plain = _HEAD.pack(FORMAT, version, preview.seconds, KINDS.index(preview.kind), len(preview.data)) + preview.data
        sealed = keys.seal(self._key, plain.ljust(padded_length(len(plain)), b"\0"), self._aad + bytes.fromhex(file_id))
        self._folder.mkdir(exist_ok=True)  # not the vault's own folder: a vault deleted meanwhile stays deleted
        path = self._folder / self._name(file_id)
        part = path.with_name(f"{path.name}.{token_hex(4)}.part")
        try:
            part.write_bytes(sealed)
            os.replace(part, path)
        except OSError:
            part.unlink(missing_ok=True)
            raise

    def remove(self, file_id: str) -> None:
        """Drop the picture of a file that was deleted; one that can't go now goes at a later unlock."""
        try:
            (self._folder / self._name(file_id)).unlink(missing_ok=True)
        except OSError:
            pass

    def tidy(self, file_ids: Iterable[str]) -> None:
        """Drop what belongs to none of these files: their pictures outlive files deleted on a phone, and
        a crash leaves half-written ones."""
        try:
            there = os.listdir(self._folder)
        except OSError:
            return  # none were made yet
        wanted = {self._name(file_id) for file_id in file_ids}
        for name in there:
            if name not in wanted:
                try:
                    (self._folder / name).unlink()
                except OSError:
                    pass


__all__ = ["FORMAT", "PREVIEW_FOLDER", "Preview", "PreviewStore"]
