# test_desktop_windows.py - the Windows side of gfglock.system.desktop

import contextlib
import ctypes
import os
import sys
from unittest.mock import MagicMock

import pytest

if sys.platform != "win32":
    pytest.skip("Windows only", allow_module_level=True)

from gfglock.system import desktop_windows


class TestTheme:
    """The registry value becomes light or dark, and a missing one means light."""

    @pytest.mark.parametrize("value, theme", [(1, "light"), (0, "dark")])
    def test_the_registry_says_the_theme(self, monkeypatch, value, theme):
        monkeypatch.setattr(desktop_windows.winreg, "OpenKey", lambda *a, **k: contextlib.nullcontext("key"))
        monkeypatch.setattr(desktop_windows.winreg, "QueryValueEx", lambda k, n: (value, 1))
        assert desktop_windows.system_theme() == theme

    def test_a_missing_value_means_light(self, monkeypatch):
        monkeypatch.setattr(desktop_windows.winreg, "OpenKey", MagicMock(side_effect=FileNotFoundError()))
        assert desktop_windows.system_theme() == "light"


class TestAnimations:
    def test_the_setting_is_read_from_windows(self, monkeypatch):
        calls = []

        def system_parameters(action, _param, value, _flags):
            calls.append(action)
            ctypes.cast(value, ctypes.POINTER(ctypes.c_int)).contents.value = 0
            return 1

        monkeypatch.setattr(desktop_windows, "_SystemParametersInfoW", system_parameters)
        assert desktop_windows.animations_on() is False
        assert calls == [0x1042]  # SPI_GETCLIENTAREAANIMATION

    def test_a_failed_read_keeps_animations_on(self, monkeypatch):
        monkeypatch.setattr(desktop_windows, "_SystemParametersInfoW", lambda *args: 0)
        assert desktop_windows.animations_on() is True


@pytest.mark.parametrize("state, expected", [(0x0001, True), (0x0000, False), (-0x7FFF, True), (-0x8000, False)])
def test_caps_lock_reads_the_toggle_bit(monkeypatch, state, expected):
    keys: list[int] = []
    monkeypatch.setattr(desktop_windows, "_GetKeyState", lambda key: keys.append(key) or state)
    assert desktop_windows.caps_lock_on() is expected
    assert keys == [0x14]  # VK_CAPITAL


class TestShowInFolder:
    """The shell selects the file; no program is started by name."""

    @pytest.fixture
    def shell(self, monkeypatch):
        fake = MagicMock()
        fake.ILCreateFromPathW.return_value = 1234
        monkeypatch.setattr(desktop_windows, "_shell32", fake)
        return fake

    def test_selects_the_file(self, shell, tmp_path):
        target = tmp_path / "report, final.txt"  # a comma used to break explorer /select,
        desktop_windows.show_in_folder(str(target))
        shell.ILCreateFromPathW.assert_called_once_with(os.path.normpath(str(target)))
        shell.SHOpenFolderAndSelectItems.assert_called_once_with(1234, 0, None, 0)
        shell.ILFree.assert_called_once_with(1234)

    def test_a_shell_failure_frees_the_item(self, shell):
        shell.SHOpenFolderAndSelectItems.side_effect = OSError("[WinError -2147024894] not found")
        with pytest.raises(OSError):
            desktop_windows.show_in_folder("a.txt")
        shell.ILFree.assert_called_once_with(1234)

    def test_no_shell_item_is_an_error(self, shell):
        shell.ILCreateFromPathW.return_value = None
        with pytest.raises(OSError):
            desktop_windows.show_in_folder("a.txt")
        shell.SHOpenFolderAndSelectItems.assert_not_called()

    def test_the_shell_functions_are_declared(self):
        assert desktop_windows._shell32.SHOpenFolderAndSelectItems.restype is ctypes.HRESULT
        assert desktop_windows._shell32.ILCreateFromPathW.restype is ctypes.c_void_p
