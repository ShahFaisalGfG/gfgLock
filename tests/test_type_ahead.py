"""Typing in a combo box finds the entry that begins with the letters typed.

The same file is kept in every app.
"""
from __future__ import annotations

import pathlib

import pytest
from PySide6.QtCore import QCoreApplication, QObject, Qt, QUrl
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

ROOT = pathlib.Path(__file__).resolve().parent.parent
QML = next(path.parent.parent for path in ROOT.glob("*/qml/components/TypeAhead.qml")
           if (path.parents[2] / "__init__.py").is_file())
_WINDOW = """
import QtQuick
import QtQuick.Controls.Basic
import "components"
Window {
    width: 300; height: 400
    ComboBox {
        id: box
        objectName: "box"
        property var picked: []
        property bool listOpen: popup.visible
        model: ["Arabic", "English", "Portuguese", "Russian", "Spanish", "Swahili", "Swedish"]
        currentIndex: 1
        onActivated: index => picked = picked.concat(index)
        TypeAhead { id: search; box: box }
        Keys.onPressed: event => event.accepted = search.take(event)
    }
}
"""


@pytest.fixture
def shown():
    """A window with a list of languages, English chosen."""
    app = QCoreApplication.instance() or QApplication([])
    engine = QQmlEngine()
    component = QQmlComponent(engine)
    component.setData(_WINDOW.encode(), QUrl.fromLocalFile(str(QML / "Shown.qml")))
    window = component.create()
    assert isinstance(window, QQuickWindow), component.errorString()
    window.show()
    window.requestActivate()
    box = window.findChild(QObject, "box")
    box.forceActiveFocus()
    app.processEvents()
    yield window, box
    window.close()
    window.deleteLater()


def _type(window: QQuickWindow, text: str) -> None:
    for letter in text:
        QTest.keyClick(window, letter)


def _names(box: QObject) -> list[str]:
    value = box.property("model")
    return value.toVariant() if hasattr(value, "toVariant") else list(value)


@pytest.mark.parametrize("typed, found", [
    ("spa", "Spanish"), ("SPA", "Spanish"), ("s", "Spanish"), ("ss", "Swahili"), ("sss", "Swedish"),
    ("ssss", "Spanish"), ("swe", "Swedish"), ("x", "English"), ("en", "English"),
])
def test_letters_are_searched_together(shown, typed, found):
    window, box = shown
    _type(window, typed)
    assert _names(box)[box.property("currentIndex")] == found


def test_an_open_list_moves_its_highlight_and_enter_chooses_it(shown):
    window, box = shown
    QTest.keyClick(window, Qt.Key.Key_Space)
    assert box.property("listOpen")
    _type(window, "swe")
    assert _names(box)[box.property("highlightedIndex")] == "Swedish" and box.property("currentIndex") == 1
    QTest.keyClick(window, Qt.Key.Key_Return)
    assert _names(box)[box.property("currentIndex")] == "Swedish"


def test_a_choice_by_letter_is_reported_as_chosen(shown):
    window, box = shown
    _type(window, "ru")
    picked = box.property("picked")
    assert (picked.toVariant() if hasattr(picked, "toVariant") else picked) == [3]


def test_space_opens_the_list_unless_it_is_part_of_a_name(shown):
    window, box = shown
    _type(window, "s ")
    assert not box.property("listOpen")
