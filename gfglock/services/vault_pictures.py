# vault_pictures.py - small pictures of a vault's photos, videos, and songs, made in memory
#
# Every byte comes from the vault's encrypted files through UnlockedVault, and a picture leaves here as a
# data: address for QML, so nothing decrypted is written to the disk.

from __future__ import annotations

import base64
from dataclasses import dataclass

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QSize, Qt
from PySide6.QtGui import QImage, QImageReader

from gfglock.core.vault.vault import UnlockedVault
from gfglock.services.media_cover import cover_of
from gfglock.services.media_frame import MediaError, media_facts

WIDTH = 384
# Larger photos (camera raws, scans) aren't read into memory for a small picture.
MAX_PHOTO = 64 * 1024 * 1024


@dataclass(frozen=True)
class Picture:
    """A file's small picture as a data: address ("" for none), and its length in seconds (0 for none)."""

    source: str = ""
    seconds: float = 0.0


def picture_of(vault: UnlockedVault, path: str, kind: str) -> Picture:
    """A file's picture and length. Call it off the UI thread; errors of the vault itself are raised."""
    with vault.open_file(path) as blob:
        if kind == "image":
            return Picture(_address(_decoded(blob.read(0, blob.size)))) if blob.size <= MAX_PHOTO else Picture()
        cover = _decoded(cover_of(blob.read, blob.size))
        try:
            frame, seconds = media_facts(blob.read, blob.size, path.rpartition("/")[2], picture=kind == "video" and cover is None)
        except MediaError:
            frame, seconds = None, 0.0
        return Picture(_address(cover or frame), seconds)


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


def _address(image: QImage | None) -> str:
    if image is None:
        return ""
    if image.width() > WIDTH:
        image = image.scaledToWidth(WIDTH, Qt.TransformationMode.SmoothTransformation)
    clear = image.hasAlphaChannel()
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(buffer, "PNG" if clear else "JPEG", -1 if clear else 82):  # type: ignore[call-overload]
        return ""
    data = base64.b64encode(bytes(buffer.data().data())).decode("ascii")
    return f"data:image/{'png' if clear else 'jpeg'};base64,{data}"
