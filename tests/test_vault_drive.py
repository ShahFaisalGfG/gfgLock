"""A vault as a drive through WinFsp, used by another process the way any program would (skipped without WinFsp).

This process serves the drive, and every file operation on it runs in a child Python process, as
in real use: a process that uses the drive it serves can deadlock on Python's GIL (see
services/vault_drive.py), which would leave the drive and the process stuck until Windows restarts.
Each child has a timeout, so a fault fails the test instead of hanging it.
"""

import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

from gfglock.core.format_v2 import KdfParams
from gfglock.core.vault.blob import CHUNK_SIZE
from gfglock.core.vault.vault import Vault
from gfglock.services import vault_drive

pytestmark = pytest.mark.skipif(not vault_drive.can_mount(), reason="WinFsp isn't installed")
FAST = KdfParams(memory_kib=64, iterations=1, lanes=1)
CHILD_TIMEOUT_S = 60


def in_child(root: Path, code: str) -> str:
    """Run Python code in another process with `root` (the drive) defined; returns what it printed."""
    script = f"from pathlib import Path\nimport os, random, shutil\nroot = Path({str(root)!r})\n" + textwrap.dedent(code)
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=CHILD_TIMEOUT_S)
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


@pytest.fixture
def drive(tmp_path: Path):
    unlocked, _recovery = Vault.create(tmp_path / "Test", "Test vault", "pw", FAST)
    mounted = vault_drive.mount(unlocked, "V")
    yield mounted, Path(mounted.root)
    mounted.unmount()
    unlocked.close()


def test_files_written_through_the_drive_come_back_whole_and_stay_encrypted(drive) -> None:
    mounted, root = drive
    printed = in_child(root, f"""
        data = random.Random(1).randbytes({3 * CHUNK_SIZE + 77})
        (root / "Docs").mkdir()
        (root / "Docs" / "film.bin").write_bytes(data)
        ok = (root / "Docs" / "film.bin").read_bytes() == data
        with open(root / "Docs" / "film.bin", "r+b") as handle:  # saving into the middle of a file
            handle.seek({CHUNK_SIZE - 10})
            handle.write(b"Z" * 30)
        data = data[:{CHUNK_SIZE - 10}] + b"Z" * 30 + data[{CHUNK_SIZE + 20}:]
        print(ok and (root / "Docs" / "film.bin").read_bytes() == data)
    """)
    assert printed == "True"
    blobs = list((mounted.vault.folder / "data").glob("*/*"))
    assert len(blobs) == 1 and b"Z" * 30 not in blobs[0].read_bytes()


def test_a_move_into_a_folder_keeps_the_folders_name_as_it_is_spelled(drive) -> None:
    mounted, root = drive
    in_child(root, """
        (root / "Trips").mkdir()
        (root / "a.txt").write_text("one", encoding="utf-8")
        os.replace(root / "a.txt", root / "Trips" / "b.txt")
    """)
    assert [entry.path for entry in mounted.vault.index.children("Trips")] == ["Trips/b.txt"]


def test_renames_moves_and_deletes_reach_the_vault(drive) -> None:
    mounted, root = drive
    printed = in_child(root, """
        (root / "a.txt").write_text("one", encoding="utf-8")
        (root / "Old").mkdir()
        os.rename(root / "a.txt", root / "Old" / "b.txt")
        os.rename(root / "Old", root / "New")
        shutil.copy(root / "New" / "b.txt", root / "c.txt")
        (root / "c.txt").unlink()
        try:
            (root / "New").rmdir()
            refused = False
        except OSError:
            refused = True  # not empty
        print(sorted(p.name for p in root.iterdir()), (root / "New" / "b.txt").read_text(encoding="utf-8"), refused)
    """)
    assert printed == "['New'] one True"
    index = mounted.vault.index
    assert index.get("New/b.txt") is not None and index.get("c.txt") is None and index.get("Old") is None


def test_the_drive_reports_open_files_and_its_activity(drive) -> None:
    mounted, root = drive
    before = mounted.last_activity
    child = subprocess.Popen([sys.executable, "-c", textwrap.dedent(f"""
        import sys
        from pathlib import Path
        path = Path({str(root)!r}) / "x.txt"
        path.write_text("x", encoding="utf-8")
        handle = open(path, "r+b")
        handle.write(b"y")
        print("open", flush=True)
        sys.stdin.readline()
        handle.close()
    """)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert child.stdout is not None and child.stdout.readline().strip() == "open"
        assert mounted.open_file_count() == 1 and mounted.last_activity >= before
        assert child.stdin is not None
        child.stdin.write("\n")
        child.stdin.flush()
        child.wait(timeout=CHILD_TIMEOUT_S)
    finally:
        if child.poll() is None:
            child.kill()
    deadline = time.monotonic() + 60
    while mounted.open_file_count() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert mounted.open_file_count() == 0


def test_folder_listings_and_short_reads_dont_keep_the_vault_awake_but_real_use_does(drive) -> None:
    """Explorer lists folders and reads a little of files for thumbnails on its own; that isn't use."""
    mounted, root = drive
    in_child(root, f"""(root / "film.bin").write_bytes(bytes({vault_drive.READ_ACTIVITY_BYTES * 2}))""")
    before = mounted.last_activity = 0.0
    in_child(root, """
        sorted(p.name for p in root.iterdir())
        (root / "film.bin").stat()
        with open(root / "film.bin", "rb") as handle:
            handle.read(100_000)
    """)
    assert mounted.last_activity == before
    in_child(root, """(root / "film.bin").read_bytes()""")
    assert mounted.last_activity > before


def test_a_file_only_being_read_doesnt_hold_up_locking(drive) -> None:
    mounted, root = drive
    in_child(root, """(root / "song.mp3").write_bytes(b"x" * 1000)""")
    child = subprocess.Popen([sys.executable, "-c", textwrap.dedent(f"""
        import sys
        handle = open({str(root / "song.mp3")!r}, "rb")
        handle.read(10)
        print("open", flush=True)
        sys.stdin.readline()
        handle.close()
    """)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert child.stdout is not None and child.stdout.readline().strip() == "open"
        assert mounted.open_file_count() == 0
    finally:
        assert child.stdin is not None
        child.stdin.write("\n")
        child.stdin.flush()
        child.wait(timeout=CHILD_TIMEOUT_S)


def test_what_the_drive_saved_reads_back_after_it_is_removed(tmp_path) -> None:
    unlocked, _recovery = Vault.create(tmp_path / "V", "V", "pw", FAST)
    mounted = vault_drive.mount(unlocked, "V")
    in_child(Path(mounted.root), """(root / "kept.txt").write_text("still here", encoding="utf-8")""")
    mounted.unmount()
    unlocked.close()
    again = Vault.open(tmp_path / "V").unlock("pw")
    with again.open_file("kept.txt") as blob:
        assert blob.read(0, blob.size) == b"still here"
    again.close()


def test_a_copied_file_keeps_the_time_it_was_given(drive) -> None:
    """A program that copies a file here writes it, then sets the original's time, and closes it last."""
    mounted, root = drive
    in_child(root, """
        with open(root / "a.txt", "wb") as handle:
            handle.write(b"one")
            handle.flush()
            os.utime(root / "a.txt", (1_600_000_000, 1_600_000_000))
        with open(root / "b.txt", "wb") as handle:
            handle.write(b"two")
    """)
    given, now = mounted.vault.index.get("a.txt"), mounted.vault.index.get("b.txt")
    assert given.mtime_ns == 1_600_000_000 * 10**9 and time.time_ns() - now.mtime_ns < 120 * 10**9
