# test_file_kind.py - FileKind.js picks an icon by a file's own name, and Theme has every icon it picks

import re
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication
from PySide6.QtQml import QJSEngine
from PySide6.QtWidgets import QApplication

_COMPONENTS = Path(__file__).resolve().parents[1] / "gfglock" / "qml" / "components"
_SCRIPT = (_COMPONENTS / "FileKind.js").read_text(encoding="utf-8").replace(".pragma library", "")


@pytest.fixture(scope="module")
def engine():
    app = QCoreApplication.instance() or QApplication([])
    engine = QJSEngine(app)
    engine.evaluate(_SCRIPT)
    return engine


def _icon(engine: QJSEngine, name: str) -> str:
    return engine.evaluate(f"iconOf({name!r}, ['.gfglock', '.gfgcha', '.gfglck'])").toString()


@pytest.mark.parametrize(("name", "icon"), [
    ("photo.JPG", "fileImage"), ("clip.mp4", "fileVideo"), ("song.mp3", "fileAudio"), ("setup.exe", "fileApp"),
    ("a.pdf", "filePdf"), ("report.docx", "fileDocument"), ("all.tar.gz", "fileArchive"), ("data.bin", "file"),
    ("photo.jpg.gfglock", "fileImage"), ("9f2c.gfgcha", "file"), ("README", "file"),
])
def test_the_icon_follows_the_files_own_name(engine, name, icon):
    assert _icon(engine, name) == icon


def test_theme_has_every_icon_it_picks():
    theme = (_COMPONENTS / "Theme.qml").read_text(encoding="utf-8")
    for icon in set(re.findall(r'"(file\w*)"', _SCRIPT)):
        assert re.search(rf'^\s*{icon}: "\\u[0-9A-F]{{4}}"', theme, re.M), icon
