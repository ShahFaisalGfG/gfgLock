# gfgLock v3.2.2 - Release Notes

**Released:** December 2026 · **Status:** Stable · **Platform:** Windows 10 (1809 or later) / 11 (64-bit)

---

v3.2.2 adds vaults: virtual encrypted partitions. A vault keeps everything in it encrypted, opens with its own password as a drive in File Explorer, and locks again on its own. It also brings the `gfglock` command line, Keep the originals and Save to, the Check button, plain reasons for every failure, and a calmer interface.

---

## Updating to 3.2.2

gfgLock 3.2.1 offers this version on its own and installs it when you close gfgLock. From 3.2.0 or older, install it once over your current copy with `winget upgrade gfgRoyal.gfgLock` or the installer you used before. Your settings and logs are kept.

---

## New: Vaults

- **A vault is a virtual encrypted partition.** The **Vaults** tab (**Ctrl+3**) creates one: a name, a folder for its encrypted files (.gfglock\Vaults\Vault 1 in your user folder by default, outside OneDrive's synced Documents), and its own password. Unlocked, it opens as a drive (V:, or the next free letter) that any program reads and writes directly; nothing decrypted is written to the disk. Locked, it is a folder of encrypted files that doesn't show the vault's name, the files' names, or their exact sizes.
- **Sealed vaults.** A vault made in gfgLock is sealed, and its card says so: nothing can be put into it without its password or recovery key. A vault made for Media Downloader takes files while it is locked instead, so downloads can go in without the password. An open vault's **More actions** switches between the two.
- **Delete vault** moves a vault's encrypted folder to the Recycle Bin and takes it off the list.
- **Tampering is caught.** Every file is encrypted and checked as it is read, so a changed byte, a swapped piece, or a file cut short is refused. A file put back from an older copy of itself is refused too, and gfgLock warns when a whole vault is older than the copy it last opened.
- **A recovery key.** Creating a vault shows its recovery key once, with **Save recovery key** (a text file in Documents, shown in File Explorer), **Copy**, and **Print**, and **Finish** waits until you tick that you saved it. If you forget the password, **Recover with the recovery key** opens the vault, asks for a new password, and gives you a fresh recovery key. Changing the password re-locks one key and touches no file.
- **Auto-lock.** An open vault locks after 60 minutes without use (5 minutes to 2 hours, or never, in **Preferences > Vaults**, and per vault). Writing to it, or reading more than 1 MB of a file, counts as use; File Explorer browsing its folders doesn't. Two minutes before, a notice above your other windows offers **Keep open** and **Lock now**. **Keep open** adds one more period to the time left and shows the total, such as "locks in 1 h 59 min". Every vault also locks when Windows locks, sleeps, or signs out, and when gfgLock closes. **Close open files when locking**, off by default in each vault's **Opening and auto-lock**, locks it at once instead of waiting for files open in other programs.
- **Two ways to open.** As a drive needs WinFsp, a free driver installed once per PC with one Windows prompt (**Install WinFsp** in the tab or in Preferences; gfgLock downloads it from its official release and checks it first). Without it, a vault opens with temporary copies: a file you open is decrypted into a private folder, changes go back into the vault, and the copies are wiped when it locks. **Preferences > Vaults** picks the way for every vault, and each vault's **More actions** can choose its own.
- **Files** lists an open vault's folders in the tab: open a file, add files or folders (the originals stay), save a decrypted copy elsewhere, rename, make folders, and delete.
- **Adding to a locked vault.** For a vault that takes files while locked, `gfglock vault add` seals files with the vault's public key, so no password is needed; they join the vault at its next unlock, or within seconds while it is open. Media Downloader uses this to save downloads into a vault. A sealed vault refuses.
- **Command line:** `gfglock vault list`, `info`, `create` (sealed, or with `--takes-locked-files`; `--window` opens the Create a vault dialog), `add`, `files`, `export`, `check`, `repair`, `unlock`, and `lock`. `vault unlock` with a password option hands it to gfgLock, starting it minimized when it isn't running, and prints the drive; without one it opens the window on the vault's unlock dialog. Media Downloader unlocks and locks vaults this way, without showing gfgLock's window.

## Also new

- **Command line:** `gfglock encrypt`, `decrypt`, `verify`, `info`, `settings`, and `vault`, with passwords from an environment variable, a file, or stdin, JSON output, and an Agent Skill for AI coding agents. The installers now add it to PATH unless you untick the box.
- **Keep the originals, or save to another folder**, from each tab's Options.
- **Check** on the Decrypt tab tests the password and the files without writing anything.
- **Plain reasons** for every failure, found before any file changes where possible.
- **Big batches:** time remaining, the files at work shown first, **Show failed only**, **Select failed**, and **Copy results**.
- **A Windows 11 look:** the tabs move to a navigation pane down the left, with **Settings** at its foot, and the window takes Mica, Windows' own shadow and rounded corners, and Snap Layouts on Maximize.
- **File icons:** each file shows what kind it is, with a lock on encrypted ones.
- **The PC stays awake** while files are encrypted or decrypted, and the taskbar button shows the progress.
- **Calmer interface:** motion that eases between states (and stays still when Windows' animation effects are off), themed tooltips, and an About dialog with every shortcut.

## Notes

- A vault's folder can be backed up or copied like any folder; **Add existing vault** brings one in on another PC.
- While a vault is unlocked, any program you run can read it, as with BitLocker or VeraCrypt; auto-lock keeps that window short.
- With temporary copies, a decrypted copy sits on the disk while it is open, and an SSD can't promise that a deleted copy is gone. Use the drive when you can.
- Fixed: files opened with gfgLock while its window was already open were now and then lost on a busy PC.
- Fixed: the portable `.7z` kept its settings in `%APPDATA%\gfgLock` instead of beside itself.
