# gfgLock on Linux

What is different on Linux: how to install and update gfgLock, how vaults open, and where its files are. Everything else in the [README](../readme.md) applies as written, and files and vaults made on Windows or Android open here too.

[Back to the README](../readme.md)

## Install

gfgLock needs a 64-bit Intel or AMD PC with a distribution from 2022 or later (glibc 2.35), such as Ubuntu 22.04, Debian 12, or Fedora 36.

| Package | Best for |
|---|---|
| `gfglock_3.2.2_amd64.deb` | Ubuntu, Debian, Linux Mint, and others that use `apt`. Adds gfgLock to the menu, the file types, the file manager's menu, and the `gfglock` command |
| `gfgLock_3.2.2_x86_64.AppImage` | Every other distribution, or trying gfgLock without installing it |

Both are on the [Releases](https://github.com/ShahFaisalGfG/gfgLock/releases/latest) page.

```bash
sudo apt install ./gfglock_3.2.2_amd64.deb
```

```bash
chmod +x gfgLock_3.2.2_x86_64.AppImage
./gfgLock_3.2.2_x86_64.AppImage
```

Both check once a day for a new version. The AppImage downloads it, checks its signature, and replaces itself when you close gfgLock. The `.deb` shows a link to it, and you install it as you did the first one.

## Vaults

Vaults open through FUSE 3, which the `.deb` installs and most distributions already have. For the AppImage, install it when gfgLock says it is missing:

```bash
sudo apt install fuse3
```

On Fedora the command is `sudo dnf install fuse3`. Without FUSE 3, a file you open is decrypted into a private folder until the vault locks, as on Windows without WinFsp.

- **Show as a drive** puts an unlocked vault in `~/gfgLock`, in a folder with the vault's name, instead of under a drive letter.
- With it off, the vault's folder is empty to other programs. They can read a file you open in them from gfgLock, as on Windows.
- Vaults lock when the screen locks, the PC goes to sleep, or you sign out, on GNOME, KDE Plasma, Cinnamon, MATE, and Xfce.
- Originals go to your desktop's trash, where you can restore them.

## The file manager's menu

With the `.deb`, **Encrypt with gfgLock** and **Decrypt with gfgLock** are in the right-click menu of Files (GNOME, with the `python3-nautilus` package), Dolphin (KDE), and Nemo (Cinnamon). An encrypted file opens in gfgLock with a double-click. In other file managers, and with the AppImage, drop files onto the window.

## The command line

The `.deb` adds the `gfglock` command. With the AppImage, put `cli` first:

```bash
./gfgLock_3.2.2_x86_64.AppImage cli info secret.pdf.gfglock
```

A link to the AppImage that is named `gfglock` works as the command too:

```bash
ln -s ~/Apps/gfgLock_3.2.2_x86_64.AppImage ~/.local/bin/gfglock
```

## Where things are

| Folder | What is in it |
|---|---|
| `~/.config/gfgLock` | Settings and logs |
| `~/.local/share/gfgLock` | The list of your vaults, update downloads, and copies of open files |
| `~/.gfglock/Vaults` | New vaults' encrypted folders, unless you choose another place |
| `~/gfgLock` | Unlocked vaults that show as a drive |

Removing the package leaves these folders. Your vaults are in them, so keep `~/.gfglock`.
