"""`gfglock vault ...`: making a vault, adding to it without the password, and reading it back."""

import io
import json
from pathlib import Path

import pytest

from gfglock import cli, cli_vaults
from gfglock.core.format_v2 import KdfParams
from gfglock.core.vault import vault as vault_module

FAST = KdfParams(memory_kib=64, iterations=1, lanes=1)


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path: Path):
    """The vault list and the default vaults folder in a temp folder, and cheap Argon2id for vaults made here."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "profile"))
    monkeypatch.setenv("HOME", str(tmp_path / "profile"))
    create = vault_module.Vault.create
    monkeypatch.setattr(vault_module.Vault, "create",
                        staticmethod(lambda folder, name, password, **kinds: create(folder, name, password, FAST, **kinds)))
    monkeypatch.setenv("VAULT_PW", "pw-for-the-vault-1")


def run(capsys, *argv: str) -> tuple[int, dict]:
    code = cli.run(list(argv))
    out = capsys.readouterr().out.strip().splitlines()
    return code, json.loads(out[-1]) if out else {}


def test_a_vault_made_here_takes_files_without_its_password_and_lists_them_with_it(capsys, tmp_path) -> None:
    code, made = run(capsys, "vault", "create", "Personal", "--folder", str(tmp_path / "Personal"),
                     "--takes-locked-files", "--password-env", "VAULT_PW", "--json")
    assert code == 0 and len(made["recovery_key"].split("-")) == 14 and made["takes_locked_files"] is True
    song = tmp_path / "song.mp3"
    song.write_bytes(b"music")
    code, added = run(capsys, "vault", "add", "personal", str(song), "--into", "Music", "--move",
                      "--pin", made["fingerprint"], "--json")
    assert code == 0 and added["added"] == [str(song)] and not song.exists()
    code, info = run(capsys, "vault", "info", "Personal", "--json")
    assert info["waiting_files"] == 1 and info["open"] is False
    # The files join the vault at its next unlock, which `files` performs read-only: they still wait.
    code, listed = run(capsys, "vault", "files", "Personal", "--password-env", "VAULT_PW", "--json")
    assert code == 0 and listed["items"] == []
    assert listed["waiting_files"] == 1
    assert cli.run(["vault", "files", "Personal", "--password-env", "VAULT_PW"]) == 0
    assert "1 added file waits for the next unlock in gfgLock." in capsys.readouterr().out
    code, refused = run(capsys, "vault", "add", "Personal", str(tmp_path / "Personal"), str(tmp_path / "gone.txt"), "--json")
    assert code == 1 and [f["message"] for f in refused["failed"]] == ["Folders can't be added; give the files in it.",
                                                                     "The file wasn't found."]


def test_a_wrong_pin_refuses_to_add(capsys, tmp_path) -> None:
    run(capsys, "vault", "create", "V", "--folder", str(tmp_path / "V"), "--takes-locked-files",
        "--password-env", "VAULT_PW", "--json")
    item = tmp_path / "a.txt"
    item.write_text("x")
    code, result = run(capsys, "vault", "add", "V", str(item), "--pin", "0" * 32, "--json")
    assert code == 1 and "key changed" in result["failed"][0]["message"] and item.exists()


def test_a_sealed_vault_refuses_files_and_says_its_kind(capsys, tmp_path) -> None:
    code, made = run(capsys, "vault", "create", "Private", "--password-env", "VAULT_PW", "--json")
    assert code == 0 and made["takes_locked_files"] is False and made["fingerprint"] == ""
    assert Path(made["folder"]).name == "Vault 1"  # the folder doesn't give the name away
    items = [tmp_path / "a.txt", tmp_path / "b.txt"]
    for item in items:
        item.write_text("x")
    code, result = run(capsys, "vault", "add", "Private", *map(str, items), "--json")
    assert code == 1 and "sealed" in result["failed"][0]["message"] and len(result["failed"]) == 1
    code, listed = run(capsys, "vault", "list", "--json")
    assert [(v["name"], v["takes_locked_files"]) for v in listed["vaults"]] == [("Private", False)]
    header = Path(made["folder"]) / "vault.gfgv"
    header.write_text(header.read_text(encoding="utf-8").replace('"version": 2', '"version": 1'), encoding="utf-8")
    code, listed = run(capsys, "vault", "list", "--json")
    assert listed["vaults"][0]["found"] is False and "early test version" in listed["vaults"][0]["problem"]


def test_create_with_window_opens_gfglocks_dialog(capsys, monkeypatch) -> None:
    launched = []
    monkeypatch.setattr(cli_vaults, "_launch_window", launched.append)
    code, _ = run(capsys, "vault", "create", "--window", "--takes-locked-files", "--json")
    assert code == 0 and launched == [["vault", cli_vaults.NEW_VAULT_TAKES_LOCKED_FILES]]


def test_an_unknown_vault_and_a_wrong_password_say_so(capsys, tmp_path) -> None:
    code, result = run(capsys, "vault", "info", "Nowhere", "--json")
    assert code == 2 and "no vault called Nowhere" in result["message"]
    run(capsys, "vault", "create", "V", "--folder", str(tmp_path / "V"), "--password-env", "VAULT_PW", "--json")
    (tmp_path / "pw.txt").write_text("not it\n", encoding="utf-8")
    code, result = run(capsys, "vault", "files", "V", "--password-file", str(tmp_path / "pw.txt"), "--json")
    assert code == 1 and result["message"] == "Wrong password."


def test_the_recovery_key_can_go_to_a_file_instead_of_the_screen(capsys, tmp_path) -> None:
    key_file = tmp_path / "key.txt"
    code, made = run(capsys, "vault", "create", "V", "--folder", str(tmp_path / "V"), "--password-env", "VAULT_PW",
                     "--recovery-key-file", str(key_file), "--json")
    assert code == 0 and "recovery_key" not in made and "Recovery key: " in key_file.read_text(encoding="utf-8")


def test_no_vault_is_made_when_its_recovery_key_cant_be_saved(capsys, tmp_path) -> None:
    kept = tmp_path / "key.txt"
    kept.write_text("another vault's key")
    code, _result = run(capsys, "vault", "create", "V", "--folder", str(tmp_path / "V"), "--password-env", "VAULT_PW",
                        "--recovery-key-file", str(kept), "--json")
    assert code == 1 and not (tmp_path / "V").exists() and kept.read_text() == "another vault's key"


def test_unlock_hands_the_vault_to_the_window(capsys, tmp_path, monkeypatch) -> None:
    launched: list[list[str]] = []
    monkeypatch.setattr(cli_vaults, "_launch_window", launched.append)
    _code, made = run(capsys, "vault", "create", "V", "--folder", str(tmp_path / "V"), "--password-env", "VAULT_PW", "--json")
    code, _result = run(capsys, "vault", "unlock", "V", "--json")
    assert code == 0 and launched == [["vault", made["vault_id"]]]


def test_unlock_with_a_password_goes_to_the_running_window_and_lock_says_when_none_runs(capsys, tmp_path, monkeypatch) -> None:
    asked: list[tuple[dict, bool]] = []

    def window(request, start):
        asked.append((request, start))
        if request["action"] == "lock":
            return {"ok": False, "error": "not_running", "message": "gfgLock isn't running."}
        return {"ok": True, "vault_id": request["vault_id"], "open": True, "drive": "V:", "message": "Open as V:"}

    monkeypatch.setattr(cli_vaults, "_ask_window", window)
    _code, made = run(capsys, "vault", "create", "V", "--folder", str(tmp_path / "V"), "--password-env", "VAULT_PW", "--json")
    code, result = run(capsys, "vault", "unlock", "V", "--password-env", "VAULT_PW", "--json")
    assert code == 0 and result["drive"] == "V:" and result["message"] == "V: Open as V:"
    assert asked[0] == ({"action": "unlock", "vault_id": made["vault_id"], "password": "pw-for-the-vault-1",
                         "share_with": 0}, True)
    run(capsys, "vault", "unlock", "V", "--password-env", "VAULT_PW", "--share-with", "41", "--json")
    assert asked[1][0]["share_with"] == 41
    code, result = run(capsys, "vault", "lock", "--all", "--json")
    assert code == 0 and "isn't running" in result["message"] and asked[-1][1] is False


def test_sharing_a_file_asks_the_window_and_says_why_it_cannot(capsys, tmp_path, monkeypatch) -> None:
    asked: list[dict] = []
    answers = [{"ok": True, "path": "C:\\m\\a.txt", "message": "Other programs can open a.txt."},
               {"ok": False, "error": "not_allowed", "message": "No."}]
    monkeypatch.setattr(cli_vaults, "_ask_window", lambda request, start: asked.append(request) or answers.pop(0))
    _code, made = run(capsys, "vault", "create", "V", "--folder", str(tmp_path / "V"), "--password-env", "VAULT_PW", "--json")
    code, result = run(capsys, "vault", "share", "V", "a.txt", "--json")
    assert code == 0 and result["path"] == "C:\\m\\a.txt"
    assert asked == [{"action": "share", "vault_id": made["vault_id"], "item": "a.txt"}]
    assert run(capsys, "vault", "share", "V", "a.txt", "--json")[0] != 0


def test_the_list_gives_an_open_vaults_drive_and_asks_the_window_only_then(capsys, tmp_path, monkeypatch) -> None:
    asked: list[dict] = []
    _code, made = run(capsys, "vault", "create", "V", "--folder", str(tmp_path / "V"), "--password-env", "VAULT_PW", "--json")

    def window(request, start, wait_s):
        asked.append(request)
        assert not start and wait_s < 30
        return answers.pop(0)

    answers = [{"ok": True, "window": True, "vaults": [{"vault_id": made["vault_id"], "drive": "V:"}]},
               {"ok": False, "error": "not_running"}]
    monkeypatch.setattr(cli_vaults, "_ask_window", window)
    _code, listed = run(capsys, "vault", "list", "--json")
    assert listed["vaults"][0]["drive"] == "" and asked == [] and not listed["window"] and listed["can_mount"] == listed["winfsp"]
    monkeypatch.setattr(cli_vaults.locks, "vault_held", lambda _vault_id: True)
    assert cli.run(["vault", "list"]) == 0 and "(open as V:, sealed)" in capsys.readouterr().out
    _code, listed = run(capsys, "vault", "list", "--json")
    assert listed["vaults"][0]["open"] and listed["vaults"][0]["drive"] == ""
    assert asked == [{"action": "status"}] * 2


@pytest.fixture
def no_window(monkeypatch) -> list[dict]:
    """No gfgLock is running; what it was asked is noted."""
    asked: list[dict] = []

    def window(request, start=False, wait_s=0.0):
        asked.append(request)
        return {"ok": False, "error": "not_running", "message": "gfgLock isn't running."}

    monkeypatch.setattr(cli_vaults, "_ask_window", window)
    return asked


def _made(capsys, tmp_path, *more: str) -> dict:
    return run(capsys, "vault", "create", "V", "--folder", str(tmp_path / "V"), "--password-env", "VAULT_PW", "--json", *more)[1]


def test_a_vaults_settings_change_in_the_list(capsys, tmp_path, no_window) -> None:
    made = _made(capsys, tmp_path)
    assert run(capsys, "vault", "set", "V", "--auto-lock", "30", "--show-drive", "on", "--close-files", "on",
               "--app-changes", "on", "--json")[0] == 0
    row = run(capsys, "vault", "list", "--json")[1]["vaults"][0]
    assert (row["auto_lock_minutes"], row["show_drive"], row["close_files"], row["app_changes"]) == (30, True, True, True)
    assert run(capsys, "vault", "set", "V", "--auto-lock", "default", "--json")[0] == 0
    assert run(capsys, "vault", "list", "--json")[1]["vaults"][0]["auto_lock_minutes"] == -1
    assert run(capsys, "vault", "set", "V", "--json")[0] == cli_vaults.EXIT_INVALID
    code, result = run(capsys, "vault", "set", "V", "--takes-locked-files", "on", "--json")
    assert code == cli_vaults.EXIT_FAILED and result["message"] == "Unlock the vault first."
    assert {"action": "kind", "vault_id": made["vault_id"], "on": True} in no_window


def test_a_password_changes_and_a_recovery_key_sets_a_new_one(capsys, tmp_path, monkeypatch, no_window) -> None:
    key = _made(capsys, tmp_path)["recovery_key"]

    def change(action: str, *lines: str) -> tuple[int, dict]:
        monkeypatch.setattr("sys.stdin", io.StringIO("\n".join(lines) + "\n"))
        return run(capsys, "vault", action, "V", "--password-stdin", "--json")

    def opens(password: str) -> bool:
        monkeypatch.setenv("VAULT_PW", password)
        return run(capsys, "vault", "check", "V", "--password-env", "VAULT_PW", "--json")[0] == 0

    assert change("password", "not it", "another-pw-2")[1]["message"] == "Wrong password."
    assert change("password", "pw-for-the-vault-1", "another-pw-2")[0] == 0 and opens("another-pw-2")
    code, result = change("recover", key, "third-pw-3")
    assert code == 0 and result["recovery_key"] != key and opens("third-pw-3") and not opens("another-pw-2")
    assert change("recover", key, "fourth-pw-4")[0] != 0  # the old key stopped working


def test_a_vault_leaves_the_list_comes_back_and_goes_to_the_recycle_bin(capsys, tmp_path, monkeypatch, no_window) -> None:
    made, binned = _made(capsys, tmp_path), []
    monkeypatch.setattr(cli_vaults.recycle, "to_recycle_bin", lambda folder: binned.append(folder) or True)
    assert run(capsys, "vault", "unregister", "V", "--json")[0] == 0 and (tmp_path / "V").is_dir()
    assert run(capsys, "vault", "list", "--json")[1]["vaults"] == []
    assert run(capsys, "vault", "register", str(tmp_path / "V"), "--json")[1]["vault_id"] == made["vault_id"]
    monkeypatch.setattr(cli_vaults.locks, "vault_held", lambda _vault_id: True)
    assert "still open" in run(capsys, "vault", "delete", made["vault_id"], "--json")[1]["message"] and binned == []
    monkeypatch.setattr(cli_vaults.locks, "vault_held", lambda _vault_id: False)
    assert run(capsys, "vault", "delete", made["vault_id"], "--json")[0] == 0 and binned == [(tmp_path / "V").resolve()]
    assert run(capsys, "vault", "list", "--json")[1]["vaults"] == []


def test_a_listed_folder_that_isnt_a_vault_is_never_deleted(capsys, tmp_path, monkeypatch, no_window) -> None:
    _made(capsys, tmp_path)
    monkeypatch.setattr(cli_vaults.recycle, "to_recycle_bin", lambda _folder: pytest.fail("moved a folder that isn't a vault"))
    for name in ("vault.gfgv", "vault.gfgv.copy"):
        (tmp_path / "V" / name).unlink()
    assert run(capsys, "vault", "delete", "V", "--json")[0] == cli_vaults.EXIT_INVALID


def test_check_tries_only_the_password(capsys, tmp_path) -> None:
    _code, made = run(capsys, "vault", "create", "V", "--folder", str(tmp_path / "V"), "--password-env", "VAULT_PW", "--json")
    code, result = run(capsys, "vault", "check", "V", "--password-env", "VAULT_PW", "--json")
    assert code == 0 and result["fingerprint"] == made["fingerprint"]
    (tmp_path / "pw.txt").write_text("not it\n", encoding="utf-8")
    code, result = run(capsys, "vault", "check", "V", "--password-file", str(tmp_path / "pw.txt"), "--json")
    assert code == 1 and result["error"] == "wrong_password"
