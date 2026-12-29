# Changelog

What changed in each gfgLock release, newest first. The [release notes](../release_notes/) have the full notes for each version.

[Back to the README](../readme.md)

## v3.2.2 - December 2026
- 🛡️ **Vaults:** virtual encrypted partitions with their own password and a one-time recovery key. Unlocked, a vault's files open in any program, through WinFsp or with temporary copies; it locks after 60 minutes unused (with a notice first that can give it another hour), when Windows locks, sleeps, or signs out, and when gfgLock closes. Previews of photos, videos, and songs are made once and kept encrypted in the vault. `gfglock vault` does all of it from a terminal, without a window: create, unlock, lock, add, change the password or settings, recover, and delete
- 🐧 **gfgLock for Linux:** an AppImage and a `.deb`, with vaults through FUSE 3, the file manager's menu, and the same `gfglock` command. Files and vaults open on Windows, Linux, and Android alike; see [gfgLock on Linux](linux.md)
- ⌨️ The installers add the `gfglock` command to PATH unless you untick it
- 🔏 A [privacy policy](../PRIVACY.md) describes gfgLock's one connection, its update check; the installers show it and let you turn the check off. Every exe and native module carries gfgLock's name and version, and releases are ready to be signed through SignPath ([Code signing policy](../readme.md#code-signing-policy))
- ⌨️ **Command line:** `gfglock encrypt`, `decrypt`, `verify`, `info`, and `settings`, with passwords from an environment variable, a file, or stdin (never the command line), JSON Lines output, and clear exit codes. The installers can add it to PATH, and its [Agent Skill](../readme.md#for-ai-coding-agents) teaches AI coding agents to use it
- 🗂️ **Keep the originals, or save to another folder:** each tab's Options can keep the files that were read, or save the results to a folder you choose. Replacing them stays the default
- ✅ **Check:** the Decrypt tab tests the password and that the files are intact, without writing anything
- 💬 **Plain reasons:** every failure says what happened and what to do ("Wrong password, or the file is damaged", "The file is open in another program. Close it and try again", "The drive is full. Free up 1.2 GB and try again"). A wrong password says so in red, without timings; mixed failures are counted by reason
- 🛑 **Found before the work:** a file open in another program, or a drive without enough free space, is reported before anything changes, and a run stops with one message if a drive fills up
- 📋 **Big batches:** time remaining; the list keeps what is happening on top (files being worked on, then failed, then still to come, then finished, each in the order added), and files glide to their place as their status changes; **Show failed only**, **Select failed**, and **Copy results**; **Open** a decrypted file from its row, by double-click or Enter, or from **Open file** at the bottom; **Open folder** names its folder, or lists each folder a run wrote to
- 🧭 **Tidier tabs:** the options fold into a short list of what each is set to, and what Encrypt or Decrypt will do is said at the bottom, so everything fits at small window sizes. The empty list mentions File Explorer's right-click menu
- ⚙️ **Preferences:** changes are saved as you make them, with **Close**; Appearance and Notifications form a General page, and Read size sits under Advanced beside **Optimize for this PC**. The Updates page says what happens when automatic checks are off
- ♿ **Screen readers and keyboard:** run results and notices are announced, moving through the list reads each file, Preferences' sections are read as tabs, password boxes say which password they are for, a vault's or a file's buttons say which one they act on, the show-password button is out of the Tab order, and the window starts with focus on Add files (or the password)
- 🔄 **Update messages** say in plain words what went wrong ("Couldn't check for updates. Check your internet connection and try again."), with the details in the log
- 📶 **Metered connections:** automatic updates wait on mobile data or another metered connection and download once you're off it, without waiting for the next daily check. **Update on metered connections** in **Preferences > Updates** (off by default) lets them download there; **Update** in the notice always works
- 🪟 **A Windows 11 look:** the tabs move to a navigation pane down the left, with **Preferences** at its foot; Mica behind the window, Windows' own shadow, rounded corners, and Snap Layouts on Maximize; and Windows 11's text sizes, corners, and text boxes
- ✨ **Calmer interface:** buttons, switches, lists, and dialogs ease between states, and stay still when Windows' animation effects are off. Tooltips match the window's light or dark theme and appear only where they add something; the show-password button shows when it is on, and text boxes and switches have stronger outlines in the dark theme
- 📄 **File icons:** each file shows what kind it is (a picture, video, song, document, archive, or program), with a lock on encrypted ones
- ☕ The PC stays awake while files are encrypted or decrypted, and the taskbar button shows how far the run has got
- 🧯 **Vaults survive crashes and power cuts:** a save that is cut off goes back to the file as it was, a full disk keeps the last saved version, the vault's header has a copy, and a damaged list of files is put together again. An edited temporary copy that can't be saved back is kept instead of wiped
- 🧪 **Files left for a locked vault** are checked before they join it: one made to break the vault, or to take another file's place, can't keep it from unlocking
- 🕶️ **Fewer traces:** logs never name a vault or a file in one, a copied recovery key stays out of the clipboard history and leaves the clipboard after 2 minutes, and a player opened from Media Downloader sees only the file it was given, not the whole vault
- 🗂️ **A vault's files** show as a list or a grid, with search, sorting, hidden files, and **Videos**, **Music**, and **Pictures** views with pictures, covers, and lengths made in memory only; select several to save copies or delete them. Videos show their own cover, or else a clear frame from inside them, past opening logos and black screens
- 🔲 **The vaults** show as a list or a grid; a click on a card opens the vault, and **Add** on it takes files and folders
- 🚚 **Remove originals** (**Preferences > Vaults**, on by default): files added to a vault go to the Recycle Bin once they are in it
- 📂 **Open with...** opens a file with an app you choose, from the file list and from a vault
- 🔏 **Read-only in other apps:** a program you open a vault's file in can't change, rename, or delete it. **Let other apps change files**, in **Vault settings**, lets it save the file; deleting stays in gfgLock. A vault shown as a drive isn't affected
- 💽 **Show as a drive**, a switch in each **Vault settings**: off by default. An unlocked vault then opens only in gfgLock, and in Media Downloader with its password; to other programs its folder is empty, except for a file you open in them. On, unlocking it in the window opens its drive in File Explorer
- 🔓 An open vault has a **Lock** button above its files, and a vault unlocked by Media Downloader or a command no longer changes what gfgLock's window shows
- 🔒 **Lock all** in the Vaults tab, when several vaults are open
- ✂️ **Close open files when locking**, a switch in each **Vault settings** (off by default): the vault locks at once instead of waiting for files open in other programs
- 🧹 Less on screen: no page titles, and shorter words
- ℹ️ **About** has a table of every shortcut and links to the privacy policy, the licences, and reporting a problem; a start-up failure says what to do next
- 🏷️ The version is shown in **About** only, no longer in the window's title
- 🐞 Fixed: files opened with gfgLock while its window was already open were now and then lost on a busy PC
- 🐞 Fixed: the portable `.7z` held gfgLock in a `dist\gfgLock` folder away from its portable marker, so the unpacked copy kept its settings and logs in `%APPDATA%\gfgLock` instead of beside itself
- 🐞 Fixed: long lists barely moved when the mouse wheel was turned fast
- 🐞 Fixed: windows for choosing files and folders opened in gfgLock's own program folder; they open in Documents

## v3.2.1 - November 2026
- 🔄 **Updates itself:** a daily check finds new versions, which download in the background and install when you close gfgLock, or at once with **Restart now**. Every update is checked against the publisher's signature and SHA-256 checksums before it runs; metered connections wait. Both steps can be turned off in the new **Preferences > Updates** page, and **Check for updates** in the About dialog now checks in place.

## v3.2.0 - October 2026
- 🔐 **New file format for new files:** Argon2id key derivation (once per run, with a key of its own for every file), an authenticated header, and 1 MB chunks that are each checked. Files cut short, reordered, or edited anywhere refuse to open, files over 64 GB work, and a wrong password is noticed at the first chunk. Files made with 3.2 need 3.2 or later; every older file still opens.
- 🛡️ **Fixed data loss with CFB:** a wrong password could produce a valid-looking name about 1 time in 450, and the `.gfglck` file was then deleted. AES-256 CFB is now decrypt-only, and a `.gfglck` file is removed only when the restored name matches it.
- 🛡️ **Fixed:** hard-linked files stayed readable through their other links (they are skipped now); a file edited during encryption could be deleted along with the newer content; a folder whose name ends with an apostrophe arrived from Explorer without it; dropping a folder during another folder's scan stopped the first scan partway; files sent from Explorer while gfgLock started or was busy could be lost.
- 🛡️ **Safer by default:** encrypting leaves Windows, program, and app folders and files marked *System* alone; notifications and "Show in folder" no longer start PowerShell or Explorer by name; temporary files left by a crash are removed on the next run; file names with invisible direction characters are refused.
- ⏹️ **Stop ends the files in progress** without changing them, and they wait for the next run.
- 📅 Decrypted files get their modification time back, and downloaded files keep their *Mark of the Web*.
- ⚡ **Responsive with huge lists:** a run over 20,000 files spent about 6 minutes of the window's time on bookkeeping; now about 4 seconds. **Optimize for this PC** also measures **Files at a time**, from cold reads.
- 📦 **Smaller:** only the Qt parts the app uses are bundled - installers 58 MB → 35 MB, portable exe 169 MB → 50 MB. The pinned OpenSSL 3.6.5 always ships (some builds picked up another copy), and the context-menu DLL no longer needs the Visual C++ runtime.
- 🎨 **Interface:** one set of Add buttons on first launch and no repeated guidance; Caps Lock hint; mismatch shown once Confirm is typed; tooltips that add something and close on their own; dialogs with visible borders and a default button; stronger contrast; windows fit their own monitor; Preferences previews the theme and fits each setting beside its label; the Encrypt tab remembers its method and Hide file names.
- 🔔 Notifications only when gfgLock is in the background or a job took over 10 s, shown by gfgLock itself.
- 🔧 **Installers:** upgrading from 2.6.9-3.0.0 no longer leaves a second entry whose uninstaller deleted the new install; a running gfgLock is asked to close instead of being ended; no Explorer restart or reboot for the DLL; silent installs can't hang; ARM64 and Windows before 10 1809 are refused; the full licence texts ship in `licenses`.
- 🧪 Native engine API 5; builds use Python 3.12 and Visual Studio 2022, and CI also runs pyright and a native build.

## v3.1.0 - October 2026
- 🛡️ **Fixed data loss:** files with the same name but different extensions (`report.docx`, `report.pdf`) were both encrypted to `report.gfglock`, so one original was lost. Encrypted files now keep the full original name, and no operation ever overwrites an existing file.
- 🛡️ **Fixed unsafe decryption names:** the file name stored inside an encrypted file is now validated. A tampered file can no longer write outside its folder, to a device name such as `NUL`, or into a hidden NTFS stream.
- 🛡️ **Safer writes:** output goes to a temporary file, is size-checked and flushed to disk, and only then replaces the name and removes the source. Failed or wrong-password operations leave the original untouched, and authenticated modes (GCM, ChaCha20-Poly1305) never expose plaintext before the authentication tag is verified.
- 🛡️ **Nothing is left in both forms:** a read-only file, or one open in another program, now fails with the reason before anything is written, or has its new copy removed again, instead of ending up both encrypted and unencrypted. Interrupted jobs no longer leave temporary files behind.
- 🛡️ **Links are skipped:** encrypting a symbolic link used to remove the link and leave the file it points to readable. Folder scans also no longer follow junctions, which could loop forever.
- 🛡️ **Closing during a job asks first,** then lets the files in progress finish before gfgLock closes.
- 🐛 **Fixed:** files with non-ASCII names (`résumé.txt`) failed to encrypt on the native path, and names like `café.txt` were restored garbled.
- 🐛 **Fixed:** encrypting a file named like `A.GFGLOCK` could delete it; dropping a folder added the folder itself instead of its files.
- 🐛 **Fixed:** turning **Keep the PC responsive** on or off reset **Files at a time** to 1.
- ⚡ **Faster encryption:** reading, encrypting, and writing a file now overlap instead of taking turns, so a large file encrypts and decrypts about 1.5 times faster, at about the speed of the disk (a 1 GB file on a SATA SSD: about 3.8 s instead of 5.5 s).
- ⚡ **Read size:** now defaults to 4 MB (which measured fastest on a typical desktop), applies to decrypting as well (it used to be ignored there), and **Optimize for this PC** in **Preferences → Speed** times every size on your PC, then selects and saves the fastest. A read size picked in an earlier version is kept (128 MB becomes 64 MB, the new maximum); the old defaults become the new default.
- ⚡ **Large folders:** folders are scanned in the background (also from the Explorer context menu) with a live count and a Stop button; removing thousands of files from the list is instant.
- 🎨 **Redesigned interface:** one window with **Encrypt** and **Decrypt** tabs replaces the launcher and its pop-up dialogs, in the same design as CC-Gen-Ultimate. Each tab keeps its own file list, and every file shows its progress and result (*Done* with the name it was saved as, *Skipped*, or *Failed* with the reason). Failed files stay in the list to retry, finished ones can be removed, and the right-click menu offers **Show in folder** and copying names or paths. The number of files at a time moved to **Preferences → Speed**, so the tabs only ask for what each job needs.
- 🎨 **New icon:** a bold white padlock on a blue-to-indigo tile, without the old built-in text that couldn't be read at taskbar size. It shares its shape with CC-Gen-Ultimate's new icon, and the splash screen's progress bar uses the same colours. `scripts/make_icons.py` draws every size and the `.ico`.
- 🎨 Dialogs dim the window with a dark layer in both themes; in the dark theme they used to fade it to a pale grey that looked like a frozen app.
- 🧭 **Easier to use:** each tab says what is missing before it can start, shows password strength (in words as well as a bar) and mismatches, and explains what will happen to the files. Notices explain files that were left out. Every control can be reached with Tab and shows a focus outline. Shortcuts: **Ctrl+1** / **Ctrl+2** tabs, **Ctrl+O** add files, **Ctrl+Shift+O** add folder, **Ctrl+Enter** or **F5** start, **Esc** stop, **Ctrl+,** preferences, **F1** about.
- 🧭 Files can be added while a job runs; they wait for the next run, and a notice says so. Rows can't be removed mid-run, and a stopped or partly failed run keeps the password so the rest can run without typing it again.
- 🖱️ **One window:** dropping files anywhere sends encrypted files to Decrypt and the rest to Encrypt, and files sent from the Explorer context menu while gfgLock is open join that window instead of opening another.
- 🧩 **Context menu:** "Decrypt with gfgLock" only appears when the selection contains encrypted files or folders, and launch failures are reported instead of being ignored.
- 🏷️ AES-256 CFB is now labelled *legacy*: measured on current PCs it is the slowest of the three methods, and it can't detect a damaged or altered file.
- 🧪 **Release checks:** every build runs the frozen app with `--self-test` (native engine, all algorithms on both the native and Python paths, every QML screen, and every image the app shows), so a missing module or DLL fails the build instead of reaching users. The test suite and the QML linter also run on every push and pull request, and builds use pinned Python packages and a pinned vcpkg commit (OpenSSL 3.6.5), so a release can be rebuilt as it shipped.
- 🔧 The Python fallback uses AES-CFB from its new location in `cryptography`, so future `cryptography` releases keep opening `.gfglck` files.
- 🔧 **Installers:** the system-wide uninstaller no longer deletes every user's `%APPDATA%\gfgLock` folder (which held other users' per-user installs and settings), and uninstalling never deletes other files in the install folder. Explorer refreshes file icons after install, and `THIRD_PARTY_NOTICES.md` and the offline readme are installed under `docs`.
- 🔧 A damaged or hand-edited settings file can no longer stop Start from working; values of the wrong type fall back to their defaults.
- 📦 **The portable exe is portable:** it keeps its settings and logs in a `gfgLock data` folder beside itself instead of in `%APPDATA%`, and takes over the settings of an earlier version on its first start. On a drive it can't write to, it falls back to `%APPDATA%\gfgLock`.
- 🔧 gfgLock is released under the MIT License; the `LICENSE` file, which the readme linked to, is now included.
- 🔧 The native engine (`gfglock_native`) now exposes API version 4; an outdated module is ignored in favour of the Python fallback. Files from earlier versions decrypt unchanged.

## v3.0.1 - July 2026
- 🖼️ **Startup splash screen:** live dependency-loading progress shown while the app boots
- 🐛 **Fixed:** unified system/user installer AppIds - resolves duplicate Add/Remove Programs entries
- 🐛 **Fixed:** user (non-admin) installer no longer schedules a reboot-time file replacement for the shell extension DLL, which required admin rights it doesn't have

## v3.0.0 - June 2026
- 🚀 **Native engine:** C++ extension backed by OpenSSL - hardware-accelerated AES-256 GCM/CFB and ChaCha20-Poly1305 with seamless Python fallback
- 🧪 **Test suite:** Full `pytest` coverage - native path, Python fallback, and cross-path round-trip compatibility
- 🔧 **Build:** `scripts/build_native.ps1` automates MSVC + vcpkg + CMake compilation in one command
- 📁 Build scripts reorganised under `scripts/`

## v2.7.5 - May 2026
- 🎨 **UI rewrite:** PyQt6 widgets replaced with PySide6 + QML, Material-style interface
- ⏱️ Remaining time estimation during operations
- 🔑 Auto-focus password field; Enter key starts operation
- 🪵 Fixed log routing - critical and full log levels now correctly separated
- 🏗️ Added `scripts/build.ps1` one-command installer build

## v2.7.0 - December 2025
- ⚡ Optimised cipher performance; AES-NI hardware detection
- 🔁 Stream mode (chunk size *Off*) for small files

## v2.6.9 - December 2025
- ✨ Multi-algorithm support (AES-256 GCM/CFB, ChaCha20-Poly1305)
- ✨ Comprehensive logging, dynamic theme support, smart file filtering

[Full release notes →](../release_notes/)
