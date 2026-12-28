# media_foundation.py - the Windows side of media_frame.py: Media Foundation, a part of Windows
#
# Media Foundation asks for its bytes through an IStream, a COM object
# made here with ctypes: a table of functions that call back into Python.
#
# Which frame is shown is decided in video_frame.py, not by whatever makes File Explorer's previews on a PC.

from __future__ import annotations

import ctypes
import struct
import sys
from ctypes import POINTER, Structure, byref, c_int64, c_long, c_uint32, c_uint64, c_ulong, c_void_p, c_wchar_p
from uuid import UUID

from PySide6.QtGui import QImage, QTransform

from gfglock.services.media_error import MAX_PICTURE, MediaError, Read
from gfglock.services.video_frame import SHORT_S, best_frame

assert sys.platform == "win32"  # tells pyright whose code this is

_S_OK, _S_FALSE = 0, 1
_E_NOINTERFACE, _E_NOTIMPL, _E_FAIL = -2147467262, -2147467263, -2147467259
_MF_VERSION = 0x00020070
_COINIT_MULTITHREADED = 0
_TICKS = 10_000_000  # Media Foundation counts time in 100 ns
# How many frames are decoded to get from a key frame to the time asked for.
_MAX_STEPS = 1500

_ALL_STREAMS, _FIRST_VIDEO, _MEDIA_SOURCE = 0xFFFFFFFE, 0xFFFFFFFC, 0xFFFFFFFF
_END_OF_STREAM = 2
_VT_I8 = 20


class _Guid(Structure):
    _fields_ = [("raw", ctypes.c_ubyte * 16)]


def _guid(text: str) -> _Guid:
    return _Guid((ctypes.c_ubyte * 16)(*UUID(text).bytes_le))


_IID_UNKNOWN = "00000000-0000-0000-c000-000000000046"
_IID_SEQUENTIAL = "0c733a30-2a1c-11ce-ade5-00aa0044773d"
_IID_STREAM = "0000000c-0000-0000-c000-000000000046"
_IID_ATTRIBUTES = _guid("2cd2d921-c447-44a7-a13c-4adabfc247e3")
_OUR_IIDS = {UUID(text).bytes_le for text in (_IID_UNKNOWN, _IID_SEQUENTIAL, _IID_STREAM)}

_NAME = _guid("fc358288-3cb6-460c-a424-b6681260375a")  # MF_BYTESTREAM_ORIGIN_NAME
_DURATION = _guid("6c990d33-bb8e-477a-8598-0d5d96fcd88a")
_MAKE_RGB = _guid("fb394f3d-ccf1-42ee-bbb3-f9b845d5681d")  # MF_SOURCE_READER_ENABLE_VIDEO_PROCESSING
_MAJOR_TYPE, _VIDEO = _guid("48eba18e-f8c9-4687-bf11-0a74c9f96a8f"), _guid("73646976-0000-0010-8000-00aa00389b71")
_SUBTYPE, _RGB32 = _guid("f7e34c9a-42e8-4714-b74b-cb29d72c35e5"), _guid("00000016-0000-0010-8000-00aa00389b71")
_FRAME_SIZE = _guid("1652c33d-d6b2-4012-b834-72030849a37d")
_SHOWN_PART = _guid("d7388766-18fe-48c6-a177-ee894867c8c4")  # MF_MT_MINIMUM_DISPLAY_APERTURE
_ROTATION = _guid("c380465d-2271-428c-9b83-ecea3b4a85c1")


class _PropVariant(Structure):
    """A PROPVARIANT holding a 64-bit number."""

    _fields_ = [("vt", ctypes.c_ushort), ("reserved", ctypes.c_ushort * 3), ("value", c_int64), ("rest", c_void_p)]


class _StatStg(Structure):
    _fields_ = [("name", c_void_p), ("type", c_uint32), ("size", c_uint64), ("times", c_uint64 * 3),
                ("mode", c_uint32), ("locks", c_uint32), ("clsid", _Guid), ("state", c_uint32), ("reserved", c_uint32)]


# ── Calling a COM object ──────────────────────────────────────────────

class _Com:
    """A COM object: call(slot, types, *values) runs one of its methods, and leaving it releases it."""

    def __init__(self) -> None:
        self.pointer = c_void_p()

    def __enter__(self) -> _Com:
        return self

    def __exit__(self, *_error: object) -> None:
        if self.pointer:
            self.call(2, ())
            self.pointer = c_void_p()

    def call(self, slot: int, types: tuple, *values: object) -> int:
        table = ctypes.cast(self.pointer, POINTER(POINTER(c_void_p)))[0]
        return ctypes.WINFUNCTYPE(c_long, c_void_p, *types)(table[slot] or 0)(self.pointer, *values)

    def need(self, slot: int, types: tuple, *values: object) -> None:
        _check(self.call(slot, types, *values))


def _check(result: int) -> None:
    if result < 0:
        raise MediaError(f"Media Foundation answered {result & 0xFFFFFFFF:#010x}")


# ── The IStream Media Foundation reads ────────────────────────────────

_METHODS = [
    ctypes.WINFUNCTYPE(c_long, c_void_p, c_void_p, POINTER(c_void_p)),  # QueryInterface
    ctypes.WINFUNCTYPE(c_ulong, c_void_p),  # AddRef
    ctypes.WINFUNCTYPE(c_ulong, c_void_p),  # Release
    ctypes.WINFUNCTYPE(c_long, c_void_p, c_void_p, c_ulong, POINTER(c_ulong)),  # Read
    ctypes.WINFUNCTYPE(c_long, c_void_p, c_void_p, c_ulong, c_void_p),  # Write
    ctypes.WINFUNCTYPE(c_long, c_void_p, c_int64, c_ulong, POINTER(c_uint64)),  # Seek
    ctypes.WINFUNCTYPE(c_long, c_void_p, c_uint64),  # SetSize
    ctypes.WINFUNCTYPE(c_long, c_void_p, c_void_p, c_uint64, c_void_p, c_void_p),  # CopyTo
    ctypes.WINFUNCTYPE(c_long, c_void_p, c_ulong),  # Commit
    ctypes.WINFUNCTYPE(c_long, c_void_p),  # Revert
    ctypes.WINFUNCTYPE(c_long, c_void_p, c_uint64, c_uint64, c_ulong),  # LockRegion
    ctypes.WINFUNCTYPE(c_long, c_void_p, c_uint64, c_uint64, c_ulong),  # UnlockRegion
    ctypes.WINFUNCTYPE(c_long, c_void_p, POINTER(_StatStg), c_ulong),  # Stat
    ctypes.WINFUNCTYPE(c_long, c_void_p, c_void_p),  # Clone
]


class _Stream:
    """A read-only IStream over a read function. It stays in `_alive` until Windows has let go of it."""

    _alive: set[_Stream] = set()

    def __init__(self, read: Read, size: int) -> None:
        self._read, self._size, self._position, self._references = read, size, 0, 1
        bodies = [self._query, self._add, self._release, self._read_bytes, self._refuse, self._seek, self._refuse,
                  self._refuse, self._refuse, self._refuse, self._refuse, self._refuse, self._stat, self._refuse]
        self._functions = [kind(body) for kind, body in zip(_METHODS, bodies)]
        self._table = (c_void_p * len(bodies))(*(ctypes.cast(function, c_void_p).value for function in self._functions))
        self._object = c_void_p(ctypes.addressof(self._table))
        self.pointer = c_void_p(ctypes.addressof(self._object))
        self._alive.add(self)

    def close(self) -> None:
        """This side is done with the stream; the read function is never called again."""
        self._read = lambda _offset, _length: b""
        self._release(None)

    def _query(self, _this: object, wanted: int, found: ctypes._Pointer) -> int:
        if ctypes.string_at(wanted, 16) not in _OUR_IIDS:
            found[0] = None
            return _E_NOINTERFACE
        self._references += 1
        found[0] = self.pointer.value
        return _S_OK

    def _add(self, _this: object) -> int:
        self._references += 1
        return self._references

    def _release(self, _this: object) -> int:
        self._references -= 1
        if self._references <= 0:
            self._alive.discard(self)
        return max(self._references, 0)

    def _read_bytes(self, _this: object, target: int, length: int, done: ctypes._Pointer) -> int:
        try:
            data = self._read(self._position, max(0, min(length, self._size - self._position)))
        except Exception:  # noqa: BLE001 - an exception can't cross into Windows
            return _E_FAIL
        ctypes.memmove(target, data, len(data))
        self._position += len(data)
        if done:
            done[0] = len(data)
        return _S_OK if len(data) == length else _S_FALSE

    def _seek(self, _this: object, offset: int, origin: int, now: ctypes._Pointer) -> int:
        base = {0: 0, 1: self._position, 2: self._size}.get(origin, -1)
        if base < 0 or base + offset < 0:
            return _E_FAIL
        self._position = base + offset
        if now:
            now[0] = self._position
        return _S_OK

    def _stat(self, _this: object, stat: ctypes._Pointer, _flag: int) -> int:
        ctypes.memset(stat, 0, ctypes.sizeof(_StatStg))
        stat.contents.type = 2  # STGTY_STREAM
        stat.contents.size = self._size
        return _S_OK

    @staticmethod
    def _refuse(*_values: object) -> int:
        return _E_NOTIMPL


# ── Reading media ─────────────────────────────────────────────────────

def media_facts(read: Read, size: int, name: str, picture: bool) -> tuple[QImage | None, float]:
    """A video's picture (when `picture`; None for none), and the media's length in seconds (0 when unknown).
    Call it off the UI thread. MediaError when Windows can't read it."""
    ole32 = ctypes.WinDLL("ole32")
    started_com = ole32.CoInitializeEx(None, _COINIT_MULTITHREADED) >= 0
    try:
        stream = _Stream(read, size)
        try:
            return _facts(stream, name, picture)
        finally:
            stream.close()
    finally:
        if started_com:
            ole32.CoUninitialize()


def _facts(stream: _Stream, name: str, picture: bool) -> tuple[QImage | None, float]:
    plat, readwrite = ctypes.WinDLL("mfplat"), ctypes.WinDLL("mfreadwrite")
    _check(plat.MFStartup(_MF_VERSION, 1))
    try:
        with _Com() as bytes_in, _Com() as wishes, _Com() as reader:
            _check(plat.MFCreateMFByteStreamOnStream(stream.pointer, byref(bytes_in.pointer)))
            with _Com() as described:  # the file's name says which reader to try first
                if bytes_in.call(0, (c_void_p, c_void_p), byref(_IID_ATTRIBUTES), byref(described.pointer)) >= 0:
                    described.call(25, (c_void_p, c_wchar_p), byref(_NAME), name)
            _check(plat.MFCreateAttributes(byref(wishes.pointer), 1))
            wishes.need(21, (c_void_p, c_uint32), byref(_MAKE_RGB), 1)
            _check(readwrite.MFCreateSourceReaderFromByteStream(bytes_in.pointer, wishes.pointer, byref(reader.pointer)))
            seconds = _length(reader)
            try:
                return _picture(plat, reader, seconds) if picture else None, seconds
            except MediaError:  # Windows has no decoder for it
                return None, seconds
    finally:
        plat.MFShutdown()


def _length(reader: _Com) -> float:
    value = _PropVariant()
    if reader.call(12, (c_uint32, c_void_p, c_void_p), _MEDIA_SOURCE, byref(_DURATION), byref(value)) < 0:
        return 0.0
    return max(0, value.value) / _TICKS


# ── A video's frames ──────────────────────────────────────────────────

def _picture(plat: ctypes.WinDLL, reader: _Com, seconds: float) -> QImage | None:
    """The frame that shows the video best, the right way up."""
    reader.need(4, (c_uint32, c_long), _ALL_STREAMS, 0)
    reader.need(4, (c_uint32, c_long), _FIRST_VIDEO, 1)
    turned = c_uint32()
    with _Com() as own, _Com() as wanted:
        if reader.call(5, (c_uint32, c_uint32, c_void_p), _FIRST_VIDEO, 0, byref(own.pointer)) >= 0:
            own.call(7, (c_void_p, c_void_p), byref(_ROTATION), byref(turned))
        _check(plat.MFCreateMediaType(byref(wanted.pointer)))
        wanted.need(24, (c_void_p, c_void_p), byref(_MAJOR_TYPE), byref(_VIDEO))
        wanted.need(24, (c_void_p, c_void_p), byref(_SUBTYPE), byref(_RGB32))
        reader.need(7, (c_uint32, c_void_p, c_void_p), _FIRST_VIDEO, None, wanted.pointer)

    def frame_at(at: float) -> QImage | None:
        # In a long video the key frame before the time asked for is near enough, and much faster to get.
        return _frame(reader, at, exact=seconds < SHORT_S)
    frame = best_frame(seconds, frame_at, lambda image: image)
    if frame is None or not turned.value:
        return frame
    return frame.transformed(QTransform().rotate(turned.value))


def _frame(reader: _Com, at: float, exact: bool) -> QImage | None:
    """The key frame at or before a time, or the frame at that very time; None when nothing is decoded."""
    place = _PropVariant(vt=_VT_I8, value=int(at * _TICKS))
    if reader.call(8, (c_void_p, c_void_p), byref(_Guid()), byref(place)) < 0 and at:
        return None
    for _step in range(_MAX_STEPS):
        flags, time = c_uint32(), c_int64()
        with _Com() as sample:
            if reader.call(9, (c_uint32, c_uint32, c_void_p, c_void_p, c_void_p, c_void_p), _FIRST_VIDEO, 0, None,
                           byref(flags), byref(time), byref(sample.pointer)) < 0 or flags.value & _END_OF_STREAM:
                return None
            if sample.pointer and (not exact or time.value >= place.value):
                return _image_of(reader, sample)
    return None


def _image_of(reader: _Com, sample: _Com) -> QImage | None:
    """A decoded frame as an image of its own, without the rows and columns a decoder adds."""
    size, part = c_uint64(), ctypes.create_string_buffer(16)
    with _Com() as kind:  # asked for each frame: a stream may change its size
        reader.need(6, (c_uint32, c_void_p), _FIRST_VIDEO, byref(kind.pointer))
        kind.need(8, (c_void_p, c_void_p), byref(_FRAME_SIZE), byref(size))
        cut = kind.call(15, (c_void_p, c_void_p, c_uint32, c_void_p), byref(_SHOWN_PART), part, 16, None) >= 0
    width, height = size.value >> 32, size.value & 0xFFFFFFFF
    if not width or not height or width * height * 4 > MAX_PICTURE:
        return None
    with _Com() as buffer:
        sample.need(41, (c_void_p,), byref(buffer.pointer))
        data, length = c_void_p(), c_uint32()
        buffer.need(3, (c_void_p, c_void_p, c_void_p), byref(data), None, byref(length))
        try:
            if length.value < width * height * 4:
                return None
            pixels = ctypes.string_at(data, length.value)
        finally:
            buffer.call(4, ())
    image = QImage(pixels, width, height, length.value // height, QImage.Format.Format_RGB32)
    # An MFVideoArea: the left and top corner, each with a fraction, then the width and height.
    _x_part, x, _y_part, y, shown_width, shown_height = struct.unpack("<HhHhii", part.raw)
    if cut and x >= 0 and y >= 0 and 0 < shown_width <= width - x and 0 < shown_height <= height - y:
        return image.copy(x, y, shown_width, shown_height)
    return image.copy()  # its own pixels, not the ones above
