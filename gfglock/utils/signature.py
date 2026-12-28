# signature.py - verifies the release signature on update manifests (stdlib and Windows CNG only)
#
# Shared by gfgLock, gfgShield, and CC-Gen-Ultimate: keep the copies identical. Each release's
# update.json is signed in CI with ECDSA P-256 over SHA-256 (scripts/sign_update.py); the signature
# file holds the raw r||s value (64 bytes) in base64. The apps carry the public key as the PEM text
# `openssl ec -pubout` prints and verify with Windows' own crypto (bcrypt.dll), so no crypto
# library has to be bundled. Linux has no crypto that every distribution ships in one form; there the
# check is done here (_verify_in_python). It uses only public values, so its timing tells nothing.

import base64
import binascii
import hashlib
import sys
from collections.abc import Iterable

# DER header of a P-256 SubjectPublicKeyInfo; the 65 bytes after it are 0x04 || X || Y.
_SPKI_P256_PREFIX = bytes.fromhex("3059301306072a8648ce3d020106082a8648ce3d030107034200")
_POINT_SIZE = 32
_SIGNATURE_SIZE = 2 * _POINT_SIZE


class SignatureError(Exception):
    """A key or signature that can't be used, or the system refused to check one."""


def public_point(pem: str) -> bytes:
    """X || Y (64 bytes) of a P-256 public key in PEM (SubjectPublicKeyInfo) form."""
    body = "".join(line.strip() for line in pem.strip().splitlines() if line.strip() and "-----" not in line)
    try:
        der = base64.b64decode(body, validate=True)
    except (binascii.Error, ValueError) as error:
        raise SignatureError(f"the public key is not valid base64: {error}") from error
    if len(der) != len(_SPKI_P256_PREFIX) + 1 + _SIGNATURE_SIZE or not der.startswith(_SPKI_P256_PREFIX):
        raise SignatureError("the public key is not an uncompressed P-256 key")
    point = der[len(_SPKI_P256_PREFIX):]
    if point[0] != 0x04:
        raise SignatureError("the public key is not an uncompressed P-256 key")
    return point[1:]


def decode_signature(text: bytes | str) -> bytes:
    """The raw r || s signature in a .sig file (base64 text, surrounding whitespace allowed)."""
    try:
        value = text.decode("ascii") if isinstance(text, bytes) else text
        raw = base64.b64decode(value.strip(), validate=True)
    except (binascii.Error, ValueError, UnicodeDecodeError) as error:
        raise SignatureError(f"the signature is not valid base64: {error}") from error
    if len(raw) != _SIGNATURE_SIZE:
        raise SignatureError(f"the signature has {len(raw)} bytes, not {_SIGNATURE_SIZE}")
    return raw


def verify(data: bytes, signature: bytes | str, public_keys: Iterable[str]) -> bool:
    """True when `signature` (the .sig file's text) signs `data` under one of `public_keys` (PEM).

    Several keys are accepted so a key can be replaced: a release signed with the old key ships the
    new one. A malformed signature or key raises SignatureError; a valid one that doesn't match is False.
    """
    raw = decode_signature(signature)
    digest = hashlib.sha256(data).digest()
    return any(_verify_point(digest, raw, public_point(pem)) for pem in public_keys)


# ── On Linux: ECDSA over P-256 (FIPS 186-5, 6.4.2) ───────────────────────────

_P = 2**256 - 2**224 + 2**192 + 2**96 - 1
_B = 0x5AC635D8AA3A93E7B3EBBD55769886BC651D06B0CC53B0F63BCE3C3E27D2604B
_N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
_G = (0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296,
      0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5)
_Point = tuple[int, int] | None  # None is the point at infinity


def _add(first: _Point, second: _Point) -> _Point:
    """The sum of two points of the curve."""
    if first is None or second is None:
        return second if first is None else first
    (x1, y1), (x2, y2) = first, second
    if x1 == x2:
        if (y1 + y2) % _P == 0:
            return None
        slope = (3 * x1 * x1 - 3) * pow(2 * y1, -1, _P)
    else:
        slope = (y2 - y1) * pow(x2 - x1, -1, _P)
    x = (slope * slope - x1 - x2) % _P
    return x, (slope * (x1 - x) - y1) % _P


def _times(factor: int, point: _Point) -> _Point:
    total: _Point = None
    while factor:
        if factor & 1:
            total = _add(total, point)
        point = _add(point, point)
        factor >>= 1
    return total


def _verify_in_python(digest: bytes, signature: bytes, point: bytes) -> bool:
    """Check one signature against one public key."""
    x, y = (int.from_bytes(point[start:start + _POINT_SIZE], "big") for start in (0, _POINT_SIZE))
    if x >= _P or y >= _P or (y * y - (x * x * x - 3 * x + _B)) % _P:
        raise SignatureError("the public key is not a point of P-256")
    r, s = (int.from_bytes(signature[start:start + _POINT_SIZE], "big") for start in (0, _POINT_SIZE))
    if not (0 < r < _N and 0 < s < _N):
        return False
    inverse = pow(s, -1, _N)
    found = _add(_times(int.from_bytes(digest, "big") * inverse % _N, _G), _times(r * inverse % _N, (x, y)))
    return found is not None and found[0] % _N == r


# ── On Windows: bcrypt.dll ───────────────────────────────────────────────────

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _ECDSA_P256 = "ECDSA_P256"
    _ECCPUBLIC_BLOB = "ECCPUBLICBLOB"
    _ECDSA_PUBLIC_P256_MAGIC = 0x31534345  # "ECS1"
    _STATUS_SUCCESS = 0
    _STATUS_INVALID_SIGNATURE = 0xC000A000

    _bcrypt = ctypes.WinDLL("bcrypt")
    _BCRYPT_HANDLE = ctypes.c_void_p
    _NTSTATUS = ctypes.c_ulong

    def _api(name: str, *argtypes):
        function = getattr(_bcrypt, name)
        function.restype = _NTSTATUS
        function.argtypes = list(argtypes)
        return function

    _OpenAlgorithmProvider = _api("BCryptOpenAlgorithmProvider", ctypes.POINTER(_BCRYPT_HANDLE), wintypes.LPCWSTR,
                                  wintypes.LPCWSTR, wintypes.ULONG)
    _CloseAlgorithmProvider = _api("BCryptCloseAlgorithmProvider", _BCRYPT_HANDLE, wintypes.ULONG)
    _ImportKeyPair = _api("BCryptImportKeyPair", _BCRYPT_HANDLE, _BCRYPT_HANDLE, wintypes.LPCWSTR,
                          ctypes.POINTER(_BCRYPT_HANDLE), ctypes.c_char_p, wintypes.ULONG, wintypes.ULONG)
    _DestroyKey = _api("BCryptDestroyKey", _BCRYPT_HANDLE)
    _VerifySignature = _api("BCryptVerifySignature", _BCRYPT_HANDLE, ctypes.c_void_p, ctypes.c_char_p, wintypes.ULONG,
                            ctypes.c_char_p, wintypes.ULONG, wintypes.ULONG)

    def _verify_with_windows(digest: bytes, signature: bytes, point: bytes) -> bool:
        """Check one signature against one public key with bcrypt.dll."""
        algorithm = _BCRYPT_HANDLE()
        _check(_OpenAlgorithmProvider(ctypes.byref(algorithm), _ECDSA_P256, None, 0), "open ECDSA P-256")
        try:
            blob = (_ECDSA_PUBLIC_P256_MAGIC.to_bytes(4, "little") + _POINT_SIZE.to_bytes(4, "little") + point)
            key = _BCRYPT_HANDLE()
            _check(_ImportKeyPair(algorithm, None, _ECCPUBLIC_BLOB, ctypes.byref(key), blob, len(blob), 0),
                   "import the public key")
            try:
                status = _VerifySignature(key, None, digest, len(digest), signature, len(signature), 0)
            finally:
                _DestroyKey(key)
        finally:
            _CloseAlgorithmProvider(algorithm, 0)
        if status == _STATUS_INVALID_SIGNATURE:
            return False
        _check(status, "check the signature")
        return True

    def _check(status: int, action: str) -> None:
        if status != _STATUS_SUCCESS:
            raise SignatureError(f"Windows could not {action} (status 0x{status:08X})")


_verify_point = _verify_with_windows if sys.platform == "win32" else _verify_in_python
