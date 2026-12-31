"""The open vaults: unlocking off the UI thread, the auto-lock and its warning, and locking for Windows."""

import os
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
from gfglock.core.vault.copies import CopiesSession
from gfglock.core.vault.registry import VaultList
from gfglock.core.vault.vault import Vault
from gfglock.services import vault_drive
from gfglock.controllers.vaults_ctrl import VaultsController, extend_text
from gfglock.services.vaults import VaultService
from gfglock.utils.settings import get_default_settings, load_settings, save_settings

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


def wait_for(condition, timeout: float = 60.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        if condition():
            return True
        time.sleep(0.02)
    return False


WINFSP = vault_drive.can_mount()


@pytest.fixture
def service(qapp, tmp_path: Path, monkeypatch):
    """A listed, locked vault, opened with temporary copies unless a test puts WinFsp back."""
    monkeypatch.setattr(vault_drive, "can_mount", lambda: False)
    save_settings(get_default_settings())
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


def test_the_warning_comes_before_the_auto_lock_and_extending_buys_one_more_period(service) -> None:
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
    age(opened, 61 * 60 + 1)  # past the deadline, whatever the clock rounds to
    svc.tick()
    assert not svc.is_open(vault_id) and ("locked", vault_id) in events


def test_extending_adds_a_period_each_time_and_says_how_much(service) -> None:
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
    assert extend_text(60) == "Extend by 1 hour" and extend_text(120) == "Extend by 2 hours"
    assert extend_text(5) == "Extend by 5 minutes"


def test_an_open_vault_follows_the_setting_when_something_else_changes_it(service) -> None:
    svc, vault_id, _events = service
    svc.unlock(vault_id, "pw")
    assert wait_for(lambda: svc.is_open(vault_id))
    opened = svc.get(vault_id)
    assert opened is not None and opened.minutes == 60
    settings = load_settings()
    settings["vaults"]["auto_lock_minutes"] = 5  # `gfglock settings set` writes the file, and no more
    save_settings(settings)
    svc.tick()
    left = opened.seconds_left(time.monotonic())
    assert opened.minutes == 5 and left is not None and 290 < left <= 300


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


@pytest.mark.skipif(not WINFSP, reason="WinFsp isn't installed")
def test_locking_waits_for_files_open_on_the_drive_unless_forced(service, monkeypatch) -> None:
    svc, vault_id, events = service
    monkeypatch.setattr(vault_drive, "can_mount", lambda: True)
    svc.vault_list.update(vault_id, show_drive=True)
    svc.unlock(vault_id, "pw")
    assert wait_for(lambda: svc.is_open(vault_id))
    opened = svc.get(vault_id)
    assert opened is not None and opened.drive is not None
    # Another process holds a file open on the drive, as a program would; this process serves the drive
    # and must not use it itself (see services/vault_drive.py).
    path = Path(opened.drive.root) / "note.txt"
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
    opened.drive = SimpleNamespace(letter="V", shown_at="V:", shows_everything=True, access=None, open_file_count=lambda: 1, last_activity=time.monotonic(), unmount=lambda: None)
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
    opened.drive = SimpleNamespace(letter="V", shown_at="V:", shows_everything=True, access=None, open_file_count=lambda: 1, last_activity=time.monotonic(), unmount=lambda: None)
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
    # It locks while the password is checked: it is unlocked again, not called open.
    controller.handle_request({"action": "unlock", "vault_id": vault_id, "password": "pw"}, answers.append)
    svc.lock(vault_id)
    assert wait_for(lambda: answers) and answers.pop()["open"] and svc.is_open(vault_id)
    controller.handle_request({"action": "status"}, answers.append)
    assert answers.pop()["vaults"][0]["vault_id"] == vault_id
    controller.handle_request({"action": "lock", "vault_id": "all"}, answers.append)
    assert answers.pop()["locked"] == [vault_id] and not svc.is_open(vault_id)
    controller.handle_request({"action": "unlock", "vault_id": "unknown"}, answers.append)
    assert answers.pop()["error"] == "not_found"


def test_without_a_window_a_vault_locks_with_the_program_it_was_opened_for(service) -> None:
    svc, vault_id, _events = service
    controller, answers = VaultsController(svc), []
    controller.hold_quietly(True)
    assert controller.idle
    program = subprocess.Popen([getattr(sys, "_base_executable", sys.executable), "-c", "input()"], stdin=subprocess.PIPE)
    try:
        request = {"action": "unlock", "vault_id": vault_id, "password": "pw", "share_with": program.pid}
        controller.handle_request(request, answers.append)
        assert not controller.idle and wait_for(lambda: answers)
        assert answers.pop()["ok"] and not controller.idle
        svc.lock_abandoned()
        assert svc.is_open(vault_id)
    finally:
        program.communicate(b"\n", timeout=60)
    controller.notice.emit("Something to say.")
    controller.handle_request({"action": "status"}, answers.append)
    assert not answers[-1]["window"] and answers[-1]["notices"] == ["Something to say."]
    controller.handle_request({"action": "status"}, answers.append)
    assert answers[-1]["notices"] == []  # said once
    svc.lock_abandoned()
    assert not svc.is_open(vault_id) and controller.idle
    controller.hold_quietly(False)
    controller.handle_request({"action": "status"}, answers.append)
    assert answers[-1]["window"]


def test_a_vault_someone_else_opened_too_stays_when_the_program_ends(service) -> None:
    svc, vault_id, _events = service
    controller, answers = VaultsController(svc), []
    program = subprocess.Popen([getattr(sys, "_base_executable", sys.executable), "-c", "input()"], stdin=subprocess.PIPE)
    try:
        for guest in (program.pid, 0):
            controller.handle_request({"action": "unlock", "vault_id": vault_id, "password": "pw", "share_with": guest}, answers.append)
            assert wait_for(lambda: answers) and answers.pop()["ok"]
    finally:
        program.communicate(b"\n", timeout=60)
    svc.lock_abandoned()
    assert svc.is_open(vault_id)


def test_what_an_answer_says_is_not_told_again_as_a_notice(service, monkeypatch) -> None:
    svc, vault_id, _events = service
    controller, answers = VaultsController(svc), []
    controller.hold_quietly(True)
    svc.unlock(vault_id, "pw")
    assert wait_for(lambda: svc.is_open(vault_id))
    monkeypatch.setattr(controller, "_sees_all", lambda *_: True)
    controller.handle_request({"action": "password", "vault_id": vault_id, "password": "pw", "new_password": "another"}, answers.append)
    assert answers.pop()["ok"]

    def waits(vault: str, _force: bool = False) -> bool:
        svc.lockWaiting.emit(vault, 1)
        return False
    monkeypatch.setattr(svc, "lock", waits)
    controller.handle_request({"action": "lock", "vault_id": vault_id}, answers.append)
    assert answers.pop()["waiting"] == [vault_id]
    controller.handle_request({"action": "status"}, answers.append)
    assert answers.pop()["notices"] == []


def test_only_a_program_with_the_password_changes_an_open_vaults_kind_or_password(service) -> None:
    svc, vault_id, _events = service
    controller, answers = VaultsController(svc), []
    svc.unlock(vault_id, "pw")
    assert wait_for(lambda: svc.is_open(vault_id))
    for request in ({"action": "kind", "on": True}, {"action": "password", "password": "pw", "new_password": "another"}):
        controller.handle_request(request | {"vault_id": vault_id, "asker": os.getpid()}, answers.append)
        assert answers.pop()["error"] == "not_allowed"
    controller.handle_request({"action": "extend", "vault_id": vault_id}, answers.append)
    assert answers[-1]["ok"] and answers.pop()["seconds_left"] > 3600
    controller.handle_request({"action": "extend", "vault_id": "gone"}, answers.append)
    assert not answers.pop()["ok"]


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


def test_only_a_password_typed_in_the_window_opens_the_drive(service, monkeypatch) -> None:
    """Not a wrong one, and not another program's request."""
    svc, vault_id, events = service
    controller = VaultsController(svc)
    launched, answers = [], []
    monkeypatch.setattr(controller, "openDrive", launched.append)
    controller.unlock(vault_id, "wrong")
    assert wait_for(lambda: not controller._typed)
    controller._unlock_for(vault_id, "pw", 0, answers.append)
    assert wait_for(lambda: answers) and answers[0]["ok"] and launched == []
    svc.lock(vault_id, True)
    assert wait_for(lambda: not svc.is_open(vault_id))
    controller.unlock(vault_id, "pw")
    assert wait_for(lambda: launched == [vault_id])


def test_a_listed_folder_that_isnt_a_vault_is_never_deleted(service, tmp_path, monkeypatch) -> None:
    from gfglock.controllers import vaults_ctrl

    svc, vault_id, _events = service
    binned = []
    monkeypatch.setattr(vaults_ctrl.recycle, "to_recycle_bin", binned.append)
    for name in ("vault.gfgv", "vault.gfgv.copy"):  # the list now points at a folder that isn't a vault
        (tmp_path / "Personal" / name).unlink()
    controller = vaults_ctrl.VaultsController(svc)
    notices = []
    controller.notice.connect(notices.append)
    assert not controller.vaults[0]["canDelete"]
    controller.deleteVault(vault_id)
    assert binned == [] and "isn't a vault" in notices[0]



@pytest.mark.skipif(not WINFSP, reason="WinFsp isn't installed")
def test_a_vault_shows_as_a_drive_only_when_asked_to(service, monkeypatch) -> None:
    """Otherwise it is served in a private folder that shows other programs nothing until they are let in."""
    svc, vault_id, events = service
    monkeypatch.setattr(vault_drive, "can_mount", lambda: True)
    controller = VaultsController(svc)
    notices: list[str] = []
    controller.notice.connect(notices.append)
    assert controller.vaults[0]["showDrive"] is False
    (svc._mount_root / vault_id).mkdir(parents=True)  # left behind by a gfgLock that was ended
    earlier = Vault.open(Path(svc.known()[0].folder)).unlock("pw")
    earlier.add_file(Path(__file__), "plan.txt")
    copy = CopiesSession(earlier, svc._open_root).open("plan.txt")  # a decrypted copy, from before WinFsp
    earlier.close()
    copy.write_text("changed", encoding="utf-8")
    svc.unlock(vault_id, "pw")
    assert wait_for(lambda: svc.is_open(vault_id))
    opened = svc.get(vault_id)
    assert not copy.exists() and opened is not None and opened.vault.index.get("plan.txt").size == len("changed")
    assert opened.mode == "folder" and opened.drive is not None and opened.copies is None
    folder = Path(opened.drive.mount_point)
    state = controller._state_of(vault_id, os.getpid())
    assert state["drive"] == "" and state["path"] == "" and controller.vaults[0]["drive"] == ""
    write = [sys.executable, "-c", f"open({str(folder / 'note.txt')!r}, 'w').write('hi')"]
    assert subprocess.run(write, capture_output=True, text=True, timeout=60).returncode != 0
    answers: list[dict] = []
    ask = {"action": "share", "vault_id": vault_id, "item": "plan.txt", "asker": os.getpid()}
    controller.handle_request(ask, answers.append)
    assert answers[-1]["error"] == "not_allowed" and not opened.drive.access.is_shared("plan.txt")

    controller.handle_request({"action": "unlock", "vault_id": vault_id, "password": "no", "share_with": os.getpid()}, answers.append)
    assert wait_for(lambda: len(answers) == 2) and not answers[-1]["ok"] and not opened.drive.access.is_guest(os.getpid())
    controller.handle_request({"action": "unlock", "vault_id": vault_id, "password": "pw", "share_with": os.getpid()}, answers.append)
    assert wait_for(lambda: len(answers) == 3) and answers[-1]["path"] == str(folder) + os.sep
    read = [sys.executable, "-c", f"print(open({str(folder / 'plan.txt')!r}).read())"]
    assert subprocess.run(read, capture_output=True, text=True, timeout=60).stdout.strip() == "changed"
    controller.handle_request(ask, answers.append)
    assert answers[-1]["ok"] and opened.drive.access.is_shared("plan.txt")
    write = [sys.executable, "-c", f"open({str(folder / 'plan.txt')!r}, 'w').write('hi')"]
    assert subprocess.run(write, capture_output=True, text=True, timeout=60).returncode != 0  # apps only read
    controller.setAppChanges(vault_id, True)
    assert controller.vaults[0]["appChanges"] is True
    written = subprocess.run(write, capture_output=True, text=True, timeout=60)
    assert written.returncode == 0, written.stderr
    assert opened.vault.index.get("plan.txt").size == len("hi")
    controller.handle_request(ask | {"item": "gone.txt"}, answers.append)
    assert answers[-1]["error"] == "not_found"

    controller.setShowDrive(vault_id, True)
    assert controller.vaults[0]["showDrive"] is True and "from its next unlock" in notices[-1]
    assert svc.lock(vault_id) and not os.path.lexists(folder)
    svc.unlock(vault_id, "pw")
    assert wait_for(lambda: svc.is_open(vault_id))
    opened = svc.get(vault_id)
    assert opened is not None and opened.mode == "drive" and opened.drive is not None and opened.drive.shows_everything
    assert controller._state_of(vault_id, 0)["drive"] == opened.drive.shown_at != ""
    assert not any(event[0] == "notice" for event in events)


def test_a_drive_without_winfsp_says_what_it_needs(service) -> None:
    svc, vault_id, events = service
    svc.vault_list.update(vault_id, show_drive=True)
    svc.unlock(vault_id, "pw")
    assert wait_for(lambda: svc.is_open(vault_id))
    opened = svc.get(vault_id)
    assert opened is not None and opened.mode == "copies"
    assert any(event[0] == "notice" and f"needs {vault_drive.NEEDS}" in event[1] for event in events)
