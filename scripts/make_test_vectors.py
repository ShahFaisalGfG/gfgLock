"""Write the test vectors gfgLock for Android is checked against, using the desktop's own code.

The Android app (android/) reads and writes the same files and vaults as the desktop, so the
desktop's Python code is the source of truth: this script runs it with seeded randomness and
writes what it made, and what it expects, into android/format/src/test/resources/vectors/. It also
writes Python's case folding table, which the Android vault index uses to compare paths the way the
desktop does, into android/format/src/main/resources/.

  python scripts/make_test_vectors.py           write the vectors
  python scripts/make_test_vectors.py --check   fail (exit 1) when the committed vectors are stale

Every byte is deterministic: random bytes, X25519 keys, and clocks are replaced while the vectors
are made (nothing under gfglock/ changes), so a second run writes identical files on any platform.
"""

from __future__ import annotations

import argparse
import base64
import filecmp
import hashlib
import json
import os
import shutil
import struct
import sys
import tempfile
import unicodedata
from contextlib import ExitStack, contextmanager, nullcontext
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Iterator
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cryptography.hazmat.primitives import hashes  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey  # noqa: E402
from cryptography.hazmat.primitives.kdf.hkdf import HKDF  # noqa: E402

from gfglock import system  # noqa: E402
from gfglock.core import file_ops, format_v2, native_bridge, py_cipher  # noqa: E402
from gfglock.core.format_v2 import FormatError, KdfParams, KeyRing  # noqa: E402
from gfglock.core.vault import blob as blob_mod  # noqa: E402
from gfglock.core.vault import index as index_mod  # noqa: E402
from gfglock.core.vault import keys as keys_mod  # noqa: E402
from gfglock.core.vault import vault as vault_mod  # noqa: E402
from gfglock.core.vault.blob import Blob, BlobError, BlobMeta  # noqa: E402
from gfglock.core.vault.index import Entry, VaultPathError, clean_path  # noqa: E402
from gfglock.core.vault.keys import VaultKeyError  # noqa: E402
from gfglock.core.vault.vault import HEADER_COPY, Vault, VaultError, VaultHeader  # noqa: E402

from gfglock.system import windows_names  # noqa: E402
from tests import v1_writer  # noqa: E402  (the 3.1 file layout, which the app no longer writes)

VECTORS = ROOT / "android" / "format" / "src" / "test" / "resources" / "vectors"
CASEFOLD = ROOT / "android" / "format" / "src" / "main" / "resources" / "io" / "github" / "shahfaisalgfg" / "gfglock" \
    / "format" / "casefold.txt"
V1_FIXTURES = ROOT / "tests" / "fixtures" / "v1"

# Cheap Argon2id costs for most vectors (the tests on the PC run Argon2id in pure Java); the
# desktop's default cost has vectors of its own.
FAST_KDF = KdfParams(memory_kib=64, iterations=1, lanes=1)
PASSWORD = "T3st!P@ss#2025_gfg"
FIXED_NOW = datetime(2026, 12, 9, 10, 30, 0, tzinfo=timezone.utc)
FIXED_NS = 1_796_812_200_000_000_000


# ── Determinism ──────────────────────────────────────────────────────────────

class _Stream:
    """Deterministic bytes: SHA-256(label | counter), one stream per vector."""

    def __init__(self, label: str) -> None:
        self._label = label.encode("utf-8")
        self._counter = 0
        self._buffer = b""

    def take(self, size: int) -> bytes:
        while len(self._buffer) < size:
            self._buffer += hashlib.sha256(self._label + struct.pack(">Q", self._counter)).digest()
            self._counter += 1
        out, self._buffer = self._buffer[:size], self._buffer[size:]
        return out


def pattern(seed: str, length: int) -> bytes:
    """File contents both sides can make: SHA-256(seed | u32 i) for i = 0, 1, ... cut to length."""
    out = bytearray()
    i = 0
    while len(out) < length:
        out += hashlib.sha256(seed.encode("utf-8") + struct.pack(">I", i)).digest()
        i += 1
    return bytes(out[:length])


class _FixedDatetime(datetime):
    @classmethod
    def now(cls, tz=None):  # type: ignore[override]
        return FIXED_NOW if tz is not None else FIXED_NOW.replace(tzinfo=None)


@contextmanager
def seeded(label: str) -> Iterator[_Stream]:
    """Replace every source of randomness and time the desktop code uses while making one vector."""
    stream = _Stream(label)

    class _X25519:
        @staticmethod
        def generate() -> X25519PrivateKey:
            return X25519PrivateKey.from_private_bytes(stream.take(32))

        from_private_bytes = staticmethod(X25519PrivateKey.from_private_bytes)

    with ExitStack() as stack:
        for module in (format_v2, keys_mod, blob_mod, vault_mod):
            stack.enter_context(mock.patch.object(module, "token_bytes", stream.take))
        stack.enter_context(mock.patch.object(keys_mod, "X25519PrivateKey", _X25519))
        stack.enter_context(mock.patch.object(blob_mod.os, "urandom", stream.take))
        stack.enter_context(mock.patch.object(vault_mod, "datetime", _FixedDatetime))
        stack.enter_context(mock.patch.object(vault_mod, "time", SimpleNamespace(time_ns=lambda: FIXED_NS, time=lambda: FIXED_NS / 1e9)))
        yield stream


class FixedStatPath(type(Path())):  # type: ignore[misc]
    """A source file whose times are fixed, so add_file and add_locked store known times."""

    mtime_ns = 1_700_000_000_123_456_789
    ctime_ns = 1_600_000_000_987_654_321

    def stat(self, *, follow_symlinks: bool = True) -> Any:  # type: ignore[override]
        on_disk = super().stat(follow_symlinks=follow_symlinks)
        return SimpleNamespace(st_size=on_disk.st_size, st_mtime_ns=self.mtime_ns, st_ctime_ns=self.ctime_ns)


def hx(data: bytes) -> str:
    return data.hex()


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def apply_change(raw: bytes, change: dict) -> bytes:
    """A file changed as a vector describes it (the Kotlin tests apply the same description):
    flip one bit at an offset, cut to a length, set bytes at an offset, swap two ranges, or append."""
    if "flip" in change:
        at = change["flip"]
        return raw[:at] + bytes([raw[at] ^ 1]) + raw[at + 1:]
    if "cut" in change:
        return raw[:change["cut"]]
    if "set" in change:
        at, value = change["set"], bytes.fromhex(change["bytes"])
        return raw[:at] + value + raw[at + len(value):]
    if "swap" in change:
        a, b, length = change["swap"]
        out = bytearray(raw)
        out[a:a + length], out[b:b + length] = raw[b:b + length], raw[a:a + length]
        return bytes(out)
    if "append" in change:
        return raw + bytes.fromhex(change["append"])
    return raw


def kdf_json(kdf: KdfParams) -> dict:
    return {"memory_kib": kdf.memory_kib, "iterations": kdf.iterations, "lanes": kdf.lanes}


class Writer:
    """Collects the vector files under one output folder."""

    def __init__(self, out: Path) -> None:
        self.out = out

    def json(self, name: str, data: object) -> None:
        path = self.out / name
        path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(data, indent=1, sort_keys=True, ensure_ascii=True) + "\n"
        path.write_bytes(text.encode("ascii"))

    def file(self, name: str, data: bytes) -> None:
        path = self.out / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def _engine_message(call) -> str:
    """The message a desktop call fails with ("" when it succeeds)."""
    try:
        call()
    except (FormatError, VaultError, VaultKeyError, VaultPathError, BlobError, ValueError) as error:
        return str(error)
    return ""


# ── Key derivation ───────────────────────────────────────────────────────────

def write_kdf(w: Writer) -> None:
    passwords = [PASSWORD, "", "café", "café", "각", "각", "pa ss word",
                 "\U0001f512 lock", "Å ohm Ω", "ﬁ"]
    secrets = [{"password": p, "nfc_utf8": hx(format_v2.password_bytes(p))} for p in passwords]
    argon2 = []
    costs = [FAST_KDF, KdfParams(64, 2, 1), KdfParams(256, 1, 4), KdfParams(1024, 3, 4), KdfParams(32, 1, 4)]
    for i, kdf in enumerate(costs):
        salt = _Stream(f"argon2 salt {i}").take(16)
        password = passwords[i % len(passwords)]
        argon2.append({"password": password, "salt": hx(salt), "kdf": kdf_json(kdf),
                       "key": hx(format_v2.argon2id(format_v2.password_bytes(password), kdf, salt))})
    # The desktop's default cost, once: 256 MiB, 3 passes, 4 lanes.
    salt = _Stream("argon2 default").take(16)
    argon2.append({"password": PASSWORD, "salt": hx(salt), "kdf": kdf_json(format_v2.DEFAULT_KDF),
                   "key": hx(format_v2.argon2id(format_v2.password_bytes(PASSWORD), format_v2.DEFAULT_KDF, salt))})
    hkdf = []
    for i, (salt, info) in enumerate([(None, b"label"), (b"", b"x"), (_Stream("hkdf salt").take(16), b"gfgLock v2 file key\x01"),
                                       (_Stream("hkdf salt 2").take(32), b"")]):
        ikm = _Stream(f"hkdf ikm {i}").take(32)
        key = HKDF(algorithm=hashes.SHA256(), length=32, salt=salt, info=info).derive(ikm)
        hkdf.append({"ikm": hx(ikm), "salt": None if salt is None else hx(salt), "info": hx(info), "key": hx(key)})
    pbkdf2 = []
    for i, password in enumerate([PASSWORD, "café", ""]):
        salt = _Stream(f"pbkdf2 salt {i}").take(16)
        pbkdf2.append({"password": password, "salt": hx(salt), "iterations": native_bridge.V1_ITERATIONS,
                       "key": hx(native_bridge.derive_key(password, salt))})
    limits = []
    for memory, iterations, lanes in [(64, 1, 1), (7, 1, 1), (31, 1, 4), (32, 1, 4), (1024 * 1024, 10, 16),
                                      (1024 * 1024 + 1, 1, 1), (64, 0, 1), (64, 11, 1), (64, 1, 0), (1024, 1, 17)]:
        kdf = KdfParams(memory, iterations, lanes)
        limits.append({"kdf": kdf_json(kdf), "error": _engine_message(kdf.check)})
    w.json("kdf.json", {"password_bytes": secrets, "argon2id": argon2, "hkdf": hkdf, "pbkdf2": pbkdf2,
                        "kdf_limits": limits})


# ── v2 files ─────────────────────────────────────────────────────────────────

def seal_v2(ring: KeyRing, algorithm: str, name: str, mtime_ns: int, data: bytes, chunk_log2: int) -> tuple[bytes, format_v2.Header, bytes]:
    """A v2 file sealed by the desktop's Python engine (py_cipher; the native engine writes the same bytes)."""
    header, key = ring.new_header(algorithm)
    header = replace(header, chunk_log2=chunk_log2)
    key = ring.file_key(header)
    with tempfile.TemporaryDirectory() as folder:
        source, target = Path(folder, "in"), Path(folder, "out")
        source.write_bytes(data)
        ok, error = py_cipher.seal_stream(algorithm, str(source), str(target), header.pack(), key, header.nonce_prefix,
                                          header.chunk_size, format_v2.pack_metadata(name, mtime_ns))
        if not ok:
            raise RuntimeError(error)
        raw = target.read_bytes()
    if len(raw) != format_v2.encrypted_size(len(data), name, chunk_log2):
        raise RuntimeError("encrypted_size disagrees with the engine")
    return raw, header, key


def open_v2(raw: bytes, password: str) -> tuple[str, bytes, bytes]:
    """(error, metadata, data) from the desktop's Python engine for these file bytes."""
    try:
        header = format_v2.parse_header(raw[:format_v2.HEADER_SIZE])
    except FormatError as error:
        return str(error), b"", b""
    ring = KeyRing(password, header.kdf)
    with tempfile.TemporaryDirectory() as folder:
        source, target = Path(folder, "in"), Path(folder, "out")
        source.write_bytes(raw)
        ok, error, metadata = py_cipher.open_stream(header.algorithm, str(source), str(target), raw[:format_v2.HEADER_SIZE],
                                                    ring.file_key(header), header.nonce_prefix, header.chunk_size)
        return ("" if ok else error), metadata, (target.read_bytes() if ok else b"")


def write_v2(w: Writer) -> None:
    cases = []
    tampers = []

    def add(file: str, ring: KeyRing, algorithm: str, name: str, mtime_ns: int, seed: str, length: int,
            chunk_log2: int = format_v2.DEFAULT_CHUNK_LOG2) -> bytes:
        data = pattern(seed, length)
        raw, header, key = seal_v2(ring, algorithm, name, mtime_ns, data, chunk_log2)
        error, metadata, opened = open_v2(raw, ring.password)
        if error or opened != data:
            raise RuntimeError(f"{file} doesn't open: {error}")
        w.file(f"v2/{file}", raw)
        cases.append({"file": f"v2/{file}", "password": ring.password, "algorithm": algorithm, "name": name,
                      "mtime_ns": mtime_ns, "data": {"seed": seed, "length": length}, "sha256": sha(data),
                      "kdf": kdf_json(header.kdf), "chunk_log2": chunk_log2, "header": hx(header.pack()),
                      "file_key": hx(key), "metadata": hx(metadata)})
        return raw

    # The file M0 decrypts: made as the desktop makes every file, at its default Argon2id cost.
    with seeded("v2 desktop"):
        ring = KeyRing(PASSWORD)
        add("report.docx.gfglock", ring, "gcm", "report.docx", 1_765_000_000_000_000_000, "report", 3000)
    with seeded("v2 run"):
        ring = KeyRing(PASSWORD, FAST_KDF)  # one run: both files share the run's KDF salt
        add("photo.jpg.gfgcha", ring, "chacha", "photo.jpg", 1_700_000_000_000_000_001, "photo", 5000)
        add("unicode.gfglock", ring, "gcm", "Résumé 履歴書 \U0001f4c4.txt", -5_000_000_000, "unicode", 77)
    with seeded("v2 boundaries"):
        ring = KeyRing("boundary é", FAST_KDF)
        name = "a.bin"
        chunk = 1 << 16
        meta = format_v2.METADATA_OVERHEAD + len(name)
        for algorithm in ("gcm", "chacha"):
            for label, length in [("empty", 0), ("one-short", chunk - meta - 1), ("exact", chunk - meta),
                                  ("one-over", chunk - meta + 1), ("two-exact", 2 * chunk - meta),
                                  ("two-over", 2 * chunk - meta + 5)]:
                add(f"{algorithm}-{label}.bin{'.gfglock' if algorithm == 'gcm' else '.gfgcha'}", ring, algorithm, name,
                    2**63 - 1 if label == "exact" else 0, f"{algorithm}-{label}", length, chunk_log2=16)
        add("chunk24.gfglock", ring, "gcm", "big chunks.bin", 1, "chunk24", 100, chunk_log2=24)

    # Changed files: what the desktop says about each.
    with seeded("v2 tamper"):
        ring = KeyRing(PASSWORD, FAST_KDF)
        base = add("tamper-base.gfglock", ring, "gcm", "base.bin", 0, "tamper", 3 * (1 << 16) + 100, chunk_log2=16)
    stride = (1 << 16) + format_v2.TAG_SIZE
    head = format_v2.HEADER_SIZE

    changes = {
        "flip-chunk0": {"flip": head + 5},
        "flip-tag-last": {"flip": len(base) - 1},
        "flip-nonce-prefix": {"flip": head - 1},
        "flip-kdf-salt": {"flip": 26},
        "truncate-1": {"cut": len(base) - 1},
        "truncate-to-tag": {"cut": head + 3 * stride + format_v2.TAG_SIZE},
        "truncate-header": {"cut": head + 10},
        "header-only": {"cut": head},
        "too-small": {"cut": 5},
        "drop-last-chunk": {"cut": head + 3 * stride},
        "swap-chunks": {"swap": [head, head + stride, stride]},
        "extra-bytes": {"append": "00" * 40},
        "newer-version": {"set": 7, "bytes": "03"},
        "old-version": {"set": 7, "bytes": "01"},
        "unknown-algorithm": {"set": 8, "bytes": "09"},
        "unknown-kdf": {"set": 9, "bytes": "02"},
        "flags": {"set": 20, "bytes": "01"},
        "chunk-15": {"set": 19, "bytes": "0f"},
        "chunk-25": {"set": 19, "bytes": "19"},
        "memory-huge": {"set": 10, "bytes": hx(struct.pack(">I", 2 * 1024 * 1024))},
        "iterations-0": {"set": 14, "bytes": "00000000"},
        "lanes-17": {"set": 18, "bytes": "11"},
    }
    for label, change in changes.items():
        error, _meta, _data = open_v2(apply_change(base, change), PASSWORD)
        if not error:
            raise RuntimeError(f"tamper case {label} opens")
        tampers.append({"label": label, "base": "v2/tamper-base.gfglock", "change": change, "password": PASSWORD,
                        "error": error})
    error, _meta, _data = open_v2(base, "wrong password")
    tampers.append({"label": "wrong-password", "base": "v2/tamper-base.gfglock", "change": {}, "password": "wrong password",
                    "error": error})

    metadata = []
    for name, mtime in [("a", 0), ("report.docx", -1), ("x" * 1024, 2**63 - 1), ("é" * 512, -(2**63))]:
        metadata.append({"name": name, "mtime_ns": mtime, "packed": hx(format_v2.pack_metadata(name, mtime))})
    too_long = [{"name": name, "error": _engine_message(lambda n=name: format_v2.pack_metadata(n, 0))}
                for name in ("", "x" * 1025, "é" * 513)]
    sizes = [{"data_size": size, "name": name, "chunk_log2": log2,
              "encrypted_size": format_v2.encrypted_size(size, name, log2)}
             for size, name, log2 in [(0, "a", 16), (65525, "a", 16), (65526, "a", 16), (10**9, "movie.mkv", 20),
                                      (5, "été", 24)]]
    w.json("v2.json", {"files": cases, "tampered": tampers, "metadata": metadata, "metadata_errors": too_long,
                       "sizes": sizes})


# ── v1 files (decrypt only) ──────────────────────────────────────────────────

def write_v1(w: Writer) -> None:
    cases = []
    written = {}
    for algorithm, ext in (("gcm", ".gfglock"), ("chacha", ".gfgcha"), ("cfb", ".gfglck")):
        stream = _Stream(f"v1 {algorithm}")
        for label, name, length in [("plain", "notes.txt", 5000), ("empty", "empty.bin", 0),
                                    ("unicode", "über été.pdf", 70000)]:
            data = pattern(f"v1 {algorithm} {label}", length)
            salt, iv = stream.take(16), stream.take(v1_writer.IV_SIZES[algorithm])
            raw = v1_writer.v1_bytes(algorithm, v1_writer.v1_key(PASSWORD, salt), salt, iv, name.encode("utf-8"), data)
            file = f"v1/{algorithm}-{label}{ext}"
            w.file(file, raw)
            written[file] = raw
            expected = _open_v1(raw, algorithm, PASSWORD)
            if expected["error"] or expected["name"] != hx(name.encode("utf-8")):
                raise RuntimeError(f"{file} doesn't open")
            cases.append({"file": file, "algorithm": algorithm, "password": PASSWORD, "name": hx(name.encode("utf-8")),
                          "data": {"seed": f"v1 {algorithm} {label}", "length": length}, "sha256": sha(data)})
    tampered = []
    base = written["v1/gcm-plain.gfglock"]
    for label, raw, algorithm, password in [
        ("wrong-password-gcm", base, "gcm", "wrong"),
        ("flip-gcm", base[:40] + bytes([base[40] ^ 1]) + base[41:], "gcm", PASSWORD),
        ("too-small", base[:20], "gcm", PASSWORD),
        ("no-name", v1_writer.v1_bytes("gcm", v1_writer.v1_key(PASSWORD, b"s" * 16), b"s" * 16, b"i" * 12, b"x" * 5000, b""),
         "gcm", PASSWORD),
    ]:
        file = f"v1/tamper/{label}.gfglock"
        w.file(file, raw)
        result = _open_v1(raw, algorithm, password)
        tampered.append({"file": file, "algorithm": algorithm, "password": password, "error": result["error"]})
    desktop = json.loads((V1_FIXTURES / "manifest.json").read_text(encoding="utf-8"))
    fixtures = []
    for file, info in sorted(desktop["files"].items()):
        raw = (V1_FIXTURES / file).read_bytes()
        w.file(f"v1/desktop-3.1/{file}", raw)
        fixtures.append({"file": f"v1/desktop-3.1/{file}", "algorithm": info["algorithm"], "password": desktop["password"],
                         "name": hx(info["stored_name"].encode("utf-8")), "size": info["size"], "sha256": info["sha256"]})
    w.json("v1.json", {"files": cases, "tampered": tampered, "desktop_3_1": fixtures})


def _open_v1(raw: bytes, algorithm: str, password: str) -> dict:
    with tempfile.TemporaryDirectory() as folder:
        source, target = Path(folder, "in"), Path(folder, "out")
        source.write_bytes(raw)
        ok, error, name = py_cipher.decrypt_stream_v1(algorithm, str(source), str(target), password)
        return {"error": "" if ok else error, "name": hx(name)}


# ── Names ────────────────────────────────────────────────────────────────────

def write_names(w: Writer) -> None:
    # The phone keeps Windows' rules, whichever system makes these files.
    names = ["report.docx", "résumé.pdf", "", ".", "..", "a/b", "a\\b", "C:x", "file:stream", "con",
             "CON.txt", "con .txt", "COM1", "com¹.log", "LPT9.x", "CONIN$", "clock$", "name.", "name ",
             " lead", "tab\tname", "ok‍zwj", "evil‮txt.exe", "​.txt", "x" * 255, "x" * 256,
             "\U0001f600" * 127, "\U0001f600" * 128, ".hidden", "a.gfgpart", "a.GFGPART", "nul.", "aux"]
    raws = [(n, n.encode("utf-8")) for n in names]
    raws += [(None, b"\xff\xfe"), (None, b"\xed\xa0\x80")]  # not UTF-8, and a surrogate encoded as if it were
    to_clean = ["a:b?.txt", "NUL.txt", "con .tar.gz", "CONIN$", "...", " .", "x" * 300 + ".txt", "x." + "y" * 300,
                "\U0001f600" * 200 + ".jpg", "a.gfgpart. ", "name<>|.gfgpart", "a\nb", ".", "\u202egpj.exe", "a/../b"]
    with mock.patch.multiple(system, name_length=windows_names.name_length, name_problem=windows_names.name_problem,
                             clean_name=windows_names.clean_name):
        cases = [{"name": n, "raw": hx(raw), "safe": file_ops.safe_original_name(raw)} for n, raw in raws]
        # Java and Python replace an encoded surrogate with a different number of characters.
        restored = [{"raw": hx(raw), "name": file_ops.restored_name(raw)}
                    for raw in [raw for _n, raw in raws[:-1]] + [n.encode("utf-8") for n in to_clean] + [b"caf\xe9.txt"]]
    split = [{"name": n, "stem": os.path.splitext(n)[0], "ext": os.path.splitext(n)[1]}
             for n in ["a.txt", ".bashrc", "..a", "a.", "a.b.c", "noext", "...", "x.tar.gz"]]
    w.json("names.json", {"safe_original_name": cases, "restored_name": restored, "splitext": split})


# ── Vault pieces ─────────────────────────────────────────────────────────────

def write_vault_keys(w: Writer) -> None:
    recovery = []
    for i in range(4):
        key = _Stream(f"recovery {i}").take(32)
        recovery.append({"key": hx(key), "text": keys_mod.format_recovery_key(key)})
    edge = [bytes(32), b"\xff" * 32]
    recovery += [{"key": hx(k), "text": keys_mod.format_recovery_key(k)} for k in edge]
    text = recovery[0]["text"]
    parse = []
    variants = [text, text.lower(), text.replace("-", " "), text.replace("-", ""), "  " + text + "\n",
                text.replace("1", "l").replace("0", "o"), text.replace("1", "I").replace("0", "O"),
                text[:-1], text + "A", text[:5] + ("B" if text[5] != "B" else "C") + text[6:],
                text[:-2] + ("0" if text[-2] != "0" else "1") + text[-1], "U" + text[1:], "not a key",
                text.replace("-", " ")]
    for variant in variants:
        try:
            parse.append({"text": variant, "key": hx(keys_mod.parse_recovery_key(variant)), "error": ""})
        except VaultKeyError as error:
            parse.append({"text": variant, "key": None, "error": str(error)})
    subkeys = []
    master = _Stream("subkey master").take(32)
    for label, salt in [(b"gfgLock vault index key", None), (b"gfgLock vault name key", None),
                        (b"gfgLock vault header mac", None), (b"gfgLock vault recovery slot", b"\x01" * 16)]:
        subkeys.append({"master": hx(master), "label": hx(label), "salt": None if salt is None else hx(salt),
                        "key": hx(keys_mod.subkey(master, label, salt))})
    sealed = []
    with seeded("vault seal"):
        key = _Stream("seal key").take(32)
        for plaintext, aad in [(b"", b""), (b"master key bytes" * 2, b"gfgLock vault password slot" + b"\x02" * 16)]:
            sealed.append({"key": hx(key), "aad": hx(aad), "plaintext": hx(plaintext), "sealed": hx(keys_mod.seal(key, plaintext, aad))})
    x25519 = []
    with seeded("vault x25519"):
        private, public = keys_mod.new_key_pair()
        for label in (b"gfgLock vault inbox file key",):
            ephemeral, shared = keys_mod.seal_to(public, label)
            if keys_mod.unseal_key(private, ephemeral, label) != shared:
                raise RuntimeError("X25519 round trip")
            x25519.append({"private": hx(private), "public": hx(public), "ephemeral_public": hx(ephemeral),
                           "label": hx(label), "shared_key": hx(shared), "fingerprint": keys_mod.fingerprint(public)})
    w.json("vault/keys.json", {"recovery_format": recovery, "recovery_parse": parse, "subkeys": subkeys, "sealed": sealed,
                               "x25519": x25519})


def write_vault_blobs(w: Writer) -> None:
    padme = [{"length": n, "padded": blob_mod.padded_length(n)}
             for n in [0, 1, 4288, 16384, 16385, 20000, 65536, 70000, 1 << 20, (1 << 20) + 1, 123_456_789, 10**12, 2**40 + 7]]
    stored = [{"size": n, "chunks": blob_mod.chunk_count(n), "stored": blob_mod.stored_size(n)}
              for n in [0, 1, 65535, 65536, 65537, 10**9]]
    metas = []
    for meta in [BlobMeta("a.txt", 1, 2), BlobMeta("Folder/Résumé \"q\" \\ \n.txt", -1, 2**63 - 1),
                 BlobMeta("deep/" * 900 + "name.bin", 5, 6)]:
        metas.append({"path": meta.path, "mtime_ns": meta.mtime_ns, "ctime_ns": meta.ctime_ns, "packed": hx(meta.pack())})
    meta_error = _engine_message(lambda: BlobMeta("x" * 5000, 0, 0).pack())
    blobs = []
    tampered = []
    with tempfile.TemporaryDirectory() as folder, seeded("vault blobs"):
        master = _Stream("blob master").take(32)
        private, public = keys_mod.new_key_pair()
        for label, length, sealed in [("empty", 0, False), ("small", 100, False), ("chunks", 2 * blob_mod.CHUNK_SIZE + 7, False),
                                      ("sealed", 70000, True)]:
            path = Path(folder, label)
            meta = BlobMeta(f"Downloads/{label}.bin", 11, 22)
            data = pattern(f"blob {label}", length)
            made = Blob.create_sealed(path, public, meta) if sealed else Blob.create(path, master, meta)
            with made:
                made.write(0, data)
            raw = path.read_bytes()
            w.file(f"vault/blobs/{label}", raw)
            blobs.append({"file": f"vault/blobs/{label}", "sealed": sealed, "file_id": hx(made.file_id),
                          "path": meta.path, "mtime_ns": meta.mtime_ns, "ctime_ns": meta.ctime_ns,
                          "data": {"seed": f"blob {label}", "length": length}, "version": 1, "length": len(raw)})
        # A blob written twice in place: version 2, a chunk rewritten in the middle.
        path = Path(folder, "rewritten")
        with Blob.create(path, master, BlobMeta("r.bin", 1, 1)) as made:
            made.write(0, pattern("rewritten", 150000))
        with Blob.open(path, master, writable=True) as again:
            again.write(70000, b"\x00" * 10)
            again.truncate(140000)
        data = bytearray(pattern("rewritten", 150000))
        data[70000:70010] = b"\x00" * 10
        w.file("vault/blobs/rewritten", path.read_bytes())
        blobs.append({"file": "vault/blobs/rewritten", "sealed": False, "file_id": hx(again.file_id), "path": "r.bin",
                      "mtime_ns": 1, "ctime_ns": 1, "sha256": sha(bytes(data[:140000])), "size": 140000, "version": 2,
                      "length": path.stat().st_size})
        # The sealed blob after unlocking: rewrapped with the master key.
        rewrapped = Path(folder, "rewrapped")
        shutil.copyfile(Path(folder, "sealed"), rewrapped)
        Blob.rewrap(rewrapped, master, private)
        w.file("vault/blobs/rewrapped", rewrapped.read_bytes())
        base = Path(folder, "chunks").read_bytes()
        for label, change in [("flip-chunk", {"flip": blob_mod.HEADER_SIZE + 20}), ("flip-state", {"flip": 140}),
                              ("flip-key", {"flip": 40}), ("flip-meta", {"flip": 300}),
                              ("cut-short", {"cut": blob_mod.stored_size(2 * blob_mod.CHUNK_SIZE + 7) - 1}),
                              ("not-a-blob", {"set": 7, "bytes": hx(b"X")}), ("newer", {"set": 8, "bytes": "03"}),
                              ("short-header", {"cut": 50})]:
            target = Path(folder, f"t-{label}")
            target.write_bytes(apply_change(base, change))
            open_error = _engine_message(lambda t=target: _read_all(t, master))
            meta_error_t = _engine_message(lambda t=target: Blob.read_meta(t, master))
            tampered.append({"label": label, "base": "vault/blobs/chunks", "change": change, "open_error": open_error,
                             "meta_error": meta_error_t})
        wrong = _engine_message(lambda: Blob.open(Path(folder, "small"), b"\x00" * 32))
        sealed_without = _engine_message(lambda: Blob.open(Path(folder, "sealed"), master))
    w.json("vault/blobs.json", {"master": hx(master), "private": hx(private), "public": hx(public), "blobs": blobs,
                                "tampered": tampered, "wrong_master_error": wrong, "sealed_without_private_error": sealed_without,
                                "padme": padme, "stored_size": stored, "meta": metas, "meta_too_long_error": meta_error})


def _read_all(path: Path, master: bytes) -> None:
    with Blob.open(path, master) as opened:
        opened.read(0, opened.size)


def write_vault_paths(w: Writer) -> None:
    clean = []
    for path in ["a/b", "\\a\\\\b\\", "./a/./b/", "", "a/../b", "a:b", "con/x", "Con.txt", "COM1.log", "com0", "LPT9",
                 "name.", "name ", "tab\tx", "x" * 255, "x" * 256, "\U0001f600" * 255, "\U0001f600" * 256,
                 "Straße/Été", "nul.tar.gz", "q?", "a|b", "a\"b", "<x>", "a*", "ı.txt"]:
        try:
            clean.append({"path": path, "clean": clean_path(path), "error": ""})
        except VaultPathError as error:
            clean.append({"path": path, "clean": None, "error": str(error)})
    fold = [{"text": t, "folded": t.casefold()} for t in
            ["Straße", "STRASSE", "Σας", "İstanbul", "Ꭰᏸ", "ﬁle", "ẞ", "KK",
             "\U00010400", "Abc/DÉF"]]
    w.json("vault/paths.json", {"clean_path": clean, "casefold": fold})


def write_vault_index(w: Writer) -> None:
    """An index folder with a saved index, a journal on top of it, a stale record, and a torn tail."""
    with tempfile.TemporaryDirectory() as tmp, seeded("vault index"):
        folder = Path(tmp)
        key = _Stream("index key").take(32)
        vault_id = _Stream("index vault id").take(16)
        index = index_mod.VaultIndex(folder, key, vault_id)
        index.load()
        index.put(Entry("Docs/a.txt", "file", "aa" * 16, 10, 1, 2, 0, 1))
        index.put(Entry("Docs/Straße.txt", "file", "bb" * 16, 20, 3, 4, 32, 2))
        index.put(Entry("Music", "dir", mtime_ns=5, ctime_ns=6))
        stale = index._record_aad(0)  # noqa: SLF001  sealed for generation 0, so stale after the save
        index.save()  # generation 1; the journal starts again
        index.put(Entry("Docs/STRASSE.txt", "file", "cc" * 16, 30, 7, 8, 0, 3))  # the same key as Straße.txt
        index.rename("docs", "Papers")
        index.put(Entry("Papers/sub/b.bin", "file", "dd" * 16, 40, 9, 10, 0, 1))
        index.remove("Music")
        index.put(Entry("Été/été.txt", "file", "ee" * 16, 50, 11, 12, 1, 4))
        index._close_journal()  # noqa: SLF001  leave the journal unsaved, as a crash would
        journal = folder / index_mod.JOURNAL_FILE
        stale_record = keys_mod.seal(key, json.dumps({"op": "remove", "path": "Papers"}).encode(), stale)
        raw = journal.read_bytes()
        torn = raw + struct.pack(">I", len(stale_record)) + stale_record + struct.pack(">I", 500) + b"\x01\x02"
        journal.write_bytes(torn)
        reloaded = index_mod.VaultIndex(folder, key, vault_id)
        reloaded.load()
        if journal.read_bytes() != raw:
            raise RuntimeError("the torn journal tail was not cut")
        journal.write_bytes(torn)
        for name in (index_mod.INDEX_FILE, index_mod.JOURNAL_FILE):
            w.file(f"vault/index/{name}", (folder / name).read_bytes())
        entries = [_entry_json(e) for e in reloaded._entries.values()]  # noqa: SLF001  Python's order
        children = {path: [e.name for e in reloaded.children(path)] for path in ("", "Papers", "papers/SUB", "été")}
        unique = {path: reloaded.unique_path(path) for path in
                  ["Papers/a.txt", "papers/A.TXT", "new.txt", "Papers/sub", ".hidden", "Papers/Straße.txt"]}
        w.json("vault/index.json", {"key": hx(key), "vault_id": hx(vault_id), "generation": reloaded.generation,
                                    "journal_good_length": len(raw), "entries": entries, "children": children,
                                    "unique_path": unique, "index_body": _index_body(reloaded)})


def _entry_json(entry: Entry) -> dict:
    return {"path": entry.path, "kind": entry.kind, "file_id": entry.file_id, "size": entry.size, "mtime_ns": entry.mtime_ns,
            "ctime_ns": entry.ctime_ns, "attributes": entry.attributes, "version": entry.version}


def _index_body(index: index_mod.VaultIndex) -> str:
    """The JSON save() seals: the compact form, entries in their order."""
    from dataclasses import asdict
    return json.dumps({"entries": [asdict(e) for e in index._entries.values()]},  # noqa: SLF001
                      ensure_ascii=False, separators=(",", ":"))


# ── Whole vaults ─────────────────────────────────────────────────────────────

def _make_source(folder: Path, name: str, data: bytes) -> FixedStatPath:
    path = folder / name
    path.write_bytes(data)
    return FixedStatPath(path)


def _expected(folder: Path, password: str, recovery: str) -> dict:
    """What unlocking a copy of the vault gives, through the desktop's own code."""
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp, "v")
        shutil.copytree(folder, copy)
        locked = Vault.open(copy)
        info = {"vault_id": locked.vault_id, "fingerprint": locked.fingerprint, "pending_inbox": locked.pending_inbox(),
                "takes_locked_files": locked.takes_locked_files}
        with seeded("expected unlock"):
            opened = locked.unlock(password)
            absorbed = [e.path for e in opened.absorb_inbox()]
        files = []
        for entry in opened.index._entries.values():  # noqa: SLF001
            item = _entry_json(entry)
            if not entry.is_dir:
                with opened.open_file(entry.path) as blob:
                    item["sha256"] = sha(blob.read(0, blob.size))
            files.append(item)
        info |= {"name": opened.name, "generation": opened.index.generation, "absorbed": absorbed, "entries": files,
                 "mac_body": _mac_body(opened.header),
                 "header_text": _header_text(opened.header), "recovered_name": Vault.open(copy).recover(recovery).name}
        opened.index._close_journal()  # noqa: SLF001
    return info


def _mac_body(header: VaultHeader) -> str:
    return json.dumps(header._fields(), sort_keys=True, ensure_ascii=False, separators=(",", ":"))  # noqa: SLF001


def _header_text(header: VaultHeader) -> str:
    return json.dumps(header._fields() | {"mac": base64.b64encode(header.mac).decode()}, ensure_ascii=False, indent=2)  # noqa: SLF001


def write_vaults(w: Writer) -> None:
    cases = []
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        sources = tmp_path / "sources"
        sources.mkdir()
        # A sealed vault with saved and unsaved changes.
        with seeded("vault sealed"):
            folder = tmp_path / "sealed"
            opened, recovery = Vault.create(folder, "Family Photos été", PASSWORD, FAST_KDF)
            opened.add_file(_make_source(sources, "beach.jpg", pattern("beach", 70000)), "Summer/beach.jpg")
            opened.add_file(_make_source(sources, "notes.txt", pattern("notes", 10)), "notes.txt")
            opened.add_file(_make_source(sources, "empty.txt", b""), "Summer/empty.txt")
            opened.add_file(_make_source(sources, "notes.txt", pattern("notes 2", 20)), "NOTES.txt")  # becomes "NOTES (2).txt"
            opened.index.save()
            opened.rename("Summer", "Summer 2026")
            opened.make_folder("Empty folder")
            opened.remove("notes.txt")
            entry, made = opened.create_file("Summer 2026/new.bin")
            with made:
                made.write(0, pattern("new", 200))
            opened.set_entry(replace(entry, size=200, version=made.version))
            opened.index._close_journal()  # noqa: SLF001  locked with changes in the journal
        cases.append(("sealed", folder, recovery))
        # A vault that takes files while locked, with two files waiting in its inbox.
        with seeded("vault inbox"):
            folder = tmp_path / "inbox"
            opened, recovery = Vault.create(folder, "Downloads vault", "inbox é", FAST_KDF, takes_locked_files=True)
            opened.add_file(_make_source(sources, "kept.bin", pattern("kept", 1000)), "Downloads/clip.mp4")
            opened.close()
            locked = Vault.open(folder)
            locked.add_locked(_make_source(sources, "clip.mp4", pattern("clip", 90000)), pinned=locked.fingerprint)
            locked.add_locked(_make_source(sources, "song.m4a", pattern("song", 5)), into="Music/Live")
        cases.append(("inbox", folder, recovery))
        # A vault whose password was changed and recovery key replaced.
        with seeded("vault rekeyed"):
            folder = tmp_path / "rekeyed"
            opened, _old = Vault.create(folder, "Rekeyed", "old password", FAST_KDF)
            opened.add_file(_make_source(sources, "a.txt", pattern("rekeyed", 3)), "a.txt")
            with mock.patch.object(vault_mod, "DEFAULT_KDF", FAST_KDF):
                opened.change_password("new password")
            recovery = opened.new_recovery_key()
            opened.close()
        cases.append(("rekeyed", folder, recovery))
        # A vault whose last save was cut off halfway: the old file is in its undo folder.
        with seeded("vault cut off"):
            folder = tmp_path / "cutoff"
            opened, recovery = Vault.create(folder, "Cut off", PASSWORD, FAST_KDF)
            opened.add_file(_make_source(sources, "report.bin", pattern("report", 150000)), "report.bin")
            opened.close()
            opened = Vault.open(folder).unlock(PASSWORD)
            blob = opened.open_file("report.bin", writable=True)
            blob.write(60000, pattern("half of a save", 100000))
            blob._handle.close()  # noqa: SLF001  the power goes before the save is finished
            blob._undo._handle.close()  # noqa: SLF001
            opened.index._close_journal()  # noqa: SLF001
        cases.append(("cutoff", folder, recovery))
        # A vault whose inbox holds files made by someone who has only its public key.
        with seeded("vault hostile"):
            folder = tmp_path / "hostile"
            opened, recovery = Vault.create(folder, "Hostile", PASSWORD, FAST_KDF, takes_locked_files=True)
            opened.add_file(_make_source(sources, "contract.pdf", pattern("contract", 5000)), "contract.pdf")
            own_id = bytes.fromhex(opened.add_file(_make_source(sources, "Downloads", b"a file"), "Downloads").file_id)
            opened.close()
            _hostile_inbox(folder, Vault.open(folder).header.public_key, own_id)
        cases.append(("hostile", folder, recovery))
        passwords = {"sealed": PASSWORD, "inbox": "inbox é", "rekeyed": "new password", "cutoff": PASSWORD,
                     "hostile": PASSWORD}
        vaults = []
        for label, folder, recovery in cases:
            for path in sorted(p for p in folder.rglob("*") if p.is_file()):
                w.file(f"vault/vaults/{label}/{path.relative_to(folder).as_posix()}", path.read_bytes())
            vaults.append({"folder": f"vault/vaults/{label}", "password": passwords[label], "recovery_key": recovery,
                           "expected": _expected(folder, passwords[label], recovery)})
        headers = _header_cases(w, tmp_path / "sealed")
    w.json("vault/vaults.json", {"vaults": vaults, "wrong_password_error": "wrong password", "headers": headers,
                                 "patterns": {"beach": "Summer 2026/beach.jpg"}})


def _hostile_inbox(folder: Path, public_key: bytes, own_id: bytes) -> None:
    """Fill a vault's inbox with whole files whose details, id, or key are made to cause trouble."""
    details = [('"../../evil.exe"', "1"), ('"con"', "1"), ('"a?b.txt"', "1"), ('""', "1"), ('"\\ud800.txt"', "1"),
               (json.dumps("n" * 300), "1"), ('"Downloads/film.mp4"', "1"), ('"huge.txt"', "9" * 400),
               ('"infinite.txt"', "1e400"), ('"soon.txt"', '"soon"'), ('"deep.txt"', "[" * 1900), ('"fine.txt"', "7")]
    for number, (path, mtime) in enumerate(details):
        text = f'{{"path": {path}, "mtime": {mtime}, "ctime": 1}}'.encode()
        _sealed_with(folder / "inbox" / f"{number:032x}", public_key, struct.pack(">H", len(text)) + text)
    text = b'{"path": "contract.pdf", "mtime": 1, "ctime": 1}'
    raw = struct.pack(">H", len(text)) + text
    _sealed_with(folder / "inbox" / ("e" * 32), public_key, raw, own_id)  # the id of a file in the vault
    weak = folder / "inbox" / ("f" * 32)
    _sealed_with(weak, public_key, raw)
    weak.write_bytes(apply_change(weak.read_bytes(), {"set": 26, "bytes": "00" * 32}))  # a key that fits any vault


def _sealed_with(path: Path, public_key: bytes, details: bytes, file_id: bytes = b"") -> None:
    """A file sealed to the vault with these exact details, as another program could write it."""
    meta = blob_mod.BlobMeta("x", 1, 1)
    padded = details.ljust(blob_mod._META_PLAIN, b"\0")  # noqa: SLF001
    take = blob_mod.token_bytes
    ids = mock.patch.object(blob_mod, "token_bytes", lambda n: file_id if n == len(file_id) else take(n)) \
        if file_id else nullcontext()
    with mock.patch.object(blob_mod.BlobMeta, "pack", lambda _self: padded), ids, \
            blob_mod.Blob.create_sealed(path, public_key, meta) as blob:
        blob.write(0, b"content")


def _header_cases(w: Writer, folder: Path) -> list[dict]:
    """Headers changed on disk, and what the desktop says when loading and unlocking each (without the
    header's copy, which would stand in for a damaged one)."""
    text = (folder / "vault.gfgv").read_text(encoding="utf-8")
    data = json.loads(text)
    public_key = base64.b64encode(_Stream("added public key").take(32)).decode()
    changes = {
        "lower-kdf": data | {"kdf": {"memory_kib": 32, "iterations": 1, "lanes": 1}},
        "public-key-added": data | {"public_key": public_key, "private_slot": data["password_slot"]},
        "public-key-only": data | {"public_key": public_key},
        "early-version": data | {"version": 1},
        "newer-version": data | {"version": 3},
        "not-a-vault": {k: v for k, v in data.items() if k != "format"},
        "bad-base64": data | {"salt": "!!!"},
        "unpadded-base64": data | {"salt": data["salt"].rstrip("=")},
        "short-id": data | {"id": "00" * 8},
        "kdf-out-of-range": data | {"kdf": {"memory_kib": 4, "iterations": 1, "lanes": 1}},
        "uppercase-id": data | {"id": data["id"].upper()},
        "created-escapes": data | {"created": "2026-12-09T10:30:00+00:00 \"\\é\u0001"},
    }
    cases = []
    for label, changed in changes.items():
        target = folder.parent / f"header-{label}"
        shutil.copytree(folder, target)
        (target / HEADER_COPY).unlink()
        raw = json.dumps(changed, ensure_ascii=False, indent=2).encode("utf-8")
        (target / "vault.gfgv").write_bytes(raw)
        w.file(f"vault/headers/{label}.gfgv", raw)
        load_error = _engine_message(lambda t=target: Vault.open(t))
        unlock_error = "" if load_error else _engine_message(lambda t=target: Vault.open(t).unlock(PASSWORD).close())
        mac_body = "" if load_error else _mac_body(Vault.open(target).header)
        cases.append({"file": f"vault/headers/{label}.gfgv", "load_error": load_error, "unlock_error": unlock_error,
                      "mac_body": mac_body})
    for name in ("garbage", "bom"):
        raw = b"not json {" if name == "garbage" else b"\xef\xbb\xbf" + text.encode("utf-8")
        target = folder.parent / f"header-{name}"
        shutil.copytree(folder, target)
        (target / HEADER_COPY).unlink()
        (target / "vault.gfgv").write_bytes(raw)
        w.file(f"vault/headers/{name}.gfgv", raw)
        cases.append({"file": f"vault/headers/{name}.gfgv", "load_error": _engine_message(lambda t=target: Vault.open(t)),
                      "unlock_error": "", "mac_body": ""})
    return cases


# ── Case folding table ───────────────────────────────────────────────────────

def casefold_table() -> bytes:
    lines = [f"# Python {sys.version_info.major}.{sys.version_info.minor} str.casefold() (Unicode {unicodedata.unidata_version}):"
             " code point, then what it folds to. Written by scripts/make_test_vectors.py."]
    for cp in range(0x110000):
        if 0xD800 <= cp <= 0xDFFF:
            continue
        folded = chr(cp).casefold()
        if folded != chr(cp):
            lines.append(" ".join(f"{c:x}" for c in [cp, *map(ord, folded)]))
    return ("\n".join(lines) + "\n").encode("ascii")


# ── Main ─────────────────────────────────────────────────────────────────────

def generate(out: Path, casefold_out: Path) -> None:
    """Write every vector into `out` and the case folding table to `casefold_out`."""
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    w = Writer(out)
    write_kdf(w)
    write_v2(w)
    write_v1(w)
    write_names(w)
    write_vault_keys(w)
    write_vault_blobs(w)
    write_vault_paths(w)
    write_vault_index(w)
    write_vaults(w)
    casefold_out.parent.mkdir(parents=True, exist_ok=True)
    casefold_out.write_bytes(casefold_table())


def _differences(expected: Path, actual: Path) -> list[str]:
    """Relative paths that differ between two trees (missing, extra, or changed)."""
    found = []
    comparison = filecmp.dircmp(expected, actual)
    stack = [(comparison, "")]
    while stack:
        cmp, prefix = stack.pop()
        found += [prefix + n for n in cmp.left_only + cmp.right_only]
        _match, mismatch, errors = filecmp.cmpfiles(cmp.left, cmp.right, cmp.common_files, shallow=False)
        found += [prefix + n for n in mismatch + errors]
        stack += [(sub, f"{prefix}{name}/") for name, sub in cmp.subdirs.items()]
    return sorted(found)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("--check", action="store_true", help="fail when the committed vectors are stale")
    args = parser.parse_args(argv)
    if not args.check:
        generate(VECTORS, CASEFOLD)
        print(f"Wrote {sum(1 for p in VECTORS.rglob('*') if p.is_file())} vector files to {VECTORS.relative_to(ROOT)}")
        return 0
    with tempfile.TemporaryDirectory() as tmp:
        fresh, fold = Path(tmp, "vectors"), Path(tmp, "casefold.txt")
        generate(fresh, fold)
        stale = _differences(VECTORS, fresh) if VECTORS.is_dir() else ["(no vectors)"]
        if not CASEFOLD.is_file() or CASEFOLD.read_bytes() != fold.read_bytes():
            stale.append(str(CASEFOLD.relative_to(ROOT)))
    if stale:
        print("The Android test vectors are stale; run python scripts/make_test_vectors.py and commit the result:")
        for name in stale:
            print(f"  {name}")
        return 1
    print("The Android test vectors are current.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
