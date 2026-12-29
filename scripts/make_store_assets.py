"""Draw the store pictures of gfgLock for Android: the 512 px icon, the 1024 x 500 feature graphic, and the
phone screenshots as PNG, into fastlane/metadata/android/en-US/images (the layout that both Google Play tools
and F-Droid read; F-Droid looks for it at the top of the repository). The screenshots come from android/screenshots.

Run from the repository root:  python scripts/make_store_assets.py
"""

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
sys.path.insert(0, str(Path(__file__).resolve().parent))

from make_icons import BOTTOM, TOP, draw_padlock  # noqa: E402
from PySide6.QtCore import QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QFontDatabase, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
IMAGES = ROOT / "fastlane/metadata/android/en-US/images"
SCREENSHOTS = ("files", "vaults", "folder", "settings", "files_dark", "vaults_dark")
HEADLINE, LINE = "gfgLock", "Files and vaults only you can open"
FONT = ROOT / "android/kit/src/main/res/font/manrope.ttf"


def _canvas(width: int, height: int) -> tuple[QImage, QPainter]:
    image = QImage(width, height, QImage.Format.Format_RGB32)
    painter = QPainter(image)
    painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    gradient = QLinearGradient(QPointF(0, 0), QPointF(width, height))
    gradient.setColorAt(0, QColor(TOP))
    gradient.setColorAt(1, QColor(BOTTOM))
    painter.fillRect(0, 0, width, height, gradient)
    return image, painter


def store_icon() -> QImage:
    """The icon without its rounded tile: the stores round the corners themselves."""
    image, painter = _canvas(512, 512)
    draw_padlock(painter, 512)
    painter.end()
    return image.convertToFormat(QImage.Format.Format_ARGB32)


def feature_graphic(family: str) -> QImage:
    """The name and one line on the left, and the Vaults page on the right."""
    image, painter = _canvas(1024, 500)
    painter.save()
    painter.translate(56, 78)
    draw_padlock(painter, 150)
    painter.restore()
    painter.setPen(QColor("white"))
    for text, top, size, weight in ((HEADLINE, 216, 76, QFont.Weight.Bold), (LINE, 318, 30, QFont.Weight.Medium)):
        font = QFont(family)
        font.setPixelSize(size)
        font.setWeight(weight)
        painter.setFont(font)
        painter.drawText(QRectF(84, top, 560, 100), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, text)
    shot = QImage(str(ROOT / "android/screenshots/vaults.webp"))
    place = QRectF(690, 56, 250, 250 * shot.height() / shot.width())
    frame = QPainterPath()
    frame.addRoundedRect(place.adjusted(-8, -8, 8, 8), 36, 36)
    painter.fillPath(frame, QColor(12, 18, 40))
    screen = QPainterPath()
    screen.addRoundedRect(place, 28, 28)
    painter.setClipPath(screen)
    painter.drawImage(place, shot)
    painter.end()
    return image


def _save(image: QImage, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if image.isNull() or not image.save(str(path)):
        raise OSError(f"couldn't write {path}")


def main() -> None:
    QGuiApplication(sys.argv[:1])
    families = QFontDatabase.applicationFontFamilies(QFontDatabase.addApplicationFont(str(FONT)))
    _save(store_icon(), IMAGES / "icon.png")
    _save(feature_graphic(families[0] if families else "Segoe UI"), IMAGES / "featureGraphic.png")
    for number, name in enumerate(SCREENSHOTS, start=1):
        shot = QImage(str(ROOT / f"android/screenshots/{name}.webp"))
        _save(shot.convertToFormat(QImage.Format.Format_RGB888), IMAGES / f"phoneScreenshots/{number}_{name}.png")
    print(f"Wrote the icon, the feature graphic, and {len(SCREENSHOTS)} screenshots to {IMAGES}")


if __name__ == "__main__":
    main()
