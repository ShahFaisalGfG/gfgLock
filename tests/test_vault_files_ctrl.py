"""The open vault's files on the Vaults tab: folders, filters, pictures, and actions on several at once."""

import threading
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QCoreApplication, QUrl
from PySide6.QtWidgets import QApplication

from gfglock.controllers import vault_files_ctrl
from gfglock.controllers.vault_files_ctrl import VaultFilesController, added_text, date_text, length_text
from gfglock.controllers.vaults_ctrl import VaultsController
from gfglock.core.format_v2 import KdfParams
from gfglock.core.vault.registry import VaultList
from gfglock.core.vault.vault import Vault
from gfglock.services import vault_drive, vault_transfer
from gfglock.services.vault_pictures import Picture
from gfglock.services.vault_transfer import Added
from gfglock.services.vaults import VaultService
from gfglock.utils.settings import get_default_settings, save_settings

FAST = KdfParams(memory_kib=64, iterations=1, lanes=1)


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def wait_for(condition, timeout: float = 60.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        if condition():
            return True
        time.sleep(0.01)
    return False


def _settings(**vaults) -> None:
    settings = get_default_settings()
    settings["vaults"].update(vaults)
    save_settings(settings)


@pytest.fixture
def files(qapp, tmp_path: Path, monkeypatch):
    """The files of an open vault: Notes.txt, and Clip.mp4 and Song.mp3 in Trips."""
    _settings()
    monkeypatch.setattr(vault_drive, "can_mount", lambda: False)
    monkeypatch.setattr(vault_files_ctrl, "picture_for", lambda _vault, entry, _kind: Picture("data:" + entry.path, 65))
    vault, _key = Vault.create(tmp_path / "Travel", "Travel", "pw", FAST)
    (tmp_path / "x").write_bytes(b"data")
    for path in ("Notes.txt", "Trips/Clip.mp4", "Trips/Song.mp3"):
        vault.add_file(tmp_path / "x", path)
    service = VaultService(VaultList(tmp_path / "vaults.json"), tmp_path / "Open")
    controller = VaultFilesController(VaultsController(service))
    controller.notices = []  # type: ignore[attr-defined]
    controller.notice.connect(controller.notices.append)  # type: ignore[attr-defined]
    service.adopt(vault)
    controller.open(vault.vault_id)
    yield controller
    controller.shutdown()
    service.shutdown()


def _names(files) -> list[str]:
    return [row["name"] for row in files.model.rows()]


def _notice(files) -> str:
    assert wait_for(lambda: files.notices)
    return files.notices.pop(0)


def test_folders_open_and_lead_back_to_the_list_of_vaults(files) -> None:
    assert _names(files) == ["Trips", "Notes.txt"] and files.trail == ["Travel"]
    files.openItem("Trips")
    assert _names(files) == ["Clip.mp4", "Song.mp3"] and files.trail == ["Travel", "Trips"]
    files.up()
    assert files.trail == ["Travel"]
    files.up()
    assert files.vaultId == "" and files.model.count == 0 and files.trail == []


def test_a_kind_or_a_search_says_which_folder_each_file_is_in(files) -> None:
    files.setKind("video")
    assert [(row["name"], row["place"]) for row in files.model.rows()] == [("Clip.mp4", "Trips")]
    files.setKind("")
    files.setQuery("song")
    assert files.paths() == ["Trips/Song.mp3"]
    files.openItem("Trips")  # into a folder, the search ends
    assert files.query == "" and _names(files) == ["Clip.mp4", "Song.mp3"]


def test_the_list_follows_the_settings_and_changes_made_elsewhere(files, tmp_path) -> None:
    vault = files._opened().vault
    vault.add_file(tmp_path / "x", ".hidden")
    files.look()
    assert ".hidden" not in _names(files)
    _settings(show_hidden=True)
    files.look()
    assert ".hidden" in _names(files)
    files.openItem("Trips")
    vault.remove("Trips")  # on the drive, say
    files.look()
    assert files.trail == ["Travel"] and "Trips" not in _names(files)


def test_a_vault_that_locks_shows_nothing_more(files) -> None:
    files._service.lock(files.vaultId, True)
    assert files.vaultId == "" and files.model.count == 0


def test_pictures_are_made_for_the_rows_in_view_and_stay_until_the_vault_is_left(files, monkeypatch) -> None:
    files.wantPicture("Notes.txt")
    files.openItem("Trips")
    for path in files.paths():
        files.wantPicture(path)
    assert wait_for(lambda: all(row["picture"] for row in files.model.rows()))
    assert files.model.get(0)["picture"] == "data:Trips/Clip.mp4" and files.model.get(0)["length"] == "1:05"
    assert "Notes.txt" not in files._pictures
    files.setQuery("clip")  # the rows that stay keep theirs
    assert files.model.get(0)["picture"] == "data:Trips/Clip.mp4"
    files.up()
    monkeypatch.setattr(vault_files_ctrl, "picture_for", None)  # a folder opened again shows them at once
    files.openItem("Trips")
    assert all(row["picture"] for row in files.model.rows())
    files.close()
    assert not files._pictures


def test_a_file_that_breaks_the_reader_keeps_its_icon_and_the_next_gets_its_turn(files, monkeypatch) -> None:
    def broken(_vault, entry, _kind):
        if entry.name == "Song.mp3":
            raise IndexError("cut short")
        return Picture("data:" + entry.path)
    monkeypatch.setattr(vault_files_ctrl, "picture_for", broken)
    monkeypatch.setattr(vault_files_ctrl, "_WORKERS", 1)
    files.openItem("Trips")
    for path in files.paths():
        files.wantPicture(path)
    assert wait_for(lambda: len(files._pictures) == 2)
    assert [bool(row["picture"]) for row in files.model.rows()] == [True, False]


def test_only_so_many_pictures_stay_in_memory(files, monkeypatch) -> None:
    monkeypatch.setattr(vault_files_ctrl, "_KEPT", 1)
    files.openItem("Trips")
    for path in files.paths():
        files.wantPicture(path)
    assert wait_for(lambda: not files._making and not files._wanted)
    assert len(files._pictures) == 1 and sum(bool(row["picture"]) for row in files.model.rows()) == 1


def test_added_files_go_to_the_recycle_bin_unless_preferences_keep_them(files, tmp_path, monkeypatch) -> None:
    binned = []
    monkeypatch.setattr(vault_transfer.recycle, "recycle", lambda paths: binned.extend(paths) or [])
    for name in ("a.txt", "b.txt"):
        (tmp_path / name).write_text(name)
    files.openItem("Trips")
    files.addFiles([QUrl.fromLocalFile(str(tmp_path / "a.txt"))])
    assert _notice(files) == "Moved 1 file to Travel." and binned == [tmp_path / "a.txt"]
    assert "Trips/a.txt" in files.paths() and files.workText == ""
    _settings(remove_originals=False)
    files.addFiles([QUrl.fromLocalFile(str(tmp_path / "b.txt")).toString()])
    assert _notice(files) == "Added 1 file to Travel." and len(binned) == 1


def test_files_are_added_to_an_open_vault_on_the_list(files, tmp_path) -> None:
    """At its top, also while a folder of it shows; a locked or unknown vault takes nothing."""
    _settings(remove_originals=False)
    (tmp_path / "Plans").mkdir()
    (tmp_path / "Plans" / "a.txt").write_text("a")
    vault_id = files.vaultId
    files.openItem("Trips")
    files.addTo(vault_id, [QUrl.fromLocalFile(str(tmp_path / "Plans"))])
    assert _notice(files) == "Added 1 file to Travel."
    assert files._opened().vault.index.get("Plans/a.txt") is not None and files.trail == ["Travel", "Trips"]
    files.addTo("unknown", [QUrl.fromLocalFile(str(tmp_path / "Plans"))])
    assert files.notices == [] and files.workText == ""  # _notice took the only one


def test_the_vault_shows_as_busy_until_every_job_is_done(files, monkeypatch) -> None:
    gate = threading.Event()
    monkeypatch.setattr(vault_files_ctrl, "add_sources", lambda *_args: gate.wait(10) and Added(1))
    files.addFiles(["a"])
    files.addFiles(["b"])
    assert files._vaults.vaults[0]["state"] == "busy" and wait_for(lambda: files.workText == "Adding...")
    gate.set()
    assert wait_for(lambda: len(files.notices) == 2) and files._vaults.vaults[0]["state"] == "open"


def test_an_unexpected_error_is_told_and_leaves_the_vault_usable(files, monkeypatch) -> None:
    def fail(*_args):
        raise RuntimeError("no")
    monkeypatch.setattr(vault_files_ctrl, "add_sources", fail)
    files.addFiles(["a"])
    assert "log" in _notice(files) and files._vaults.vaults[0]["state"] == "open"


def test_several_are_saved_out_and_deleted_at_once(files, tmp_path) -> None:
    (tmp_path / "Out").mkdir()
    files.exportItems(["Notes.txt", "Trips"], QUrl.fromLocalFile(str(tmp_path / "Out")).toString())
    assert _notice(files) == "Saved 2 items."
    assert (tmp_path / "Out" / "Trips" / "Clip.mp4").read_bytes() == b"data"
    files.deleteItems(["Trips", "Trips/Clip.mp4"])
    assert _notice(files) == "Deleted 2 files from Travel." and _names(files) == ["Notes.txt"]


def test_renaming_and_new_folders_say_why_they_fail(files) -> None:
    assert files.newFolder(" Plans ") == "" and "Plans" in _names(files)
    assert files.renameItem("Notes.txt", "Plans") == "Plans is already there."
    assert files.renameItem("Notes.txt", "Ideas.txt") == "" and "Ideas.txt" in _names(files)
    assert "can't be used" in files.newFolder("a?b")


def test_a_file_opens_with_a_chosen_app(files, monkeypatch) -> None:
    """From the drive by its path there, else as a temporary copy."""
    chosen: list[str] = []
    monkeypatch.setattr(vault_files_ctrl, "choose_app", chosen.append)
    files.openItemWith("Trips/Clip.mp4")
    assert wait_for(lambda: chosen) and Path(chosen[0]).name == "Clip.mp4"
    files._opened().drive = SimpleNamespace(mount_point="V:", letter="V", open_file_count=lambda: 0,
                                            share=lambda path: "V:\\" + path.replace("/", "\\"),
                                            last_activity=time.monotonic(), unmount=lambda: None)
    files.openItemWith("Trips/Clip.mp4")
    assert chosen[1] == "V:\\Trips\\Clip.mp4"


@pytest.mark.parametrize(("result", "removed", "text"), [
    (Added(3), True, "Moved 3 files to Travel."),
    (Added(3), False, "Added 3 files to Travel."),
    (Added(3, kept=1), True, "Added 3 files to Travel. The original couldn't be removed."),
    (Added(3, kept=2), True, "Added 3 files to Travel. 2 originals couldn't be removed."),
    (Added(0, ["a couldn't be added."]), True, "a couldn't be added."),
    (Added(1, ["a", "b"]), True, "Moved 1 file to Travel. 2 items couldn't be added."),
])
def test_the_notice_after_adding(result, removed, text) -> None:
    assert added_text(result, "Travel", removed) == text


def test_lengths_read_as_players_show_them() -> None:
    assert [length_text(value) for value in (0, 5, 65.4, 3727)] == ["", "0:05", "1:05", "1:02:07"]


def test_locking_stops_an_add_and_loses_nothing(files, tmp_path, monkeypatch) -> None:
    """Every original is in the vault or still in its folder, also when the vault is unlocked again at once."""
    gone: list[str] = []
    monkeypatch.setattr(vault_transfer.recycle, "recycle", lambda paths: gone.extend(p.name for p in paths) or [])
    sources = []
    for number in range(40):
        sources.append(tmp_path / f"{number}.bin")
        sources[-1].write_bytes(bytes(1000))
    vault = files._opened().vault
    files.addFiles([str(path) for path in sources])
    assert wait_for(lambda: len(vault.index.files()) > 5)
    files._service.lock(vault.vault_id, force=True)
    again = Vault.open(vault.folder).unlock("pw")
    listed = {entry.name for entry in again.index.files()}
    again.close()
    assert "locked before the rest was added" in _notice(files)
    assert 0 < len(gone) < len(sources) and set(gone) <= listed


def test_nothing_is_saved_onto_an_open_vaults_drive(files, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(files, "_drives", lambda: [str(tmp_path)])
    files.exportItems(["Notes.txt"], str(tmp_path))
    assert _notice(files) == "That folder is in an open vault. Choose another one."


def test_odd_names_and_old_dates_are_listed(files, tmp_path) -> None:
    vault = files._opened().vault
    for name in ("\u2460", "1\u00b23.txt", "1.txt"):
        vault.add_file(tmp_path / "x", name)
    vault.index.put(replace(vault.index.get("1.txt"), mtime_ns=-86_400_000_000_000 * 400))
    files.look()
    assert {"\u2460", "1\u00b23.txt", "1.txt"} <= set(_names(files))
    assert date_text(-86_400_000_000_000 * 400)[-4:] == "1968" and date_text(10 ** 30) == ""


def test_only_an_unlock_from_this_window_opens_the_vaults_files(files) -> None:
    vault_id, vaults, answers = files.vaultId, files._vaults, []
    files.close()
    files._service.lock(vault_id)
    vaults.handle_request({"action": "unlock", "vault_id": vault_id, "password": "pw"}, answers.append)
    assert wait_for(lambda: answers) and answers[0]["open"] and files.vaultId == ""
    files._service.lock(vault_id)
    vaults.unlock(vault_id, "pw")
    assert wait_for(lambda: files.vaultId == vault_id)
