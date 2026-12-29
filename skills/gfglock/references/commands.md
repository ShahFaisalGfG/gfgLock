# gfglock command reference

```text
gfglock encrypt PATH... [options]
gfglock decrypt PATH... [options]
gfglock verify PATH... [options]
gfglock info FILE... [--json]
gfglock settings {list,get,set,reset} [--json]
gfglock vault {list,info,create,add,files,export,check,repair,unlock,share,lock,keep-open,set,password,recover,register,unregister,delete,winfsp} [options]
gfglock skill {install,uninstall,path,show} [options]
gfglock --version
gfglock --help
```

Every command takes `--help`. PATH is a file or a folder; folders are walked with their subfolders.

## encrypt

Replaces each file with an encrypted copy once the copy is written and checked: `report.docx` becomes `report.docx.gfglock` (AES-256-GCM) or `report.docx.gfgcha` (ChaCha20-Poly1305), with " (2)" added when that name is taken. Windows, program, and app folders (and gfgLock's own), files marked System, links, hard-linked files, and files already encrypted are left out.

| Option | Default | What it does |
|---|---|---|
| `--password-stdin` | | Read the password from the first line of stdin, as UTF-8 |
| `--password-env VAR` | | Read the password from the environment variable VAR |
| `--password-file FILE` | | Read the password from the first line of FILE (UTF-8) |
| `--algorithm aes-256-gcm\|chacha20-poly1305` | as in the app (`aes-256-gcm`) | The encryption method |
| `--hide-names` | as in the app (off) | Give encrypted files random names; decrypting restores the original ones |
| `--show-names` | | Keep each name visible, as `report.docx.gfglock` |
| `--keep-originals` | as in the app (off) | Leave each original in place beside its encrypted copy |
| `--replace-originals` | | Remove each original once its encrypted copy is safely saved |
| `--output-dir DIR` | as in the app (next to each file) | Save the encrypted files in DIR (made if missing) |
| `--same-folder` | | Save each encrypted file next to its original |
| `--threads N` | as in the app's Preferences | Files worked on at once (at most the PC's processor threads) |
| `--dry-run` | | List what would change, and change nothing (no password needed) |
| `--json` | | One JSON object per line on stdout (see json-events.md) |
| `-v`, `--verbose` | | Also print the engine's own messages on stderr |

Choose one password option; with none, gfglock asks on a terminal (twice when encrypting) and exits with status 2 without one. A weak password (short, common, or of one kind of character) gets a `warning` event but is allowed.

## decrypt

Restores each file under its original name (stored inside it) and removes the encrypted file once the restored one is written and checked. An existing file is never overwritten: the restored copy gets " (2)" instead. With a wrong password nothing changes. An old `.gfglck` file (gfgLock 3.1 and earlier) is kept unless its restored name matches its own, since that format can't confirm the password.

Options: `--password-stdin`, `--password-env VAR`, `--password-file FILE`, `--keep-originals` (keep the encrypted files), `--replace-originals`, `--output-dir DIR`, `--same-folder`, `--threads N`, `--dry-run`, `--json`, `-v`/`--verbose`, as for encrypt.

## verify

Checks that the password opens each file and that its data is intact, writing nothing. AES-256-GCM and ChaCha20-Poly1305 authenticate every part of the file, so a `checked` file decrypts. The old `.gfglck` format can only have its stored name checked.

Options: `--password-stdin`, `--password-env VAR`, `--password-file FILE`, `--threads N`, `--json`, `-v`/`--verbose`.

## info

Reads each file's plaintext header, without a password: format version (1 is gfgLock 3.1 and earlier, 2 is current), method, key derivation and its cost, chunk size, and whether its name is hidden.

## settings

The same preferences file and rules as the app's Preferences window.

| Command | What it does |
|---|---|
| `gfglock settings list` | Every preference as `key = value` |
| `gfglock settings get KEY` | One preference |
| `gfglock settings set KEY VALUE` | Change one preference; a value the app couldn't use is refused with status 2 |
| `gfglock settings reset` | Every preference back to its default (the installer's choices stay) |

| Key | Values |
|---|---|
| `theme` | `system`, `light`, `dark` |
| `encryption.cpu_threads`, `decryption.cpu_threads` | 1 to the PC's processor threads |
| `encryption.read_size`, `decryption.read_size` | `0` (4 MB), `1048576`, `8388608`, `16777216`, `33554432`, `67108864` |
| `encryption.encrypt_filenames` | `true` or `false` (hide names) |
| `encryption.keep_originals`, `decryption.keep_originals` | `true` or `false` |
| `encryption.output_dir`, `decryption.output_dir` | a full folder path, or `""` for next to each file |
| `advanced.encryption_mode` | `aes256_gcm`, `chacha20_poly1305` |
| `advanced.enable_logs` | `true` or `false` |
| `advanced.log_level` | `critical` (errors only) or `all` |
| `advanced.clamp_cpu_threads` | `true` keeps one processor thread free |
| `advanced.operation_notifications` | `true` or `false` |
| `advanced.auto_check_updates`, `advanced.auto_install_updates` | `true` or `false` |
| `advanced.allow_metered_updates` | `true` lets automatic updates download on a metered connection (default `false`) |
| `vaults.auto_lock_minutes` | `5`, `15`, `30`, `60` (default), `120`, or `0` (never) |
| `vaults.lock_on_session` | `true` locks every vault when the PC locks, sleeps, or signs out |
| `vaults.drive_letter` | the letter a vault shown as a drive tries first, `D` to `Z` (default `V`) |
| `vaults.remove_originals` | `true` (default) moves the originals of files added in the window to the Recycle Bin; `vault add` has `--move` |
| `vaults.sort`, `vaults.grid`, `vaults.show_hidden` | how the window lists a vault's files: `name`, `date`, or `size`; `true` for a grid; `true` shows hidden files |

## vault

A vault is a folder whose files are always stored encrypted, with its own password and a recovery key. Unlocked in the gfgLock window, its files show in that window, or as a drive in File Explorer when the vault's Show as a drive is on (off by default). Without a drive, its private folder shows other programs only the files opened from gfgLock, and shows them all to a program that `vault unlock --share-with` let in. VAULT is a vault's name, its id, or its folder. A locked vault's folder doesn't hold its name in readable form, so names come from gfgLock's list of vaults; a vault added from its folder goes by the folder's name until its first unlock.

A vault is one of two kinds. A sealed vault (the default) takes files only while it is unlocked: nothing can be added to it without its password. A vault made with `--takes-locked-files` (as Media Downloader's are) has a public key that `vault add` seals files to, so files can be added while it is locked. `vault set --takes-locked-files` switches an open vault between the two. A running gfgLock holds the open vaults, their auto-lock, and locking with Windows: `vault unlock` with a password option hands it the password over its private pipe and prints the result, and `vault lock` asks it to lock. When none is running, one starts without a window and ends by itself soon after its last vault locks. There, a vault unlocked with `--share-with` also locks a few seconds after that program ends. Opening gfgLock shows the same vaults in its window.

| Command | Password | What it does |
|---|---|---|
| `gfglock vault list` | | The vaults gfgLock knows, which are open (`path` is where an open one's files are, empty when the calling program may not read them there; `drive` its drive, such as `V:`, when it shows as one; `mode` is `drive`, `folder`, or `copies`), and which take files while locked |
| `gfglock vault keep-open VAULT` | | Give an open vault one more auto-lock period, this time only |
| `gfglock vault set VAULT` | | Change its settings, with the options below |
| `gfglock vault password VAULT` | current, then new | Change the password; the recovery key keeps working |
| `gfglock vault recover VAULT` | recovery key, then new password | Set a new password on a locked vault and print its new recovery key, shown this once; the old key stops working |
| `gfglock vault register FOLDER` | | Add an existing vault folder to the list |
| `gfglock vault unregister VAULT` | | Lock a vault and take it off the list; its folder stays |
| `gfglock vault delete VAULT` | | Lock a vault, move its folder to the Recycle Bin, and take it off the list |
| `gfglock vault winfsp` | | Whether what vaults open through is installed (`can_mount`): WinFsp on Windows, FUSE 3 on Linux; `--install` downloads and installs WinFsp (Windows asks for approval), and on Linux says how to install FUSE 3 |
| `gfglock vault info VAULT` | | Name, id, folder, kind, key fingerprint, whether it is open, and how many added files wait for its next unlock |
| `gfglock vault create NAME` | yes (asked twice on a terminal) | Make a sealed vault and print its recovery key, shown this once |
| `gfglock vault create --window` | | Open the gfgLock window's Create a vault dialog instead, where the recovery key is saved or printed |
| `gfglock vault add VAULT PATH...` | | Seal files into a vault that takes files while locked, for its key alone; an open vault takes them in within seconds, a locked one at its next unlock. A sealed vault refuses |
| `gfglock vault files VAULT [FOLDER]` | yes | List a folder of the vault. Files added while it was locked show after its next unlock in gfgLock; `waiting_files` counts them |
| `gfglock vault export VAULT ITEM --to DIR` | yes | Save a decrypted copy of one vault file in DIR |
| `gfglock vault check VAULT` | yes | Check that the password opens the vault (only its key is tried; safe while it is open). Prints its id and key fingerprint |
| `gfglock vault repair VAULT` | yes | Rebuild the vault's list of files from the files themselves (refused while the window has it open) |
| `gfglock vault unlock VAULT --password-stdin` | yes | Unlock in gfgLock, which keeps the vault open until it locks; prints where its files are, if the calling program may read them there |
| `gfglock vault unlock VAULT` | | Without a password option: open the gfgLock window on the vault's unlock dialog |
| `gfglock vault share VAULT ITEM` | | Let any program open one file of an open vault until the vault locks, and print where it is. Works for a program that `--share-with` let in, and for any program when the vault shows as a drive |
| `gfglock vault lock VAULT` or `--all` | | Lock an open vault, or every one; it waits for files open for writing unless `--force`, or unless the vault's own **Close open files when locking** is on in the app |

| Option | Command | What it does |
|---|---|---|
| `--folder DIR` | create | Where the encrypted folder goes (default: the first free `%USERPROFILE%\.gfglock\Vaults\Vault N`, which doesn't give the name away) |
| `--share-with PID` | unlock | Let this running program, and those it starts, read every file of a vault that isn't shown as a drive, until the vault locks or the program ends |
| `--takes-locked-files` | create | Let files be added while the vault is locked (`vault add`, Media Downloader) |
| `--takes-locked-files on` or `off` | set | The same for an open vault; `off` seals it |
| `--auto-lock MINUTES` | set | Lock after `5`, `15`, `30`, `60`, or `120` minutes without use, `0` for never, or `default` for `vaults.auto_lock_minutes` |
| `--show-drive on` or `off` | set | Show it as a drive, from its next unlock |
| `--close-files on` or `off` | set | Close files open from it when it locks instead of waiting; their unsaved changes are lost |
| `--app-changes on` or `off` | set | Let the programs its files are opened in change them; off (the default), they only read. A vault shown as a drive always allows changes |
| `--install` | winfsp | Download WinFsp from its publisher and install it (Windows) |
| `--window` | create | Open the window's Create a vault dialog (with `--takes-locked-files`, for a vault that takes files while locked) |
| `--recovery-key-file FILE` | create | Write the recovery key into a new FILE instead of printing it |
| `--into FOLDER` | add | The vault folder the files go into (default `Downloads`) |
| `--move` | add | Delete each original once it is sealed |
| `--pin FINGERPRINT` | add | Refuse unless the vault's key has this fingerprint (from `vault info`), so a replaced vault header can't receive the files |
| `--to DIR` | export | The folder the decrypted copy goes in |
| `--all` | lock | Lock every open vault |
| `--force` | lock | Lock even while programs have its files open for writing; their unsaved changes are lost |

The password options are the encrypt command's: `--password-stdin`, `--password-env VAR`, `--password-file FILE`. `password` and `recover` take `--password-stdin` only, with their two secrets on two lines. With `--json` each vault command prints one JSON object with `ok`, `exit_code`, and `message`. `list`, `info`, `create`, and `check` give each vault's `takes_locked_files` (false for a sealed vault, whose `fingerprint` is empty). `list` also gives each vault's `open`, `path` (the folder its files are in while it is open, empty without WinFsp), and `drive` (empty unless it shows as a drive), its settings (`auto_lock_minutes`, -1 for the default, `show_drive`, `close_files`, `app_changes`), and `waiting_files`; an open one also has `minutes`, `seconds_left`, `files`, `size`, and `locking`. Beside the vaults, it gives `notices` (what gfgLock has to say while it has no window, each once), `window` (whether its window is there), and `winfsp`. `create` and `recover` give `recovery_key`. An unlock adds `vault_id`, `open`, `mode` (`folder`, `drive`, or `copies`), `path`, and `drive` (such as `V:`), or on failure `error`: `wrong_password`, `unlock_failed`, `not_found`, or `not_running` (gfgLock didn't start). A lock adds `locked` and `waiting` (vaults that lock once their files close).

```powershell
gfglock vault list --json
gfglock vault info Personal --json
$env:VAULT_PW | gfglock vault create Personal --password-stdin --recovery-key-file "D:\Keys\Personal recovery key.txt" --json
$env:VAULT_PW | gfglock vault create Downloads --takes-locked-files --password-stdin --recovery-key-file "D:\Keys\Downloads recovery key.txt" --json
gfglock vault add Downloads "D:\Downloads\film.mp4" --into Videos --move --json
gfglock vault create --window --takes-locked-files
gfglock vault files Personal Videos --password-env VAULT_PW --json
gfglock vault export Personal "Videos/film.mp4" --to "D:\Opened" --password-env VAULT_PW
$env:VAULT_PW | gfglock vault unlock Personal --password-stdin --json
gfglock vault lock --all --json
gfglock vault set Personal --auto-lock 30 --show-drive on --json
gfglock vault keep-open Personal --json
$env:TWO_LINES | gfglock vault password Personal --password-stdin --json
$env:TWO_LINES | gfglock vault recover Personal --password-stdin --json
gfglock vault register "D:\Backup\Vault 1" --json
gfglock vault unregister Personal --json
gfglock vault delete Personal --json
gfglock vault winfsp --json
gfglock vault unlock Personal
```

## The skill command

| Command | What it does |
|---|---|
| `gfglock skill install` | Copy this skill into `~/.agents/skills/gfglock` and `~/.claude/skills/gfglock` |
| `gfglock skill install --agent AGENT` | Into one agent's own folder (repeatable): `agents`, `amp`, `augment`, `claude`, `codex`, `continue`, `copilot`, `cursor`, `droid`, `gemini`, `goose`, `junie`, `kilo`, `kiro`, `opencode`, `openhands`, `qwen`, `roo`, `trae`, `windsurf` |
| `gfglock skill install --dir FOLDER` | Into a skills folder of your own (the skill goes in `FOLDER\gfglock`) |
| `gfglock skill uninstall` | Remove it again (same `--agent` and `--dir` choices) |
| `gfglock skill path` | List the folders it goes in and whether it is there |
| `gfglock skill show` | Print the skill and its references |

Each takes `--json`.

## Examples

```powershell
gfglock --version
gfglock encrypt "D:\Taxes" --dry-run --json
gfglock encrypt "D:\Taxes" --password-env GFGLOCK_PASSWORD --json
gfglock encrypt "D:\Taxes" --password-env GFGLOCK_PASSWORD --show-names --replace-originals --same-folder --json
gfglock encrypt notes.txt --password-file "C:\Users\me\key.txt" --threads 2 --verbose
gfglock decrypt "D:\Taxes" --password-env GFGLOCK_PASSWORD --dry-run --json
gfglock decrypt "D:\Taxes" --password-env GFGLOCK_PASSWORD --keep-originals --output-dir "D:\Opened" --json
$env:GFGLOCK_PASSWORD | gfglock verify "D:\Taxes" --password-stdin --json
gfglock info "D:\Taxes\2025.pdf.gfglock" --json
gfglock settings set encryption.keep_originals true --json
gfglock settings set decryption.output_dir "D:\Opened" --json
gfglock skill install --dir "C:\Users\me\.config\agent\skills" --json
gfglock skill uninstall --agent codex
gfglock skill path --json
```
