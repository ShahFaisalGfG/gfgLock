"""A vault that doesn't show as a drive: which programs see its files (skipped without WinFsp).

As in test_vault_drive.py, every use of the folder runs in a child process.
"""

import os
import subprocess
import sys
import textwrap
from dataclasses import replace
from pathlib import Path

import pytest

from gfglock.core.format_v2 import KdfParams
from gfglock.core.vault.vault import Vault
from gfglock.services import vault_access, vault_drive
from gfglock.services.vault_access import VaultAccess

pytestmark = pytest.mark.skipif(not vault_drive.can_mount(), reason="WinFsp isn't installed")
FAST = KdfParams(memory_kib=64, iterations=1, lanes=1)

LOOK = """
    def look(folder):
        return sorted(p.relative_to(root).as_posix() for p in folder.rglob("*"))
    def read(name):
        try:
            return (root / name).read_text(encoding="utf-8")
        except OSError as error:
            return type(error).__name__
"""


class Child:
    """Another program: runs code with `root` (the vault's folder) defined, once told to."""

    def __init__(self, root: Path, code: str) -> None:
        script = f"from pathlib import Path\nimport os, subprocess, sys\nroot = Path({str(root)!r})\n" + \
            textwrap.dedent(LOOK) + "input()\n" + textwrap.dedent(code)
        # The interpreter itself: a virtual environment's python.exe only starts it.
        self._process = subprocess.Popen([getattr(sys, "_base_executable", sys.executable), "-c", script], stdin=subprocess.PIPE,
                                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.pid = self._process.pid

    def run(self) -> str:
        try:
            out, err = self._process.communicate("\n", timeout=60)
        except subprocess.TimeoutExpired:
            self._process.kill()
            raise
        assert self._process.returncode == 0, err
        return out.strip()


@pytest.fixture
def editable(served):
    """The same vault, set to let the programs its files are opened in change them."""
    served[0].access.changes = True
    return served


@pytest.fixture
def served(tmp_path: Path):
    unlocked, _recovery = Vault.create(tmp_path / "Test", "Test vault", "pw", FAST)
    unlocked.make_folder("Films")
    for path in ("Films/Trip.mp4", "Films/Trip.en.srt", "Films/Tripod.mp4", "Secret.txt"):
        entry, blob = unlocked.create_file(path)
        with blob:
            blob.write(0, path.encode())
            blob.flush()
        unlocked.set_entry(replace(entry, size=len(path)))
    drive = vault_drive.mount_folder(unlocked, tmp_path / "Mounts" / "vault")
    yield drive, Path(drive.mount_point)
    drive.unmount()
    unlocked.close()


def test_other_programs_find_nothing_in_the_folder(served) -> None:
    _drive, root = served
    assert Child(root, 'print(look(root), read("Secret.txt"), read("Films/Trip.mp4"), (root / "Films").exists())').run() \
        == "[] FileNotFoundError FileNotFoundError False"


def test_a_file_opened_in_another_app_is_all_that_shows(served) -> None:
    drive, root = served
    assert drive.share("Films/Trip.mp4") == str(root / "Films" / "Trip.mp4")
    assert Child(root, 'print(look(root), read("Films/Trip.mp4"), read("Films/Tripod.mp4"), read("Secret.txt"))').run() == \
        "['Films', 'Films/Trip.en.srt', 'Films/Trip.mp4'] Films/Trip.mp4 FileNotFoundError FileNotFoundError"


def test_an_editor_saves_a_shared_file_but_not_over_a_hidden_one(editable) -> None:
    drive, root = editable
    drive.share("Films/Trip.mp4")
    printed = Child(root, """
        films = root / "Films"
        (films / "~new.tmp").write_text("saved", encoding="utf-8")
        os.replace(films / "~new.tmp", films / "Trip.mp4")
        def refused(work):
            try:
                work()
            except OSError:
                return True
            return False
        print(read("Films/Trip.mp4"), refused(lambda: (films / "Tripod.mp4").write_text("x")),
              refused(lambda: os.replace(films / "Trip.mp4", films / "Tripod.mp4")),
              refused(lambda: os.rename(films, root / "Moved")), refused(lambda: (root / "Secret.txt").write_text("x")),
              refused(lambda: (root / "New.txt").write_text("x")))
    """).run()
    assert printed == "saved True True True True True"
    assert drive.vault.index.get("Films/Tripod.mp4") is not None


REFUSED = """
    def refused(work):
        try:
            work()
        except OSError:
            return True
        return False
"""


def test_a_shared_file_cannot_be_deleted_from_the_vault(editable) -> None:
    drive, root = editable
    drive.share("Films/Trip.mp4")
    printed = Child(root, textwrap.dedent(REFUSED) + textwrap.dedent("""
        import shutil
        trip, captions = root / "Films" / "Trip.mp4", root / "Films" / "Trip.en.srt"
        away = root / "Films" / "gone.mp4"
        print(refused(lambda: os.remove(trip)), refused(lambda: os.remove(captions)),
              refused(lambda: open(os.open(trip, os.O_RDWR | getattr(os, "O_TEMPORARY", os.O_CREAT | os.O_EXCL))).close()),
              refused(lambda: os.replace(captions, trip)), refused(lambda: shutil.rmtree(root / "Films")))
        os.rename(trip, away)
        print(refused(lambda: os.remove(away)), refused(lambda: os.replace(away, captions)))
    """)).run()
    assert printed.split() == ["True"] * 7
    assert {entry.name for entry in drive.vault.index.children("Films")} == {"gone.mp4", "Trip.en.srt", "Tripod.mp4"}
    vault = drive.vault
    drive.unmount()  # locking gives the renamed file its name back
    with vault.open_file("Films/Trip.mp4") as blob:
        assert blob.read(0, 100) == b"Films/Trip.mp4"
    assert vault.index.get("Films/gone.mp4") is None


def test_an_editor_may_drop_the_old_version_once_the_new_one_is_there(editable) -> None:
    """How Word saves: the old file aside, the new one in its place, then the old one goes."""
    drive, root = editable
    drive.share("Films/Trip.mp4")
    printed = Child(root, textwrap.dedent(REFUSED) + textwrap.dedent("""
        films = root / "Films"
        for text in ("one", "two"):
            (films / "new.tmp").write_text(text, encoding="utf-8")
            os.rename(films / "Trip.mp4", films / "old.tmp")
            os.rename(films / "new.tmp", films / "Trip.mp4")
            os.remove(films / "old.tmp")
        (films / "lock.tmp").write_text("x", encoding="utf-8")
        os.remove(films / "lock.tmp")
        print(read("Films/Trip.mp4"), refused(lambda: os.remove(films / "Trip.mp4")))
    """)).run()
    assert printed == "two True"
    assert {entry.name for entry in drive.vault.index.children("Films")} == {"Trip.mp4", "Trip.en.srt", "Tripod.mp4"}


CHANGES = REFUSED + """
    trip = root / "Films" / "Trip.mp4"
    def changes():
        return [refused(work) for work in (
            lambda: os.remove(trip), lambda: trip.write_text("x"), lambda: open(trip, "r+b").close(),
            lambda: open(trip, "ab").close(), lambda: os.rename(trip, root / "Films" / "b.mp4"),
            lambda: os.utime(trip, (1, 1)), lambda: (root / "Films" / "new.txt").write_text("x"),
            lambda: (root / "Films" / "New").mkdir(), lambda: os.rmdir(root / "Films"),
            lambda: os.rename(root / "Films", root / "Movies"))]
"""


def test_other_programs_only_read_unless_the_vault_lets_them_change_files(served) -> None:
    drive, root = served
    drive.share("Films/Trip.mp4")
    look = textwrap.dedent(CHANGES) + 'print(read("Films/Trip.mp4"), all(changes()), look(root))'
    assert Child(root, look).run() == "Films/Trip.mp4 True ['Films', 'Films/Trip.en.srt', 'Films/Trip.mp4']"
    assert len(drive.vault.index.children("Films")) == 3


def test_a_program_started_by_one_let_in_changes_nothing(served) -> None:
    """A player Media Downloader opens a video in is started by it, but nobody gave that one the password."""
    drive, root = served
    code = textwrap.dedent(CHANGES) + 'print(all(changes()))'
    drive.share("Films/Trip.mp4")
    head = f"from pathlib import Path\nimport os\nroot = Path({str(root)!r})\n"
    guest = Child(root, f"""
        print(subprocess.run([sys.executable, "-c", {head + code!r}], capture_output=True, text=True).stdout.strip())
        (root / "Films" / "Trip.mp4").write_text("mine", encoding="utf-8")
        os.remove(root / "Secret.txt")
        print(read("Films/Trip.mp4"), read("Secret.txt"))
    """)
    assert drive.access.let_in(guest.pid)
    assert guest.run().split() == ["True", "mine", "FileNotFoundError"]


def test_a_program_let_in_sees_everything_and_so_do_its_helpers(served) -> None:
    drive, root = served
    code = """
        found = subprocess.run([sys.executable, "-c", "import sys; print(len(open(sys.argv[1]).read()))", str(root / "Secret.txt")],
                               capture_output=True, text=True).stdout.strip()
        print(look(root), read("Secret.txt"), found)
    """
    guest = Child(root, code)
    assert drive.access.let_in(guest.pid)
    everything = "['Films', 'Films/Trip.en.srt', 'Films/Trip.mp4', 'Films/Tripod.mp4', 'Secret.txt'] Secret.txt 10"
    assert guest.run() == everything
    # The next program sees nothing: neither what the first one listed, nor what it opened.
    assert Child(root, 'print(look(root), read("Secret.txt"))').run() == "[] FileNotFoundError"


def test_a_player_started_by_a_program_let_in_sees_only_the_file_it_was_given(served, tmp_path) -> None:
    """The player is a program of the system here: any that isn't the guest's own or its FFmpeg."""
    drive, root = served
    code = """
        typer, lister = ((["cmd.exe", "/c", "type"], ["cmd.exe", "/c", "dir", "/b", "/s"]) if os.name == "nt" else
                         (["cat"], ["find"]))
        def typed(name):
            shown = subprocess.run([*typer, str(root / name)], capture_output=True, text=True)
            return shown.stdout.strip() or "nothing"
        listed = subprocess.run([*lister, str(root)], capture_output=True, text=True).stdout
        names = sorted(Path(line).name for line in listed.split("\\n") if line and Path(line) != root)
        print(typed("Films/Trip.mp4".replace("/", os.sep)), typed("Secret.txt"), names, read("Secret.txt"))
    """
    before, after = Child(root, code), Child(root, code)
    for guest in (before, after):
        assert drive.access.let_in(guest.pid)
    assert before.run() == "nothing nothing [] Secret.txt"
    drive.share("Films/Trip.mp4")
    assert after.run() == "Films/Trip.mp4 nothing ['Films', 'Trip.en.srt', 'Trip.mp4'] Secret.txt"


def test_ffmpeg_started_by_a_program_let_in_reads_the_whole_vault(monkeypatch) -> None:
    """And gfgLock's command line may ask for its files, but not read them."""
    access = VaultAccess()
    child = subprocess.Popen([getattr(sys, "_base_executable", sys.executable), "-c", "input()"], stdin=subprocess.PIPE)
    assert access.let_in(os.getpid())
    guest = access._guests[os.getpid()]  # noqa: SLF001
    exe = ".exe" if sys.platform == "win32" else ""
    for name, reads in ((f"ffmpeg{exe}", True), (f"ffprobe{exe}", True), (f"python{exe}", True), (f"vlc{exe}", False),
                        (f"gfglock{exe}", False)):
        monkeypatch.setattr(vault_access, "program_of", lambda process, name=name: f"python{exe}" if process == guest else name)
        assert (access.is_guest(child.pid), access.speaks_for_guest(child.pid)) == (reads, True), name
    child.communicate(b"\n", timeout=30)
    access.close()


def test_a_program_let_in_renames_and_deletes_and_others_still_cannot(served) -> None:
    """Windows names no program for a rename, so the open file has to remember who opened it."""
    drive, root = served
    guest = Child(root, """
        os.rename(root / "Secret.txt", root / "Plan.txt")
        os.rename(root / "Films", root / "Movies")
        os.remove(root / "Movies" / "Tripod.mp4")
        print(look(root))
    """)
    assert drive.access.let_in(guest.pid)
    assert guest.run() == "['Movies', 'Movies/Trip.en.srt', 'Movies/Trip.mp4', 'Plan.txt']"
    assert Child(root, """
        try:
            os.rename(root / "Plan.txt", root / "Mine.txt")
        except OSError as error:
            print(type(error).__name__)
    """).run() == "FileNotFoundError"


def test_a_program_that_ended_lets_nobody_in() -> None:
    access = VaultAccess()
    ended = subprocess.Popen([sys.executable, "-c", ""])
    assert access.let_in(ended.pid)
    ended.wait(30)
    assert not access.is_guest(ended.pid) and not access.is_guest(os.getpid())
    assert not access.let_in(0) and not access.let_in(-1)
    assert access.let_in(os.getpid()) and access.is_guest(os.getpid())
    access.close()
    assert not access.is_guest(os.getpid())
