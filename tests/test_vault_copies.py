"""Vaults opened with temporary copies, and the user's list of vaults."""

import errno
import os
import sys
import threading
import time
from pathlib import Path

import pytest

from gfglock.core.format_v2 import KdfParams
from gfglock.core.vault.copies import CopiesSession, wipe_after_crash
from gfglock.core.vault.registry import VaultList, default_vault_folder
from gfglock.core.vault.vault import Vault, VaultError

FAST = KdfParams(memory_kib=64, iterations=1, lanes=1)


@pytest.fixture
def vault(tmp_path: Path):
    unlocked, _recovery = Vault.create(tmp_path / "Personal", "Personal", "pw", FAST)
    source = tmp_path / "notes.txt"
    source.write_text("first draft", encoding="utf-8")
    unlocked.add_file(source, "Docs/notes.txt")
    yield unlocked
    unlocked.close()


def _edit(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")
    stat = path.stat()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))  # a clearly newer time


def _vault_text(unlocked, path: str) -> str:
    with unlocked.open_file(path) as blob:
        return blob.read(0, blob.size).decode("utf-8")


def test_a_read_only_copy_never_changes_the_vault(vault, tmp_path) -> None:
    session = CopiesSession(vault, tmp_path / "Open")
    session.read_only = True
    copy = session.open("Docs/notes.txt")
    with pytest.raises(PermissionError):
        copy.write_text("changed", encoding="utf-8")
    os.chmod(copy, 0o666)  # as a program that insists would
    _edit(copy, "changed")
    assert session.sync() == [] and _vault_text(vault, "Docs/notes.txt") == "first draft"
    session.read_only = False  # changes are let in from now on, through a copy of its own
    fresh = session.open("Docs/notes.txt")
    assert fresh != copy
    _edit(fresh, "second draft")
    assert session.close() == [] and not session.folder.exists()
    assert _vault_text(vault, "Docs/notes.txt") == "second draft"


def test_a_changed_copy_is_written_back_and_every_copy_is_wiped_on_lock(vault, tmp_path) -> None:
    session = CopiesSession(vault, tmp_path / "Open")
    copy = session.open("Docs/notes.txt")
    assert copy.read_text(encoding="utf-8") == "first draft"
    assert session.open("docs/NOTES.txt") == copy  # one copy per file
    _edit(copy, "second draft")
    assert session.sync() == ["Docs/notes.txt"]
    assert _vault_text(vault, "Docs/notes.txt") == "second draft"
    assert session.close() == []
    assert not session.folder.exists()


@pytest.mark.skipif(sys.platform != "win32", reason="Linux deletes a file that is open")
def test_a_copy_a_program_holds_open_is_wiped_once_it_lets_go(vault, tmp_path) -> None:
    session = CopiesSession(vault, tmp_path / "Open")
    copy = session.open("Docs/notes.txt")
    holder = open(copy, "rb")  # Python opens without delete sharing, as most programs do
    try:
        assert session.close() == [copy]
        assert copy.exists() and copy.read_bytes() == bytes(len("first draft"))  # already overwritten
    finally:
        holder.close()
    assert session.retry_wipe() == [] and not session.folder.exists()


def test_after_a_crash_the_next_unlock_still_writes_changes_back(vault, tmp_path) -> None:
    first = CopiesSession(vault, tmp_path / "Open")
    copy = first.open("Docs/notes.txt")
    _edit(copy, "edited before the crash")
    # No close(): gfgLock ended while the copy was open.
    second = CopiesSession(vault, tmp_path / "Open")
    assert second.sync() == ["Docs/notes.txt"]
    assert _vault_text(vault, "Docs/notes.txt") == "edited before the crash"
    assert second.close() == []


def test_changes_that_dont_fit_in_the_vault_are_kept_for_the_next_unlock(vault, tmp_path, monkeypatch) -> None:
    session = CopiesSession(vault, tmp_path / "Open")
    copy = session.open("Docs/notes.txt")
    _edit(copy, "a long evening's work")

    def full(*_args) -> None:
        raise OSError(errno.ENOSPC, "no space left")
    with monkeypatch.context() as patch:
        patch.setattr(vault, "replace_file", full)
        assert session.close() == [] and session.unsaved == ["Docs/notes.txt"]
    assert copy.read_text(encoding="utf-8") == "a long evening's work"
    again = CopiesSession(vault, tmp_path / "Open")
    assert again.close() == [] and again.unsaved == [] and not again.folder.exists()
    assert _vault_text(vault, "Docs/notes.txt") == "a long evening's work"


def test_copies_a_crash_left_are_wiped_as_gfglock_starts_but_for_changed_ones(vault, tmp_path) -> None:
    root = tmp_path / "Open"
    vault.add_file(tmp_path / "notes.txt", "Docs/other.txt")
    crashed = CopiesSession(vault, root)
    same, changed = crashed.open("Docs/notes.txt"), crashed.open("Docs/other.txt")
    _edit(changed, "not saved yet")
    part = same.with_name(".1234.gfgpart")
    part.write_bytes(b"half a copy")
    wipe_after_crash(root, lambda vault_id: vault_id == vault.vault_id)
    assert same.exists() and part.exists()  # that vault is open somewhere
    wipe_after_crash(root, lambda _id: False)
    assert not same.exists() and not part.exists() and changed.exists()
    assert CopiesSession(vault, root).sync() == ["Docs/other.txt"]


def test_a_damaged_vault_list_comes_back_from_its_copy_and_a_busy_one_isnt_replaced(vault, tmp_path, monkeypatch) -> None:
    vaults = VaultList(tmp_path / "vaults.json")
    known = vaults.add(vault.folder, "Diary")
    vaults.path.write_text("{ damaged", encoding="utf-8")
    assert vaults.load() == [known]
    vaults.update(known.vault_id, show_drive=True)
    assert [v.show_drive for v in VaultList(vaults.path).load()] == [True]

    def busy(*_args, **_kwargs) -> str:
        raise PermissionError("held")
    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_text", busy)
        with pytest.raises(PermissionError):
            vaults.remove("another")
    assert [v.name for v in vaults.load()] == ["Diary"]


def test_new_vaults_go_to_their_own_folder_in_the_user_folder_not_documents(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))
    first = default_vault_folder()
    assert first == tmp_path / ".gfglock" / "Vaults" / "Vault 1" and first.parent.is_dir()
    first.mkdir()
    assert default_vault_folder() == first  # an empty folder is still free
    (first / "vault.gfgv").write_text("{}")
    assert default_vault_folder().name == "Vault 2"  # a taken folder isn't reused


def test_the_vault_list_adds_finds_and_keeps_each_vaults_own_choices(vault, tmp_path) -> None:
    vaults = VaultList(tmp_path / "vaults.json")
    known = vaults.add(vault.folder)
    assert known.name == "Personal" and known.generation == 0  # the folder's name until it is unlocked
    assert vaults.add(vault.folder, "Diary").name == "Diary" and len(vaults.load()) == 1  # adding twice keeps one
    known = vaults.add(vault.folder)
    assert known.name == "Diary"  # a name learned at an unlock stays
    vaults.update(known.vault_id, name="Personal", generation=4)
    known = vaults.find("personal")
    assert known.generation == 4
    assert vaults.find("personal") == known and vaults.find(str(vault.folder)) == known
    vaults.update(known.vault_id, show_drive=True, auto_lock_minutes=5)
    assert vaults.find(known.vault_id).show_drive is True
    with pytest.raises(VaultError, match="no vault called"):
        vaults.find("Work")
    with pytest.raises(VaultError, match="isn't a vault"):
        vaults.add(tmp_path)
    vaults.remove(known.vault_id)
    assert vaults.load() == [] and vault.folder.exists()


def test_a_vault_that_locks_while_a_file_opens_leaves_no_copy(vault, tmp_path, monkeypatch) -> None:
    session = CopiesSession(vault, tmp_path / "Open")
    started, go = threading.Event(), threading.Event()
    export = vault.export

    def slow_export(*arguments, **options):
        started.set()
        go.wait(5)
        return export(*arguments, **options)
    monkeypatch.setattr(vault, "export", slow_export)
    failed = []

    def open_file() -> None:
        try:
            session.open("Docs/notes.txt")
        except VaultError as error:
            failed.append(str(error))
    opening = threading.Thread(target=open_file)
    opening.start()
    assert started.wait(5) and session.sync() == []  # the timer doesn't wait for it
    closing = threading.Thread(target=session.close)
    closing.start()
    while not session._closed:
        time.sleep(0.001)
    go.set()
    opening.join(5)
    closing.join(5)
    assert failed == ["stopped"] and not session.folder.exists()
    with pytest.raises(VaultError):
        session.open("Docs/notes.txt")
