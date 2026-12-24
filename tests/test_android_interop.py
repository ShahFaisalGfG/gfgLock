"""Files and vaults written by gfgLock for Android open on the desktop.

The Android format module's tests (`./gradlew :format:test` in android/) write encrypted files and
vaults into android/format/build/interop/ with a manifest of what each holds; these tests open them
with the desktop's own code. Without that folder the tests skip, unless GFGLOCK_INTEROP_REQUIRED=1
(as in CI, which runs the Gradle tests first). GFGLOCK_INTEROP_DIR points somewhere else.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

import pytest

from gfglock.core import format_v2, py_cipher
from gfglock.core.format_v2 import KeyRing
from gfglock.core.vault.vault import Vault

ROOT = Path(__file__).resolve().parent.parent
INTEROP = Path(os.environ.get("GFGLOCK_INTEROP_DIR", ROOT / "android" / "format" / "build" / "interop"))


@pytest.fixture(scope="module")
def manifest() -> dict:
    """What the Android tests wrote, or a skip when they haven't run."""
    path = INTEROP / "manifest.json"
    if not path.is_file():
        if os.environ.get("GFGLOCK_INTEROP_REQUIRED") == "1":
            pytest.fail(f"{path} is missing: run ./gradlew :format:test in android/ first")
        pytest.skip("the Android format tests haven't written android/format/build/interop yet")
    return json.loads(path.read_text(encoding="utf-8"))


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def test_android_files_open_with_the_desktop_engine(manifest, tmp_path):
    for case in manifest["files"]:
        source = INTEROP / case["file"]
        prefix = source.read_bytes()[:format_v2.HEADER_SIZE]
        header = format_v2.parse_header(prefix)
        target = tmp_path / "out"
        ok, error, metadata = py_cipher.open_stream(header.algorithm, str(source), str(target), prefix,
                                                    KeyRing(case["password"]).file_key(header), header.nonce_prefix,
                                                    header.chunk_size)
        assert ok, f"{case['file']}: {error}"
        name, mtime_ns = format_v2.unpack_metadata(metadata)
        assert name.decode("utf-8") == case["name"]
        assert mtime_ns == case["mtime_ns"]
        data = target.read_bytes()
        assert len(data) == case["size"] and _sha(data) == case["sha256"], case["file"]
        assert source.stat().st_size == format_v2.encrypted_size(case["size"], case["name"], header.chunk_log2)


@pytest.mark.skipif(sys.platform != "win32", reason="file_ops is the Windows app's file handling")
def test_android_files_decrypt_through_file_ops(manifest, tmp_path):
    from gfglock.core import file_ops

    for case in manifest["files"]:
        out = tmp_path / f"out-{Path(case['file']).name}"  # one folder each: the two methods store one name
        out.mkdir()
        source = tmp_path / Path(case["file"]).name
        shutil.copyfile(INTEROP / case["file"], source)
        result = file_ops.decrypt_file(str(source), KeyRing(case["password"]), keep_original=True, output_dir=str(out))
        ok, message = result
        assert ok, message
        output = Path(result.output)
        assert output.name == case["name"]
        assert _sha(output.read_bytes()) == case["sha256"]
        assert output.stat().st_mtime_ns // 100 == case["mtime_ns"] // 100  # NTFS keeps 100 ns steps


def _copy_vault(case: dict, tmp_path: Path, label: str) -> Path:
    target = tmp_path / f"{label}-{Path(case['folder']).name}"
    shutil.copytree(INTEROP / case["folder"], target)
    return target


def test_android_vaults_unlock_on_the_desktop(manifest, tmp_path):
    for case in manifest["vaults"]:
        folder = _copy_vault(case, tmp_path, "unlock")
        locked = Vault.open(folder)
        assert locked.pending_inbox() == case["pending_inbox"]
        assert locked.fingerprint == case["fingerprint"]
        opened = locked.unlock(case["password"])
        try:
            opened.absorb_inbox()
            files = {entry.path: entry for entry in opened.index.files()}
            expected = {item["path"]: item["sha256"] for item in case["files"]}
            assert sorted(files) == sorted(expected), case["folder"]
            for path, digest in expected.items():
                with opened.open_file(path) as blob:
                    assert _sha(blob.read(0, blob.size)) == digest, path
                    assert blob.version >= files[path].version
        finally:
            opened.close()
        assert Vault.open(folder).unlock(case["password"]).index.generation >= 1


def test_android_vaults_recover_and_repair_on_the_desktop(manifest, tmp_path):
    for case in manifest["vaults"]:
        folder = _copy_vault(case, tmp_path, "recover")
        opened = Vault.open(folder).recover(case["recovery_key"])
        try:
            opened.absorb_inbox()
            found, unreadable = opened.repair()
            assert (found, unreadable) == (len(case["files"]), 0), case["folder"]
            assert sorted(e.path for e in opened.index.files()) == sorted(item["path"] for item in case["files"])
        finally:
            opened.close()
