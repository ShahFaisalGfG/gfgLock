"""What a vault leaves behind outside itself: the log, and a recovery key on the clipboard."""

import re
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from gfglock.core.vault.blob import BlobError
from gfglock.core.vault.keys import NamedError
from gfglock.core.vault.vault import VaultError
from gfglock.utils.logging import reason
from gfglock.utils.secret_clipboard import SecretClipboard

ROOT = Path(__file__).resolve().parent.parent / "gfglock"
VAULT_CODE = ["services/vaults.py", "services/vault_serving.py", "services/vault_winfsp.py", "services/vault_fuse.py",
              "controllers/vaults_ctrl.py", "controllers/vault_files_ctrl.py"]


@pytest.fixture(scope="module")
def clipboard():
    app = QApplication.instance() or QApplication([])
    yield app.clipboard()
    app.clipboard().clear()


def test_a_reason_for_the_log_names_no_file() -> None:
    assert reason(PermissionError(13, "Access is denied", r"C:\Private\diary.txt")) == "PermissionError: Access is denied"
    assert reason(BlobError("diary.txt was replaced", "a file was replaced")) == "BlobError: a file was replaced"
    assert reason(VaultError("the vault is full")) == "VaultError: the vault is full"


def test_a_message_that_names_something_has_another_for_the_log() -> None:
    """Every error of the vault's core whose text is put together from values says what the log gets instead."""
    for path in (ROOT / "core" / "vault").glob("*.py"):
        for call in re.findall(r"raise (?:VaultError|VaultPathError|BlobError)\((f\"[^\n]*(?:\n[^\n]*\")?)", path.read_text(encoding="utf-8")):
            assert re.search(r'", *\n? *"', call), f"{path.name}: {call}"
    assert issubclass(VaultError, NamedError)


@pytest.mark.parametrize("name", VAULT_CODE)
def test_the_vaults_code_logs_no_name_or_plain_error(name) -> None:
    lines = [line for line in (ROOT / name).read_text(encoding="utf-8").splitlines() if "write_log(" in line]
    assert lines
    for line in lines:
        assert not re.search(r"\{error\}|\.name\}|\{path\}|\{dest\}", line), line


def test_a_copied_key_is_marked_secret_and_goes_away(clipboard) -> None:
    secret = SecretClipboard()
    secret.copy("KEY-1")
    assert clipboard.text() == "KEY-1"
    marked = " ".join(clipboard.mimeData().formats())
    assert "ExcludeClipboardContentFromMonitorProcessing" in marked and "CanIncludeInClipboardHistory" in marked
    secret.clear()
    assert clipboard.text() == ""


def test_what_was_copied_after_the_key_stays(clipboard) -> None:
    secret = SecretClipboard()
    secret.copy("KEY-2")
    clipboard.setText("a shopping list")
    secret.clear()
    assert clipboard.text() == "a shopping list"
