"""Which frame of a video becomes its picture: not the logo or black screen it opens with."""

from PySide6.QtGui import QColor, QImage, QPainter

from gfglock.services.video_frame import PLACES, best_frame, detail


def _image(*boxes: tuple[int, str], ground: str = "#f0f0f0") -> QImage:
    """A picture with boxes of a width, side by side, on a flat ground."""
    image = QImage(320, 180, QImage.Format.Format_RGB32)
    image.fill(QColor(ground))
    painter, left = QPainter(image), 0
    for width, colour in boxes:
        painter.fillRect(left, 0, width, 180, QColor(colour))
        left += width
    painter.end()
    return image


LOGO, BLACK = _image((40, "#ff0000")), _image(ground="#000000")
SCENE = _image((80, "#101010"), (80, "#606060"), (80, "#a0a0a0"))


def _chosen(frames: dict[float, QImage | None], seconds: float = 100.0) -> tuple[QImage | None, list[float]]:
    asked = []

    def frame_at(at: float) -> QImage | None:
        asked.append(round(at / seconds, 2) if seconds else at)
        return frames.get(asked[-1])
    return best_frame(seconds, frame_at, lambda image: image), asked


def test_a_flat_picture_has_less_to_see_than_a_scene() -> None:
    assert detail(BLACK) == detail(QImage()) == 0 and detail(LOGO) < 0.2 and detail(SCENE) > 0.5


def test_a_logo_and_a_black_screen_are_passed_over() -> None:
    assert _chosen({0.2: LOGO, 0.35: BLACK, 0.5: SCENE, 0.65: SCENE}) == (SCENE, [0.2, 0.35, 0.5])


def test_the_best_frame_is_shown_when_none_has_much_to_see() -> None:
    assert _chosen({0.2: BLACK, 0.35: LOGO, 0.65: BLACK}) == (LOGO, list(PLACES))


def test_a_video_of_unknown_length_or_that_cant_seek_shows_its_first_frame() -> None:
    assert _chosen({0.0: LOGO}, seconds=0) == (LOGO, [0.0])
    assert _chosen({0.0: LOGO}) == (LOGO, [*PLACES, 0.0]) and _chosen({})[0] is None
