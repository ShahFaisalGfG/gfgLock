# media_qt.py - the Linux side of media_frame.py: Qt Multimedia, which brings FFmpeg along
#
# Qt's player reads the media through a device made here, so nothing decrypted is written to the disk. It
# has no sound and no window; it is asked for a place in the video and hands back the frame there.

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QEventLoop, QIODevice, QObject, QTimer, QUrl
from PySide6.QtGui import QImage, QTransform
from PySide6.QtMultimedia import QMediaPlayer, QVideoFrame, QVideoSink

from gfglock.services.media_error import MAX_PICTURE, MediaError, Read
from gfglock.services.video_frame import best_frame

_OPEN_MS = 15_000
_FRAME_MS = 8_000
_BAD = (QMediaPlayer.MediaStatus.InvalidMedia, QMediaPlayer.MediaStatus.NoMedia)
_READY = (QMediaPlayer.MediaStatus.LoadedMedia, QMediaPlayer.MediaStatus.BufferedMedia, QMediaPlayer.MediaStatus.EndOfMedia)


class _Device(QIODevice):
    """The media's bytes, asked for from the player's own threads."""

    def __init__(self, read: Read, size: int) -> None:
        super().__init__()
        self._read = read
        self._size = size
        self.failure: Exception | None = None
        self.open(QIODevice.OpenModeFlag.ReadOnly | QIODevice.OpenModeFlag.Unbuffered)

    def size(self) -> int:
        return self._size

    def bytesAvailable(self) -> int:
        return max(0, self._size - self.pos())

    def readData(self, length: int) -> bytes:  # type: ignore[override]
        try:
            return self._read(self.pos(), min(length, max(0, self._size - self.pos())))
        except Exception as error:  # nothing may be raised into the player; media_facts raises it  # noqa: BLE001
            self.failure = error
            return b""

    def writeData(self, _data: object, _length: int) -> int:  # type: ignore[override]
        return -1


class _Player(QObject):
    """One media file, opened and stepped through on the calling thread."""

    def __init__(self, device: _Device, name: str) -> None:
        super().__init__()
        self.player = QMediaPlayer(self)
        self.sink = QVideoSink(self)
        self.player.setVideoSink(self.sink)
        self.player.setSourceDevice(device, QUrl(bytes(QUrl.toPercentEncoding(name).data()).decode("ascii")))

    def wait(self, signal: object, done: Callable[[], bool], limit_ms: int) -> bool:
        """Let the player work until `done`, asked again at each `signal`; False when the time is over."""
        loop = QEventLoop()
        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(loop.quit)

        def look(*_values: object) -> None:
            if done():
                loop.quit()
        signal.connect(look)  # type: ignore[attr-defined]
        try:
            if not done():
                timer.start(limit_ms)
                loop.exec()
            return done()
        finally:
            signal.disconnect(look)  # type: ignore[attr-defined]

    def load(self) -> None:
        def settled() -> bool:
            return self.player.mediaStatus() in (*_BAD, *_READY) or self.player.error() != QMediaPlayer.Error.NoError
        if not self.wait(self.player.mediaStatusChanged, settled, _OPEN_MS) or self.player.mediaStatus() not in _READY:
            raise MediaError(self.player.errorString() or "the media can't be read")

    def frame_at(self, at: float) -> QImage | None:
        """The frame shown at a time in seconds; None when nothing is decoded."""
        found: list[QVideoFrame] = []

        def keep(frame: QVideoFrame) -> None:
            if frame.isValid():
                found[:] = [frame]
        self.sink.videoFrameChanged.connect(keep)
        try:
            self.player.setPosition(int(at * 1000))
            self.player.pause()  # a paused player shows the frame of its place
            self.wait(self.sink.videoFrameChanged, lambda: bool(found), _FRAME_MS)
        finally:
            self.sink.videoFrameChanged.disconnect(keep)
        return _image_of(found[0]) if found else None


def media_facts(read: Read, size: int, name: str, picture: bool) -> tuple[QImage | None, float]:
    """A video's picture (when `picture`; None for none), and the media's length in seconds (0 when unknown).
    Call it off the UI thread. MediaError when it can't be read."""
    device = _Device(read, size)
    media = None
    try:
        media = _Player(device, name)
        media.load()
        seconds = max(0, media.player.duration()) / 1000
        shown = picture and media.player.hasVideo()
        return best_frame(seconds, media.frame_at, lambda image: image) if shown else None, seconds
    except MediaError:
        if device.failure is not None:
            raise device.failure from None
        raise
    finally:
        if media is not None:
            media.player.stop()
            media.player.setSourceDevice(None)  # pyright: ignore[reportArgumentType]  # it lets go of the device before the device goes
            media.player.setVideoSink(None)  # pyright: ignore[reportArgumentType]
        device.close()


def _image_of(frame: QVideoFrame) -> QImage | None:
    """A decoded frame as an image of its own, the right way up."""
    if frame.width() * frame.height() * 4 > MAX_PICTURE:
        return None
    image = frame.toImage()
    if image.isNull():
        return None
    turned = frame.rotation().value
    return image.transformed(QTransform().rotate(turned)) if turned else image
