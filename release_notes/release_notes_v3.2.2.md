# gfgLock v3.2.2 - Release Notes

**Released:** December 2026 · **Status:** Stable · **Platform:** Windows 10 (1809 or later) / 11, and Linux with glibc 2.35 or later (64-bit)

---

v3.2.2 adds vaults: virtual encrypted partitions. A vault keeps everything in it encrypted, opens with its own password, can show as a drive in File Explorer, and locks again on its own. It also brings the `gfglock` command line, Keep the originals and Save to, the Check button, plain reasons for every failure, and a calmer interface.

---

## Updating to 3.2.2

gfgLock 3.2.1 offers this version on its own and installs it when you close gfgLock. From 3.2.0 or older, install it once over your current copy with `winget upgrade gfgRoyal.gfgLock` or the installer you used before. Your settings and logs are kept.

---

## New: Vaults

- **A vault is a virtual encrypted partition.** The **Vaults** tab (**Ctrl+3**) creates one: a name, a folder for its encrypted files (.gfglock\Vaults\Vault 1 in your user folder by default, outside OneDrive's synced Documents), and its own password. Unlocked, its files open in any program; with WinFsp, nothing decrypted is written to the disk. Locked, it is a folder of encrypted files that doesn't show the vault's name, the files' names, or their exact sizes.
- **Sealed vaults.** A vault made in gfgLock is sealed, and its card says so: nothing can be put into it without its password or recovery key. A vault made in Media Downloader accepts files while it is locked instead, so downloads can go in without the password. **Accept files while locked**, in an open vault's **Vault settings**, switches between the two.
- **Delete vault** moves a vault's encrypted folder to the Recycle Bin and takes it off the list.
- **Tampering is caught.** Every file is encrypted and checked as it is read, so a changed byte, a swapped piece, or a file cut short is refused. A file put back from an older copy of itself is refused too, and gfgLock warns when a whole vault is older than the copy it last opened.
- **Crashes and power cuts don't cost a file.** A save that is cut off goes back to the file as it was, a full disk keeps the last saved version, and a lost header or damaged list of files is put together again. Without WinFsp, an edited copy that can't be saved back into the vault is kept, and gfgLock tells you.
- **A recovery key.** Creating a vault shows its recovery key once, with **Save recovery key** (a text file in Documents, shown in File Explorer), **Copy**, and **Print**, and **Finish** waits until you tick that you saved it. If you forget the password, **Recover access** opens the vault with the key, asks for a new password, and gives you a fresh recovery key. Changing the password re-locks one key and touches no file.
- **Auto-lock.** An open vault locks after 60 minutes without use (5 minutes to 2 hours, or never, in **Preferences > Vaults**, and per vault). Writing to it, or reading more than 1 MB of a file, counts as use; File Explorer browsing its folders doesn't. Two minutes before, a notice above your other windows offers **Extend by 1 hour** (one more of the vault's own periods) and **Lock now**. Every vault also locks when Windows locks, sleeps, or signs out, and when gfgLock closes. **Close open files when locking**, off by default in each **Vault settings**, locks it at once instead of waiting for files open in other programs.
- **WinFsp**, a free driver installed once per PC with one Windows prompt, keeps decrypted files off the disk and lets a vault show as a drive. **Install WinFsp** in the tab or in **Preferences > Vaults** downloads it from its official release and checks it first. Without it, a file you open is decrypted into a private folder, changes go back into the vault, and the copies are wiped when it locks.
- **A vault's files** show as soon as it is unlocked: open a file, also with an app you choose, add files or folders, export decrypted copies, rename, make folders, and delete, one item or several at once. They show as a list or a grid, with search, sorting, and **Videos**, **Music**, and **Pictures** with their pictures, covers, and lengths. A video shows its own cover, or else a clear frame from inside it, past opening logos and black screens. The pictures are made once and kept encrypted in the vault, so a folder shows them at once the next time.
- **Files open read-only in other programs**, which can't change, rename, or delete them. **Let other apps change files**, in **Vault settings**, lets programs save them; it is off by default and doesn't apply to a vault shown as a drive.
- **Fewer traces.** Logs never name a vault or a file in one, and a copied recovery key stays out of the clipboard history and leaves the clipboard after 2 minutes.
- **Show as a drive**, in **Vault settings**, puts it in File Explorer while it is unlocked, and opens it there right after you unlock it. It is off by default: the vault then opens in gfgLock and in Media Downloader only.
- **Remove originals.** Files added to a vault move there: the originals go to the Recycle Bin once the vault has them. Turn it off in **Preferences > Vaults**.
- **Adding to a locked vault.** For a vault that takes files while locked, `gfglock vault add` seals files with the vault's public key, so no password is needed; they join the vault at its next unlock, or within seconds while it is open. Media Downloader uses this to save downloads into a vault. A sealed vault refuses.
- **Command line:** `gfglock vault list`, `info`, `create` (sealed, or with `--takes-locked-files`), `add`, `files`, `export`, `check`, `repair`, `unlock`, `share`, `lock`, `keep-open`, `set`, `password`, `recover`, `register`, `unregister`, `delete`, and `winfsp`. `vault unlock` with a password option hands it to gfgLock, which opens the vault without a window when it isn't running and ends by itself after the last vault locks. Media Downloader's **Vaults** tab works this way.

## New: gfgLock for Linux

- **Two packages:** an AppImage that runs on distributions from 2022 or later and updates itself, and a `.deb` for Ubuntu, Debian, and Linux Mint, with a menu entry, file types, and the file manager's right-click menu.
- **The same files and vaults.** What one system encrypts opens on the others: Windows, Linux, and Android.
- **Vaults** open through FUSE 3, with the same rules as on Windows: hidden from other programs unless a vault shows as a drive, and read-only there unless you allow changes. They lock with the screen, on sleep, and when you sign out.
- **It feels at home:** notifications and file dialogs are your desktop's own, on KDE Plasma, GNOME, and others.
- [gfgLock on Linux](https://github.com/ShahFaisalGfG/gfgLock/blob/main/docs/linux.md) covers installing, updating, and where things are.

## Also new

- **Command line:** `gfglock encrypt`, `decrypt`, `verify`, `info`, `settings`, and `vault`, with passwords from an environment variable, a file, or stdin, JSON output, and an Agent Skill for AI coding agents. The installers now add it to PATH unless you untick the box.
- **Keep the originals, or save to another folder**, from each tab's Options.
- **Check** on the Decrypt tab tests the password and the files without writing anything.
- **Plain reasons** for every failure, found before any file changes where possible.
- **Big batches:** time remaining, the files at work shown first, **Show failed only**, **Select failed**, and **Copy results**.
- **A Windows 11 look:** the tabs move to a navigation pane down the left, with **Preferences** at its foot, and the window takes Mica, Windows' own shadow and rounded corners, and Snap Layouts on Maximize.
- **File icons:** each file shows what kind it is, with a lock on encrypted ones.
- **The PC stays awake** while files are encrypted or decrypted, and the taskbar button shows the progress.
- **Calmer interface:** motion that eases between states (and stays still when Windows' animation effects are off), themed tooltips, and an About dialog with every shortcut.
- **The version** is in **About** only, no longer in the window's title.

## Notes

- A vault's folder can be backed up or copied like any folder; **Add existing vault** brings one in on another PC.
- While a vault shows as a drive, any program you run can read it, as with BitLocker or VeraCrypt; auto-lock keeps that window short.
- With temporary copies, a decrypted copy sits on the disk while it is open, and an SSD can't promise that a deleted copy is gone. Use the drive when you can.
- Fixed: files opened with gfgLock while its window was already open were now and then lost on a busy PC.
- Fixed: the portable `.7z` kept its settings in `%APPDATA%\gfgLock` instead of beside itself.
- Fixed: uninstalling left an empty folder, a cache, and the update state behind. Your list of vaults stays, and the vaults themselves are never touched.
- Fixed: long lists barely moved when the mouse wheel was turned fast.
- Fixed: typing in a list of choices finds the entry that begins with the letters typed together, where each letter searched on its own before.
- Fixed: windows for choosing files and folders opened in gfgLock's own program folder; they open in Documents.
