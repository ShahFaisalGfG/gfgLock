# Adding files to a vault from another app

Media Downloader for Android (and any app the user pairs) can save files into a gfgLock vault without ever knowing the vault's password. The file is sealed to the vault's public key and joins the vault at its next unlock, the same way the desktop's `gfglock vault add` works. Only vaults that take files while locked can be used.

[Back to gfgLock for Android](../README.md)

## Pairing

Start gfgLock's pairing screen for a result. The user picks a vault (or makes one) and types its password in gfgLock; your app gets back the vault's id, name, and key fingerprint.

```kotlin
val pair = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
    if (result.resultCode == Activity.RESULT_OK) {
        val data = result.data!!
        val vaultId = data.getStringExtra("vault_id")!!       // 32 hex characters
        val name = data.getStringExtra("name")!!              // for showing the vault
        val fingerprint = data.getStringExtra("fingerprint")!! // the vault key's fingerprint
    }
}
pair.launch(Intent("io.github.shahfaisalgfg.gfglock.action.PAIR_INBOX").setPackage("io.github.shahfaisalgfg.gfglock"))
```

gfgLock records your package name and the SHA-256 of your signing certificate with the pairing, and checks both on every call. An app reinstalled under the same name with another certificate has to be paired again. The user can pair one app with several vaults.

Add `<queries><package android:name="io.github.shahfaisalgfg.gfglock" /></queries>` to your manifest so Android 11 and later let your app see gfgLock.

## Calls

Everything else goes through `ContentResolver.call` on the authority `io.github.shahfaisalgfg.gfglock.inbox`. Every reply has `ok` (Boolean) and, when `ok` is false, `message` (a sentence for the user). Call from a background thread: adding a file copies it.

Your call may start gfgLock. Versions up to 0.1.0 weren't ready for a call that early and gave an empty reply (no `ok` in it), or none: wait a second and call again.

| Method | Extras | Reply |
|---|---|---|
| `vaults` | none | `vaults`: an ArrayList of Bundles with `vault_id`, `name`, `fingerprint`, `pending` (files waiting for the next unlock) |
| `add` | `vault_id`, `name` (a plain file name, no folders), `file` (a `ParcelFileDescriptor` gfgLock reads from the start), optional `into` (the vault folder, default `Downloads`; use `""` for the top) and `mtime_ms` | `path`: where the file will appear in the vault |
| `unpair` | `vault_id` | none |

```kotlin
val reply = contentResolver.call("io.github.shahfaisalgfg.gfglock.inbox", "add", null, Bundle().apply {
    putString("vault_id", vaultId)
    putString("name", "song.m4a")
    putString("into", "Music")
    putLong("mtime_ms", file.lastModified())
    putParcelable("file", ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_ONLY))
})
if (reply?.getBoolean("ok") != true) showError(reply?.getString("message"))
```

gfgLock closes the descriptor once it has read it. When the vault is unlocked at that moment, the file joins it at once; otherwise it waits in the vault's `inbox` folder and joins at the next unlock, on the phone or on a PC.

## Opening a vault

`Intent("io.github.shahfaisalgfg.gfglock.action.OPEN_VAULT").setPackage("io.github.shahfaisalgfg.gfglock")` with the extra `vault_id` shows that vault in your app's task: gfgLock asks for its password and shows its files, and Back returns to your app. Without `vault_id` it shows the list of vaults. Your app needs no pairing for this and learns nothing about the vault. Versions up to 0.1.0 don't have it, so catch `ActivityNotFoundException`.

## Asking for a vault's password

An app that shows something about a vault's files, such as downloads on their way into it, can have gfgLock ask for that vault's password first, or for the fingerprint or face when the user set that up for the vault. Your app gets only yes or no, and the vault stays locked.

```kotlin
val confirm = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
    if (result.resultCode == Activity.RESULT_OK) showDetails()
    else result.data?.getStringExtra("message")?.let(::showError) // not paired, or the vault is gone; none when the user backs out
}
confirm.launch(Intent("io.github.shahfaisalgfg.gfglock.action.CONFIRM_VAULT")
    .setPackage("io.github.shahfaisalgfg.gfglock").putExtra("vault_id", vaultId))
```

It answers only for a vault your app is paired with. Versions up to 0.1.0 don't have it, so catch `ActivityNotFoundException`, and show nothing then.

## What is refused

- A vault your app isn't paired with, or one whose key changed since pairing (its header was replaced): `ok` is false and nothing is written.
- A sealed vault, which takes files only while unlocked in gfgLock.
- A name that isn't a single safe file name (`..`, a slash, a control character, a device name such as `CON`).
