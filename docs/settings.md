# Settings

Every setting in gfgLock's Preferences window and on the tabs' **Options** cards, with the key the `gfglock settings` command uses and its default.

[Back to the README](../readme.md)

Open **Preferences** with **Settings** at the bottom of the navigation pane (**Ctrl+,**). Each change is saved as you make it, and **Close** or **Esc** closes the window. **Reset to defaults** asks first, then saves the defaults at once. The `gfglock settings` command reads and changes the same preferences.

Each tab keeps its own choices on its **Options** card and remembers them: the encryption method and **Hide file names** (Encrypt), **Keep the originals** (or keep the encrypted files, on Decrypt), and **Save to** (next to each file, or a folder you choose).

Preferences are saved in `%APPDATA%\gfgLock` (the portable exe: the `gfgLock data` folder beside it). The **Key** column is the name `gfglock settings get` and `gfglock settings set` use; a setting without a key is an action or a status, not a stored value.

## Tab options

| Option | Key | Default |
|---|---|---|
| Encryption method (Encrypt) | `advanced.encryption_mode` | AES-256 GCM (`aes256_gcm`); ChaCha20-Poly1305 is `chacha20_poly1305` |
| **Hide file names** (Encrypt) | `encryption.encrypt_filenames` | Off |
| **Keep the originals** | `encryption.keep_originals`, `decryption.keep_originals` | Off |
| **Save to** | `encryption.output_dir`, `decryption.output_dir` | Next to each file (`""`) |

## General

| Setting | Key | Default | Description |
|---|---|---|---|
| **App theme** | `theme` | System | System (follows your Windows light or dark mode), Light, or Dark |
| **Notify when finished** | `advanced.operation_notifications` | On | Show a Windows notification when a job ends while gfgLock is in the background, or after a job longer than 10 seconds |

## Speed

| Setting | Key | Default | Description |
|---|---|---|---|
| **Files at a time** | `encryption.cpu_threads`, `decryption.cpu_threads` | Half the processor threads | How many files are encrypted or decrypted at once, set separately for each (1 up to your processor threads). Each file is already read, encrypted, and written at the same time, so this mostly speeds up batches of smaller files |
| **Keep the PC responsive** | `advanced.clamp_cpu_threads` | On | Leave one processor thread free for Windows (on by default; turn off to use every thread) |

## Vaults

| Setting | Key | Default | Description |
|---|---|---|---|
| **Drive letter** | `vaults.drive_letter` | V | The letter a vault with **Show as a drive** on tries first (V: by default); the next free one is used when it is taken. On Linux such a vault shows in `~/gfgLock` instead |
| **WinFsp** | | | Whether it is installed, with **Install WinFsp** when it isn't (Windows only; on Linux vaults use FUSE 3) |
| **Auto-lock** | `vaults.auto_lock_minutes` | 60 | Minutes without use before an open vault locks: 5, 15, 30, 60 (default), or 120, or never (`0`) |
| **Remove originals** | `vaults.remove_originals` | On | Files and folders added to a vault go to the Recycle Bin once they are in it. One that changed meanwhile, or a folder with links or another vault in it, stays |
| **Lock with Windows** (**Lock with the screen** on Linux) | `vaults.lock_on_session` | On | Lock every vault when Windows locks, sleeps, or signs out (on by default) |
| List or grid of vaults | `vaults.list_grid` | off | The vaults show as a grid of cards, as last chosen above them |
| Sort, view, and hidden files | `vaults.sort`, `vaults.grid`, `vaults.show_hidden` | `name`, off, off | How an open vault's files are listed, as last chosen above the list: by `name`, `date`, or `size`; as a grid; hidden files too |

## Logs

| Setting | Key | Default | Description |
|---|---|---|---|
| **Keep logs** / **What to log** | `advanced.enable_logs`, `advanced.log_level` | Off; errors only (`critical`) | Write log files with errors only, or every file processed (`all`). Logs list file names, never passwords; with **Hide file names** on they don't record the original names of encrypted files, and they never name a vault or a file in one. Each log keeps up to 5 MB plus one older copy |
| **Open logs folder** / **Clear logs** | | | Show the log files in File Explorer, or empty them |

Logs are saved to `%APPDATA%\gfgLock\logs\` (the portable exe: `gfgLock data\logs\` beside it).

## Updates

| Setting | Key | Default | Description |
|---|---|---|---|
| **Check automatically** | `advanced.auto_check_updates` | On | Ask GitHub at most once a day whether a newer version is out (on by default). **Check for updates** asks at once, and the same button then takes each next step: **Update to** the new version, **Cancel download** while it downloads, and **Restart to install**. The About dialog (**F1**) checks too |
| **Install automatically** | `advanced.auto_install_updates` | On | Download a new version in the background and install it when you close gfgLock (on by default). Turned off, the notice asks before downloading |
| **Update on metered connections** | `advanced.allow_metered_updates` | Off | Let automatic updates download on mobile data or another metered connection (off by default). Off, they wait until you're off it; **Update** in the notice still works |

## Advanced

| Setting | Key | Default | Description |
|---|---|---|---|
| **Read size** | `encryption.read_size`, `decryption.read_size` | 4 MB (`0`) | How much of a file is read at once, set separately for encrypting and decrypting. The **Default (4 MB)** suits most PCs; 1 MB to 64 MB can be picked by hand. Each file being worked on holds about eight times the size in memory, and gfgLock picks a smaller size when free memory is short |
| **Optimize for this PC** | | | Times a test file in the temp folder with every read size, then times each number of files at a time (about a minute, with a progress bar), and saves the fastest of each for encrypting and for decrypting. A value replaces the default only when it is at least 5% faster. It can't run while a job is running |
