# test_desktop_linux.py - the Linux side of gfglock.system.desktop, the trash, and the folder scan

import os
import signal
import subprocess
import sys
from pathlib import Path

import pytest

if sys.platform == "win32":
    pytest.skip("Linux only", allow_module_level=True)

from gfglock import system
from gfglock.core.scan import ScanReport, protected_locations, scan_paths
from gfglock.services import recycle, recycle_linux
from gfglock.system import desktop_linux

_REPO = Path(__file__).resolve().parent.parent


@pytest.fixture
def home(monkeypatch, tmp_path):
    folder = tmp_path / "home"
    folder.mkdir()
    monkeypatch.setenv("HOME", str(folder))
    monkeypatch.setenv("XDG_DATA_HOME", str(folder / ".local" / "share"))
    return folder


class TestTrash:
    def test_a_file_goes_to_the_trash_with_its_note(self, home, tmp_path):
        source = tmp_path / "A plan 50%.txt"
        source.write_text("x")
        assert recycle.to_recycle_bin(source)
        trash = home / ".local" / "share" / "Trash"
        assert not source.exists() and (trash / "files" / "A plan 50%.txt").read_text() == "x"
        note = (trash / "info" / "A plan 50%.txt.trashinfo").read_text()
        assert note.startswith("[Trash Info]\nPath=") and "/A%20plan%2050%25.txt\nDeletionDate=20" in note

    def test_the_same_name_twice_keeps_both(self, home, tmp_path):
        for text in ("one", "two"):
            source = tmp_path / "same.txt"
            source.write_text(text)
            assert recycle_linux.recycle([source]) == []
        files = home / ".local" / "share" / "Trash" / "files"
        assert sorted(path.read_text() for path in files.iterdir()) == ["one", "two"]
        assert {path.name for path in files.iterdir()} == {"same.txt", "same.2.txt"}

    def test_a_link_goes_and_its_target_stays(self, home, tmp_path):
        target = tmp_path / "target.txt"
        target.write_text("x")
        link = tmp_path / "link.txt"
        link.symlink_to(target)
        assert recycle_linux.recycle([link]) == []
        assert target.read_text() == "x" and not os.path.lexists(link)

    def test_a_missing_file_is_named(self, home, tmp_path):
        gone = tmp_path / "gone.txt"
        assert recycle_linux.recycle([gone]) == [gone]
        assert not list(home.rglob("*.trashinfo"))

    def test_another_drive_has_a_trash_of_its_own(self, home, tmp_path, monkeypatch):
        drive = tmp_path / "drive"
        (drive / "work").mkdir(parents=True)
        source = drive / "work" / "a.txt"
        source.write_text("x")
        monkeypatch.setattr(recycle_linux, "drive_of", lambda _path: str(drive))
        trash, base = recycle_linux._trash_for(source, -1)
        assert trash == drive / f".Trash-{os.getuid()}" and base == drive


class TestScan:
    def test_system_folders_and_settings_are_protected(self, home):
        protected = protected_locations()
        assert {"/usr", "/etc", str(home / ".config"), str(home / ".ssh")} <= protected
        assert not any(folder in protected for folder in ("/", "/home", "/run", "/media", "/mnt", "/var", "/tmp"))

    def test_a_drives_trash_is_left_out(self, tmp_path):
        for name in (".Trash-1000", "Photos"):
            (tmp_path / name).mkdir()
            (tmp_path / name / "a.txt").write_text("x")
        report = ScanReport()
        found = [path for path, _size in scan_paths([str(tmp_path)], False, report, frozenset())]
        assert found == [str(tmp_path / "Photos" / "a.txt")] and report.protected_folders == 1


class TestDesktop:
    def test_opening_uses_xdg_open(self, tmp_path, monkeypatch):
        """With the path as one argument, and none of this program's own libraries."""
        said = tmp_path / "said.txt"
        tool = tmp_path / "xdg-open"
        tool.write_text(f'#!/bin/sh\nprintf "%s|%s" "$1" "$LD_LIBRARY_PATH" > "{said}.part"; mv "{said}.part" "{said}"\n')
        tool.chmod(0o755)
        monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        monkeypatch.setenv("LD_LIBRARY_PATH", "/opt/gfgLock")
        monkeypatch.setenv("LD_LIBRARY_PATH_ORIG", "")
        desktop_linux.open_path("/a b/c;d.txt")
        for _ in range(100):
            if said.exists():
                break
            signal.sigtimedwait([], 0.05)
        assert said.read_text() == "/a b/c;d.txt|"

    def test_opening_without_xdg_open_is_an_error(self, monkeypatch):
        monkeypatch.setenv("PATH", "/nowhere")
        with pytest.raises(OSError):
            desktop_linux.open_path("/a")

    def test_caps_lock_and_the_theme_have_an_answer(self, qapp):
        assert desktop_linux.caps_lock_on() in (True, False)
        assert desktop_linux.system_theme() in ("light", "dark")

    def test_watching_the_session_without_a_bus_is_harmless(self, qapp):
        watcher = desktop_linux.SessionWatcher(lambda: None)
        watcher.start()
        watcher.stop()

    @pytest.mark.parametrize("number", [signal.SIGTERM, signal.SIGINT, signal.SIGHUP])
    def test_a_signal_closes_the_app_the_usual_way(self, number):
        code = ("import os, signal\n"
                "from PySide6.QtCore import QCoreApplication, QTimer\n"
                "from gfglock.system.desktop import QuitSignals\n"
                "app = QCoreApplication([])\n"
                "watch = QuitSignals(app.quit)\n"
                f"QTimer.singleShot(50, lambda: os.kill(os.getpid(), {int(number)}))\n"
                "QTimer.singleShot(10000, lambda: app.exit(3))\n"
                "code = app.exec(); watch.close(); print('closed', code)\n")
        done = subprocess.run([sys.executable, "-c", code], cwd=_REPO, capture_output=True, text=True, timeout=30)
        assert done.stdout.strip() == "closed 0", done.stderr


def test_the_appimage_notes_where_it_is(home, tmp_path, monkeypatch):
    """Media Downloader finds a gfgLock that no package installed by this note."""
    note = Path(system.local_folder()) / "program"
    monkeypatch.delenv("APPIMAGE", raising=False)
    system.note_program()
    assert not note.exists()
    image = tmp_path / "gfgLock 3.AppImage"
    image.write_text("x")
    monkeypatch.setenv("APPIMAGE", str(image))
    monkeypatch.setenv("APPDIR", "/tmp/.mount_gfgLock")
    system.note_program()
    assert note.read_text() == str(image) and [path.name for path in note.parent.iterdir()] == ["program"]


def test_a_programs_environment_drops_the_bundles_libraries(monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setenv("LD_LIBRARY_PATH", "/tmp/_MEI")
    monkeypatch.setenv("LD_LIBRARY_PATH_ORIG", "/usr/local/lib")
    assert system.program_environment()["LD_LIBRARY_PATH"] == "/usr/local/lib"
