# vault.py - a vault folder: its header, unlocking it, and the file operations every front end shares
#
# A vault is an ordinary folder:
#   vault.gfgv            the header (JSON): id, Argon2id settings and salt, the master key wrapped
#                         by the password and by the recovery key, the vault's name sealed with a
#                         key from the master key, for a vault that takes files while locked its
#                         X25519 public key and the private key wrapped by the master key, and a
#                         MAC over all of it
#   vault.gfgv.copy       the same again: without a header nothing opens the vault
#   index.gfgvi(.journal) the folder tree (index.py)
#   data\ab\<id>          one blob per file (blob.py)
#   undo\<id>             a file's old parts while a program saves into it (undo.py)
#   inbox\<id>            files added while the vault was locked, sealed to its public key
#   previews\<name>       small pictures of photos, videos, and songs (previews.py)
#
# The header's MAC uses a key derived from the master key, so a header changed on disk (a lowered
# Argon2id cost, a public key added or swapped) is caught as soon as the vault is unlocked.
#
# Two kinds of vault: a sealed one (made in gfgLock) has no public key, so nothing can be put into
# it without its password. One that takes files while locked (made for Media Downloader) publishes
# a public key that files are sealed to; apps that add files that way pin its fingerprint when the
# password is checked. Either kind can become the other while it is unlocked.
#
# The name is in the header only sealed: a locked vault's folder doesn't say what it is called.
# gfgLock's list of vaults (registry.py, outside the vault) keeps the name for showing it locked.

from __future__ import annotations

import base64
import contextlib
import hashlib
import hmac
import json
import os
import time
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from secrets import token_bytes

from gfglock.core.format_v2 import DEFAULT_KDF, KdfParams
from gfglock.core.vault import keys
from gfglock.core.vault.blob import CHUNK_SIZE, KIND_MASTER, Blob, BlobError, BlobMeta, blob_path, undo_path
from gfglock.core.vault.index import Entry, VaultIndex, VaultPathError, clean_path
from gfglock.core.vault.keys import NamedError, VaultKeyError
from gfglock.core.vault.previews import PreviewStore
from gfglock.core.vault.undo import UNDO_FOLDER

VAULT_FILE = "vault.gfgv"
HEADER_COPY = "vault.gfgv.copy"
FORMAT = "gfgLock vault"
FORMAT_VERSION = 2
ID_SIZE = 16
DEFAULT_INBOX_FOLDER = "Downloads"
_PASSWORD_AAD = b"gfgLock vault password slot"
_RECOVERY_AAD = b"gfgLock vault recovery slot"
_PRIVATE_AAD = b"gfgLock vault private key"
_NAME_AAD = b"gfgLock vault name"
_NAME_KEY = b"gfgLock vault name key"
_COPY_STEP = CHUNK_SIZE * 16
# A file being added to a locked vault, until it is whole; one untouched this long was cut off.
_PART_SUFFIX = ".part"
_PART_KEPT_S = 3600
_JOINING_AT_ONCE = 8

Progress = Callable[[int, int], None]  # (bytes done, bytes in all)
Stop = Callable[[], bool]


class VaultError(NamedError):
    """Anything a vault operation reports to the user, in plain words."""


class VaultVersionError(VaultError):
    """A vault another version of gfgLock made."""


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _unb64(text: object) -> bytes:
    if not isinstance(text, str):
        raise VaultError("the vault's header is damaged")
    try:
        return base64.b64decode(text, validate=True)
    except ValueError as error:
        raise VaultError("the vault's header is damaged") from error


@dataclass(frozen=True)
class VaultHeader:
    """The contents of vault.gfgv."""

    vault_id: bytes
    name_slot: bytes
    created: str
    kdf: KdfParams
    salt: bytes
    password_slot: bytes
    recovery_slot: bytes
    public_key: bytes = b""  # empty for a sealed vault
    private_slot: bytes = b""
    mac: bytes = b""

    @property
    def takes_locked_files(self) -> bool:
        """True when files can be added while the vault is locked (it has a public key)."""
        return bool(self.public_key)

    def _fields(self) -> dict:
        return {
            "format": FORMAT, "version": FORMAT_VERSION, "id": self.vault_id.hex(), "name_slot": _b64(self.name_slot),
            "created": self.created,
            "kdf": {"memory_kib": self.kdf.memory_kib, "iterations": self.kdf.iterations, "lanes": self.kdf.lanes},
            "salt": _b64(self.salt), "password_slot": _b64(self.password_slot),
            "recovery_slot": _b64(self.recovery_slot), "public_key": _b64(self.public_key),
            "private_slot": _b64(self.private_slot),
        }

    def compute_mac(self, master: bytes) -> bytes:
        body = json.dumps(self._fields(), sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        return hmac.new(keys.subkey(master, b"gfgLock vault header mac"), body, hashlib.sha256).digest()

    def signed(self, master: bytes) -> VaultHeader:
        return replace(self, mac=self.compute_mac(master))

    def verify(self, master: bytes) -> None:
        if not hmac.compare_digest(self.mac, self.compute_mac(master)):
            raise VaultError("the vault's header was changed outside gfgLock")

    def save(self, folder: Path) -> None:
        """Write vault.gfgv atomically, and then its copy."""
        data = self._fields() | {"mac": _b64(self.mac)}
        temp = folder / (VAULT_FILE + ".tmp")
        for name in (VAULT_FILE, HEADER_COPY):
            with open(temp, "w", encoding="utf-8", newline="\n") as handle:
                json.dump(data, handle, ensure_ascii=False, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp, folder / name)

    def check_copy(self, folder: Path) -> None:
        """Make the header's copy, or bring it up to date: an old one would keep an old password working."""
        try:
            same = (folder / HEADER_COPY).read_bytes() == (folder / VAULT_FILE).read_bytes()
        except OSError:
            same = False
        if not same:
            self.save(folder)

    @staticmethod
    def load(folder: Path) -> VaultHeader:
        """The vault's header, or its copy when the header is missing or damaged."""
        try:
            return VaultHeader._read(folder / VAULT_FILE)
        except VaultVersionError:
            raise
        except VaultError as error:
            try:
                return VaultHeader._read(folder / HEADER_COPY)
            except VaultError:
                raise error from error.__cause__

    @staticmethod
    def _read(path: Path) -> VaultHeader:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError as error:
            raise VaultError("this folder isn't a vault") from error
        except (OSError, ValueError) as error:
            raise VaultError("the vault's header can't be read") from error
        if not isinstance(data, dict) or data.get("format") != FORMAT:
            raise VaultError("this folder isn't a vault")
        version = data.get("version")
        if isinstance(version, int) and version < FORMAT_VERSION:
            raise VaultVersionError("this vault was made by an early test version of gfgLock and can't be opened by this one")
        if version != FORMAT_VERSION:
            raise VaultVersionError("this vault needs a newer gfgLock")
        try:
            kdf = KdfParams(int(data["kdf"]["memory_kib"]), int(data["kdf"]["iterations"]), int(data["kdf"]["lanes"]))
            kdf.check()
            vault_id = bytes.fromhex(data["id"])
            header = VaultHeader(vault_id, _unb64(data["name_slot"]), str(data["created"]), kdf, _unb64(data["salt"]),
                                 _unb64(data["password_slot"]), _unb64(data["recovery_slot"]),
                                 _unb64(data["public_key"]), _unb64(data["private_slot"]), _unb64(data["mac"]))
        except (KeyError, TypeError, ValueError) as error:
            raise VaultError("the vault's header is damaged") from error
        if len(vault_id) != ID_SIZE or len(header.public_key) not in (0, keys.PUBLIC_KEY_SIZE) \
                or bool(header.public_key) != bool(header.private_slot):
            raise VaultError("the vault's header is damaged")
        return header


def is_vault(folder: Path) -> bool:
    """True when the folder holds a vault header."""
    return (folder / VAULT_FILE).is_file() or (folder / HEADER_COPY).is_file()


class Vault:
    """A vault as it is while locked: its header, unlocking, and adding files to its inbox."""

    def __init__(self, folder: Path, header: VaultHeader) -> None:
        self.folder = folder
        self.header = header

    @property
    def vault_id(self) -> str:
        return self.header.vault_id.hex()

    @property
    def takes_locked_files(self) -> bool:
        return self.header.takes_locked_files

    @property
    def fingerprint(self) -> str:
        """The public key's fingerprint, which apps adding files pin ("" for a sealed vault)."""
        return keys.fingerprint(self.header.public_key) if self.header.public_key else ""

    @staticmethod
    def open(folder: Path) -> Vault:
        return Vault(folder, VaultHeader.load(folder))

    @staticmethod
    def create(folder: Path, name: str, password: str, kdf: KdfParams = DEFAULT_KDF,
               takes_locked_files: bool = False) -> tuple[UnlockedVault, str]:
        """Make a new vault in an empty (or new) folder; returns it unlocked, and its recovery key's text.

        A sealed vault (the default) takes files only while unlocked; `takes_locked_files` gives it a
        public key so files can be added while it is locked.
        """
        name = name.strip()
        if not name:
            raise VaultError("give the vault a name")
        if not password:
            raise VaultError("choose a password")
        if folder.exists() and any(folder.iterdir()):
            raise VaultError("choose an empty folder for the vault")
        folder.mkdir(parents=True, exist_ok=True)
        vault_id = token_bytes(ID_SIZE)
        master = keys.new_key()
        salt = token_bytes(16)
        recovery = keys.new_recovery_key()
        public, private_slot = _key_pair(master, vault_id) if takes_locked_files else (b"", b"")
        header = VaultHeader(
            vault_id, _seal_name(master, vault_id, name), datetime.now(timezone.utc).isoformat(timespec="seconds"),
            kdf, salt,
            keys.seal(keys.password_kek(password, kdf, salt), master, _PASSWORD_AAD + vault_id),
            keys.seal(keys.recovery_kek(recovery, vault_id), master, _RECOVERY_AAD + vault_id),
            public, private_slot).signed(master)
        (folder / "data").mkdir(exist_ok=True)
        header.save(folder)
        unlocked = UnlockedVault(folder, header, master)
        unlocked.index.save()
        return unlocked, keys.format_recovery_key(recovery)

    def unlock(self, password: str, reading: bool = False) -> UnlockedVault:
        """The vault unlocked with its password; VaultError when the password is wrong. With `reading`,
        another gfgLock has it open, and this one changes nothing on the disk."""
        kek = keys.password_kek(password, self.header.kdf, self.header.salt)
        try:
            master = keys.open_sealed(kek, self.header.password_slot, _PASSWORD_AAD + self.header.vault_id, "")
        except VaultKeyError as error:
            raise VaultError("wrong password") from error
        return self._unlocked(master, reading)

    def check_password(self, password: str) -> bool:
        """True when the password opens this vault. Only the key is unwrapped: no file or list of files is
        read or written, so it is safe while gfgLock has the vault open."""
        kek = keys.password_kek(password, self.header.kdf, self.header.salt)
        try:
            master = keys.open_sealed(kek, self.header.password_slot, _PASSWORD_AAD + self.header.vault_id, "")
        except VaultKeyError:
            return False
        self.header.verify(master)
        return True

    def recover(self, recovery_text: str) -> UnlockedVault:
        """The vault unlocked with its recovery key; set a new password with `change_password` next."""
        try:
            recovery = keys.parse_recovery_key(recovery_text)
        except VaultKeyError as error:
            raise VaultError(str(error)) from error
        try:
            master = keys.open_sealed(keys.recovery_kek(recovery, self.header.vault_id), self.header.recovery_slot,
                                      _RECOVERY_AAD + self.header.vault_id, "")
        except VaultKeyError as error:
            raise VaultError("that recovery key belongs to another vault") from error
        return self._unlocked(master)

    def _unlocked(self, master: bytes, reading: bool = False) -> UnlockedVault:
        self.header.verify(master)
        return UnlockedVault(self.folder, self.header, master, reading)

    def add_locked(self, source: Path, into: str = DEFAULT_INBOX_FOLDER, pinned: str = "",
                   progress: Progress | None = None, stop: Stop | None = None) -> Path:
        """Seal a file into the inbox without the password; it joins `into` at the next unlock.

        `pinned` is the public-key fingerprint the caller saw while the vault was unlocked; a
        different key means the header was replaced, and nothing is written.
        """
        if not self.header.takes_locked_files:
            raise VaultError("this vault is sealed: it takes files only while it is unlocked in gfgLock")
        if pinned and pinned != self.fingerprint:
            raise VaultError("this vault's key changed since it was linked; unlock it in gfgLock to check it")
        name = source.name
        path = f"{clean_path(into)}/{name}" if clean_path(into) else name
        stat = source.stat()
        target = self.folder / "inbox" / token_bytes(ID_SIZE).hex()
        # Under its final name only once it is whole: an unlock could take a file still being written, or one
        # that was cut off, for an empty one.
        part = target.with_name(target.name + _PART_SUFFIX)
        blob = Blob.create_sealed(part, self.header.public_key, BlobMeta(clean_path(path), stat.st_mtime_ns, stat.st_ctime_ns))
        os.replace(_copy_into(source, blob, part, progress, stop), target)
        return target

    def pending_inbox(self) -> int:
        """How many files wait in the inbox for the next unlock (none for a sealed vault, which never
        takes them)."""
        return len(_waiting(self.folder)) if self.takes_locked_files else 0


def _waiting(folder: Path) -> list[Path]:
    """The whole files in a vault's inbox, without the ones still being written."""
    inbox = folder / "inbox"
    if not inbox.is_dir():
        return []
    return sorted(p for p in inbox.iterdir() if p.is_file() and p.suffix != _PART_SUFFIX)


def _id_of(sealed: Path) -> bytes:
    """A waiting file's id; b"" when it can't be read."""
    try:
        return Blob.read_id(sealed)[0]
    except (BlobError, OSError):
        return b""


def _drop_cut_off(folder: Path) -> None:
    """Delete what an add that was cut off (a crash, a power cut) left in the inbox. One still being written
    changes all the time, so its age tells them apart."""
    oldest = time.time() - _PART_KEPT_S
    for part in (folder / "inbox").glob(f"*{_PART_SUFFIX}"):
        with contextlib.suppress(OSError):
            if part.stat().st_mtime < oldest:
                part.unlink()


def _seal_name(master: bytes, vault_id: bytes, name: str) -> bytes:
    return keys.seal(keys.subkey(master, _NAME_KEY), name.encode("utf-8"), _NAME_AAD + vault_id)


def _key_pair(master: bytes, vault_id: bytes) -> tuple[bytes, bytes]:
    """A new public key and its private key wrapped by the master key (the header's two fields)."""
    private, public = keys.new_key_pair()
    return public, keys.seal(master, private, _PRIVATE_AAD + vault_id)


def _copy_into(source: Path, blob: Blob, target: Path, progress: Progress | None, stop: Stop | None) -> Path:
    """Stream a file's bytes into a new blob; a stopped or failed copy leaves no blob behind."""
    total = source.stat().st_size
    done = 0
    try:
        with blob, open(source, "rb") as reader:
            while chunk := reader.read(_COPY_STEP):
                if stop is not None and stop():
                    raise VaultError("stopped")
                blob.write(done, chunk)
                done += len(chunk)
                if progress is not None:
                    progress(done, total)
            blob.flush()
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    return target


class UnlockedVault:
    """An unlocked vault: its master key, its folder tree, and the operations on its files."""

    def __init__(self, folder: Path, header: VaultHeader, master: bytes, reading: bool = False) -> None:
        self.folder = folder
        self.header = header
        self._master = master
        self._private = self._open_private()
        self.name = keys.open_sealed(keys.subkey(master, _NAME_KEY), header.name_slot, _NAME_AAD + header.vault_id,
                                     "the vault's header is damaged").decode("utf-8")
        self.index = VaultIndex(folder, keys.subkey(master, b"gfgLock vault index key"), header.vault_id)
        self.index.load(reading)
        self.previews = PreviewStore(folder, master, header.vault_id)
        if not reading:
            header.check_copy(folder)
            self._undo_cut_off_saves()
            if self.index.from_backup:
                self._list_again()
            self.previews.tidy(e.file_id for e in self.index.files())

    def _open_private(self) -> bytes | None:
        if not self.header.private_slot:
            return None
        return keys.open_sealed(self._master, self.header.private_slot, _PRIVATE_AAD + self.header.vault_id,
                                "the vault's header is damaged")

    def _undo_cut_off_saves(self) -> None:
        """Put back the files whose last save a crash or a power cut stopped halfway."""
        folder = self.folder / UNDO_FOLDER
        for undo in sorted(folder.iterdir()) if folder.is_dir() else []:
            try:
                found = Blob.recover(blob_path(self.folder, bytes.fromhex(undo.name)), undo, self._master)
            except (OSError, ValueError):
                continue  # tried again at the next unlock
            entry = next((e for e in self.index.files() if e.file_id == undo.name), None)
            if found is not None and entry is not None and (entry.size, entry.version) != found:
                self.index.put(replace(entry, size=found[0], version=found[1]))

    def _list_again(self) -> None:
        """The index was damaged and the one before it is in use: list the files added since, and drop the
        ones deleted since."""
        listed = {e.file_id: e for e in self.index.files()}
        there = {p.name: p for p in (self.folder / "data").glob("*/*")}
        for file_id in listed.keys() - there.keys():
            self.index.remove(listed[file_id].path)
        for file_id in sorted(there.keys() - listed.keys()):
            entry = self._entry_of(there[file_id])
            if entry is not None:
                self.index.put(replace(entry, path=self.index.unique_path(entry.path)))
        self.index.save()

    def _entry_of(self, blob_file: Path) -> Entry | None:
        """A blob's entry from what it says about itself; None when it can't be read. One whose details are
        damaged, but not its content, is named after its id."""
        try:
            with Blob.open(blob_file, self._master, private_key=self._private) as blob:
                file_id, size, version = blob.file_id, blob.size, blob.version
        except (BlobError, VaultKeyError, OSError):
            return None
        try:
            meta = Blob.read_meta(blob_file, self._master, self._private)[2]
        except (BlobError, VaultKeyError, OSError):
            now = time.time_ns()
            meta = BlobMeta(f"Recovered/{file_id.hex()[:8]}", now, now)
        return Entry(meta.path, "file", file_id.hex(), size, meta.mtime_ns, meta.ctime_ns, version=version)

    @property
    def vault_id(self) -> str:
        return self.header.vault_id.hex()

    @property
    def takes_locked_files(self) -> bool:
        return self.header.takes_locked_files

    @property
    def fingerprint(self) -> str:
        return keys.fingerprint(self.header.public_key) if self.header.public_key else ""

    def set_takes_locked_files(self, on: bool) -> None:
        """Let files be added while the vault is locked (a new public key), or seal it (the key is
        dropped, so files sealed to it are refused). Files waiting in the inbox join first."""
        if on == self.takes_locked_files:
            return
        if on:
            public, private_slot = _key_pair(self._master, self.header.vault_id)
        else:
            self.absorb_inbox()
            public, private_slot = b"", b""
        self._save_header(replace(self.header, public_key=public, private_slot=private_slot))
        self._private = self._open_private()

    @property
    def master_key(self) -> bytes:
        """For the native file system, which reads and writes blobs itself."""
        return self._master

    # ── Files ─────────────────────────────────────────────────────────

    def add_file(self, source: Path, dest: str, progress: Progress | None = None, stop: Stop | None = None) -> Entry:
        """Encrypt a file into the vault at `dest` (a free name is picked when it is taken)."""
        dest = self.index.unique_path(dest)
        stat = source.stat()
        file_id = token_bytes(ID_SIZE)
        target = blob_path(self.folder, file_id)
        blob = Blob.create(target, self._master, BlobMeta(dest, stat.st_mtime_ns, stat.st_ctime_ns), file_id)
        _copy_into(source, blob, target, progress, stop)
        return self._list(target, Entry(dest, "file", file_id.hex(), stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns,
                                        version=blob.version))

    def _list(self, blob: Path, entry: Entry) -> Entry:
        """Put a new blob's entry in the index; a blob that can't be listed (the vault was locked) goes."""
        try:
            return self.index.put(entry)
        except BaseException:
            blob.unlink(missing_ok=True)
            raise

    def create_file(self, path: str, attributes: int = 0) -> tuple[Entry, Blob]:
        """A new, empty file at `path` (which must be free), open for writing."""
        if self.index.get(path) is not None:
            raise VaultError("something with that name is already there")
        now = time.time_ns()
        file_id = token_bytes(ID_SIZE)
        blob = Blob.create(blob_path(self.folder, file_id), self._master, BlobMeta(clean_path(path), now, now), file_id,
                           undo_path(self.folder, file_id))
        try:
            entry = self.index.put(Entry(path, "file", file_id.hex(), 0, now, now, attributes, version=blob.version))
        except BaseException:
            blob.close()
            blob_path(self.folder, file_id).unlink(missing_ok=True)
            raise
        return entry, blob

    def set_entry(self, entry: Entry) -> Entry:
        """Store an entry's changed size, times, or attributes."""
        return self.index.put(entry)

    def replace_file(self, path: str, source: Path) -> Entry:
        """Put a file's new content in place of a vault file's, keeping its path (a saved copy)."""
        entry = self.index.get(path)
        if entry is None or entry.is_dir:
            raise VaultError("that file isn't in the vault any more")
        stat = source.stat()
        file_id = token_bytes(ID_SIZE)
        target = blob_path(self.folder, file_id)
        blob = Blob.create(target, self._master, BlobMeta(entry.path, stat.st_mtime_ns, entry.ctime_ns), file_id)
        _copy_into(source, blob, target, None, None)
        updated = self._list(target, replace(entry, file_id=file_id.hex(), size=stat.st_size,
                                             mtime_ns=stat.st_mtime_ns, version=blob.version))
        blob_path(self.folder, bytes.fromhex(entry.file_id)).unlink(missing_ok=True)
        self.previews.remove(entry.file_id)
        return updated

    def add_folder(self, source: Path, dest: str, progress: Progress | None = None, stop: Stop | None = None) -> list[Entry]:
        """Encrypt a folder and everything in it into the vault under `dest`."""
        added: list[Entry] = []
        dest = self.index.unique_path(dest)
        self.make_folder(dest)
        for root, folders, files in os.walk(source):
            folders.sort()
            relative = Path(root).relative_to(source).as_posix()
            base = dest if relative == "." else f"{dest}/{relative}"
            for folder in folders:
                self.make_folder(f"{base}/{folder}")
            for name in sorted(files):
                added.append(self.add_file(Path(root) / name, f"{base}/{name}", progress, stop))
        return added

    def make_folder(self, path: str) -> Entry:
        existing = self.index.get(path)
        if existing is not None:
            if not existing.is_dir:
                raise VaultError(f"{existing.name} is a file, not a folder", "a file is where a folder should be")
            return existing
        now = datetime.now(timezone.utc).timestamp()
        return self.index.put(Entry(path, "dir", mtime_ns=int(now * 1e9), ctime_ns=int(now * 1e9)))

    def open_file(self, path: str, writable: bool = False) -> Blob:
        """Open a file's blob; one older than the index records (an earlier copy put back) is refused."""
        entry = self.index.get(path)
        if entry is None or entry.is_dir:
            raise VaultError("that file isn't in the vault any more")
        file_id = bytes.fromhex(entry.file_id)
        blob = Blob.open(blob_path(self.folder, file_id), self._master, writable, undo=undo_path(self.folder, file_id))
        if blob.version < entry.version:
            blob.close()
            raise BlobError(f"{entry.name} was replaced by an older copy of itself outside gfgLock",
                            "a file was replaced by an older copy of itself outside gfgLock")
        if writable and (entry.size, entry.version) != (blob.size, blob.version):
            # A crash came between the last save and its record in the index.
            self.index.put(replace(entry, size=blob.size, version=blob.version))
        return blob

    def export(self, path: str, dest_folder: Path, progress: Progress | None = None, stop: Stop | None = None) -> Path:
        """Decrypt a copy of a vault file into a folder outside it; returns the new file's path. A damaged
        file, or an older copy put in its place, is a VaultError that says so."""
        entry = self.index.get(path)
        if entry is None or entry.is_dir:
            raise VaultError("that file isn't in the vault any more")
        target = _free_name(dest_folder / entry.name)
        partial = target.with_name(f".{token_bytes(8).hex()}.gfgpart")
        try:
            with self.open_file(path) as blob, open(partial, "xb") as writer:
                done = 0
                while done < blob.size:
                    if stop is not None and stop():
                        raise VaultError("stopped")
                    data = blob.read(done, _COPY_STEP)
                    writer.write(data)
                    done += len(data)
                    if progress is not None:
                        progress(done, blob.size)
                writer.flush()
                os.fsync(writer.fileno())  # its original may leave the vault next
            os.utime(partial, ns=(entry.mtime_ns, entry.mtime_ns))
            os.replace(partial, target)
        except BlobError as error:
            partial.unlink(missing_ok=True)
            raise VaultError(str(error)) from error
        except BaseException:
            partial.unlink(missing_ok=True)
            raise
        return target

    def remove(self, path: str) -> int:
        """Delete a file or folder from the vault for good; returns how many files went."""
        removed = self.index.remove(path)
        for entry in removed:
            if not entry.is_dir:
                blob_path(self.folder, bytes.fromhex(entry.file_id)).unlink(missing_ok=True)
                self.previews.remove(entry.file_id)
        return sum(1 for e in removed if not e.is_dir)

    def rename(self, old: str, new: str) -> Entry:
        """Move or rename a file or folder; each moved file's blob learns its new path (for Repair)."""
        entry = self.index.rename(old, new)
        moved = [entry] if not entry.is_dir else [e for e in self.index.files()
                                                  if e.path.casefold().startswith(entry.path.casefold() + "/")]
        for item in moved:
            self._store_meta(item)
        return entry

    def _store_meta(self, entry: Entry) -> None:
        with Blob.open(blob_path(self.folder, bytes.fromhex(entry.file_id)), self._master, writable=True) as blob:
            blob.set_meta(BlobMeta(entry.path, entry.mtime_ns, entry.ctime_ns))

    # ── Inbox, repair ─────────────────────────────────────────────────

    def absorb_inbox(self) -> list[Entry]:
        """Move files added while the vault was locked into its folders; returns them. A sealed vault
        has no private key, so anything in its inbox stays there unopened (see foreign_inbox)."""
        if self._private is None:
            return []
        _drop_cut_off(self.folder)
        waiting = _waiting(self.folder)
        added = []
        listed = {e.file_id: e for e in self.index.files()}
        # Each file's new key waits for the disk; side by side, thousands of files join in half the time. Files that
        # share an id take their turn below: only one of them may get a key.
        if len(waiting) > 1:
            with ThreadPoolExecutor(_JOINING_AT_ONCE) as pool:
                ids = list(pool.map(_id_of, waiting))
                shared = Counter(ids)
                list(pool.map(lambda sealed: self._take_key(sealed, listed),
                              [sealed for sealed, file_id in zip(waiting, ids) if shared[file_id] == 1]))
        for sealed in waiting:
            try:
                file_id = self._take_key(sealed, listed)
                if file_id is None:
                    continue
                entry, target = listed.get(file_id.hex()), blob_path(self.folder, file_id)
                meta = Blob.read_meta(sealed, self._master)[2]
                with Blob.open(sealed, self._master) as blob:
                    size, version = blob.size, blob.version
            except (BlobError, VaultKeyError, OSError):
                continue  # one that was cut short or isn't for this vault stays for Repair to report
            # Listed first: a file that power is lost for here is still in the inbox, and moves next time.
            if entry is None:
                entry = self._list_received(Entry(meta.path, "file", file_id.hex(), size, meta.mtime_ns, meta.ctime_ns,
                                                  version=version))
            if entry is None:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(sealed, target)
            if entry.path != meta.path:
                self._store_meta(entry)
            added.append(entry)
        return added

    def _take_key(self, sealed: Path, listed: dict[str, Entry]) -> bytes | None:
        """Give a waiting file its key in this vault; returns its id. None when it can't join: it is damaged, isn't
        for this vault, or has the id of a file in the vault, whose place it may not take (anyone can put a file here)."""
        try:
            file_id, kind = Blob.read_id(sealed)
            if blob_path(self.folder, file_id).exists() or (file_id.hex() in listed and kind != KIND_MASTER):
                return None
            if self._private is not None:
                Blob.rewrap(sealed, self._master, self._private)
            return file_id
        except (BlobError, VaultKeyError, OSError):
            return None

    def _list_received(self, entry: Entry) -> Entry | None:
        """List a file from the inbox where it asks to be, or else in the top folder: whoever sent it didn't see
        what the vault holds, and may have made its path up. None when no name is left for it."""
        name = entry.path.replace("\\", "/").rpartition("/")[2]
        for path in (entry.path, name, f"Received {entry.file_id[:8]}"):
            with contextlib.suppress(VaultPathError):
                if clean_path(path):
                    return self.index.put(replace(entry, path=self.index.unique_path(path)))
        return None

    def foreign_inbox(self) -> int:
        """How many files wait in the inbox of a sealed vault: they were put there outside gfgLock and
        are never added."""
        return len(_waiting(self.folder)) if self._private is None else 0

    def repair(self) -> tuple[int, int]:
        """Rebuild the folder tree from the blobs; returns (files found, files that couldn't be read)."""
        entries: list[Entry] = []
        bad = 0
        data = self.folder / "data"
        paths: set[str] = set()
        for blob_file in sorted(data.glob("*/*")) if data.is_dir() else []:
            entry = self._entry_of(blob_file)
            if entry is None:
                bad += 1
                continue
            path = entry.path
            number = 2
            while path.casefold() in paths:
                stem, dot, ext = entry.path.rpartition(".")
                path = f"{stem} ({number}).{ext}" if dot else f"{entry.path} ({number})"
                number += 1
            paths.add(path.casefold())
            entries.append(replace(entry, path=path))
        folders = {e.path.rsplit("/", 1)[0] for e in entries if "/" in e.path}
        for folder in list(folders):
            while "/" in folder:
                folder = folder.rsplit("/", 1)[0]
                folders.add(folder)
        entries += [Entry(f, "dir") for f in sorted(folders)]
        self.index.replace_all(entries)
        return len(entries) - len(folders), bad

    # ── Keys ──────────────────────────────────────────────────────────

    def change_password(self, new_password: str) -> None:
        if not new_password:
            raise VaultError("choose a password")
        salt = token_bytes(16)
        kdf = DEFAULT_KDF
        slot = keys.seal(keys.password_kek(new_password, kdf, salt), self._master, _PASSWORD_AAD + self.header.vault_id)
        self._save_header(replace(self.header, kdf=kdf, salt=salt, password_slot=slot))

    def new_recovery_key(self) -> str:
        """Replace the recovery key; the old one stops working. Returns the new key's text."""
        recovery = keys.new_recovery_key()
        slot = keys.seal(keys.recovery_kek(recovery, self.header.vault_id), self._master,
                         _RECOVERY_AAD + self.header.vault_id)
        self._save_header(replace(self.header, recovery_slot=slot))
        return keys.format_recovery_key(recovery)

    def _save_header(self, header: VaultHeader) -> None:
        header = header.signed(self._master)
        header.save(self.folder)
        self.header = header

    def close(self) -> None:
        """Save the folder tree, and change nothing after that; the vault is locked once nothing holds this
        object."""
        self.index.close()


def _free_name(path: Path) -> Path:
    if not path.exists():
        return path
    for number in range(2, 10_000):
        candidate = path.with_name(f"{path.stem} ({number}){path.suffix}")
        if not candidate.exists():
            return candidate
    raise VaultError("too many files share that name")


__all__ = ["Vault", "UnlockedVault", "VaultError", "VaultHeader", "VaultKeyError", "VaultPathError", "is_vault",
           "DEFAULT_INBOX_FOLDER"]
