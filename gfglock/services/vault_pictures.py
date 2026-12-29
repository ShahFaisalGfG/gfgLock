# vault_pictures.py - small pictures of a vault's photos, videos, and songs, made in memory
#
# Every byte comes from the vault's encrypted files through UnlockedVault, and a picture leaves here as a
# data: address for QML, so nothing decrypted is written to the disk. Each is made once: the vault keeps it,
# encrypted, for the next time (core/vault/previews.py).

from __future__ import annotations

import base64
from dataclasses import dataclass

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QSize, Qt
from PySide6.QtGui import QImage, QImageReader

from gfglock.core.vault.index import Entry
from gfglock.core.vault.previews import Preview
from gfglock.core.vault.vault import UnlockedVault
from gfglock.services.media_cover import cover_of
from gfglock.services.media_frame import MediaError, media_facts
from gfglock.utils.logging import reason, write_log

WIDTH = 384
# Larger photos (camera raws, scans) aren't read into memory for a small picture.
MAX_PHOTO = 64 * 1024 * 1024


@dataclass(frozen=True)
class Picture:
    """A file's small picture as a data: address ("" for none), and its length in seconds (0 for none)."""

    source: str = ""
    seconds: float = 0.0


def picture_for(vault: UnlockedVault, entry: Entry, kind: str) -> Picture:
    """A file's picture and length: the one the vault keeps, or a new one, which it then keeps. Call it off
    the UI thread; errors of the vault itself are raised."""
    preview = vault.previews.load(entry.file_id, entry.version)
    if preview is None:
        preview = make_preview(vault, entry.path, kind)
        # A video without a picture is tried again next time: the system may have learned its format since.
        if preview.data or (kind == "audio" and preview.seconds):
            try:
                vault.previews.save(entry.file_id, entry.version, preview)
            except OSError as error:  # a full disk, or a vault that can only be read
                write_log(f"A vault file's picture couldn't be kept: {reason(error)}", "info")
    return Picture(_address(preview), preview.seconds)


def make_preview(vault: UnlockedVault, path: str, kind: str) -> Preview:
    """Make a file's picture from its content, and find its length."""
    with vault.open_file(path) as blob:
        if kind == "image":
            return _encoded(_decoded(blob.read(0, blob.size))) if blob.size <= MAX_PHOTO else Preview()
        cover = _decoded(cover_of(blob.read, blob.size))
        try:
            frame, seconds = media_facts(blob.read, blob.size, path.rpartition("/")[2], picture=kind == "video" and cover is None)
        except MediaError:
            frame, seconds = None, 0.0
        return _encoded(cover or frame, seconds)


def _decoded(data: bytes) -> QImage | None:
    """A picture's bytes decoded at about the size needed, the right way up; None when Qt can't."""
    if not data:
        return None
    buffer = QBuffer()
    buffer.setData(QByteArray(data))
    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(buffer)
    reader.setAutoTransform(True)
    reader.setDecideFormatFromContent(True)
    size = reader.size()
    if size.isValid() and max(size.width(), size.height()) > 2 * WIDTH:
        reader.setScaledSize(size.scaled(QSize(2 * WIDTH, 2 * WIDTH), Qt.AspectRatioMode.KeepAspectRatio))
    image = reader.read()
    return None if image.isNull() else image


def _encoded(image: QImage | None, seconds: float = 0.0) -> Preview:
    """The picture at its small size, as a JPEG, or as a PNG when parts of it are clear."""
    if image is None:
        return Preview(seconds=seconds)
    if image.width() > WIDTH:
        image = image.scaledToWidth(WIDTH, Qt.TransformationMode.SmoothTransformation)
    clear = image.hasAlphaChannel()
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(buffer, "PNG" if clear else "JPEG", -1 if clear else 82):  # type: ignore[call-overload]
        return Preview(seconds=seconds)
    return Preview("png" if clear else "jpeg", bytes(buffer.data().data()), seconds)


def _address(preview: Preview) -> str:
    return f"data:image/{preview.kind};base64,{base64.b64encode(preview.data).decode('ascii')}" if preview.data else ""
