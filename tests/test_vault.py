"""Vaults: keys and the recovery key, the blob layout and its padding, file versions, the folder tree,
the two kinds of vault and the inbox, and tampering."""

import json
import random
from dataclasses import replace
from pathlib import Path

import pytest

from gfglock.core.format_v2 import KdfParams
from gfglock.core.vault import keys
from gfglock.core.vault.blob import (CHUNK_SIZE, HEADER_SIZE, MIN_PADDED, STORED_CHUNK, Blob, BlobError, BlobMeta,
                                     blob_path, padded_length, stored_size)
from gfglock.core.vault.index import VaultPathError, clean_path
from gfglock.core.vault.keys import VaultKeyError
from gfglock.core.vault.vault import VAULT_FILE, Vault, VaultError

FAST = KdfParams(memory_kib=64, iterations=1, lanes=1)


@pytest.fixture
def vault(tmp_path: Path):
    """A sealed vault, as gfgLock makes them."""
    unlocked, recovery = Vault.create(tmp_path / "Personal", "Personal", "correct horse", FAST)
    yield unlocked, recovery
    unlocked.close()


@pytest.fixture
def open_vault(tmp_path: Path):
    """A vault that takes files while locked, as one made for Media Downloader."""
    unlocked, recovery = Vault.create(tmp_path / "Downloads", "Downloads", "correct horse", FAST,
                                      takes_locked_files=True)
    yield unlocked, recovery
    unlocked.close()


def sample(tmp_path: Path, name: str, size: int, seed: int = 1) -> Path:
    path = tmp_path / name
    path.write_bytes(random.Random(seed).randbytes(size))
    return path


# ── Recovery key ──────────────────────────────────────────────────────

def test_a_recovery_key_reads_back_whatever_the_case_spacing_and_lookalike_letters() -> None:
    key = keys.new_recovery_key()
    text = keys.format_recovery_key(key)
    assert len(text.split("-")) == 14 and all(len(group) == 4 for group in text.split("-"))
    assert keys.parse_recovery_key(text) == key
    sloppy = text.lower().replace("-", " ").replace("0", "o").replace("1", "l")
    assert keys.parse_recovery_key(sloppy) == key


def test_a_mistyped_recovery_key_is_caught_before_any_decryption() -> None:
    text = keys.format_recovery_key(keys.new_recovery_key())
    position = 7 if text[7] != "-" else 8
    swapped = text[:position] + ("A" if text[position] != "A" else "B") + text[position + 1:]
    with pytest.raises(VaultKeyError, match="mistyped"):
        keys.parse_recovery_key(swapped)
    with pytest.raises(VaultKeyError, match="14 groups"):
        keys.parse_recovery_key(text[:-5])


# ── Unlocking ─────────────────────────────────────────────────────────

def test_the_password_and_the_recovery_key_both_unlock_and_a_wrong_one_doesnt(vault) -> None:
    unlocked, recovery = vault
    locked = Vault.open(unlocked.folder)
    with pytest.raises(VaultError, match="wrong password"):
        locked.unlock("wrong")
    locked.unlock("correct horse").close()
    locked.recover(recovery).close()
    other_key = keys.format_recovery_key(keys.new_recovery_key())
    with pytest.raises(VaultError, match="another vault"):
        locked.recover(other_key)


def test_changing_the_password_and_the_recovery_key_retires_the_old_ones(vault) -> None:
    unlocked, recovery = vault
    unlocked.change_password("battery staple")
    fresh = unlocked.new_recovery_key()
    locked = Vault.open(unlocked.folder)
    with pytest.raises(VaultError):
        locked.unlock("correct horse")
    with pytest.raises(VaultError):
        locked.recover(recovery)
    locked.unlock("battery staple").close()
    locked.recover(fresh).close()


def test_a_header_changed_on_disk_is_caught_at_unlock(vault) -> None:
    unlocked, _recovery = vault
    path = unlocked.folder / VAULT_FILE
    data = json.loads(path.read_text(encoding="utf-8"))
    data["created"] = "2001-01-01T00:00:00+00:00"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(VaultError, match="changed outside gfgLock"):
        Vault.open(unlocked.folder).unlock("correct horse")


def test_a_locked_vault_doesnt_show_its_name(vault) -> None:
    unlocked, _recovery = vault
    header = (unlocked.folder / VAULT_FILE).read_text(encoding="utf-8")
    assert "Personal" not in header and '"name"' not in header
    assert not hasattr(Vault.open(unlocked.folder), "name")
    assert Vault.open(unlocked.folder).unlock("correct horse").name == "Personal"


def test_a_vault_from_an_early_test_version_is_refused_plainly(vault) -> None:
    unlocked, _recovery = vault
    path = unlocked.folder / VAULT_FILE
    data = json.loads(path.read_text(encoding="utf-8"))
    data["version"] = 1
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(VaultError, match="early test version"):
        Vault.open(unlocked.folder)


def test_a_folder_without_a_header_isnt_a_vault(tmp_path) -> None:
    with pytest.raises(VaultError, match="isn't a vault"):
        Vault.open(tmp_path)
    (tmp_path / "x.txt").write_text("x")
    with pytest.raises(VaultError, match="empty folder"):
        Vault.create(tmp_path, "V", "pw", FAST)


# ── Blobs ─────────────────────────────────────────────────────────────

def test_random_writes_reads_and_truncations_match_a_plain_buffer(tmp_path) -> None:
    master = keys.new_key()
    path = tmp_path / "blob"
    model = bytearray()
    rng = random.Random(7)
    with Blob.create(path, master, BlobMeta("a.bin", 0, 0)) as blob:
        for _ in range(120):
            action = rng.random()
            if action < 0.6:
                offset = rng.randrange(0, len(model) + CHUNK_SIZE * 2)
                data = rng.randbytes(rng.choice([1, 100, CHUNK_SIZE - 1, CHUNK_SIZE, CHUNK_SIZE + 3, 3 * CHUNK_SIZE]))
                blob.write(offset, data)
                if offset > len(model):
                    model.extend(bytes(offset - len(model)))
                model[offset:offset + len(data)] = data
            else:
                size = rng.randrange(0, len(model) + CHUNK_SIZE * 2)
                blob.truncate(size)
                model = model[:size] + bytearray(max(0, size - len(model)))
            assert blob.size == len(model)
        assert blob.read(0, len(model) + 10) == bytes(model)
    with Blob.open(path, master) as again:
        assert again.size == len(model)
        start = len(model) // 3
        assert again.read(start, CHUNK_SIZE + 17) == bytes(model[start:start + CHUNK_SIZE + 17])


@pytest.mark.parametrize("size", [0, 1, CHUNK_SIZE - 1, CHUNK_SIZE, CHUNK_SIZE + 1, 3 * CHUNK_SIZE])
def test_sizes_at_chunk_boundaries_round_trip(tmp_path, size) -> None:
    master = keys.new_key()
    data = random.Random(size).randbytes(size)
    with Blob.create(tmp_path / "b", master, BlobMeta("b", 0, 0)) as blob:
        blob.write(0, data)
    with Blob.open(tmp_path / "b", master) as blob:
        assert blob.size == size and blob.read(0, size + 1) == data


def _three_chunk_blob(tmp_path: Path) -> tuple[Path, bytes]:
    master = keys.new_key()
    with Blob.create(tmp_path / "b", master, BlobMeta("b", 0, 0)) as blob:
        blob.write(0, random.Random(3).randbytes(3 * CHUNK_SIZE))
    return tmp_path / "b", master


def test_a_flipped_bit_is_caught(tmp_path) -> None:
    path, master = _three_chunk_blob(tmp_path)
    raw = bytearray(path.read_bytes())
    raw[HEADER_SIZE + STORED_CHUNK + 40] ^= 1
    path.write_bytes(raw)
    with Blob.open(path, master) as blob, pytest.raises(BlobError, match="damaged"):
        blob.read(CHUNK_SIZE, 10)


def test_swapped_chunks_are_caught(tmp_path) -> None:
    path, master = _three_chunk_blob(tmp_path)
    raw = bytearray(path.read_bytes())
    first = raw[HEADER_SIZE:HEADER_SIZE + STORED_CHUNK]
    raw[HEADER_SIZE:HEADER_SIZE + STORED_CHUNK] = raw[HEADER_SIZE + STORED_CHUNK:HEADER_SIZE + 2 * STORED_CHUNK]
    raw[HEADER_SIZE + STORED_CHUNK:HEADER_SIZE + 2 * STORED_CHUNK] = first
    path.write_bytes(raw)
    with Blob.open(path, master) as blob, pytest.raises(BlobError):
        blob.read(0, 10)


def test_a_blob_cut_at_a_chunk_boundary_is_caught(tmp_path) -> None:
    path, master = _three_chunk_blob(tmp_path)
    path.write_bytes(path.read_bytes()[:HEADER_SIZE + 2 * STORED_CHUNK])
    with pytest.raises(BlobError, match="cut short"):
        Blob.open(path, master)  # its size, sealed in the blob, needs a third chunk


@pytest.mark.parametrize("length", [1, MIN_PADDED - 1, MIN_PADDED, 100_000, 3_000_001, 2**31 + 7])
def test_padded_lengths_hide_exact_sizes_within_twelve_percent(length) -> None:
    padded = padded_length(length)
    assert padded >= max(length, MIN_PADDED) and padded <= max(MIN_PADDED, length * 1.12)
    assert padded_length(padded) == padded


def test_files_of_nearby_sizes_make_blobs_of_one_length_padded_with_random_bytes(tmp_path) -> None:
    master = keys.new_key()
    lengths = set()
    for size in (1, 900, 9000):  # small files all look the same size
        with Blob.create(tmp_path / str(size), master, BlobMeta("f", 0, 0)) as blob:
            blob.write(0, b"x" * size)
        lengths.add((tmp_path / str(size)).stat().st_size)
    assert lengths == {MIN_PADDED}
    with Blob.create(tmp_path / "big", master, BlobMeta("f", 0, 0)) as blob:
        blob.write(0, bytes(1_000_000))
    raw = (tmp_path / "big").read_bytes()
    assert len(raw) == padded_length(stored_size(1_000_000)) > stored_size(1_000_000)
    assert raw[stored_size(1_000_000):].count(0) < 1000  # random, not zeros that would mark where the file ends
    with Blob.open(tmp_path / "big", master, writable=True) as blob:
        assert blob.size == 1_000_000
        blob.truncate(10)
    assert (tmp_path / "big").stat().st_size == MIN_PADDED


def test_another_vaults_key_doesnt_open_a_blob(tmp_path) -> None:
    path, _master = _three_chunk_blob(tmp_path)
    with pytest.raises(VaultKeyError):
        Blob.open(path, keys.new_key())


# ── Files and folders ─────────────────────────────────────────────────

def test_added_files_export_unchanged_and_survive_a_relock(vault, tmp_path) -> None:
    unlocked, _recovery = vault
    source = sample(tmp_path, "film.mp4", 3 * CHUNK_SIZE + 5)
    entry = unlocked.add_file(source, "Videos/film.mp4")
    folder = unlocked.index.get("Videos")
    assert entry.size == source.stat().st_size and folder is not None and folder.is_dir
    again = unlocked.add_file(source, "Videos/film.mp4")
    assert again.path == "Videos/film (2).mp4"
    unlocked.close()
    reopened = Vault.open(unlocked.folder).unlock("correct horse")
    out = tmp_path / "out"
    out.mkdir()
    exported = reopened.export("videos/FILM.mp4", out)
    assert exported.read_bytes() == source.read_bytes()
    assert [e.name for e in reopened.index.children("Videos")] == ["film (2).mp4", "film.mp4"]
    reopened.close()


def test_changes_since_the_last_save_come_back_from_the_journal(vault, tmp_path) -> None:
    unlocked, _recovery = vault
    unlocked.add_file(sample(tmp_path, "a.txt", 10), "a.txt")
    unlocked.make_folder("Docs")
    unlocked.rename("a.txt", "Docs/b.txt")
    # No close(): as after a crash, only the journal holds these changes.
    unlocked.index._close_journal()
    reopened = Vault.open(unlocked.folder).unlock("correct horse")
    assert reopened.index.get("Docs/b.txt") is not None and reopened.index.get("a.txt") is None
    with reopened.open_file("Docs/b.txt") as blob:
        assert blob.size == 10
    reopened.close()


def test_a_journal_cut_short_keeps_its_whole_records(vault, tmp_path) -> None:
    unlocked, _recovery = vault
    unlocked.make_folder("One")
    unlocked.make_folder("Two")
    journal = unlocked.folder / "index.gfgvi.journal"
    unlocked.index._close_journal()
    journal.write_bytes(journal.read_bytes()[:-5])
    reopened = Vault.open(unlocked.folder).unlock("correct horse")
    assert reopened.index.get("One") is not None and reopened.index.get("Two") is None
    reopened.make_folder("Three")  # new records follow the last whole one
    reopened.index._close_journal()
    again = Vault.open(unlocked.folder).unlock("correct horse")
    assert again.index.get("Three") is not None
    again.close()


def _rewrite(unlocked, path: str, data: bytes) -> None:
    """Write a file as the vault's drive does: through its blob, then its index entry."""
    entry = unlocked.index.get(path)
    with unlocked.open_file(path, writable=True) as blob:
        blob.write(0, data)
        blob.flush()
        unlocked.set_entry(replace(entry, size=blob.size, version=blob.version))


def test_an_older_copy_of_a_file_put_back_in_its_place_is_refused(vault, tmp_path) -> None:
    unlocked, _recovery = vault
    entry = unlocked.add_file(sample(tmp_path, "will.txt", 100), "will.txt")
    blob_file = blob_path(unlocked.folder, bytes.fromhex(entry.file_id))
    first = blob_file.read_bytes()
    _rewrite(unlocked, "will.txt", b"the new will")
    assert unlocked.index.get("will.txt").version == entry.version + 1
    blob_file.write_bytes(first)
    with pytest.raises(BlobError, match="older copy"):
        unlocked.open_file("will.txt")
    with pytest.raises(VaultError, match="older copy"):  # what the Files list and the command line show
        unlocked.export("will.txt", tmp_path)


def test_a_blob_written_after_its_index_entry_still_opens(vault, tmp_path) -> None:
    """A crash between writing a file and recording it leaves the blob newer than the index, never older."""
    unlocked, _recovery = vault
    unlocked.add_file(sample(tmp_path, "a.txt", 10), "a.txt")
    with unlocked.open_file("a.txt", writable=True) as blob:
        blob.write(0, b"changed")
    with unlocked.open_file("a.txt") as blob:
        assert blob.read(0, 7) == b"changed"


def test_removing_a_folder_deletes_its_files_blobs(vault, tmp_path) -> None:
    unlocked, _recovery = vault
    entry = unlocked.add_file(sample(tmp_path, "a.txt", 10), "Docs/a.txt")
    blob = blob_path(unlocked.folder, bytes.fromhex(entry.file_id))
    assert blob.exists()
    assert unlocked.remove("docs") == 1
    assert not blob.exists() and unlocked.index.get("Docs") is None


@pytest.mark.parametrize("bad", ["../x", "a/con.txt", "what?.txt", "name.", "a\0b"])
def test_names_windows_cant_use_are_refused(bad) -> None:
    with pytest.raises(VaultPathError):
        clean_path(bad)


# ── Inbox (adding while locked) and Repair ────────────────────────────

def test_files_added_while_locked_join_the_vault_at_the_next_unlock(open_vault, tmp_path) -> None:
    unlocked, _recovery = open_vault
    pinned = unlocked.fingerprint
    unlocked.add_file(sample(tmp_path, "song.mp3", 5), "Downloads/song.mp3")
    unlocked.close()
    locked = Vault.open(unlocked.folder)
    source = sample(tmp_path, "song.mp3", CHUNK_SIZE + 9, seed=2)
    locked.add_locked(source, pinned=pinned)
    assert locked.pending_inbox() == 1
    reopened = locked.unlock("correct horse")
    added = reopened.absorb_inbox()
    assert [e.path for e in added] == ["Downloads/song (2).mp3"] and locked.pending_inbox() == 0
    out = tmp_path / "out"
    out.mkdir()
    assert reopened.export("Downloads/song (2).mp3", out).read_bytes() == source.read_bytes()
    reopened.close()


def test_a_replaced_public_key_is_refused_by_a_pinned_sender(open_vault, tmp_path) -> None:
    unlocked, _recovery = open_vault
    pinned = unlocked.fingerprint
    path = unlocked.folder / VAULT_FILE
    data = json.loads(path.read_text(encoding="utf-8"))
    data["public_key"] = __import__("base64").b64encode(keys.new_key_pair()[1]).decode()
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(VaultError, match="key changed"):
        Vault.open(unlocked.folder).add_locked(sample(tmp_path, "x", 3), pinned=pinned)
    assert not any((unlocked.folder / "inbox").glob("*")) if (unlocked.folder / "inbox").exists() else True


def test_a_sealed_vault_takes_nothing_while_locked(vault, tmp_path) -> None:
    unlocked, _recovery = vault
    assert not unlocked.takes_locked_files and unlocked.fingerprint == ""
    unlocked.close()
    locked = Vault.open(unlocked.folder)
    with pytest.raises(VaultError, match="sealed"):
        locked.add_locked(sample(tmp_path, "x", 3))
    assert locked.pending_inbox() == 0


def test_a_public_key_added_to_a_sealed_vaults_header_is_caught(vault) -> None:
    unlocked, _recovery = vault
    path = unlocked.folder / VAULT_FILE
    data = json.loads(path.read_text(encoding="utf-8"))
    private, public = keys.new_key_pair()
    data["public_key"] = __import__("base64").b64encode(public).decode()
    data["private_slot"] = __import__("base64").b64encode(keys.seal(keys.new_key(), private, b"x")).decode()
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(VaultError, match="changed outside gfgLock"):
        Vault.open(unlocked.folder).unlock("correct horse")


def test_files_put_into_a_sealed_vaults_inbox_are_never_added(vault, open_vault, tmp_path) -> None:
    sealed, _recovery = vault
    other, _ = open_vault
    other.close()
    planted = Vault.open(other.folder).add_locked(sample(tmp_path, "x", 3))
    (sealed.folder / "inbox").mkdir()
    planted.rename(sealed.folder / "inbox" / planted.name)
    assert sealed.absorb_inbox() == [] and sealed.foreign_inbox() == 1


def test_a_vault_can_switch_kinds_while_unlocked(vault, tmp_path) -> None:
    unlocked, _recovery = vault
    unlocked.set_takes_locked_files(True)
    pinned = unlocked.fingerprint
    assert pinned and Vault.open(unlocked.folder).takes_locked_files
    Vault.open(unlocked.folder).add_locked(sample(tmp_path, "song.mp3", 5), pinned=pinned)
    unlocked.set_takes_locked_files(False)  # what waits in the inbox joins first
    assert unlocked.index.get("Downloads/song.mp3") is not None
    locked = Vault.open(unlocked.folder)
    assert not locked.takes_locked_files
    with pytest.raises(VaultError, match="sealed"):
        locked.add_locked(sample(tmp_path, "late.mp3", 5), pinned=pinned)
    unlocked.close()
    locked.unlock("correct horse").close()  # the changed header is signed


def test_repair_rebuilds_the_folder_tree_from_the_blobs(vault, tmp_path) -> None:
    unlocked, _recovery = vault
    unlocked.add_file(sample(tmp_path, "a.txt", 10), "Docs/Work/a.txt")
    unlocked.add_file(sample(tmp_path, "b.txt", 20), "b.txt")
    unlocked.rename("b.txt", "Docs/c.txt")
    unlocked.close()
    for name in ("index.gfgvi", "index.gfgvi.bak", "index.gfgvi.journal"):
        (unlocked.folder / name).unlink(missing_ok=True)
    reopened = Vault.open(unlocked.folder).unlock("correct horse")
    assert reopened.index.files() == []
    assert reopened.repair() == (2, 0)
    assert {e.path for e in reopened.index.files()} == {"Docs/Work/a.txt", "Docs/c.txt"}
    assert all(e.version == 1 for e in reopened.index.files())
    folder = reopened.index.get("Docs/Work")
    assert folder is not None and folder.is_dir
    reopened.close()
