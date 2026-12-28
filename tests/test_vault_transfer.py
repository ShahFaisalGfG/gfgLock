"""Adding files to a vault with Remove originals, and saving several out of it."""

import os
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from gfglock.core.format_v2 import KdfParams
from gfglock.core.vault.vault import Vault
from gfglock.services import vault_transfer
from gfglock.services.vault_transfer import add_sources, export_items

FAST = KdfParams(memory_kib=64, iterations=1, lanes=1)


@pytest.fixture
def vault(tmp_path: Path):
    unlocked, _key = Vault.create(tmp_path / "Vaults" / "Travel", "Travel", "pw", FAST)
    yield unlocked
    unlocked.close()


@pytest.fixture
def binned(monkeypatch):
    """The Recycle Bin, as a list."""
    gone: list[Path] = []

    def recycle(paths):
        for path in paths:
            gone.append(path)
            shutil.rmtree(path) if path.is_dir() else path.unlink()
        return []
    monkeypatch.setattr(vault_transfer.recycle, "recycle", recycle)
    return gone


def _make(folder: Path, **files: str) -> Path:
    for name, text in files.items():
        path = folder / name.replace("__", "/").replace("_txt", ".txt")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return folder


def _blobs(vault) -> list[Path]:
    return [path for path in (vault.folder / "data").rglob("*") if path.is_file()]


def test_originals_go_to_the_recycle_bin_once_they_are_in_the_vault(vault, binned, tmp_path) -> None:
    source = _make(tmp_path / "In", one_txt="1", trip__a_txt="a", trip__deep__b_txt="b")
    steps, used = [], []
    result = add_sources(vault, "New", [source / "one.txt", source / "trip"], True, (),
                         lambda done, total: steps.append((done, total)), lambda: used.append(1))
    assert (result.files, result.failed, result.kept) == (3, [], 0)
    assert binned == [source / "one.txt", source / "trip"] and list(source.iterdir()) == []
    assert steps == [(0, 2), (1, 2)] and used
    with vault.open_file("New/trip/deep/b.txt") as blob:
        assert blob.read(0, 10) == b"b"


def test_originals_stay_when_asked(vault, binned, tmp_path) -> None:
    source = _make(tmp_path / "In", one_txt="1")
    assert add_sources(vault, "", [source / "one.txt"], False).kept == 0
    assert binned == [] and (source / "one.txt").exists()


def test_an_original_that_changed_while_it_was_read_stays(vault, binned, tmp_path, monkeypatch) -> None:
    source = _make(tmp_path / "In", one_txt="1", trip__a_txt="a")
    add_file = vault.add_file

    def add_then_write(path, dest, *more):
        entry = add_file(path, dest, *more)
        path.write_text("written meanwhile")
        return entry
    monkeypatch.setattr(vault, "add_file", add_then_write)
    result = add_sources(vault, "", [source / "one.txt", source / "trip"], True)
    assert (result.files, result.kept) == (2, 2) and binned == []


def test_a_folder_that_gains_a_file_meanwhile_stays(vault, binned, tmp_path, monkeypatch) -> None:
    source = _make(tmp_path / "In", trip__a_txt="a")
    add_folder = vault.add_folder

    def add_then_gain(path, *more):
        added = add_folder(path, *more)
        (path / "late.txt").write_text("late")
        return added
    monkeypatch.setattr(vault, "add_folder", add_then_gain)
    assert add_sources(vault, "", [source / "trip"], True).kept == 1 and binned == []


def test_what_could_not_be_added_stays_and_the_rest_goes_on(vault, binned, tmp_path, monkeypatch) -> None:
    source = _make(tmp_path / "In", one_txt="1", two_txt="2")
    add_file = vault.add_file

    def refuse_one(path, *more):
        if path.name == "one.txt":
            raise PermissionError("in use")
        return add_file(path, *more)
    monkeypatch.setattr(vault, "add_file", refuse_one)
    result = add_sources(vault, "", [source / "one.txt", source / "two.txt", source / "gone.txt"], True)
    assert result.files == 1 and binned == [source / "two.txt"]
    assert result.failed == ["one.txt couldn't be added.", "gone.txt isn't there any more."]


def test_a_vaults_own_folder_and_the_folders_around_it_are_refused(vault, binned, tmp_path) -> None:
    result = add_sources(vault, "", [tmp_path / "Vaults", tmp_path / "Vaults" / "Travel",
                                     tmp_path / "Vaults" / "Travel" / "vault.gfgv"], True)
    assert result.files == 0 and len(result.failed) == 3 and binned == [] and vault.index.files() == []


def test_a_folder_with_another_vault_in_it_is_never_removed(vault, binned, tmp_path) -> None:
    other, _key = Vault.create(tmp_path / "Docs" / "Other", "Other", "pw", FAST)
    other.close()
    assert add_sources(vault, "", [tmp_path / "Docs"], True).kept == 1
    assert binned == [] and (tmp_path / "Docs" / "Other" / "vault.gfgv").exists()


@pytest.mark.skipif(os.name != "nt", reason="a junction needs Windows")
def test_a_folder_with_a_link_in_it_is_never_removed(vault, binned, tmp_path) -> None:
    source = _make(tmp_path / "In", trip__a_txt="a", elsewhere__b_txt="b")
    subprocess.run(["cmd", "/c", "mklink", "/J", str(source / "trip" / "link"), str(source / "elsewhere")],
                   check=True, capture_output=True)
    assert add_sources(vault, "", [source / "trip"], True).kept == 1 and binned == []


def test_files_on_an_open_vaults_drive_are_refused(vault, binned, tmp_path) -> None:
    source = _make(tmp_path / "In", one_txt="1") / "one.txt"
    result = add_sources(vault, "", [source], True, [source.drive.lower() or str(source.parent)])
    assert result.failed == ["one.txt is already in an open vault."] and binned == []


def test_several_files_and_folders_are_saved_out_with_free_names(vault, tmp_path) -> None:
    source = _make(tmp_path / "In", one_txt="1", trip__a_txt="a", trip__deep__b_txt="b")
    add_sources(vault, "", [source / "one.txt", source / "trip"], False)
    vault.make_folder("trip/empty")
    out = _make(tmp_path / "Out", one_txt="mine", trip__x_txt="mine")
    made, failed = export_items(vault, ["one.txt", "trip", "trip/a.txt", "gone.txt"], out)
    assert failed == 1 and {path.name for path in made} == {"one (2).txt", "trip (2)"}
    assert (out / "one.txt").read_text() == "mine" and (out / "one (2).txt").read_text() == "1"
    assert (out / "trip (2)" / "deep" / "b.txt").read_text() == "b" and (out / "trip (2)" / "empty").is_dir()


def test_an_original_edited_while_the_others_are_added_stays(vault, binned, tmp_path) -> None:
    source = _make(tmp_path / "In", one_txt="1", two_txt="2")

    def step(done: int, _total: int) -> None:
        if done == 1:
            (source / "one.txt").write_text("a later edit")
    result = add_sources(vault, "", [source / "one.txt", source / "two.txt"], True, (), step)
    assert (result.files, result.kept) == (2, 1) and binned == [source / "two.txt"]


def test_a_vault_that_locks_takes_nothing_more_and_the_rest_stays(vault, binned, tmp_path) -> None:
    source = _make(tmp_path / "In", one_txt="1", two_txt="2", three_txt="3")
    asked = []

    def stop() -> bool:  # locked while two.txt is read
        asked.append(1)
        return len(asked) > 3
    result = add_sources(vault, "", [source / name for name in ("one.txt", "two.txt", "three.txt")], True, stop=stop)
    assert (result.files, result.failed, result.stopped) == (1, [], True)
    assert binned == [source / "one.txt"] and [entry.name for entry in vault.index.files()] == ["one.txt"]
    assert len(_blobs(vault)) == 1  # nothing of two.txt is left


def test_a_closed_vault_takes_no_file_so_its_original_stays(vault, binned, tmp_path) -> None:
    """Whoever unlocks it next writes the same list of files; two writers would lose entries."""
    source = _make(tmp_path / "In", one_txt="1")
    vault.close()
    result = add_sources(vault, "", [source / "one.txt"], True)
    assert result.failed == ["one.txt couldn't be added."] and binned == []
    assert _blobs(vault) == []


@pytest.mark.skipif(os.name != "nt", reason="a junction needs Windows")
def test_a_link_is_refused_without_following_it(vault, binned, tmp_path) -> None:
    source = _make(tmp_path / "In", elsewhere__b_txt="b")
    subprocess.run(["cmd", "/c", "mklink", "/J", str(source / "link"), str(source / "elsewhere")],
                   check=True, capture_output=True)
    assert add_sources(vault, "", [source / "link"], True).failed == ["link is a link. Add what it leads to."]


def _count_pushes(monkeypatch) -> list[int]:
    pushes: list[int] = []
    real = os.fsync
    monkeypatch.setattr(os, "fsync", lambda number: (pushes.append(number), real(number))[1])
    return pushes


def test_many_files_reach_the_disk_with_one_push_each_and_one_for_the_list(vault, binned, tmp_path, monkeypatch) -> None:
    source = _make(tmp_path / "many", **{f"n{number}": "text" for number in range(20)})
    pushes = _count_pushes(monkeypatch)
    result = add_sources(vault, "", [source], remove_originals=True)
    assert result.files == 20 and binned == [source]
    assert len(pushes) <= 20 + 2  # the folder's own entry may add one


def test_originals_stay_when_the_list_of_files_does_not_reach_the_disk(vault, binned, tmp_path, monkeypatch) -> None:
    source = _make(tmp_path / "many", a="text")

    def refuse() -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(vault.index, "_push", refuse)
    result = add_sources(vault, "", [source], remove_originals=True)
    assert result.failed and binned == [] and source.is_dir()


def test_another_threads_change_is_pushed_at_once_while_files_are_added(vault, monkeypatch) -> None:
    pushes = _count_pushes(monkeypatch)
    with vault.index.gather():
        vault.make_folder("mine")
        assert pushes == []
        other = threading.Thread(target=vault.make_folder, args=("theirs",))
        other.start()
        other.join()
        assert len(pushes) == 1
