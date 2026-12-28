# video_frame.py - which frame of a video becomes its picture
#
# A video often opens with a logo, a title card, or a black screen, so its picture comes from further in.
# A few places are looked at, and the first frame with enough to see is taken, or else the best of them.
# Shared by gfgLock and gfgRoyal Media Downloader: keep the copies identical.

from __future__ import annotations

from collections.abc import Callable
from typing import TypeVar

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QImage

Frame = TypeVar("Frame")

# Where to look, as parts of the video's length.
PLACES = (0.2, 0.35, 0.5, 0.65, 0.1)
# Below a minute a video may have a single key frame, its first, so the frame at the very time is decoded.
SHORT_S = 60.0
_ENOUGH = 0.5
_SMALL = QSize(64, 36)


def detail(image: QImage) -> float:
    """How much there is to see, from 0 (one flat tone) to 1: the part outside the image's main tone."""
    if image.isNull():
        return 0.0
    small = image.convertToFormat(QImage.Format.Format_Grayscale8).scaled(
        _SMALL, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    data, line, width = bytes(small.constBits()), small.bytesPerLine(), small.width()
    tones = [0] * 16
    for row in range(small.height()):
        for tone in data[row * line:row * line + width]:
            tones[tone >> 4] += 1
    # Two neighbours together: a flat background can fall on the border between them.
    main = max(first + second for first, second in zip(tones, tones[1:]))
    return 1 - main / (width * small.height())


def best_frame(seconds: float, frame_at: Callable[[float], Frame | None], image_of: Callable[[Frame], QImage]) -> Frame | None:
    """The frame to show for a video of this length; None when it gives none. `frame_at` decodes one at a time."""
    best, most = None, -1.0
    for place in PLACES if seconds > 0 else ():
        frame = frame_at(seconds * place)
        if frame is None:
            continue
        seen = detail(image_of(frame))
        if seen >= _ENOUGH:
            return frame
        if seen > most:
            best, most = frame, seen
    return frame_at(0.0) if best is None else best
