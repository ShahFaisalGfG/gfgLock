"""Small pictures of a vault's photos, songs, and videos, made in memory from hostile or damaged files too."""

import base64
import struct
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QColor, QImage

from gfglock.core.format_v2 import KdfParams
from gfglock.core.vault.vault import Vault
from gfglock.services import vault_pictures
from gfglock.services.media_cover import cover_of
from gfglock.services.media_frame import MediaError, media_facts
from gfglock.services.vault_pictures import WIDTH, Picture, picture_for

FAST = KdfParams(memory_kib=64, iterations=1, lanes=1)


def _picture(width: int = 8, height: int = 6, kind: str = "PNG") -> bytes:
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor("#336699"))
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, kind)
    return bytes(buffer.data().data())


COVER = _picture()


def _shown(vault, path: str, kind: str) -> Picture:
    return picture_for(vault, vault.index.get(path), kind)


def _cover(data: bytes) -> bytes:
    return cover_of(lambda offset, length: data[offset:offset + length], len(data))


def _safe(number: int) -> bytes:
    return bytes(number >> shift & 0x7F for shift in (21, 14, 7, 0))


def _box(name: bytes, body: bytes) -> bytes:
    return struct.pack(">I", 8 + len(body)) + name + body


def _mp3(version: int, picture: bytes = COVER) -> bytes:
    if version == 2:
        body = b"\0PNG\x03cover\0" + picture
        frames = b"TT2" + len(b"\0hi").to_bytes(3, "big") + b"\0hi" + b"PIC" + len(body).to_bytes(3, "big") + body
    else:
        body = b"\x01image/png\0\x03\xff\xfeh\0i\0\0\0" + picture
        size = _safe if version == 4 else lambda number: struct.pack(">I", number)
        frames = b"TIT2" + size(3) + b"\0\0" + b"\0hi" + b"APIC" + size(len(body)) + b"\0\0" + body
    return b"ID3" + bytes([version, 0, 0]) + _safe(len(frames)) + frames + b"\xff\xfb" + bytes(64)


def _flac() -> bytes:
    body = struct.pack(">II", 3, 9) + b"image/png" + struct.pack(">I", 0) + bytes(16) + struct.pack(">I", len(COVER)) + COVER
    return b"fLaC" + b"\0" + (34).to_bytes(3, "big") + bytes(34) + b"\x86" + len(body).to_bytes(3, "big") + body


def _m4a() -> bytes:
    data = _box(b"data", struct.pack(">II", 14, 0) + COVER)
    items = _box(b"ilst", _box(b"trkn", bytes(4)) + _box(b"covr", data))
    return _box(b"ftyp", b"M4A " + bytes(4)) + _box(b"moov", _box(b"mvhd", bytes(8))
                                                   + _box(b"udta", _box(b"meta", bytes(4) + _box(b"hdlr", bytes(8)) + items)))


def _element(kind: int, body: bytes) -> bytes:
    return kind.to_bytes((kind.bit_length() + 7) // 8, "big") + (1 << 56 | len(body)).to_bytes(8, "big") + body


def _mkv(attachments_last: bool = False) -> bytes:
    def attached(name: bytes, kind: bytes, data: bytes) -> bytes:
        return _element(0x61A7, _element(0x466E, name) + _element(0x4660, kind) + _element(0x465C, data))

    files = _element(0x1941A469, attached(b"a.ttf", b"font/ttf", b"font") + attached(b"cover.png", b"image/png", COVER))
    cluster = _element(0x1F43B675, bytes(40))
    if not attachments_last:
        return _element(0x1A45DFA3, b"\x42\x86\x81\x01") + _element(0x18538067, files + cluster)

    def contents(place: int) -> bytes:
        return _element(0x114D9B74, _element(0x4DBB, _element(0x53AB, bytes.fromhex("1941a469"))
                                             + _element(0x53AC, place.to_bytes(4, "big"))))

    return _element(0x1A45DFA3, b"") + _element(0x18538067, contents(len(contents(0)) + len(cluster)) + cluster + files)


@pytest.mark.parametrize("song", [_mp3(2), _mp3(3), _mp3(4), _flac(), _m4a(), _mkv(), _mkv(True)],
                         ids=["id3v2.2", "id3v2.3", "id3v2.4", "flac", "m4a", "mkv", "mkv, attached last"])
def test_a_files_own_cover_is_found(song) -> None:
    assert _cover(song) == COVER
    for cut in range(0, len(song), 7):  # cut short anywhere, it answers something and never fails
        _cover(song[:cut])


def test_sizes_that_lie_find_no_cover() -> None:
    assert _cover(b"ID3\x03\0\0" + _safe(1 << 20) + b"APIC\xff\xff\xff\xff\0\0" + bytes(50)) == b""
    assert _cover(_box(b"ftyp", b"M4A ") + struct.pack(">I", 2 ** 31) + b"moov" + bytes(20)) == b""
    assert _cover(_box(b"ftyp", b"M4A ") + struct.pack(">I", 0) + b"free" + bytes(20)) == b""
    assert _cover(_mkv()[:60]) == b"" and _cover(b"\x1a\x45\xdf\xa3" + bytes(40)) == b""
    assert _cover(b"") == b"" and _cover(b"ID3") == b"" and _cover(b"fLaC") == b""


@pytest.mark.parametrize("data", [b"", b"not a video", _box(b"ftyp", b"isom") + bytes(4000)])
def test_a_file_that_isnt_media_is_an_error_and_not_a_crash(qapp, data) -> None:
    with pytest.raises(MediaError):
        media_facts(lambda offset, length: data[offset:offset + length], len(data), "a.mp4", True)


def test_the_length_of_a_sound_is_read_through_the_function(qapp) -> None:
    samples = bytes(8000 * 2 * 3)  # three seconds of silence, 16 bits at 8 kHz
    head = b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, 8000, 16000, 2, 16) + b"data" + struct.pack("<I", len(samples))
    data = b"RIFF" + struct.pack("<I", len(head) + len(samples)) + head + samples
    frame, seconds = media_facts(lambda offset, length: data[offset:offset + length], len(data), "a.wav", True)
    assert frame is None and round(seconds, 1) == 3.0


def test_a_picture_comes_out_of_the_vault_small_and_in_memory(tmp_path: Path, monkeypatch) -> None:
    vault, _key = Vault.create(tmp_path / "V", "V", "pw", FAST)
    for name, data in (("wide.jpg", _picture(2000, 1000, "JPEG")), ("bad.jpg", b"no picture"), ("song.mp3", _mp3(3))):
        (tmp_path / name).write_bytes(data)
        vault.add_file(tmp_path / name, name)
    before = set(tmp_path.rglob("*"))
    monkeypatch.setattr(vault_pictures, "media_facts", lambda *_args, **_kind: (None, 61.0))
    wide = _shown(vault, "wide.jpg", "image")
    head, data = wide.source.split(",")
    assert head == "data:image/jpeg;base64" and QImage.fromData(base64.b64decode(data)).width() == WIDTH
    assert _shown(vault, "bad.jpg", "image").source == ""
    song = _shown(vault, "song.mp3", "audio")
    assert song.source.startswith("data:image/") and song.seconds == 61.0
    kept = [path for path in set(tmp_path.rglob("*")) - before if path.is_file()]
    assert len(kept) == 2 and all(path.parent == tmp_path / "V" / "previews" for path in kept)
    assert not any(b"JFIF" in path.read_bytes() or b"PNG" in path.read_bytes()[:64] for path in kept)  # encrypted
    clip = tmp_path / "clip.mkv"
    clip.write_bytes(_mkv())
    vault.add_file(clip, "clip.mkv")
    asked = []
    monkeypatch.setattr(vault_pictures, "media_facts", lambda *_args, picture: asked.append(picture) or (None, 5.0))
    assert _shown(vault, "clip.mkv", "video").source.startswith("data:image/") and asked == [False]  # its cover does
    vault.close()


@pytest.mark.skipif(sys.platform == "win32", reason="Windows reads media with a part of its own")
def test_a_pc_without_a_sound_library_only_goes_without_pictures_of_videos(monkeypatch) -> None:
    """Qt Multimedia can't be loaded there; the window has to open all the same."""
    from gfglock import services
    monkeypatch.setitem(sys.modules, "gfglock.services.media_qt", None)
    monkeypatch.delattr(services, "media_qt", raising=False)
    with pytest.raises(MediaError, match="Qt Multimedia"):
        media_facts(lambda _offset, _length: b"", 0, "film.mp4", True)


def test_a_picture_is_made_once_and_kept_with_the_vault(tmp_path: Path, monkeypatch) -> None:
    vault, _key = Vault.create(tmp_path / "V", "V", "pw", FAST)
    (tmp_path / "x").write_bytes(_picture())
    vault.add_file(tmp_path / "x", "photo.png")
    made = _shown(vault, "photo.png", "image")
    assert made.source
    monkeypatch.setattr(vault_pictures, "make_preview", None)  # nothing is made from now on
    assert _shown(vault, "photo.png", "image") == made
    vault.rename("photo.png", "holiday.png")
    vault.close()
    again = Vault.open(tmp_path / "V").unlock("pw")
    assert _shown(again, "holiday.png", "image") == made
    again.close()


def test_a_video_without_a_picture_is_tried_again_and_a_song_without_a_cover_is_not(tmp_path: Path, monkeypatch) -> None:
    vault, _key = Vault.create(tmp_path / "V", "V", "pw", FAST)
    (tmp_path / "x").write_bytes(b"data")
    asked: list[str] = []
    monkeypatch.setattr(vault_pictures, "media_facts", lambda _read, _size, name, picture: (asked.append(name), (None, 5.0))[1])
    for name, kind in (("clip.mp4", "video"), ("song.mp3", "audio")):
        vault.add_file(tmp_path / "x", name)
        assert _shown(vault, name, kind) == _shown(vault, name, kind) == Picture("", 5.0)
    assert asked == ["clip.mp4", "clip.mp4", "song.mp3"]
    vault.close()


def test_a_vault_that_takes_no_picture_still_shows_it(tmp_path: Path) -> None:
    vault, _key = Vault.create(tmp_path / "V", "V", "pw", FAST)
    (tmp_path / "x").write_bytes(_picture())
    vault.add_file(tmp_path / "x", "photo.png")
    (tmp_path / "V" / "previews").write_bytes(b"in the way")
    assert _shown(vault, "photo.png", "image").source
    vault.close()
