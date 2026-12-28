# Security

How gfgLock encrypts files: the algorithms, how your password becomes a key, what the app connects to, and how to keep encrypted files safe.

[Back to the README](../readme.md)

## Encryption Algorithms

| Algorithm | Extension | Type | Recommended For |
|---|---|---|---|
| **AES-256 GCM** | `.gfglock` | AEAD | ✅ General purpose - the safe default |
| **ChaCha20-Poly1305** | `.gfgcha` | AEAD | CPUs without AES-NI; timing-attack resistance |
| **AES-256 CFB** | `.gfglck` | Stream | Decrypt only: files made by gfgLock 3.1 and older |

- **AES-256 GCM** is authenticated, hardware-accelerated, and the fastest on most PCs. It is the default.
- **ChaCha20-Poly1305** is authenticated and constant-time, which resists timing attacks, and needs no AES-NI, so it suits older hardware.
- **AES-256 CFB** can't detect a damaged or altered file and can't tell a wrong password from a right one, so gfgLock only decrypts it: a `.gfglck` file is kept after decrypting unless the restored name matches it.

The methods run on a native C++ engine backed by OpenSSL, with AES-NI hardware acceleration. On a PC where the native engine can't load, gfgLock uses Python ciphers that read and write the same files.

The file's method is read from the file itself, so decrypting needs no configuration. Files encrypted with v3.2.0 or later use a file format that v3.1.0 and older can't open; v3.2.0 opens every older file. Files encrypted with v2.7.0 or earlier are not compatible with v2.7.5 or later due to a file-structure change.

## Key Derivation

Your password is never stored or transmitted anywhere. Each run of Encrypt derives a key from it once, and every file gets its own key from that:

```
Password (UTF-8, Unicode NFC) + random 16-byte salt for the run
  ↓
Argon2id  (256 MB of memory, 3 passes, 4 lanes)
  ↓
master key + random 16-byte salt for each file
  ↓
HKDF-SHA256
  ↓
256-bit key for one file
```

Each file is sealed in 1 MB chunks, and every chunk is checked against the file's header, so a file that was cut short, reordered, or edited anywhere refuses to open instead of decrypting wrongly. The salt of a run is the same in every file of that run, which shows that those files were encrypted together. Files made by gfgLock 3.1 and older used PBKDF2-HMAC-SHA256 with 200 000 iterations and still open.

Decrypting restores the name, the contents, and the modification time. Other details of the original file - its permissions, attributes, and NTFS alternate data streams other than the *Mark of the Web* - are not kept.

## Privacy Guarantees

- ❌ No telemetry or usage reporting
- ❌ No cloud sync or remote backup
- ❌ No accounts or registration required
- ❌ No third-party analytics or tracking
- ✅ The only connection is the update check: at most once a day, one request to GitHub carrying gfgLock's name and version, never your files, passwords, or settings. Turn it off in **Preferences > Updates** or during installation; the [privacy policy](../PRIVACY.md) has the details
- ✅ An update installs only when its publisher signature (ECDSA P-256, checked with Windows' own crypto, or with OpenSSL on Linux) and every file's SHA-256 checksum match

## Best Practices

- Use **strong, unique passwords** - 12+ characters, mixed case, numbers, and symbols
- Keep encrypted files in a **secure location** - gfgLock protects content, not storage
- Enable **logging** for audit trails in compliance-sensitive environments
- **Back up your passwords** - there is no recovery mechanism by design
- **Know what a replaced original leaves behind** - gfgLock deletes the original the way Windows does. On a hard drive (not an SSD), a deleted file can sometimes be recovered with recovery tools until its space is reused. Encrypt files before they hold secrets on a shared hard drive, or keep them on an encrypted drive (BitLocker)

Vaults use a scheme of their own, with a recovery key: see [Vault format](vault-format.md).
