"""The open vaults: unlocking off the UI thread, the auto-lock and its warning, and locking for Windows."""

import subprocess
import sys
import textwrap
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QApplication

from gfglock.core.format_v2 import KdfParams
from gfglock.core.vault.registry import VaultList
from gfglock.core.vault.vault import Vault
from gfglock.services import vault_drive
from gfglock.controllers.vaults_ctrl import VaultsController, extend_text
from gfglock.services.vaults import VaultService
from gfglock.utils.settings import get_default_settings, save_settings

FAST = KdfParams(memory_kib=64, iterations=1, lanes=1)


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def age(opened, seconds: float) -> None:
    """Make an open vault look unused for `seconds` longer."""
    opened.opened_at -= seconds
    opened.deadline -= seconds
    if opened.copies is not None:
        opened.copies.last_activity -= seconds


def wait_for(condition, timeout: float = 10.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        if condition():
            return True
        time.sleep(0.02)
    return False


@pytest.fixture
def service(qapp, tmp_path: Path):
    settings = get_default_settings()
    settings["vaults"]["open_mode"] = "copies"
    save_settings(settings)
    unlocked, _recovery = Vault.create(tmp_path / "Personal", "Personal", "pw", FAST)
    unlocked.close()
    vault_list = VaultList(tmp_path / "vaults.json")
    known = vault_list.add(tmp_path / "Personal")
    svc = VaultService(vault_list, tmp_path / "Open")
    events: list[tuple] = []
    for name in ("unlocked", "unlockFailed", "lockWarning", "lockWaiting", "locked", "notice"):
        getattr(svc, name).connect(lambda *args, n=name: events.append((n, *args)))
    yield svc, known.vault_id, events
    svc.shutdown()


def test_a_vault_unlocks_in_the_background_and_a_wrong_password_says_so(service) -> None:
    svc, vault_id, events = service
    svc.unlock(vault_id, "wrong")
    assert wait_for(lambda: any(e[0] == "unlockFailed" for e in events))
    assert ("unlockFailed", vault_id, "Wrong password.") in events and not svc.is_open(vault_id)
    svc.unlock(vault_id, "pw")
    assert wait_for(lambda: svc.is_open(vault_id))
    opened = svc.get(vault_id)
    assert opened is not None and opened.mode == "copies" and opened.minutes == 60


def test_an_unlock_learns_the_name_and_an_older_copy_of_the_vault_is_reported(service, tmp_path) -> None:
    svc, vault_id, events = service
    svc.vault_list.update(vault_id, name="Folder name")  # as after Add existing vault
    svc.unlock(vault_id, "pw")
    assert wait_for(lambda: svc.is_open(vault_id))
    svc.lock(vault_id)
    known = svc.vault_list.find(vault_id)
    assert known.name == "Personal" and known.generation == 1  # saved once, when it was created
    backup = {p.name: p.read_bytes() for p in (tmp_path / "Personal").glob("index.gfgvi*")}
    svc.unlock(vault_id, "pw")
    assert wait_for(lambda: svc.is_open(vault_id))
    svc.get(vault_id).vault.make_folder("New")
    svc.lock(vault_id)
    for name, data in backup.items():  # the vault put back from the earlier copy
        (tmp_path / "Personal" / name).write_bytes(data)
    (tmp_path / "Personal" / "index.gfgvi.journal").unlink(missing_ok=True)
    events.clear()
    svc.unlock(vault_id, "pw")
    assert wait_for(lambda: svc.is_open(vault_id))
    assert any(e[0] == "notice" and "older copy" in e[1] for e in events)


def test_the_warning_comes_before_the_auto_lock_and_keep_open_buys_one_more_period(service) -> None:
    svc, vault_id, events = service
    svc.unlock(vault_id, "pw")
    assert wait_for(lambda: svc.is_open(vault_id))
    opened = svc.get(vault_id)
    assert opened is not None
    age(opened, 59 * 60)  # an hour less a minute since it was last used
    svc.tick()
    assert [e for e in events if e[0] == "lockWarning"] == [("lockWarning", vault_id, pytest.approx(60, abs=2))]
    svc.extend(vault_id)  # one more hour on top of the minute left
    left = opened.seconds_left(time.monotonic())
    assert left == pytest.approx(60 + 3600, abs=3)
    svc.tick()
    assert svc.is_open(vault_id)
    age(opened, 61 * 60)
    svc.tick()
    assert not svc.is_open(vault_id) and ("locked", vault_id) in events


def test_keep_open_adds_a_period_each_time_and_says_how_much(service) -> None:
    svc, vault_id, _events = service
    svc.unlock(vault_id, "pw")
    assert wait_for(lambda: svc.is_open(vault_id))
    opened = svc.get(vault_id)
    assert opened is not None
    age(opened, 60)  # 59 minutes left
    svc.extend(vault_id)
    svc.extend(vault_id)
    left = opened.seconds_left(time.monotonic())
    assert left == pytest.approx(59 * 60 + 2 * 3600, abs=3)
    assert extend_text(60, 59 * 60 + 5) == "Keep open 1 more hour (locks in 1 h 59 min)"
    assert extend_text(5, 70) == "Keep open 5 more minutes (locks in 6 min)"
    assert extend_text(120, 3600) == "Keep open 2 more hours (locks in 3 h)"


def test_never_means_no_auto_lock(service) -> None:
    svc, vault_id, _events = service
    svc.vault_list.update(vault_id, auto_lock_minutes=0)
    svc.unlock(vault_id, "pw")
    assert wait_for(lambda: svc.is_open(vault_id))
    opened = svc.get(vault_id)
    assert opened is not None
    age(opened, 24 * 3600)
    svc.tick()
    assert svc.is_open(vault_id)


def test_windows_locking_locks_every_vault_unless_turned_off(service) -> None:
    svc, vault_id, _events = service
    svc.unlock(vault_id, "pw")
    assert wait_for(lambda: svc.is_open(vault_id))
    settings = get_default_settings()
    settings["vaults"]["lock_on_session"] = False
    save_settings(settings)
    svc.lock_all_for_session()
    assert svc.is_open(vault_id)
    settings["vaults"]["lock_on_session"] = True
    save_settings(settings)
    svc.lock_all_for_session()
    assert not svc.is_open(vault_id)


@pytest.mark.skipif(not vault_drive.winfsp_installed(), reason="WinFsp isn't installed")
def test_locking_waits_for_files_open_on_the_drive_unless_forced(service) -> None:
    svc, vault_id, events = service
    svc.vault_list.update(vault_id, open_mode="drive")
    svc.unlock(vault_id, "pw")
    assert wait_for(lambda: svc.is_open(vault_id))
    opened = svc.get(vault_id)
    assert opened is not None and opened.drive is not None
    # Another process holds a file open on the drive, as a program would; this process serves the drive
    # and must not use it itself (see services/vault_drive.py).
    path = Path(opened.drive.mount_point + "\\") / "note.txt"
    child = subprocess.Popen([sys.executable, "-c", textwrap.dedent(f"""
        import sys
        handle = open({str(path)!r}, "w+b")
        handle.write(b"y")
        print("open", flush=True)
        sys.stdin.readline()
        handle.close()
    """)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert child.stdout is not None and child.stdout.readline().strip() == "open"
        assert svc.lock(vault_id) is False and ("lockWaiting", vault_id, 1) in events
        assert child.stdin is not None
        child.stdin.write("\n")
        child.stdin.flush()
        child.wait(timeout=60)
    finally:
        if child.poll() is None:
            child.kill()
    assert wait_for(lambda: (svc.tick(), not svc.is_open(vault_id))[1])


def test_a_vault_can_close_open_files_instead_of_waiting(service) -> None:
    """The vault's own switch, off by default, applies to a lock that is already waiting too."""
    svc, vault_id, events = service
    svc.unlock(vault_id, "pw")
    assert wait_for(lambda: svc.is_open(vault_id))
    opened = svc.get(vault_id)
    assert opened is not None and not opened.known.close_files
    opened.drive = SimpleNamespace(letter="V", open_file_count=lambda: 1, last_activity=time.monotonic(), unmount=lambda: None)
    assert svc.lock(vault_id) is False and ("lockWaiting", vault_id, 1) in events
    controller = VaultsController(svc)
    controller.setCloseFiles(vault_id, True)
    assert svc.vault_list.load()[0].close_files and controller.vaults[0]["closeFiles"]
    svc.tick()
    assert not svc.is_open(vault_id)
    svc.unlock(vault_id, "pw")
    assert wait_for(lambda: svc.is_open(vault_id))
    opened = svc.get(vault_id)
    assert opened is not None and opened.known.close_files
    opened.drive = SimpleNamespace(letter="V", open_file_count=lambda: 1, last_activity=time.monotonic(), unmount=lambda: None)
    assert svc.lock(vault_id)


def test_command_line_requests_unlock_lock_and_report_wrong_passwords(service) -> None:
    svc, vault_id, _events = service
    controller = VaultsController(svc)
    answers: list[dict] = []
    controller.handle_request({"action": "unlock", "vault_id": vault_id, "password": "nope"}, answers.append)
    assert wait_for(lambda: answers)
    assert answers.pop() == {"ok": False, "error": "wrong_password", "message": "Wrong password."}
    controller.handle_request({"action": "unlock", "vault_id": vault_id, "password": "pw"}, answers.append)
    assert wait_for(lambda: answers)
    answer = answers.pop()
    assert answer["ok"] and answer["open"] and answer["mode"] == "copies"
    # Already open: the state goes only to the right password.
    controller.handle_request({"action": "unlock", "vault_id": vault_id, "password": "nope"}, answers.append)
    assert wait_for(lambda: answers) and answers.pop()["error"] == "wrong_password"
    controller.handle_request({"action": "unlock", "vault_id": vault_id, "password": "pw"}, answers.append)
    assert wait_for(lambda: answers) and answers.pop()["message"] == "It was already open."
    controller.handle_request({"action": "status"}, answers.append)
    assert answers.pop()["vaults"][0]["vault_id"] == vault_id
    controller.handle_request({"action": "lock", "vault_id": "all"}, answers.append)
    assert answers.pop()["locked"] == [vault_id] and not svc.is_open(vault_id)
    controller.handle_request({"action": "unlock", "vault_id": "unknown"}, answers.append)
    assert answers.pop()["error"] == "not_found"


def test_a_vault_whose_header_cant_be_read_shows_why_without_breaking_the_list(service, tmp_path) -> None:
    svc, vault_id, _events = service
    header = tmp_path / "Personal" / "vault.gfgv"
    header.write_text(header.read_text(encoding="utf-8").replace('"version": 2', '"version": 1'), encoding="utf-8")
    rows = VaultsController(svc).vaults
    assert [(r["vaultId"], r["state"]) for r in rows] == [(vault_id, "missing")]
    assert "early test version" in rows[0]["detail"] and rows[0]["canDelete"]  # it can still be deleted


def test_lock_all_locks_every_open_vault(service) -> None:
    svc, vault_id, _events = service
    svc.unlock(vault_id, "pw")
    assert wait_for(lambda: svc.is_open(vault_id))
    VaultsController(svc).lockAll()
    assert wait_for(lambda: not svc.is_open(vault_id))


def test_deleting_a_vault_sends_its_folder_to_the_recycle_bin_and_takes_it_off_the_list(service, tmp_path,
                                                                                      monkeypatch) -> None:
    import shutil

    from gfglock.controllers import vaults_ctrl

    svc, vault_id, events = service
    binned = []
    monkeypatch.setattr(vaults_ctrl.recycle, "to_recycle_bin", lambda path: binned.append(path) or shutil.rmtree(path) or True)
    controller = vaults_ctrl.VaultsController(svc)
    svc.unlock(vault_id, "pw")
    assert wait_for(lambda: svc.is_open(vault_id))
    assert controller.vaults[0]["canDelete"]
    controller.deleteVault(vault_id)
    assert wait_for(lambda: binned and not controller.vaults)
    assert binned == [tmp_path / "Personal"] and not svc.is_open(vault_id) and svc.vault_list.load() == []


def test_a_listed_folder_that_isnt_a_vault_is_never_deleted(service, tmp_path, monkeypatch) -> None:
    from gfglock.controllers import vaults_ctrl

    svc, vault_id, _events = service
    binned = []
    monkeypatch.setattr(vaults_ctrl.recycle, "to_recycle_bin", binned.append)
    (tmp_path / "Personal" / "vault.gfgv").unlink()  # the list now points at a folder that isn't a vault
    controller = vaults_ctrl.VaultsController(svc)
    notices = []
    controller.notice.connect(notices.append)
    assert not controller.vaults[0]["canDelete"]
    controller.deleteVault(vault_id)
    assert binned == [] and "isn't a vault" in notices[0]
