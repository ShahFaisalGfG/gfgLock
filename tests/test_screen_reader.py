"""What a screen reader is told about boxes and buttons that don't say it by themselves.

The same file is kept in gfgLock and gfgRoyal Media Downloader.
"""
from __future__ import annotations

import pathlib
import re

import pytest
from PySide6.QtCore import QObject, QUrl, Slot
from PySide6.QtGui import QAccessible
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtQuick import QQuickItem, QQuickWindow

ROOT = pathlib.Path(__file__).resolve().parent.parent
QML = next(path.parent.parent for path in ROOT.glob("*/qml/components/PasswordField.qml")
           if (path.parents[2] / "__init__.py").is_file())
# The rows and cards of the lists, whose buttons are read without the row around them.
ROWS = [path for path in sorted((QML / "components").glob("*.qml")) if path.stem.endswith(("Item", "Card"))
        and "Accessible.role: Accessible.ListItem" in path.read_text(encoding="utf-8")]


class _App(QObject):
    """appController for a password box."""

    @Slot(str, result=int)
    def passwordStrength(self, _password: str) -> int:
        return 1

    @Slot(result=bool)
    def capsLockOn(self) -> bool:
        return False


@pytest.fixture
def show(qapp):
    """Show a component of the app and return its text box."""
    kept: list[QObject] = []

    def make(code: str) -> tuple[QObject, QQuickItem]:
        engine, controller = QQmlEngine(), _App()
        engine.rootContext().setContextProperty("appController", controller)
        engine.addImportPath(str(QML))
        component = QQmlComponent(engine)
        component.setData(f'import QtQuick\nimport "components"\nWindow {{ width: 300; height: 200; {code} }}'.encode(),
                          QUrl.fromLocalFile(str(QML / "Shown.qml")))
        window = component.create()
        assert isinstance(window, QQuickWindow), component.errorString()
        kept.extend((window, component, engine, controller))
        window.show()
        box = next(item for item in window.findChildren(QQuickItem) if item.inherits("QQuickTextInput"))
        return window, box

    active = QAccessible.isActive()
    QAccessible.setActive(True)
    yield make
    QAccessible.setActive(active)
    if kept:
        kept[0].deleteLater()


def _said(item: QQuickItem) -> tuple[str, str]:
    """The name and the description a screen reader gets."""
    told = QAccessible.queryAccessibleInterface(item)
    return told.text(QAccessible.Text.Name), told.text(QAccessible.Text.Description)


def test_a_hidden_password_box_says_what_it_is(show):
    """Qt drops the name of a box that hides its text."""
    window, box = show('PasswordField { label: "Confirm password"; helpText: "Try 12 or more." }')
    assert _said(box)[1] == "Confirm password. Try 12 or more."
    reveal = next(item for item in window.findChildren(QQuickItem) if item.property("checkable"))
    reveal.setProperty("checked", True)
    assert _said(box) == ("Confirm password", "Try 12 or more.")


@pytest.mark.skipif(not (QML / "components" / "StyledSpinBox.qml").exists(), reason="this app has no number box")
def test_a_number_box_says_what_it_is(show):
    _window, box = show('StyledSpinBox { Accessible.name: "Last video number" }')
    assert _said(box)[0] == "Last video number"


@pytest.mark.parametrize("path", ROWS, ids=lambda path: path.stem)
def test_a_rows_buttons_say_which_row_they_act_on(path):
    text = path.read_text(encoding="utf-8")
    buttons = re.findall(r"^( *)AppButton \{\n(.*?)^\1\}", text, re.MULTILINE | re.DOTALL)
    assert buttons
    title = re.compile(r"(Accessible\.description: |Accessible\.name: .*|toolTipText: \"\w+ \" \+ )\w+\.(vault\.)?(name|title)")
    for _indent, body in buttons:
        assert title.search(body), body
