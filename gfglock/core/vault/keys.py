# keys.py - a vault's keys: wrapping, sub-keys, the recovery key, and sealing to the vault's public key
#
# A vault has one random master key. The password (through Argon2id) and the recovery key (through
# HKDF) each wrap it, so changing the password or the recovery key rewrites a few bytes of the
# header and no file. Every other key is derived from the master key with HKDF and a fixed label.
#
# The recovery key is 32 random bytes shown as 14 groups of four Crockford base32 characters: 52
# characters carry the key and the last 4 a check, so a mistyped group is caught before any
# decryption is tried. Crockford's alphabet has no I, L, O, or U, and reading treats I and L as 1
# and O as 0, so the usual mix-ups don't matter.

from __future__ import annotations

import hashlib
from secrets import token_bytes

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from gfglock.core.format_v2 import KdfParams, argon2id, password_bytes

KEY_SIZE = 32
NONCE_SIZE = 12
TAG_SIZE = 16
WRAPPED_SIZE = NONCE_SIZE + KEY_SIZE + TAG_SIZE
PUBLIC_KEY_SIZE = 32

RECOVERY_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
_RECOVERY_DATA_CHARS = 52  # 256 bits in 5-bit characters, the last one padded with 4 zero bits
_RECOVERY_CHECK_CHARS = 4
_RECOVERY_GROUP = 4
_READ_AS = {"O": "0", "I": "1", "L": "1"}


class NamedError(ValueError):
    """An error for the user whose message may name a file of the vault; `for_log` says the same without it."""

    def __init__(self, message: str, for_log: str = "") -> None:
        super().__init__(message)
        self.for_log = for_log or message


class VaultKeyError(ValueError):
    """A password, recovery key, or wrapped key that doesn't open; the message suits the user."""


def new_key() -> bytes:
    """A fresh random 256-bit key."""
    return token_bytes(KEY_SIZE)


def subkey(master: bytes, label: bytes, salt: bytes | None = None) -> bytes:
    """A key for one purpose, derived from the master key with HKDF-SHA256."""
    return HKDF(algorithm=hashes.SHA256(), length=KEY_SIZE, salt=salt, info=label).derive(master)


def seal(key: bytes, plaintext: bytes, aad: bytes) -> bytes:
    """nonce | AES-256-GCM ciphertext | tag."""
    nonce = token_bytes(NONCE_SIZE)
    return nonce + AESGCM(key).encrypt(nonce, plaintext, aad)


def open_sealed(key: bytes, sealed: bytes, aad: bytes, message: str) -> bytes:
    """The plaintext of `seal`'s output; raises VaultKeyError(message) when it doesn't open."""
    if len(sealed) < NONCE_SIZE + TAG_SIZE:
        raise VaultKeyError(message)
    try:
        return AESGCM(key).decrypt(sealed[:NONCE_SIZE], sealed[NONCE_SIZE:], aad)
    except InvalidTag as error:
        raise VaultKeyError(message) from error


def password_kek(password: str, kdf: KdfParams, salt: bytes) -> bytes:
    """The key that wraps the master key for this password."""
    kdf.check()
    return argon2id(password_bytes(password), kdf, salt)


def recovery_kek(recovery_key: bytes, vault_id: bytes) -> bytes:
    """The key that wraps the master key for this recovery key."""
    return subkey(recovery_key, b"gfgLock vault recovery slot", salt=vault_id)


# ── The recovery key as text ──────────────────────────────────────────

def new_recovery_key() -> bytes:
    """A fresh recovery key (32 random bytes)."""
    return token_bytes(KEY_SIZE)


def format_recovery_key(key: bytes) -> str:
    """The key as 14 groups of four characters, the last group a check: ABCD-EFGH-..."""
    if len(key) != KEY_SIZE:
        raise ValueError("a recovery key is 32 bytes")
    text = _base32(key, _RECOVERY_DATA_CHARS) + _check(key)
    return "-".join(text[i:i + _RECOVERY_GROUP] for i in range(0, len(text), _RECOVERY_GROUP))


def parse_recovery_key(text: str) -> bytes:
    """The key from its text, ignoring spaces, hyphens, and case; VaultKeyError when it is mistyped."""
    chars = "".join(_READ_AS.get(c, c) for c in text.upper() if not c.isspace() and c != "-")
    if len(chars) != _RECOVERY_DATA_CHARS + _RECOVERY_CHECK_CHARS or any(c not in RECOVERY_ALPHABET for c in chars):
        raise VaultKeyError("That isn't a recovery key: it has 14 groups of four letters and numbers")
    value = 0
    for c in chars[:_RECOVERY_DATA_CHARS]:
        value = value << 5 | RECOVERY_ALPHABET.index(c)
    if value & 0xF:
        raise VaultKeyError("That recovery key has a mistyped group; check each one")
    key = (value >> 4).to_bytes(KEY_SIZE, "big")
    if _check(key) != chars[_RECOVERY_DATA_CHARS:]:
        raise VaultKeyError("That recovery key has a mistyped group; check each one")
    return key


def _base32(data: bytes, chars: int) -> str:
    value = int.from_bytes(data, "big") << (chars * 5 - len(data) * 8)
    return "".join(RECOVERY_ALPHABET[(value >> (5 * (chars - 1 - i))) & 31] for i in range(chars))


def _check(key: bytes) -> str:
    digest = hashlib.sha256(b"gfgLock recovery key check" + key).digest()
    return _base32(digest[:3], 5)[:_RECOVERY_CHECK_CHARS]


# ── Sealing to the vault's public key (adding files while it is locked) ──

def new_key_pair() -> tuple[bytes, bytes]:
    """(private, public) raw X25519 keys."""
    private = X25519PrivateKey.generate()
    return (private.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                                  serialization.NoEncryption()),
            private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw))


def seal_to(public_key: bytes, label: bytes) -> tuple[bytes, bytes]:
    """(ephemeral public key, shared key) for sealing something only the vault's private key opens."""
    ephemeral = X25519PrivateKey.generate()
    shared = ephemeral.exchange(X25519PublicKey.from_public_bytes(public_key))
    ephemeral_public = ephemeral.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return ephemeral_public, subkey(shared, label, salt=ephemeral_public + public_key)


def unseal_key(private_key: bytes, ephemeral_public: bytes, label: bytes) -> bytes:
    """The shared key `seal_to` gave the sender, recovered with the vault's private key."""
    private = X25519PrivateKey.from_private_bytes(private_key)
    public = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    try:
        shared = private.exchange(X25519PublicKey.from_public_bytes(ephemeral_public))
    except ValueError as error:  # a key made to give everyone the same secret
        raise VaultKeyError("a vault key is invalid") from error
    return subkey(shared, label, salt=ephemeral_public + public)


def fingerprint(public_key: bytes) -> str:
    """A short, comparable name for a vault's public key (other apps pin it)."""
    return hashlib.sha256(b"gfgLock vault public key" + public_key).hexdigest()[:32]
