# gfgLock for Android

The Android app reads and writes the same encrypted files (`.gfglock`, `.gfgcha`, and the old `.gfglck`) and the same vaults as gfgLock for Windows. The formats are described in [Security](../docs/security.md) and [Vault format](../docs/vault-format.md); the desktop's Python code in `gfglock/core/` is the reference for every byte.

## What the app does

- **Files**: a built-in file browser (the phone's storage, Download, Documents, SD cards and USB drives, and recently encrypted files) with breadcrumbs, a list or grid, sorting, an All / Encrypted / Not encrypted filter, search (into subfolders too), and multi-select. Files and whole folders encrypt and decrypt where they are, or into a folder you choose; originals are deleted once each result is saved and checked (switch it off per batch, or in Settings), and only while they are still the file that was read. It needs All files access (Android 11 and newer) or the storage permission (Android 8 to 10); without it, it browses folders you add through the system picker. Vault folders are left out, so encrypting a whole folder never breaks a vault in it.
- **Pictures, Movies, and Music**: every folder on the phone with pictures, videos, or songs, each shown by its newest one. What you do with a folder here applies to the files it shows, not to other files in it.
- **Opening files**: gfgLock asks which app opens a type of file the first time and remembers it: one app each for videos, music, and pictures, and one for each other ending (`.pdf`, `.docx`). Media Downloader's viewer and players are among the choices. The phone's own defaults aren't used or changed. Change a choice, or go back to being asked, in Settings under **Open with**. **Open with** in a file's menu, also inside a vault, opens it with another app this once.
- **Picking and sharing**: encrypt and decrypt files picked in the system file picker or shared from any app ("Share to gfgLock"). With file access, results go next to the originals; otherwise they go to `Download/gfgLock`, or to a folder you choose. Each file is written to a temporary file, checked, and only then given its name, as on the desktop. Batches run in the foreground with a notification and a Stop button.
- **Security at a glance**: a status card says whether every vault is locked or when an open one locks itself, with Lock now; the security checkup in Settings lists recovery keys saved, auto-lock, biometric unlock, and screenshot blocking, each a tap away from its fix. "Block screenshots", which also hides gfgLock in recent apps, is on by default.
- **Vaults**: make, unlock (password, recovery key, or fingerprint and face), browse (as a list or a grid, with search, sorting, and Videos, Music, and Pictures views), add, save decrypted copies, rename, delete, repair, change the password, and make a new recovery key (shown on a screen that blocks screenshots). Vaults are kept in `Documents/gfgLock Vaults`, or a folder you choose in Settings, so uninstalling gfgLock leaves them there and installing it again finds them. Without file access they stay inside the app, where an uninstall deletes them; the Vaults tab says so and moves them out. gfgLock for Windows and Linux opens vault folders as they are. A decrypted copy whose name this phone can't store is saved with the characters it refuses replaced. Files added to a vault are removed from where they were once the vault has them (Android may ask first), and a folder keeps its folders inside the vault; turn off **Remove originals** in Settings to keep the originals too.
- **Previews in a vault**: pictures, videos, and songs in an unlocked vault show their thumbnail or cover, decrypted in memory only and forgotten when the vault locks. A video without a cover shows a clear frame from inside it, past opening logos and black screens.
- **Read-only in other apps**: a file you open in another app can be read but not changed. **Let other apps change files**, in the vault's settings (off by default), lets the app save it too; it can never rename or delete it.
- **Files app**: with **Show in the Files app** on in a vault's settings (off by default), the vault appears as a place in the Files app and every app's file picker while it is unlocked, and those apps can change its files. Reads and writes decrypt and encrypt 64 KiB at a time in memory.
- **Locking**: a vault locks after its idle time (it waits while a file is open in another app, unless the vault's **Close open files when locking** is on; that switch is off by default and also stops a video playing from the vault), when the screen turns off (once files being added are in), from the notification shown while any vault is unlocked (which stops an adding: files already in stay in, and the rest stay where they were), and whenever the system closes the app. The app keeps running while a vault is unlocked, so it locks on time in the background too, and the notification goes with the lock. On Android 13 and newer the notification can be swiped away before that; the vault still locks on time.
- **Updates**: **Check for updates** in Settings > About asks GitHub for a newer version (a release tagged `android-vX.Y.Z`) and opens its page. It is the only connection the app makes, and only when tapped. In a copy from Google Play the button opens the app's page there, as Google Play updates it.
- **Other apps**: Media Downloader can save into a vault without its password, and has gfgLock ask for the password, fingerprint, or face before it shows what is still downloading: see [Adding files to a vault from another app](docs/inbox-api.md).

## How to add files to a locked vault

A vault with **Accept files while locked** on takes new files without its password. Turn it on when you create the vault, or later in the unlocked vault's settings, under **Other apps**. Each file is encrypted for that vault alone, waits inside it, and joins it at the next unlock. The app that adds it can't open the vault or see what is in it.

| Who adds the file | How |
|---|---|
| **Media Downloader** | In its Settings, under **gfgLock vault**, tap **Save into a vault**. gfgLock opens: choose the vault, type its password, and tap **Allow**. Then turn on **Save to gfgLock** for a download, and it goes into the vault |
| **Another app** | Only an app that supports gfgLock can ask, and you allow it the same way, once per vault. Developers: see [Adding files to a vault from another app](docs/inbox-api.md) |
| **You, on the phone** | Unlock the vault first: select files in the Files tab and tap **Vault**, or use **Add files** in the open vault. Android has no way to drop files into a locked one |
| **You, on a PC** | For a vault whose folder is on the PC, use `gfglock vault add`: see [the Windows steps](../readme.md#how-to-add-files-to-a-locked-vault) |

Sharing a file to gfgLock from another app encrypts it as a separate file; it doesn't put it into a vault.

## Screenshots

| | Files | A folder | Vaults | Settings |
|---|---|---|---|---|
| Light | <img src="screenshots/files.webp" width="180" alt="Files"> | <img src="screenshots/folder.webp" width="180" alt="A folder"> | <img src="screenshots/vaults.webp" width="180" alt="Vaults"> | <img src="screenshots/settings.webp" width="180" alt="Settings"> |
| Dark | <img src="screenshots/files_dark.webp" width="180" alt="Files in the dark theme"> | <img src="screenshots/folder_dark.webp" width="180" alt="A folder in the dark theme"> | <img src="screenshots/vaults_dark.webp" width="180" alt="Vaults in the dark theme"> | <img src="screenshots/settings_dark.webp" width="180" alt="Settings in the dark theme"> |

The files, pictures, and vaults shown are made up.

## Modules

| Module | What it holds |
|---|---|
| `:format` | The file and vault formats in pure Kotlin, with no Android dependencies, so its tests run on the PC |
| `:argon2` | Argon2id from the PHC reference C code ([phc-winner-argon2](https://github.com/P-H-C/phc-winner-argon2) 20190702, CC0 or Apache 2.0, in `argon2/src/main/cpp/phc-argon2/`), built with the NDK, 4 threads |
| `:kit` | gfgRoyal Aurora, the look gfgLock shares with Media Downloader for Android (a copy of `gfgRoyal-Media-Downloader/android/kit/`) |
| `:app` | The app: Jetpack Compose on the kit, in gfgLock's blue with its security colours (teal for protected, amber for open) |

## Building

You need JDK 21 (`JAVA_HOME`) and the Android SDK with NDK 27.1.12297006 and CMake 3.22.1. Put the SDK's path in `local.properties` (`sdk.dir=C:/Users/you/AppData/Local/Android/Sdk`) or set `ANDROID_HOME`.

```powershell
.\gradlew.bat :app:assembleDebug
```

A release build is signed with the upload key when `GFGLOCK_ANDROID_KEYSTORE`, `GFGLOCK_ANDROID_KEYSTORE_PASSWORD`, `GFGLOCK_ANDROID_KEY_ALIAS`, and `GFGLOCK_ANDROID_KEY_PASSWORD` are set; without them it is left unsigned. `:app:bundleRelease` makes the bundle for Google Play; [gfgLock on Google Play](docs/google-play.md) has the listing, the answers for its forms, and the closed test, and [gfgLock on F-Droid](docs/f-droid.md) the recipe.

A push of the tag `android-vX.Y.Z` publishes the version on GitHub: `.github/workflows/android-release.yml` checks that the tag names the app's version, runs the tests, builds and signs the APK, and makes the release with `release_notes/release_notes_android_vX.Y.Z.md`. It needs the secrets `ANDROID_KEYSTORE_BASE64`, `ANDROID_KEYSTORE_PASSWORD`, `ANDROID_KEY_ALIAS`, `ANDROID_KEY_PASSWORD`, and `RELEASE_PAT` on GitHub.

## Tests

```powershell
.\gradlew.bat :format:test :app:testDebugUnitTest
```

`:format:test` checks the Kotlin code against vectors the desktop's own Python code made (`format/src/test/resources/vectors/`) and writes files and vaults into `format/build/interop/`. From the folder above, the desktop then opens those:

```powershell
python -m pytest tests/test_android_interop.py
```

When a format changes, change the Python code, the Kotlin code, and the vectors together. `python scripts/make_test_vectors.py` writes the vectors and the case folding table the vault index uses (`format/src/main/resources/.../casefold.txt`); `--check` fails when the committed ones are stale, as CI does.

With a device or emulator connected:

```powershell
.\gradlew.bat :argon2:connectedDebugAndroidTest :app:connectedDebugAndroidTest
```

The first checks the native Argon2id against the vectors and logs how long the desktop's default cost (256 MiB, 3 passes, 4 lanes) takes, under the logcat tag `gfgArgon2`. The second unlocks a vault made by the desktop, runs a batch through the Files-app provider, adds a file from a paired app, and checks auto-lock.

To check that the desktop opens what the phone writes, install both APKs, run the writer test, and pull its output (Gradle's connected test task uninstalls the app, which deletes that output):

```powershell
adb install -r app\build\outputs\apk\debug\app-debug.apk
adb install -r app\build\outputs\apk\androidTest\debug\app-debug-androidTest.apk
adb shell am instrument -w -e class io.github.shahfaisalgfg.gfglock.DeviceFlowTest#writeFilesAndAVaultForTheDesktop io.github.shahfaisalgfg.gfglock.test/androidx.test.runner.AndroidJUnitRunner
adb pull /sdcard/Android/data/io.github.shahfaisalgfg.gfglock/files/interop phone-interop
```

Then, from the folder above:

```powershell
$env:GFGLOCK_INTEROP_DIR = "android\phone-interop"; python -m pytest tests/test_android_interop.py
```
