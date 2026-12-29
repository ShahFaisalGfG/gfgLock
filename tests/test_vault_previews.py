"""The small pictures a vault keeps: encrypted, bound to their file and its version, and gone with it."""

from pathlib import Path

import pytest

from gfglock.core.format_v2 import KdfParams
from gfglock.core.vault import previews
from gfglock.core.vault.previews import Preview
from gfglock.core.vault.vault import UnlockedVault, Vault

FAST = KdfParams(memory_kib=64, iterations=1, lanes=1)
SHOWN = Preview("jpeg", b"a small picture" * 100, 65.5)


@pytest.fixture
def vault(tmp_path: Path):
    """A vault with a.mp4 and b.mp4, each with its picture kept."""
    made, _key = Vault.create(tmp_path / "V", "V", "pw", FAST)
    (tmp_path / "x").write_bytes(b"data")
    for name in ("a.mp4", "Trips/b.mp4"):
        entry = made.add_file(tmp_path / "x", name)
        made.previews.save(entry.file_id, entry.version, SHOWN)
    yield made
    made.close()


def _kept(vault: UnlockedVault) -> list[Path]:
    return sorted((vault.folder / "previews").iterdir())


def _load(vault: UnlockedVault, path: str) -> Preview | None:
    entry = vault.index.get(path)
    assert entry is not None
    return vault.previews.load(entry.file_id, entry.version)


def test_a_picture_comes_back_as_it_was_and_the_vault_does_not_list_it(vault) -> None:
    assert _load(vault, "a.mp4") == _load(vault, "Trips/b.mp4") == SHOWN
    assert {entry.path for entry in vault.index.entries()} == {"a.mp4", "Trips", "Trips/b.mp4"}
    assert vault.repair() == (2, 0)


def test_a_locked_vault_shows_neither_a_picture_nor_whose_it_is(vault) -> None:
    ids = {entry.file_id for entry in vault.index.files()}
    for path in _kept(vault):
        stored = path.read_bytes()
        assert path.name not in ids and SHOWN.data[:15] not in stored
        assert len(stored) == 16 * 1024 + 28  # a smaller picture looks the same
    assert len(_kept(vault)) == 2


def test_an_older_damaged_or_swapped_picture_is_not_used(vault, monkeypatch) -> None:
    entry = vault.index.get("a.mp4")
    assert vault.previews.load(entry.file_id, entry.version + 1) is None
    first, second = _kept(vault)
    one, other = first.read_bytes(), second.read_bytes()
    first.write_bytes(other)
    second.write_bytes(one)
    assert _load(vault, "a.mp4") is None and _load(vault, "Trips/b.mp4") is None
    for stored in (one[:40], b"", one[:-1] + bytes([one[-1] ^ 1])):
        first.write_bytes(stored)
        second.write_bytes(stored)
        assert _load(vault, "a.mp4") is None and _load(vault, "Trips/b.mp4") is None
    vault.previews.save(entry.file_id, entry.version, SHOWN)
    monkeypatch.setattr(previews, "FORMAT", previews.FORMAT + 1)
    assert _load(vault, "a.mp4") is None


def test_a_deleted_file_takes_its_picture_with_it(vault, tmp_path: Path) -> None:
    vault.remove("Trips")
    assert len(_kept(vault)) == 1
    vault.replace_file("a.mp4", tmp_path / "x")
    assert not _kept(vault)


def test_unlocking_clears_what_belongs_to_no_file(vault) -> None:
    vault.previews.save("ab" * 16, 1, SHOWN)  # its file was deleted on a phone that knows no pictures here
    (vault.folder / "previews" / "0123.part").write_bytes(b"cut off")
    vault.close()
    again = Vault.open(vault.folder).unlock("pw")
    assert len(_kept(again)) == 2 and _load(again, "a.mp4") == SHOWN
    again.close()


def test_a_new_password_keeps_the_pictures(vault) -> None:
    vault.change_password("another")
    vault.close()
    again = Vault.open(vault.folder).unlock("another")
    assert _load(again, "a.mp4") == SHOWN
    again.close()


def test_nothing_is_written_for_a_vault_deleted_meanwhile(vault, tmp_path: Path) -> None:
    gone = previews.PreviewStore(tmp_path / "gone", bytes(32), bytes(16))
    with pytest.raises(OSError):
        gone.save("ab" * 16, 1, SHOWN)
    assert not (tmp_path / "gone").exists()
    gone.tidy([])
    gone.remove("ab" * 16)
