# Vault format

How a gfgLock vault stores its files, how it is encrypted, what it protects against, and what it doesn't. For using vaults, see the README.

[Back to the README](../readme.md)

## What a vault is

A vault is an ordinary folder of encrypted files, not a disk partition or a virtual disk file. While it is unlocked, gfgLock serves its contents through WinFsp, a user-mode file system driver: in a private folder that looks empty to other programs (`%LOCALAPPDATA%\gfgLock\Mounts\<vault id>`), or as a drive (V:, or the next free letter) when the vault's **Show as a drive** is on. A program reading a file there asks WinFsp, WinFsp asks gfgLock, and gfgLock decrypts that part of the file in memory and hands it back, so nothing decrypted is written to the disk. Locking takes the folder or drive away and drops the keys. Without WinFsp, a vault opens with temporary copies instead: a file you open is decrypted into `%LOCALAPPDATA%\gfgLock\Open`, saved changes go back into the vault, and the copies are overwritten and deleted when the vault locks.

## The folder

```
%USERPROFILE%\.gfglock\Vaults\Vault 1\
  vault.gfgv                the header (JSON)
  vault.gfgv.copy           the same again, used when the header is lost or damaged
  index.gfgvi               the encrypted folder tree
  index.gfgvi.bak           the previous index
  index.gfgvi.journal       encrypted change records since the index was last saved
  data\3f\3f9a0c...e1       one encrypted blob per file, named by a random 128-bit id
  undo\<id>                 a file's old parts, only while a program saves into it
  inbox\<id>                files added while the vault was locked (vaults that take them)
  previews\<name>           small pictures of photos, videos, and songs, encrypted
```

New vaults go into the first free `Vault N` folder, not a folder named after the vault, since the header keeps the name encrypted. Blob names are random ids, spread over subfolders by their first two hex characters.

## Keys

| Key | What it is |
|---|---|
| Master key | 256 random bits made with the vault. Every other key is wrapped by it or derived from it |
| Password slot | The password goes through Argon2id (256 MiB of memory, 3 passes, 4 lanes, a random 128-bit salt); the result wraps the master key with AES-256-GCM |
| Recovery slot | The 256-bit recovery key goes through HKDF-SHA256, salted with the vault's id, and wraps the master key. It is shown once as 14 groups of four Crockford base32 characters, the last group a check that catches a mistyped group |
| Derived keys | The index key, the name key, the header's check key, and the two keys of the previews come from the master key through HKDF-SHA256, each with its own label |
| File keys | Each file has its own random 256-bit key, wrapped by the master key |
| Key pair | Only in a vault that takes files while locked: an X25519 public key in the header, and its private key wrapped by the master key |

Changing the password or the recovery key rewrites one slot of the header; no file changes.

## The header

`vault.gfgv` holds the format version, the vault's id, its creation time, the Argon2id settings and salt, the password and recovery slots, the vault's name sealed with the name key, and for a vault that takes files while locked its public key and wrapped private key. An HMAC-SHA256, keyed from the master key, covers every field. An edited header (cheaper Argon2id settings, a public key added or swapped) is refused when the vault is unlocked.

The name is never in the header in readable form. gfgLock's list of vaults (`%LOCALAPPDATA%\gfgLock\vaults.json`, outside the vault) keeps it for showing a locked vault; a vault added from its folder goes by the folder's name until its first unlock.

## A file (blob)

| Offset | Bytes | Contents |
|---|---|---|
| 0 | 26 | Magic `GFGVBLOB`, format version, key kind, 128-bit file id |
| 26 | 92 | The file key: wrapped by the master key (kind 0), or sealed to the vault's public key (kind 1, a file added while locked) |
| 128 | 44 | State: the content size and the file's version, AES-256-GCM |
| 192 | 4096 | Metadata: the file's path in the vault and its times, AES-256-GCM, padded to a fixed size |
| 4288 | | The content in 64 KiB chunks, each a 12-byte nonce, the AES-256-GCM ciphertext, and a 16-byte tag |
| | | Random bytes up to the padded length |

- Each chunk takes a fresh random nonce every time it is written, so a program can save into the middle of a file without the rest being encrypted again, and a nonce is never reused.
- A chunk's authenticated data is the file id and its position, so a chunk moved to another file or position fails to decrypt instead of returning wrong data. The size in the state record says how many chunks the file needs, so a blob cut short is refused when it is opened.
- The blob is padded with random bytes to a length that shows only roughly how big the file is: files up to about 12 KB all look 16 KiB long, and a bigger file's length is rounded up by at most 12% (the Padmé scheme), with fewer possible lengths the bigger it gets.
- The metadata holds each file's path, so **Repair** can rebuild a lost or damaged index from the blobs alone.

## Previews

gfgLock on Windows and Linux shows small pictures of photos, videos, and songs. Each is made once, in memory, and kept in `previews\`, so a folder opened again shows it at once, also after the vault was locked. It isn't one of the vault's files: no list, drive, or export shows it.

A preview is one AES-256-GCM record: a 12-byte nonce, the ciphertext, and a 16-byte tag, with the vault's id and the file's id as authenticated data. It holds a format version, the version of the file it was made of, the media's length, the kind of picture (JPEG or PNG), its size, and the picture, up to 384 pixels wide, padded like a blob. Its name is an HMAC-SHA256 of the file's id under a key of its own, cut to 128 bits, so it doesn't tell which file it belongs to. A preview of an earlier version of its file isn't used. Deleting a file deletes its preview, and unlocking clears those left of files deleted on a phone. The folder can be deleted at any time: gfgLock makes the previews again.

## File versions

Each blob counts its versions: the count rises once each time the file is opened and written, and the index records it. A blob with a lower version than its index entry, which is an earlier copy of the file put back in its place, is refused, and the file shows as damaged with the reason in the log. The state record is written as the count rises, before the index records it, so after a crash the blob is never older than its index entry.

The index has a generation number that rises each time it is saved, and gfgLock's list of vaults keeps the highest generation it has seen for each vault. A vault whose index is older than that, which is an earlier copy of the whole vault put back, gets a warning when it is unlocked. Restoring a vault from your own backup gives the same warning.

## Crashes, power cuts, and full disks

A vault is changed so that stopping at any moment leaves each file as it was before its last save, or as it is after it. Windows and Android do this the same way, and each puts back what the other left unfinished.

- **Saving into a file.** A blob is changed in place. Before a chunk of the last finished save is overwritten, its stored, encrypted bytes go into `undo\<id>` and onto the disk. A finished save writes the chunks to the disk, then the size, and then empties the undo file. An undo file that isn't empty at the next unlock is put back.
- **A full disk** keeps the file as it was saved last, and the program that was saving is told the disk is full.
- **The header** is written to a new file that replaces the old one, and then to `vault.gfgv.copy`. The copy is brought up to date at every unlock, so an old password doesn't live on in it. A header from another version of gfgLock is refused, not replaced by the copy.
- **Files from the inbox.** The new key section is written whole at the end of the blob before it replaces the one at the start, and the file is listed before it moves into `data\`.
- **The index.** When `index.gfgvi` is damaged, `.bak` takes its place: files added since are listed again from their blobs, and files deleted since are dropped.
- **Temporary copies** left by a crash are overwritten and deleted at the next start. A changed copy that can't go back into the vault is kept, and gfgLock says so.

An undo file has the magic `GFGVUNDO`, the 128-bit file id, and the state record to go back to (44 bytes), then for each chunk its position (64 bits), its length (32 bits), and its stored bytes. Integers are big-endian. A chunk that doesn't decrypt ends it: it was cut short, so the chunk in the blob was still untouched.

## The index and journal

`index.gfgvi` maps every path to a folder, or to a file's blob id, size, times, attributes, and version. It is decrypted once at unlock and kept in memory, so browsing the vault never reads the disk. Each change appends one encrypted record to the journal; saving folds the journal into a new index and keeps the old one as `.bak`. The generation number is part of each record's authenticated data, so records from before the last save are skipped, and a crash can't apply a change twice. A record cut short by a crash ends the journal.

## The two kinds of vault

| | Sealed | Takes files while locked |
|---|---|---|
| Made by | gfgLock (the default) | Media Downloader's **Create vault**, or `gfglock vault create --takes-locked-files` |
| Public key | None | X25519, in the header |
| Adding files | Only while unlocked, with the password | Also while locked, without the password (`gfglock vault add`) |
| Files in `inbox\` | Never added; gfgLock reports them | Added at the next unlock |

Adding to a locked vault makes a one-time X25519 key, combines it with the vault's public key, and turns the shared secret into the key that wraps the file key (HKDF-SHA256). Only the vault's private key, wrapped by the master key, opens it. It is written as `inbox\<id>.part` and renamed once it is whole, so an unlock never takes in a file that is still being written; a `.part` untouched for an hour was cut off and is deleted at an unlock. At the next unlock gfgLock wraps each inbox file's key with the master key and moves it into `data\`. Media Downloader checks the vault's password once when you choose the vault and pins its public key's fingerprint, so a swapped key is refused.

Anyone who can read the vault's folder can seal a file to its public key, so what waits in the inbox isn't trusted. A file whose key, details, or content can't be opened stays where it is and never keeps the vault from unlocking. One that carries the id of a file already in the vault is left out, even when that file's blob is missing. A path the vault can't use becomes the file's name in the top folder, or `Received <first 8 digits of its id>`, and times are held within 64 bits.

A sealed vault has no public key, so nothing can be sealed to it, and the header check refuses a public key added later. **Accept files while locked** in an open vault's settings switches its kind: turning it on makes a new key pair; sealing it adds what waits in the inbox first, then drops the key pair.

## How strong it is

AES-256-GCM, Argon2id, HKDF-SHA256, and X25519 come from the `cryptography` package (OpenSSL) and an Argon2 library; none has a known practical attack. The master key and the recovery key are 256 random bits and can't be guessed, so the password is the weak point. Argon2id makes every guess cost 256 MiB of memory, which limits how many guesses a graphics card runs at once.

Rough figures for an attacker with about 100 high-end graphics cards (estimates, not measurements):

| Password | Guessing it |
|---|---|
| 8 random lowercase letters | Months |
| 4 random words (diceware) | Thousands of years |
| 6 random words, or 14 or more random characters | Out of reach |

## What it doesn't protect against

- **While a vault shows as a drive**, the drive is open to your Windows account: any program running as you, malware included, can read it. Its permissions allow only you, Administrators, and SYSTEM.
- **While a vault is unlocked without a drive**, its folder shows its files only to a program that gave the vault's password (such as Media Downloader), and to the FFmpeg it starts. Other programs, a player that it opens a video in included, see an empty folder, except for a file you open in another app from gfgLock or Media Downloader, which every program can read by its path until the vault locks. Those programs can't change it unless the vault's **Let other apps change files** is on (off by default), and even then they can save it but not delete it from the vault. Only gfgLock and the program that gave the password can change anything else. This keeps other programs out, but not malware that takes over gfgLock or an app that was let in, or that runs as an administrator.
- **Temporary copies** are decrypted to the disk while open. They are overwritten when the vault locks, but on an SSD overwriting doesn't promise the old data is gone. Through WinFsp, nothing decrypted is written.
- **Keys in memory.** While a vault is unlocked its keys are in gfgLock's memory, which Windows can write to the page file. Vaults lock before the PC sleeps or hibernates, unless **Lock with Windows** is turned off in Preferences.
- **What a locked vault still shows:** how many files it holds (one blob each), each file's size rounded as above, when blobs last changed, and how many files have a preview, but not which.
- **Older copies of parts of a file.** A file put back whole from an older copy is refused, but someone who can write to the vault's folder and kept an older copy of it can put single 64 KiB chunks of the same file back, and they still decrypt. They can't read them, change what they say, or move them. Keep a vault where only people you trust can write.
- **The recovery key** is readable text wherever you save or print it. Copied, it is kept out of Windows' clipboard history and leaves the clipboard after 2 minutes, or when gfgLock closes.
- **Deleting.** Encryption doesn't stop someone deleting the vault's folder. Keep a backup.
- **Both secrets lost.** Without the password and the recovery key, nobody can open the vault, gfgLock included.
