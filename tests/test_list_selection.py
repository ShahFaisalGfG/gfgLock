"""Picking rows by clicks in the lists (ListSelection.qml), as in File Explorer."""

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QUrl
from PySide6.QtQml import QQmlComponent, QQmlEngine

from gfglock.utils.helpers import resource_path

_PAGE = b"""
import QtQuick
import "components"

Item {
    id: page
    readonly property string picked: selection.ids.join("")
    ListModel { id: rows; Component.onCompleted: { for (var c of "abcdef") rows.append({"key": c}) } }
    ListSelection { id: selection; model: rows }
    function toggle(index) { selection.toggle(rows.get(index).key, index) }
    function range(index) {
        var from = selection.anchor < 0 ? index : selection.anchor
        var keys = []
        for (var i = Math.min(from, index); i <= Math.max(from, index); ++i) keys.push(rows.get(i).key)
        selection.addRange(keys)
    }
    function click(index, keys) {
        selection.click(index, keys === "ctrl" ? Qt.ControlModifier : keys === "shift" ? Qt.ShiftModifier : Qt.NoModifier, page.toggle, page.range)
    }
    function mark(index) { page.toggle(index) }
    function add() { rows.insert(0, {"key": "z"}) }
    function clear() { selection.clear() }
}
"""


@pytest.fixture
def page(qapp):
    engine = QQmlEngine()
    engine.addImportPath(resource_path("gfglock/qml"))
    component = QQmlComponent(engine)
    component.setData(_PAGE, QUrl.fromLocalFile(resource_path("gfglock/qml") + "/SelectionPage.qml"))
    made = component.create()
    assert made is not None, component.errorString()
    yield made
    made.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.mark.parametrize("clicks, picked", [
    ([(1, "")], ""),  # a plain click picks nothing
    ([(1, ""), (3, "ctrl")], "bd"),  # Ctrl+click picks the row clicked before too
    ([(1, ""), (1, "ctrl")], "b"),
    ([(3, "ctrl")], "d"),
    ([(1, "ctrl"), (1, "ctrl"), (3, "ctrl")], "d"),  # let go of, it stays out
    ([(1, ""), (4, "shift")], "bcde"),
    ([(4, ""), (2, "shift")], "cde"),
    ([(4, "shift"), (2, "shift")], "ecd"),
    ([(1, ""), (3, "ctrl"), (5, "shift")], "bdef"),
])
def test_clicks_pick_rows(page, clicks, picked):
    for row, keys in clicks:
        page.click(row, keys)
    assert page.property("picked") == picked


def test_a_click_is_forgotten_once_the_rows_move(page):
    page.click(1, "")
    page.add()
    page.click(3, "ctrl")
    assert page.property("picked") == "c"


@pytest.mark.parametrize("keys, picked", [("ctrl", "d"), ("shift", "d")])
def test_a_click_is_forgotten_once_the_selection_ends(page, keys, picked):
    page.click(1, "")
    page.mark(2)
    page.clear()
    page.click(3, keys)
    assert page.property("picked") == picked
