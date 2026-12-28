<div align="center">

![gfgLock Logo](gfglock/assets/icons/Square150x150Logo.scale-100.png)

# gfgLock

**Free, open-source file encryption for Windows, Linux, and Android - private, works offline, and built to last.**

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11%20%7C%20Linux-0078D4.svg)](https://github.com/ShahFaisalGfG/gfgLock/releases)
[![Latest Release](https://img.shields.io/github/v/release/ShahFaisalGfG/gfgLock?color=brightgreen&label=Latest%20Release)](https://github.com/ShahFaisalGfG/gfgLock/releases/latest)
[![winget](https://img.shields.io/badge/winget-gfgRoyal.gfgLock-0078D4.svg?logo=windows&logoColor=white)](https://winstall.app/apps/gfgRoyal.gfgLock)

</div>

---

gfgLock is a **free, open-source** desktop app that encrypts and decrypts files using battle-tested cryptography - AES-256 GCM or ChaCha20-Poly1305 with Argon2id key derivation - all powered by a native C++ engine backed by OpenSSL. Drop files onto the window, enter a password, done. No account, no cloud, no subscription, no telemetry. Ever.

> *Your files. Your machine. Your rules.*

![gfgLock, ready to encrypt six files](./screenshots/encrypt_ready.png)

---

## Table of Contents

- [gfgLock](#gfglock)
  - [Table of Contents](#table-of-contents)
  - [Who Is This For?](#who-is-this-for)
  - [Why gfgLock?](#why-gfglock)
  - [Features](#features)
  - [Download \& Install](#download--install)
    - [Option 1 - Windows Package Manager (Recommended)](#option-1---windows-package-manager-recommended)
    - [Option 2 - Installers](#option-2---installers)
    - [Linux](#linux)
    - [Updating](#updating)
  - [Quick Start](#quick-start)
  - [Vaults](#vaults)
    - [Showing a vault as a drive](#showing-a-vault-as-a-drive)
    - [How to add files to a locked vault](#how-to-add-files-to-a-locked-vault)
    - [How a vault is protected](#how-a-vault-is-protected)
  - [Command Line](#command-line)
    - [For AI Coding Agents](#for-ai-coding-agents)
  - [Screenshots](#screenshots)
  - [Encryption Algorithms](#encryption-algorithms)
    - [Quick Decision Guide](#quick-decision-guide)
  - [Settings \& Preferences](#settings--preferences)
  - [Troubleshooting](#troubleshooting)
  - [Security \& Privacy](#security--privacy)
  - [Code Signing Policy](#code-signing-policy)
  - [Roadmap](#roadmap)
  - [What's New](#whats-new)
  - [For Developers](#for-developers)
  - [License \& Credits](#license--credits)
  - [Support the Project](#support-the-project)

---

## Who Is This For?

gfgLock is for anyone who takes file privacy seriously without wanting to become a cryptography expert first:

- **Developers** storing sensitive config files, credentials, or client data locally
- **Freelancers & contractors** delivering confidential documents to clients
- **Students & researchers** protecting academic work, drafts, or datasets
- **Privacy-conscious users** who simply don't trust cloud sync with everything
- **IT professionals** needing a portable, no-admin-required encryption tool for remote work
- **Sensitive media owners** - private photos, videos, or personal archives you'd rather keep completely off the cloud

If you've ever thought *"I wish I could just lock this file"* - this is for you.

---

## Why gfgLock?

Most encryption tools make you choose between complexity and trust. Either the UI is a maze, the algorithm is outdated, or the app needs a cloud account to function. gfgLock was built to close that gap.

- 🔒 **Private by design** - works fully offline: no accounts, no cloud sync, no telemetry. The only connection is an update check you can turn off
- 🔄 **Updates itself** - checks once a day and installs a new version when you close it, only after its publisher signature checks out; on mobile data or another metered connection it waits unless you allow it
- ⚡ **Hardware-accelerated** - native C++ extension backed by OpenSSL; seamless Python fallback on any machine
- 🎨 **Modern, clean UI** - PySide6 + QML with System, Light, and Dark themes; controls stay still when Windows' animation effects are off
- 🧩 **Two authenticated ciphers** - AES-256 GCM and ChaCha20-Poly1305 detect damaged or altered files; files made with the older AES-256 CFB still open
- 📦 **Three install modes** - system-wide, per-user (no admin), and a portable exe that keeps its settings beside itself (USB-friendly)
- 🖱️ **Context-menu integration** - right-click any file in Windows Explorer to encrypt or decrypt

---

## Features

- **Vaults** - virtual encrypted partitions: a vault keeps everything in it encrypted, opens with its own password, can show as a drive in File Explorer, locks again on its own, and comes with a recovery key for a forgotten password ([Vaults](#vaults))
- **Two methods** - AES-256 GCM (`.gfglock`) and ChaCha20-Poly1305 (`.gfgcha`); older AES-256 CFB files (`.gfglck`) still decrypt
- **Strong keys** - Argon2id turns your password into a key once per run, and every file gets its own key from it
- **Native C++ engine** - OpenSSL-backed AES-NI hardware acceleration with transparent Python fallback
- **Batch processing** - encrypt or decrypt entire folders in one operation using multi-threading
- **A result for every file** - each file shows its own progress, then *Done* with the name it was saved as, *Skipped*, or *Failed* with the reason in plain words and what to do (a wrong password, a file open in another program, a full drive). Failed files stay in the list, so you can fix the problem and run them again
- **Guided form** - the Encrypt and Decrypt tabs say what is still missing before you can start, show password strength and mismatches, and say what will happen to the files before anything changes
- **Replace, keep, or save elsewhere** - by default each file is replaced by its encrypted (or decrypted) copy; each tab's **Options** can keep the originals or save the results to a folder you choose
- **Check without changing anything** - **Check** on the Decrypt tab tests the password and that the files are intact, writing nothing
- **Found before the work starts** - a file open in another program, a read-only file, or a drive without enough free space is reported before any file is changed, and a run stops with one message if a drive fills up
- **Big batches** - time remaining during long runs; the list shows what is happening first (the files being worked on, then the failed ones, then those still to come, then the finished ones, each in the order you added them), and **Show failed only**, **Select failed**, and **Copy results**
- **Command line** - the `gfglock` command encrypts, decrypts, and checks from any terminal or script, with JSON output for automation and an [Agent Skill](#for-ai-coding-agents) for AI coding agents
- **Fast on big files** - each file is read, encrypted, and written at the same time, so one large file encrypts about as fast as the disk can copy it
- **File Explorer context menu** - right-click any file → *Encrypt with gfgLock* / *Decrypt with gfgLock* (on Windows 11 under **Show more options**); while gfgLock is open, more files you send this way join the same window
- **Drag & drop** - drop files or folders anywhere on the window; encrypted files go to the Decrypt tab, other files to the Encrypt tab, and folders to the tab in view
- **Keeps what matters** - decrypted files get their original name and modification time back, and downloaded files stay marked as downloaded
- **Keyboard friendly** - every control can be reached with Tab and shows a focus outline, and the main actions have shortcuts
- **Detailed logging** - full activity or critical-only log levels saved to `%APPDATA%\gfgLock\logs\` (the portable exe: `gfgLock data\logs\` beside it)
- **Live theme switching** - System / Light / Dark, applied as you pick it
- **Zero dependencies at runtime** - fully self-contained executable

---

## Download & Install

### Option 1 - Windows Package Manager (Recommended)

```powershell
winget install gfgRoyal.gfgLock
```

### Option 2 - Installers

| Package | Admin Required | Best For |
| --- | :---: | --- |
| [`gfgLock_3.2.2_system_installer.exe`](https://github.com/ShahFaisalGfG/gfgLock/releases/latest) | ✅ | Shared / corporate machines |
| [`gfgLock_3.2.2_user_installer.exe`](https://github.com/ShahFaisalGfG/gfgLock/releases/latest) | ❌ | Personal machines - recommended |
| [`gfgLock_3.2.2_portable.exe`](https://github.com/ShahFaisalGfG/gfgLock/releases/latest) | ❌ | USB drives and PCs where you can't install; settings and logs stay in a `gfgLock data` folder beside the exe |

The [Releases](https://github.com/ShahFaisalGfG/gfgLock/releases) page also has `gfgLock_3.2.2_portable.7z`: the same portable app unpacked into a folder, which starts faster than the single exe. gfgLock needs Windows 10 version 1809 or later on a 64-bit Intel or AMD PC.

The Windows files are signed as the [Code signing policy](#code-signing-policy) describes, and the installers show the [privacy policy](PRIVACY.md) before they install.

### Linux

| Package | Best For |
| --- | --- |
| [`gfglock_3.2.2_amd64.deb`](https://github.com/ShahFaisalGfG/gfgLock/releases/latest) | Ubuntu 22.04 or later, Debian 12, Linux Mint, and others that use `apt` |
| [`gfgLock_3.2.2_x86_64.AppImage`](https://github.com/ShahFaisalGfG/gfgLock/releases/latest) | Every other distribution from 2022 or later; nothing to install |

[gfgLock on Linux](docs/linux.md) covers installing, updating, vaults, and the file manager's menu. This page describes gfgLock on Windows; on Linux it looks and works the same, except as described there.

### Updating

From 3.2.1 on, gfgLock updates itself. Once a day it asks GitHub whether a newer version is out; a copy installed with either installer, or the portable exe, downloads it in the background and installs it when you close gfgLock (an all-users install asks for administrator approval first). Before anything runs, the update's publisher signature and the SHA-256 checksum of every file are checked. **Restart now** in the notice installs at once. The portable `.7z` folder can't replace itself, so it shows a link to the new release instead. Both steps can be turned off in **Preferences > Updates**.

On mobile data or another metered connection, a new version waits to download until you're off it, then downloads without waiting for the next daily check. **Update** in the notice still downloads it there, and **Update on metered connections** in **Preferences > Updates** (off by default) lets automatic updates download there too.

gfgLock 3.2.0 and older can't update themselves: install 3.2.1 once over them (`winget upgrade gfgRoyal.gfgLock` or an installer above). Your settings are kept.

---

## Quick Start

**To lock files**

1. On the **Encrypt** tab, add files or folders: drag them onto the window, use **Add files** / **Add folder**, or right-click them in File Explorer and choose *Encrypt with gfgLock*
2. **Type a password twice** - 12+ characters strongly recommended; the strength meter helps
3. **Optional:** press **Change** on the **Options** card to hide file names, pick another encryption method (AES-256 GCM is the default; see [Encryption Algorithms](#encryption-algorithms) if unsure), keep the originals, or save the encrypted files to another folder. The closed card shows the choices in one line, and the tab remembers them for next time
4. Check the line at the bottom: it says what Encrypt will do to the files. Press **Encrypt** - each file shows its progress, then *Done* and the name it was saved as

**To open them again**

1. On the **Decrypt** tab, add the encrypted files (or right-click them and choose *Decrypt with gfgLock*)
2. Enter the password and press **Decrypt** - each file gets its original name back. With a wrong password the files are marked *Failed* and nothing changes; type the password again and press **Decrypt**. **Check** tests the password and the files without changing anything
3. Double-click a decrypted file, or press **Open file** at the bottom, to open it

| Shortcut | Action |
|---|---|
| **Ctrl+1** / **Ctrl+2** | Encrypt tab / Decrypt tab |
| **Ctrl+O** / **Ctrl+Shift+O** | Add files / add a folder |
| **Enter** in the last password box, **Ctrl+Enter**, or **F5** | Start |
| **Esc** | Stop a running job (the files in progress stop and stay unchanged) or a folder scan |
| **Ctrl+,** / **F1** | Preferences / About |
| **Ctrl+A**, **Space**, **Ctrl+C**, **Delete** in the list | Select all, select a file, copy the file names, remove from the list |
| **Enter** on a finished file | Open it (Decrypt tab) or show it in its folder (Encrypt tab) |
| **Shift+F10** or the **Menu** key in the list | Open, show in folder, copy paths or results, and the other file actions |
| **Enter**, **Backspace**, **F2**, **Delete** in a vault | Open, go up one folder, rename, delete |
| **Ctrl+Space**, **Ctrl+A**, **Esc**, **Ctrl+F** in a vault | Select one, select all, clear the selection, search |
| **Esc** in Preferences | Close (changes are saved as you make them) |

The About dialog (**F1**) lists every shortcut.

Encrypted files are saved in the same folder as the original (or the folder chosen in **Options**) under its full name plus the algorithm's extension (`report.docx` → `report.docx.gfglock`), and the original is removed only after the encrypted copy is completely written to disk, and only if the original wasn't changed meanwhile. With **Keep the originals** on, the original stays. To decrypt, drop an encrypted file onto gfgLock - the method is read from the file itself, no configuration needed. Neither step ever overwrites an existing file: if the name is taken, the new file gets a suffix such as `report (2).docx`. Dropping a folder adds every file inside it, including subfolders; even folders with tens of thousands of files load in about a second. Encrypting leaves Windows, program and app folders (including AppData) and files marked *System* alone, and says how many it left out.

---

## Vaults

A vault is a virtual encrypted partition. Unlock it with its password and its files open in your other programs, which can read them but not change them unless you let them (**Let other apps change files** in its **Vault settings**). It can also [show as a drive](#showing-a-vault-as-a-drive) in File Explorer. Lock it, and it is a folder of encrypted files again that doesn't show the vault's name, the files' names, or their exact sizes.

1. Open the **Vaults** tab (**Ctrl+3**) and click **Create vault**.
2. Give it a name, keep or change the folder for its encrypted files (`.gfglock\Vaults\Vault 1` in your user folder, beside Documents, so OneDrive doesn't sync it; the folder isn't named after the vault, so it doesn't give the name away), and choose its password.
3. Save the recovery key: **Save recovery key** writes it to a text file in Documents and shows it in File Explorer; **Copy** and **Print** are there too. Keep a copy off this PC, on paper, a USB drive, or in a password manager. **Finish** waits until you tick that you saved it.
4. The vault is open and shows its files. On its card, **Add** puts files or folders in, **Lock** locks it, and **Open V:** shows its drive when it has one.

The vaults themselves show as a list or a grid; the switch is above them.

**A vault's files** show as a list or a grid, with search, sorting, and a switch for hidden files. **Videos**, **Music**, and **Pictures** gather one kind from every folder below, with pictures, covers, and lengths, which are made in memory and never written to the disk. A video shows its own cover, or else a clear frame from inside it, past opening logos and black screens. Ctrl+click and Shift+click select several, to save decrypted copies of them or delete them together.

**Adding files** moves them: once they are in the vault, the originals go to the Recycle Bin. A file that changed while it was read stays, and so does a folder with links or another vault in it. Shortcuts and other links are left out. If the vault locks in the middle, files already in it stay there and the rest stay where they were. Turn off **Remove originals** in **Preferences > Vaults** to keep them where they are. Originals in the Recycle Bin can still be read until you empty it.

**Auto-lock.** An open vault locks after 60 minutes without use. Use means writing, creating, renaming, or deleting files, or reading more than 1 MB from a file, so a film playing from it keeps it open, while File Explorer browsing its folders doesn't. Two minutes before, a notice above your other windows shows the time left and offers **Extend by 1 hour** (one more of the vault's own periods, this time only) and **Lock now**; the vault's **More actions** (**⋯**) has the same item. Every vault also locks when Windows locks, sleeps, or signs out, and when gfgLock closes. A file still open in another program makes the lock wait until it is closed; **Force lock** in the vault's **More actions** doesn't wait. To have a vault never wait, turn on **Close open files when locking** in its **Vault settings**: it is off by default, applies to vaults opened as a drive, and loses unsaved changes.

**Forgot the password?** Choose **Recover access** in the vault's **More actions**, type the key (case and hyphens don't matter, and a mistyped group is caught), and choose a new password. A fresh recovery key replaces the one you used. Without the password and the recovery key, nobody can open the vault, gfgLock included.

**Sealed, or for Media Downloader.** A vault you create in gfgLock is **Sealed**, as its card says: nothing can be put into it without its password or recovery key. A vault created in Media Downloader's **Vaults** tab **Accepts files while locked**, so your downloads go into it even while it is locked and join it at the next unlock. Downloads go only into vaults of that kind. To change a vault's kind, unlock it and turn **Accept files while locked** on or off in its **Vault settings**; only gfgLock can seal a vault again. Other apps and you can add files to such a vault too: see [How to add files to a locked vault](#how-to-add-files-to-a-locked-vault).

**Moving a vault.** A vault is an ordinary folder: copy or back it up like one, and **Add existing vault** brings it into gfgLock on another PC. Until its first unlock there, it goes by its folder's name.

**Deleting a vault.** **Delete vault** in a vault's **More actions** locks it, moves its encrypted folder to the Recycle Bin, and takes it off the list; emptying the Recycle Bin deletes it for good. **Remove from list** only takes it off the list and leaves its folder as it is.

### Showing a vault as a drive

Unlocking a vault shows its files in the **Vaults** tab, and they open in your other programs from there. To see it in File Explorer too, as a drive (V:, or the next free letter), turn on **Show as a drive** in its **Vault settings**, under **More actions** (**⋯**). It is off by default, each vault has its own, and it applies at the vault's next unlock. Unlocking the vault in the window then opens its drive in File Explorer as well.

| | Needs | How files open |
|---|---|---|
| **Drive off** (default) | WinFsp | From the vault's card in gfgLock, or in Media Downloader's **Vaults** tab, which asks for the vault's password. Other programs can't look through the vault; they can read a file you open in them, until the vault locks, and change it only with **Let other apps change files** on |
| **Drive on** | WinFsp | The same, and from the drive in File Explorer and every program, which can change and delete files as on any drive |
| **Without WinFsp** | Nothing | A file you open is decrypted into a private folder in `%LOCALAPPDATA%\gfgLock\Open`, saved changes go back into the vault when **Let other apps change files** is on, and the copies are wiped when the vault locks. While a copy is open, its decrypted bytes are on the disk |

WinFsp is a free driver installed once per PC with one Windows prompt; **Install WinFsp** in the tab or in **Preferences > Vaults** downloads it from its official release and checks it first. With it, content is decrypted and encrypted in 64 KB pieces as it moves, and nothing decrypted is written to the disk. Any program you run can read a vault that shows as a drive; with the drive off, its folder is empty to other programs.

### How to add files to a locked vault

A vault whose card says **Accepts files while locked** takes new files without its password. Each file is encrypted for that vault alone and waits inside it, and at the next unlock it appears in the vault's **Downloads** folder. Adding a file never opens the vault or shows what is in it.

**First, allow it.** A vault made in gfgLock starts as **Sealed**, which refuses files while locked. Unlock it once and turn on **Accept files while locked** in its **Vault settings**, under **More actions** (**⋯**).

| Who adds the file | How |
|---|---|
| **Media Downloader** | Turn on **Save new downloads here** in the vault's settings in its **Vaults** tab. Every finished download then goes into the vault |
| **You, from a terminal** | Run `gfglock vault add` with the vault's name and the files, as below |
| **You, from File Explorer** | Make a **Send to** entry once (steps below), then right-click files and choose it |
| **Another app or a script** | Have it run the same `gfglock vault add` command, for example a download manager that can run a program when a download finishes. It needs no password, and `--json` gives a result a program can read |

```powershell
gfglock vault add "My vault" "D:\Scans\passport.pdf"
gfglock vault add "My vault" "D:\Videos\film.mp4" --into Videos --move
```

`--into` picks another folder in the vault, and `--move` deletes the original once it is safely in the vault; without it the original stays where it is, unencrypted. `gfglock vault list` shows your vaults and which of them take files while locked. If the terminal doesn't find `gfglock`, see [Command Line](#command-line).

**To make the Send to entry:**

1. Press **Win+R**, type `shell:sendto`, and press **Enter**.
2. Right-click in the folder that opens and choose **New > Shortcut**.
3. As the location, type the path of `gfglock.exe` in quotes, then `vault add` and your vault's name in quotes. For an installation for all users: `"C:\Program Files\gfgLock\bin\gfglock.exe" vault add "My vault"`. For an installation for your account only, the path is `"%APPDATA%\gfgLock\bin\gfglock.exe"`.
4. Name it, for example *My vault (locked)*. It is now under **Send to** when you right-click files (on Windows 11, under **Show more options**).

It takes files, not folders, and leaves the originals in place; add `--move` after `vault add` to delete them once they are in the vault.

**What doesn't work:** files dropped on the gfgLock window go to its **Encrypt** tab, not into a vault, and files copied into the vault's own folder are never added and stay unencrypted.

On Android, apps are allowed one by one: see [gfgLock for Android](https://github.com/ShahFaisalGfG/gfgLock/blob/main/android/README.md#how-to-add-files-to-a-locked-vault).

### How a vault is protected

- Everything in a vault is encrypted with AES-256-GCM under its own random keys. Your password (through Argon2id) and the recovery key each unlock them, so changing the password touches no file.
- A changed, moved, or cut-off piece of a file is caught when it is read, and so is a file put back from an older copy of itself. gfgLock warns when a whole vault is older than the copy it last opened.
- A locked vault shows how many files it holds, but not their names, the folders, or their exact sizes.
- While a vault shows as a drive, any program you run can read it, as with BitLocker or VeraCrypt; auto-lock keeps that window short. With the drive off, only gfgLock and the apps you gave the password see its files.
- Your password is the part an attacker can guess: use four or more random words, or 14 or more random characters.

[Vault format](docs/vault-format.md) describes how vaults are stored and encrypted, and what they don't protect against.

---

## Command Line

`gfglock` does what the window does from any terminal, script, or AI coding agent: the same engine, the same safety rules, and the same preferences. The installers can add it to PATH (the unchecked task *Add the gfglock command to PATH*); otherwise it is `bin\gfglock.exe` in gfgLock's install folder or in the folder unpacked from the portable `.7z`. From source: `python -m gfglock.cli`.

```powershell
gfglock encrypt "D:\Taxes" --dry-run
gfglock encrypt "D:\Taxes" --password-env GFGLOCK_PASSWORD
gfglock encrypt report.docx --password-file "C:\Users\me\key.txt" --keep-originals
gfglock verify "D:\Taxes" --password-env GFGLOCK_PASSWORD
gfglock decrypt "D:\Taxes" --password-env GFGLOCK_PASSWORD --output-dir "D:\Opened"
gfglock info "D:\Taxes\2025.pdf.gfglock"
gfglock settings set encryption.cpu_threads 4
```

**Passwords never go on the command line**, where other programs and logs could see them: use `--password-env NAME`, `--password-file FILE`, or `--password-stdin`. [Command line](docs/command-line.md) covers passwords, the safety rules, JSON output, and exit codes, and the [command reference](skills/gfglock/references/commands.md) lists every command and option.

### For AI Coding Agents

The [gfglock Agent Skill](skills/gfglock/SKILL.md) teaches coding agents (Claude Code, Codex, Cursor, Copilot, Gemini CLI, and others) to use `gfglock` safely: where to find it, how to pass the password, how to read `--json`, and to ask before replacing files.

```powershell
gfglock skill install
gfglock skill install --agent cursor
gfglock skill show
```

`gfglock skill install` copies it into `~/.agents/skills` and `~/.claude/skills`; `--agent NAME` or `--dir FOLDER` choose other folders, and `gfglock skill show` prints it for agents that can't load skills. It can also be added straight from GitHub with `npx skills add ShahFaisalGfG/gfgLock`.

---

## Screenshots

<details>
<summary>📸 Click to expand screenshots</summary>
<br />

| First launch | Ready to encrypt |
|---|---|
| ![Empty Encrypt tab](./screenshots/encrypt_empty.png) | ![Files added and password typed twice](./screenshots/encrypt_ready.png) |

| Encrypted | Wrong password |
|---|---|
| ![Every file done with its new name](./screenshots/encrypt_done.png) | ![Each file says why it failed](./screenshots/decrypt_wrong_password.png) |

| Decrypted | Preferences |
|---|---|
| ![Original names restored](./screenshots/decrypt_done.png) | ![Preferences](./screenshots/preferences.png) |

| Dark theme | Dark theme |
|---|---|
| ![Encrypt tab in the dark theme](./screenshots/encrypt_ready_dark.png) | ![Decrypt tab in the dark theme](./screenshots/decrypt_wrong_password_dark.png) |

</details>

---

## Encryption Algorithms

| Algorithm | Extension | Recommended For |
|---|---|---|
| **AES-256 GCM** | `.gfglock` | ✅ General purpose - the safe default |
| **ChaCha20-Poly1305** | `.gfgcha` | CPUs without AES-NI; timing-attack resistance |
| **AES-256 CFB** | `.gfglck` | Decrypt only: files made by gfgLock 3.1 and older |

### Quick Decision Guide

```
Need strong, authenticated encryption?
  → AES-256 GCM  (authenticated, hardware-accelerated, fastest on most PCs, recommended)

Older hardware or need constant-time, timing-attack-resistant encryption?
  → ChaCha20-Poly1305  (AEAD, constant-time, no AES-NI required)
```

> ⚠️ **Version notice:** Files encrypted with v3.2.0 or later use a new file format that v3.1.0 and older can't open; v3.2.0 opens every older file. Files encrypted with v2.7.0 or earlier are not compatible with v2.7.5 or later due to a file-structure change.
>
> ⚠️ **AES-256 CFB** can't tell a wrong password from a right one, so decrypting a `.gfglck` file keeps the encrypted file unless the restored name matches it. Delete it yourself once the decrypted file opens.

[Security](docs/security.md#encryption-algorithms) describes each method in more depth.

---

## Settings & Preferences

Open **Preferences** with **Settings** at the bottom of the navigation pane (**Ctrl+,**). Each change is saved as you make it, and **Close** or **Esc** closes the window. **Reset to defaults** asks first, then saves the defaults at once. The `gfglock settings` command reads and changes the same preferences.

Each tab keeps its own choices on its **Options** card and remembers them: the encryption method and **Hide file names** (Encrypt), **Keep the originals** (or keep the encrypted files, on Decrypt), and **Save to** (next to each file, or a folder you choose).

| Page | What it sets |
|---|---|
| **General** | The app theme (System, Light, or Dark) and a notification when a job finishes |
| **Speed** | How many files are worked on at once, and whether one processor thread stays free for Windows |
| **Vaults** | The drive letter for vaults shown as a drive, WinFsp, whether added files' originals are removed, auto-lock, and locking with Windows |
| **Logs** | Whether to keep logs and what goes in them; open or clear the logs folder |
| **Updates** | Automatic checks and installs, and updating on metered connections |
| **Advanced** | Read size, and **Optimize for this PC**, which measures the fastest settings for this PC |

[Settings](docs/settings.md) describes every setting with its settings key and default.

---

## Troubleshooting

| Issue | Solution |
|---|---|
| *"Could not parse stylesheet"* warning | Harmless Qt startup message - no data loss, safe to ignore |
| A file is marked *Failed* | Its row says why and what to do. "Wrong password, or the file is damaged" means the password is wrong or the file was damaged; type the password again and press **Decrypt**. "Made by a newer gfgLock" means the file needs a newer gfgLock (update it from About). "Open in another program" means a program such as Word still has the file open; close it and try again. Nothing is changed when a file fails. In a long list, **Show failed only** in the list menu (**⋯**) shows just those files |
| A `.gfglck` file was kept after decrypting | The old AES-256 CFB method can't confirm the password, so the encrypted file stays unless the restored name matches it. Check that the decrypted file opens, then delete the `.gfglck` file |
| A file I added isn't in the list | The Encrypt tab leaves out files that are already encrypted, files in Windows, program, or app folders (including AppData), and files marked *System*; the Decrypt tab leaves out files that aren't encrypted. A notice says how many. Use the other tab, or move the file somewhere else first |
| A file is still waiting after Stop | Stop ends the files in progress without changing them; press **Encrypt** or **Decrypt** again to process them |
| Slow performance | For many small files, raise **Files at a time** in **Preferences → Speed**, or let **Optimize for this PC** pick it. A single large file goes about as fast as the disk allows; close background apps that use the same disk |
| Context menu not appearing | On Windows 11 the entries are under **Show more options** (or press Shift+F10). Otherwise re-run the installer; use *Run as administrator* for the system installer |
| Logs not created | Turn on **Keep logs** in **Preferences → Logs**; check write permissions on `%APPDATA%\gfgLock\logs\` (portable exe: `gfgLock data\logs\` beside it) |
| A vault opened with temporary copies | WinFsp isn't installed: click **Install WinFsp** in the Vaults tab or **Preferences > Vaults** and approve the Windows prompt, then unlock the vault again |
| "V: locks when you close the files open from it" | A program still has a file from the vault open. Close it (or save and close the document), and the vault locks; **Force lock** in **More actions** doesn't wait, and unsaved changes in that program are lost |
| I forgot a vault's password | **Recover access** in the vault's **More actions**. Without the recovery key the vault can't be opened, by design |
| Media Downloader doesn't offer my vault for downloads | The vault is **Sealed**. Unlock it and turn on **Accept files while locked** in its **Vault settings**, or create a vault in Media Downloader's **Vaults** tab |
| "A file was replaced by an older copy of itself" | Something outside gfgLock put back an earlier copy of that file, from a backup or on purpose. The file isn't opened; restore the vault from a backup you trust |
| `gfglock` isn't found in a terminal | Install again with *Add the gfglock command to PATH* ticked and open a new terminal, or run `bin\gfglock.exe` from gfgLock's folder |

Still stuck? [Open an issue](https://github.com/ShahFaisalGfG/gfgLock/issues) with your log file and gfgLock version - I'll get back to you.

---

## Security & Privacy

- **Your password stays with you.** It is never stored or sent anywhere. Argon2id turns it into a key once per run, and every file gets its own key from that.
- **Damage and tampering are caught.** Each file is sealed in 1 MB chunks that are each checked, so a file that was cut short, reordered, or edited refuses to open instead of decrypting wrongly.
- **Private.** No telemetry, no accounts, no cloud sync, and no tracking. The only connection is the update check to GitHub, at most once a day, which you can turn off; the [privacy policy](PRIVACY.md) has the details.
- **No password, no files.** An encrypted file has no recovery mechanism, by design. Use a strong, unique password (12+ characters) and keep a copy of it somewhere safe. Vaults have a recovery key ([Vaults](#vaults)).
- **A replaced original is deleted the way Windows deletes files.** On a hard drive (not an SSD), it can sometimes be recovered until its space is reused, so encrypt files before they hold secrets, or keep them on an encrypted drive (BitLocker).

[Security](docs/security.md) explains how keys are made and files are sealed, what decrypting restores, how updates are checked, and more best practices.

---

## Code Signing Policy

Free code signing provided by [SignPath.io](https://about.signpath.io/), certificate by [SignPath Foundation](https://signpath.org/).

Releases are built from this repository by GitHub Actions and signed through SignPath once the project is accepted into the SignPath Foundation's program for open-source projects; until then they are unsigned. Signed files name SignPath Foundation as their publisher, and each release is approved by hand before it is signed.

- Committers and reviewers: [Shah Faisal](https://github.com/ShahFaisalGfG)
- Approvers: [Shah Faisal](https://github.com/ShahFaisalGfG)

Privacy policy: see [PRIVACY.md](PRIVACY.md). This program connects only to GitHub, for its update check, as that page describes.

---

## Roadmap

| Version | Planned Feature |
|---|---|
| v3.3.0 | Local Password Wallet |
| v3.4.0 | File integrity verification (SHA-256 checksums) |
| v3.5.0 | Resumable / pause-and-continue for large file operations |
| v4.0.0 | Cloud-encrypted password backup |

Have a feature idea or a use case we haven't thought of? [Start a discussion](https://github.com/ShahFaisalGfG/gfgLock/discussions) - feature requests that get traction move up the roadmap.

---

## What's New

**gfgLock 3.2.2 (December 2026)** adds Vaults, the `gfglock` command line, keeping the originals or saving to another folder, and **Check** on the Decrypt tab. The [Changelog](docs/changelog.md) lists what changed in every version.

---

## For Developers

gfgLock is written in Python 3.12 with PySide6 and QML, on a native C++ engine backed by OpenSSL. To run it from source, install the packages in `requirements.txt` into a virtual environment and run `python -m gfglock`.

- [Development](docs/development.md) - prerequisites, running from source, tests, building the installers, signing releases, and contributing
- [Developer setup guide](dev_setup.md) - each build script, the tests, and the update signing key in detail
- [Security](docs/security.md) - the algorithms, key derivation, and how files are sealed
- [Settings](docs/settings.md) - every setting with its settings key and default
- [Command line](docs/command-line.md) and the [command reference](skills/gfglock/references/commands.md)
- [Changelog](docs/changelog.md)

---

## License & Credits

Released under the [MIT License](LICENSE) - free to use, modify, and distribute.

Built with ❤️ by **Shah Faisal** · [Portfolio](https://shahfaisalgfg.github.io/) · [shahfaisalgfg@gmail.com](mailto:shahfaisalgfg@gmail.com)

---

## Support the Project

gfgLock is free and will always stay free. If it's saved you time, protected a file that mattered, or just made your workflow a little smoother, here are a few ways to give back:

- ⭐ **Star the repo** - it takes two seconds and helps others find the project
- 🐛 **Report a bug** - honest feedback makes the tool better for everyone
- 💡 **Suggest a feature** - if you need it, chances are someone else does too
- 🔁 **Share it** - tell a friend, post it in a forum, or mention it in a blog post
- 🛠️ **Contribute code** - PRs are always welcome; see [Contributing](docs/development.md#contributing)

**[★ Star gfgLock on GitHub](https://github.com/ShahFaisalGfG/gfgLock)**

---

*Stay secure. Encrypt responsibly.* 🔐
