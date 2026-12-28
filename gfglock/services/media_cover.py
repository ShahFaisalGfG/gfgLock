# media_cover.py - the cover picture inside a song or video file (MP3's ID3v2, MP4's covr, FLAC's PICTURE,
# Matroska's attachments)
#
# Only the tags are read, through a read function, so a vault's file is never decrypted to the disk. Sizes in
# a file aren't trusted: every length is held to the file's own size and to MAX_COVER.

from __future__ import annotations

from collections.abc import Callable, Iterator

Read = Callable[[int, int], bytes]

MAX_COVER = 16 * 1024 * 1024
_MAX_STEPS = 4096  # tags, boxes, or blocks looked at before giving up


def cover_of(read: Read, size: int) -> bytes:
    """The cover's own JPEG or PNG bytes, or b"" when the file has none."""
    head = read(0, 12)
    if head[:3] == b"ID3":
        return _id3(read, size)
    if head[:4] == b"fLaC":
        return _flac(read, size)
    if head[4:8] == b"ftyp":
        return _mp4(read, size)
    if head[:4] == b"\x1a\x45\xdf\xa3":
        return _matroska(read, size)
    return b""


def _number(data: bytes) -> int:
    return int.from_bytes(data, "big")


def _syncsafe(data: bytes) -> int:
    """ID3's sizes keep each byte's top bit clear."""
    value = 0
    for byte in data:
        value = value << 7 | (byte & 0x7F)
    return value


def _id3(read: Read, size: int) -> bytes:
    head = read(0, 10)
    if len(head) < 10 or head[3] not in (2, 3, 4):
        return b""
    version, flags = head[3], head[5]
    end = min(10 + _syncsafe(head[6:10]), size)
    whole_tag_unsynced = bool(flags & 0x80)
    at = 10
    if flags & 0x40 and version != 2:  # an extended header; version 4 counts its own four size bytes
        length = read(10, 4)
        at += _syncsafe(length) if version == 4 else 4 + _number(length)
    header, name = (6, b"PIC") if version == 2 else (10, b"APIC")
    for _step in range(_MAX_STEPS):
        frame = read(at, header) if at + header <= end else b""
        if len(frame) < header or not frame[0]:
            break
        length = _number(frame[3:6]) if version == 2 else _syncsafe(frame[4:8]) if version == 4 else _number(frame[4:8])
        if length <= 0 or at + header + length > end:
            break
        if frame[:len(name)] == name and length <= MAX_COVER:
            body = read(at + header, length)
            own = frame[9] if version == 4 else 0
            if own & 0x01:  # its length once more
                body = body[4:]
            if whole_tag_unsynced or own & 0x02:
                body = body.replace(b"\xff\x00", b"\xff")
            return _id3_picture(body, version)
        at += header + length
    return b""


def _id3_picture(body: bytes, version: int) -> bytes:
    """An APIC frame: the text encoding, the picture's type, its place, a description, the picture."""
    wide = body[:1] in (b"\x01", b"\x02")
    at = 4 if version == 2 else body.find(b"\0", 1) + 1
    if at <= 0:
        return b""
    at += 1
    if not wide:
        end = body.find(b"\0", at)
        return body[end + 1:] if end >= 0 else b""
    while at + 1 < len(body) and body[at:at + 2] != b"\0\0":
        at += 2
    return body[at + 2:]


def _flac(read: Read, size: int) -> bytes:
    at = 4
    for _step in range(_MAX_STEPS):
        head = read(at, 4)
        if len(head) < 4:
            break
        length = _number(head[1:])
        if head[0] & 0x7F == 6 and length <= min(MAX_COVER, size):
            body = read(at + 4, length)
            place = 4
            for _text in range(2):  # the picture's type of file, and its description
                place += 4 + _number(body[place:place + 4])
            place += 16  # width, height, depth, colors
            return body[place + 4:place + 4 + _number(body[place:place + 4])]
        if head[0] & 0x80:
            break
        at += 4 + length
    return b""


def _mp4(read: Read, size: int) -> bytes:
    """The covr box: moov > udta > meta > ilst > covr > data."""
    start, end = 0, size
    for name in (b"moov", b"udta", b"meta", b"ilst", b"covr", b"data"):
        found = _box(read, start, end, name)
        if found is None:
            return b""
        start, end = found
        if name == b"meta":
            start += 4  # a version and flags come before its boxes
    start += 8  # the data's type and language
    return read(start, end - start) if 0 < end - start <= MAX_COVER else b""


def _box(read: Read, start: int, end: int, name: bytes) -> tuple[int, int] | None:
    """Where the contents of the first box called `name` begin and end."""
    for _step in range(_MAX_STEPS):
        head = read(start, 16) if start + 8 <= end else b""
        if len(head) < 8:
            return None
        length, header = _number(head[:4]), 8
        if length == 1:
            length, header = _number(head[8:16]), 16
        elif length == 0:
            length = end - start
        if length < header or start + length > end:
            return None
        if head[4:8] == name:
            return start + header, start + length
        start += length
    return None

# ── Matroska (.mkv, .webm) ────────────────────────────────────────────

_SEGMENT, _SEEK_HEAD, _SEEK, _SEEK_ID, _SEEK_POSITION = 0x18538067, 0x114D9B74, 0x4DBB, 0x53AB, 0x53AC
_CLUSTER, _ATTACHMENTS, _ATTACHED, _TYPE, _DATA = 0x1F43B675, 0x1941A469, 0x61A7, 0x4660, 0x465C


def _matroska(read: Read, size: int) -> bytes:
    """The first picture attached to the video. Its attachments come before the video itself, or where the
    file's own table of contents says."""
    segment = next((part for part in _elements(read, 0, size) if part[0] == _SEGMENT), None)
    if segment is None:
        return b""
    _segment, start, end = segment
    for kind, at, stop in _elements(read, start, end):
        if kind == _ATTACHMENTS:
            return _attached_picture(read, at, stop)
        if kind == _SEEK_HEAD:
            place = _place_of_attachments(read, at, stop)
            if place:
                found = next(_elements(read, start + place, end), None)
                if found is not None and found[0] == _ATTACHMENTS:
                    return _attached_picture(read, found[1], found[2])
        if kind == _CLUSTER:
            break
    return b""


def _place_of_attachments(read: Read, start: int, end: int) -> int:
    for kind, at, stop in _elements(read, start, end):
        parts = {part: _number(read(first, min(last - first, 8))) for part, first, last in _elements(read, at, stop)} \
            if kind == _SEEK else {}
        if parts.get(_SEEK_ID) == _ATTACHMENTS:
            return parts.get(_SEEK_POSITION, 0)
    return 0


def _attached_picture(read: Read, start: int, end: int) -> bytes:
    for kind, at, stop in _elements(read, start, end):
        parts = {part: (first, last - first) for part, first, last in _elements(read, at, stop)} if kind == _ATTACHED else {}
        if _TYPE in parts and _DATA in parts and parts[_DATA][1] <= MAX_COVER \
                and read(parts[_TYPE][0], min(parts[_TYPE][1], 64)).startswith(b"image/"):
            return read(*parts[_DATA])
    return b""


def _elements(read: Read, start: int, end: int) -> Iterator[tuple[int, int, int]]:
    """Each element from `start`: its id, and where its contents begin and end."""
    for _step in range(_MAX_STEPS):
        head = read(start, 12) if start < end else b""
        id_length = 9 - head[0].bit_length() if head and head[0] else 9
        size_byte = head[id_length] if id_length <= 4 and len(head) > id_length else 0
        size_length = 9 - size_byte.bit_length() if size_byte else 9
        body = start + id_length + size_length
        if size_length > 8 or len(head) < id_length + size_length:
            return
        unknown = (1 << 7 * size_length) - 1  # a stream written without knowing its length
        length = _number(head[id_length:id_length + size_length]) & unknown
        stop = end if length == unknown else body + length
        if stop > end:
            return
        yield _number(head[:id_length]), body, stop
        start = stop
