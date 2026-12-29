"""Vaults: keys and the recovery key, the blob layout and its padding, file versions, the folder tree,
the two kinds of vault and the inbox, and tampering."""

import contextlib
import errno
import json
import os
import random
import secrets
import struct
import time
from dataclasses import replace
from pathlib import Path

import pytest

from gfglock.core.format_v2 import KdfParams
from gfglock.core.vault import blob as blob_module
from gfglock.core.vault import keys
from gfglock.core.vault import undo as undo_module
from gfglock.core.vault import vault as vault_module
from gfglock.core.vault.blob import (CHUNK_SIZE, HEADER_SIZE, MIN_PADDED, STORED_CHUNK, Blob, BlobError, BlobMeta,
                                     blob_path, padded_length, stored_size)
from gfglock.core.vault.index import VaultPathError, clean_path
from gfglock.core.vault.keys import VaultKeyError
from gfglock.core.vault.vault import HEADER_COPY, VAULT_FILE, Vault, VaultError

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


# ── Power cuts and full disks ─────────────────────────────────────────

class _PowerCut(Exception):
    """Stands for the PC losing power in the middle of a write."""


class _CutHandle:
    """A file that takes only so many more bytes, then loses power with part of the write on the disk."""

    def __init__(self, handle, budget: list[int]) -> None:
        self._handle, self._budget = handle, budget

    def write(self, data: bytes) -> int:
        part = bytes(data[:self._budget[0]])
        if len(part) < len(data) <= 512:
            part = b""  # a disk writes a sector whole or not at all
        self._handle.write(part)
        self._handle.flush()
        self._budget[0] -= len(part)
        if len(part) < len(data):
            raise _PowerCut
        return len(data)

    def __getattr__(self, name: str):
        return getattr(self._handle, name)

    def __enter__(self):
        return self

    def __exit__(self, *_exc: object) -> None:
        self._handle.close()


class _FullDisk(_CutHandle):
    """A file on a disk with only so many bytes left; what is already there can still be overwritten."""

    def write(self, data: bytes) -> int:
        here = self._handle.tell()
        room = max(0, self._handle.seek(0, 2) - here)
        self._handle.seek(here)
        part = bytes(data[:room + self._budget[0]])
        if not part:
            raise OSError(errno.ENOSPC, "no space left")
        self._budget[0] -= max(0, len(part) - room)
        return self._handle.write(part)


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


def test_a_lost_or_damaged_header_comes_back_from_its_copy(vault) -> None:
    unlocked, _recovery = vault
    unlocked.close()
    header = unlocked.folder / VAULT_FILE
    whole = header.read_bytes()
    for damage in (header.unlink, lambda: header.write_bytes(bytes(len(whole)))):
        damage()
        Vault.open(unlocked.folder).unlock("correct horse").close()
        assert header.read_bytes() == whole


def test_an_old_password_doesnt_live_on_in_the_headers_copy(vault) -> None:
    unlocked, _recovery = vault
    copy = unlocked.folder / HEADER_COPY
    old = copy.read_bytes()
    unlocked.change_password("new password")
    copy.write_bytes(old)  # power went between the header and its copy
    unlocked.close()
    Vault.open(unlocked.folder).unlock("new password").close()
    (unlocked.folder / VAULT_FILE).unlink()
    with pytest.raises(VaultError, match="wrong password"):
        Vault.open(unlocked.folder).unlock("correct horse")


def test_a_vault_open_elsewhere_can_be_read_without_changing_anything(vault, tmp_path) -> None:
    unlocked, _recovery = vault
    source = sample(tmp_path, "a.bin", CHUNK_SIZE * 2)
    unlocked.add_file(source, "a.bin")
    with unlocked.open_file("a.bin", writable=True) as blob:
        blob.write(10, b"half saved")  # the undo file is in use
        with open(unlocked.folder / "index.gfgvi.journal", "ab") as journal:
            journal.write(b"\0\0")  # a record on its way
        before = {p: p.read_bytes() for p in unlocked.folder.rglob("*") if p.is_file()}
        reader = Vault.open(unlocked.folder).unlock("correct horse", reading=True)
        assert [e.path for e in reader.index.files()] == ["a.bin"]
        with pytest.raises(VaultPathError):
            reader.make_folder("New")
        reader.close()
        assert {p: p.read_bytes() for p in unlocked.folder.rglob("*") if p.is_file()} == before


def test_a_damaged_index_keeps_the_files_added_since_the_one_before(vault, tmp_path) -> None:
    unlocked, _recovery = vault
    unlocked.add_file(sample(tmp_path, "gone.txt", 10), "gone.txt")
    unlocked.add_file(sample(tmp_path, "old.txt", 20), "old.txt")
    unlocked.index.save()
    unlocked.remove("gone.txt")
    unlocked.add_file(sample(tmp_path, "new.txt", 30), "Trips/new.txt")
    unlocked.close()
    index = unlocked.folder / "index.gfgvi"
    index.write_bytes(bytes(index.stat().st_size))
    again = Vault.open(unlocked.folder).unlock("correct horse")
    assert sorted(e.path for e in again.index.files()) == ["Trips/new.txt", "old.txt"]
    again.close()


def test_repair_keeps_a_file_whose_details_are_damaged(vault, tmp_path) -> None:
    unlocked, _recovery = vault
    source = sample(tmp_path, "a.bin", 3000)
    entry = unlocked.add_file(source, "a.bin")
    path = blob_path(unlocked.folder, bytes.fromhex(entry.file_id))
    raw = bytearray(path.read_bytes())
    raw[1000] ^= 1  # in the metadata
    path.write_bytes(raw)
    assert unlocked.repair() == (1, 0)
    found = unlocked.index.files()[0]
    assert found.path == f"Recovered/{entry.file_id[:8]}"
    with unlocked.open_file(found.path) as blob:
        assert blob.read(0, blob.size) == source.read_bytes()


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

@pytest.mark.parametrize("gathers", [False, True])
def test_random_writes_reads_and_truncations_match_a_plain_buffer(tmp_path, gathers) -> None:
    master = keys.new_key()
    path = tmp_path / "blob"
    model = bytearray()
    rng = random.Random(7)
    with Blob.create(path, master, BlobMeta("a.bin", 0, 0)) as blob:
        if gathers:
            blob.gather_writes()
        offset = 0
        for step in range(240 if gathers else 120):
            action = rng.random()
            if action < 0.8 if gathers else action < 0.6:
                if action < 0.5 and gathers and offset <= len(model):
                    offset = min(offset + 100, len(model))  # goes on near where the last write ended
                else:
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
            if step % 7 == 0:
                blob.flush()
            around = max(0, offset - 50)
            assert blob.read(around, 200) == bytes(model[around:around + 200])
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


def test_changes_after_a_save_that_couldnt_delete_the_journal_are_kept(vault, tmp_path, monkeypatch) -> None:
    unlocked, _recovery = vault
    unlocked.make_folder("Before")

    def held(*_args, **_kwargs) -> None:
        raise PermissionError("held by a virus scanner")
    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", held)
        with contextlib.suppress(PermissionError):
            unlocked.index.save()
    unlocked.make_folder("After")
    unlocked.index._close_journal()  # power goes before the next save
    again = Vault.open(unlocked.folder).unlock("correct horse")
    assert sorted(e.path for e in again.index.entries()) == ["After", "Before"]
    again.close()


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


def _append(blob) -> None:
    blob.write(blob.size, b"more" * 9000)


def _overwrite_the_middle(blob) -> None:
    blob.write(CHUNK_SIZE - 50, b"new" * 30_000)


def _shorten(blob) -> None:
    blob.truncate(CHUNK_SIZE + 100)


def _save_anew(blob) -> None:
    """As most programs save: emptied, then written from the start."""
    blob.truncate(0)
    blob.write(0, b"anew" * 20_000)


def _write_a_little_at_a_time(blob) -> None:
    blob.gather_writes()
    for offset in range(CHUNK_SIZE - 9000, CHUNK_SIZE + 9000, 3000):
        blob.write(offset, b"bit" * 1000)
    for _ in range(4):
        blob.write(blob.size, b"end" * 1000)


@pytest.mark.parametrize("change", [_append, _overwrite_the_middle, _shorten, _save_anew, _write_a_little_at_a_time])
def test_power_lost_while_a_file_is_saved_leaves_the_old_or_the_new_one(vault, tmp_path, monkeypatch, change) -> None:
    unlocked, _recovery = vault
    old = sample(tmp_path, "note.txt", CHUNK_SIZE * 3 + 500).read_bytes()
    unlocked.add_file(tmp_path / "note.txt", "note.txt")
    unlocked.close()
    before = {p: p.read_bytes() for p in unlocked.folder.rglob("*") if p.is_file()}

    def save(limit: int) -> int:
        """Save with power for only so many bytes; returns how many were written."""
        budget = [limit]
        opened = Vault.open(unlocked.folder).unlock("correct horse")
        with monkeypatch.context() as patch:
            for module in (blob_module, undo_module):
                patch.setattr(module, "open", lambda *args: _CutHandle(open(*args), budget), raising=False)
            blob = opened.open_file("note.txt", writable=True)
            try:
                change(blob)
                blob.flush()
            except _PowerCut:
                pass
            finally:  # the files are left as they are, as the power cut does
                blob._handle.close()
                if blob._undo is not None and blob._undo._handle is not None:
                    blob._undo._handle.close()
        opened.index._close_journal()
        return limit - budget[0]

    def content() -> bytes:
        again = Vault.open(unlocked.folder).unlock("correct horse")
        with again.open_file("note.txt", writable=True) as blob:
            assert again.index.get("note.txt").size == blob.size
            data = blob.read(0, blob.size)
        again.close()
        return data

    needed = save(1 << 40)
    new = content()
    assert new != old
    cuts = sorted({0, 44, *random.Random(3).sample(range(needed), 40), needed - 1})
    for limit in cuts:
        for path in [p for p in unlocked.folder.rglob("*") if p.is_file() and p not in before]:
            path.unlink()
        for path, data in before.items():
            path.write_bytes(data)
        save(limit)
        assert content() in (old, new), f"cut after {limit} of {needed} bytes"


@pytest.mark.parametrize("room", [0, 40, 100, 5000, CHUNK_SIZE + 200, CHUNK_SIZE * 2 + 5000])
def test_a_full_disk_keeps_the_file_as_it_was_saved_last(vault, tmp_path, monkeypatch, room) -> None:
    unlocked, _recovery = vault
    old = sample(tmp_path, "log.txt", CHUNK_SIZE + 500).read_bytes()
    unlocked.add_file(tmp_path / "log.txt", "log.txt")
    budget = [room]
    with monkeypatch.context() as patch:
        for module in (blob_module, undo_module):
            patch.setattr(module, "open", lambda *args: _FullDisk(open(*args), budget), raising=False)
        with unlocked.open_file("log.txt", writable=True) as blob:
            with pytest.raises(OSError) as full:
                blob.write(blob.size, bytes(CHUNK_SIZE * 40))
            assert full.value.errno == errno.ENOSPC
            assert blob.read(0, blob.size) == old
    unlocked.close()
    again = Vault.open(unlocked.folder).unlock("correct horse")
    with again.open_file("log.txt") as blob:
        assert blob.read(0, blob.size) == old
    again.close()
    assert not any((unlocked.folder / "undo").iterdir())


@pytest.mark.parametrize("room", [0, 40, 5000])
def test_a_full_disk_refuses_gathered_writes_when_they_are_saved(vault, tmp_path, monkeypatch, room) -> None:
    unlocked, _recovery = vault
    old = sample(tmp_path, "log.txt", CHUNK_SIZE + 60_000).read_bytes()
    unlocked.add_file(tmp_path / "log.txt", "log.txt")
    with monkeypatch.context() as patch:
        budget = [1 << 40]
        patch.setattr(blob_module, "open", lambda *args: _FullDisk(open(*args), budget), raising=False)
        with unlocked.open_file("log.txt", writable=True) as blob:
            blob.gather_writes()
            blob.write(0, b"kept")
            blob.flush()
            blob._handle._handle.truncate(blob_module.stored_size(blob.size))  # no padding left to grow into
            budget[0] = room
            blob.write(blob.size, b"lost" * 1380)
            with pytest.raises(OSError) as full:
                blob.flush()
            assert full.value.errno == errno.ENOSPC
            assert blob.read(0, blob.size) == b"kept" + old[4:]
    unlocked.close()
    again = Vault.open(unlocked.folder).unlock("correct horse")
    with again.open_file("log.txt") as blob:
        assert blob.read(0, blob.size) == b"kept" + old[4:]
    again.close()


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


@pytest.mark.parametrize("written", [0, 1, 60, 118, 150, 300, 2000, 4287, 4288, 4289, 4400, 6000, 8575])
def test_power_lost_while_a_waiting_file_joins_the_vault_loses_nothing(open_vault, tmp_path, monkeypatch, written) -> None:
    unlocked, _recovery = open_vault
    unlocked.close()
    locked = Vault.open(unlocked.folder)
    source = sample(tmp_path, "clip.mp4", 200_000)
    locked.add_locked(source)
    budget = [written]
    with monkeypatch.context() as patch:
        patch.setattr(blob_module, "open", lambda *args: _CutHandle(open(*args), budget), raising=False)
        with contextlib.suppress(_PowerCut):
            locked.unlock("correct horse").absorb_inbox()
    again = locked.unlock("correct horse")
    again.absorb_inbox()
    assert [e.path for e in again.index.files()] == ["Downloads/clip.mp4"]
    out = tmp_path / "out"
    out.mkdir()
    assert again.export("Downloads/clip.mp4", out).read_bytes() == source.read_bytes()
    again.close()


def test_power_lost_before_a_listed_file_leaves_the_inbox_moves_it_once(open_vault, tmp_path, monkeypatch) -> None:
    unlocked, _recovery = open_vault
    unlocked.close()
    locked = Vault.open(unlocked.folder)
    source = sample(tmp_path, "song.mp3", 70_000)
    locked.add_locked(source)

    def cut(*_args) -> None:
        raise _PowerCut
    first = locked.unlock("correct horse")
    with monkeypatch.context() as patch:
        patch.setattr(vault_module.os, "replace", cut)
        with pytest.raises(_PowerCut):
            first.absorb_inbox()
    first.index._close_journal()  # as the power cut does
    again = locked.unlock("correct horse")
    again.absorb_inbox()
    assert [e.path for e in again.index.files()] == ["Downloads/song.mp3"] and locked.pending_inbox() == 0
    with again.open_file("Downloads/song.mp3") as blob:
        assert blob.read(0, blob.size) == source.read_bytes()
    again.close()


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


# ── Files that others put in the inbox ────────────────────────────────

def _send(folder: Path, public_key: bytes, path: str, data: bytes, file_id: bytes = b"", times: str = "1") -> None:
    """Put a file in the inbox as another program could, which has only the vault's public key."""
    details = f'{{"path": {json.dumps(path)}, "mtime": {times}, "ctime": 1}}'.encode()
    raw = struct.pack(">H", len(details)) + details
    meta = BlobMeta("x", 1, 1)
    target = folder / "inbox" / (secrets.token_hex(16))
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(BlobMeta, "pack", lambda _self: raw.ljust(blob_module._META_PLAIN, b"\0"))
        if file_id:
            patch.setattr(blob_module, "token_bytes", lambda n, real=secrets.token_bytes: file_id if n == 16 else real(n))
        with Blob.create_sealed(target, public_key, meta) as blob:
            blob.write(0, data)


@pytest.mark.parametrize(("path", "times"), [("../../evil.exe", "1"), ("con", "1"), ("a?b", "1"), ("", "1"), ("/", "1"),
                                             ("n" * 300, "1"), ("\ud800.txt", "1"), ("Downloads/film.mp4", "1"),
                                             ("ok.txt", "1e400"), ("ok.txt", "9" * 400), ("ok.txt", '"soon"'), ("ok.txt", "[" * 1900)])
def test_a_waiting_file_with_odd_details_never_keeps_the_vault_shut(open_vault, tmp_path, path, times) -> None:
    unlocked, _recovery = open_vault
    unlocked.add_file(sample(tmp_path, "mine.txt", 10), "Downloads")  # a file has the folder's name
    unlocked.close()
    public_key = Vault.open(unlocked.folder).header.public_key
    _send(unlocked.folder, public_key, path, b"content", times=times)
    _send(unlocked.folder, public_key, "fine.txt", b"fine")
    for _time in range(2):
        again = Vault.open(unlocked.folder).unlock("correct horse")
        again.absorb_inbox()
        paths = {entry.path for entry in again.index.files()}
        assert {"Downloads", "fine.txt"} <= paths and all(clean_path(p) == p and p for p in paths)
        again.close()


def test_a_waiting_file_cant_take_the_place_of_one_in_the_vault(open_vault, tmp_path) -> None:
    unlocked, _recovery = open_vault
    entry = unlocked.add_file(sample(tmp_path, "contract.pdf", 5000), "contract.pdf")
    unlocked.close()
    file_id = bytes.fromhex(entry.file_id)
    mine = blob_path(unlocked.folder, file_id)
    public_key = Vault.open(unlocked.folder).header.public_key
    for deleted in (False, True):  # also when the one in the vault is gone
        _send(unlocked.folder, public_key, "contract.pdf", b"forged" * 1000, file_id)
        kept = mine.read_bytes()
        if deleted:
            mine.unlink()
        again = Vault.open(unlocked.folder).unlock("correct horse")
        assert again.absorb_inbox() == [] and again.absorb_inbox() == []
        assert [e.path for e in again.index.files()] == ["contract.pdf"]
        assert mine.exists() is not deleted and (deleted or mine.read_bytes() == kept)
        again.close()


def test_a_file_cut_off_while_it_was_added_never_joins_and_is_cleaned_up(open_vault, tmp_path, monkeypatch) -> None:
    """Killed in the middle of `vault add`: no empty file with its name, nothing said to be waiting, no space kept."""
    unlocked, _recovery = open_vault
    unlocked.close()
    locked = Vault.open(unlocked.folder)
    film, seen = sample(tmp_path, "film.mkv", 9_000_000), []

    def look(done: int, _total: int) -> None:  # while it is written, as by Media Downloader into an open vault
        if not seen:
            again = Vault.open(unlocked.folder).unlock("correct horse")
            seen.append((again.absorb_inbox(), locked.pending_inbox(), len(list((unlocked.folder / "inbox").iterdir()))))
            again.close()

    locked.add_locked(film, progress=look)
    assert seen == [([], 0, 1)] and locked.pending_inbox() == 1
    whole = next((unlocked.folder / "inbox").iterdir())
    part = whole.rename(whole.with_name(whole.name + ".part"))  # as a kill leaves it
    again = Vault.open(unlocked.folder).unlock("correct horse")
    assert again.absorb_inbox() == [] and part.exists()  # it may still be written
    os.utime(part, (time.time() - 7200,) * 2)
    assert again.absorb_inbox() == [] and not part.exists() and list(again.index.files()) == []
    again.close()


def test_only_one_of_the_waiting_files_that_share_an_id_ever_gets_a_key(open_vault, tmp_path) -> None:
    """A second one with a key could take the first one's place later."""
    unlocked, _recovery = open_vault
    unlocked.close()
    public_key, file_id = Vault.open(unlocked.folder).header.public_key, secrets.token_bytes(16)
    for name in ("first.txt", "second.txt"):
        _send(unlocked.folder, public_key, name, name.encode() * 100, file_id)
    again = Vault.open(unlocked.folder).unlock("correct horse")
    joined = again.absorb_inbox()
    assert len(joined) == 1
    blob_path(unlocked.folder, file_id).unlink()
    assert again.absorb_inbox() == [] and not blob_path(unlocked.folder, file_id).exists()
    again.close()


def test_a_waiting_file_with_an_unusable_key_is_left_alone(open_vault, tmp_path) -> None:
    unlocked, _recovery = open_vault
    unlocked.close()
    locked = Vault.open(unlocked.folder)
    waiting = locked.add_locked(sample(tmp_path, "a.txt", 10))
    raw = bytearray(waiting.read_bytes())
    raw[26:58] = bytes(32)  # a public key every private key gives the same secret with
    waiting.write_bytes(raw)
    again = locked.unlock("correct horse")
    assert again.absorb_inbox() == [] and waiting.exists()
    again.close()
