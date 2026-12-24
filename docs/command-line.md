# Command Line

How the `gfglock` command handles passwords, which safety rules it follows, and what it prints for scripts. The README's [Command Line](../readme.md#command-line) section has examples.

[Back to the README](../readme.md)

## Where to find it

The installers can add `gfglock` to PATH (the unchecked task *Add the gfglock command to PATH*); otherwise it is `bin\gfglock.exe` in gfgLock's install folder or in the folder unpacked from the portable `.7z`. From source: `python -m gfglock.cli`. If a terminal doesn't find it, install again with that task ticked and open a new terminal.

## Passwords

Passwords never go on the command line, where other programs and logs could see them. Use `--password-env NAME`, `--password-file FILE`, or `--password-stdin` (the first line piped in, as UTF-8). Without one, `gfglock` asks on a terminal and refuses to run without one.

## Safety rules

`gfglock` follows the same rules as the window: a file is replaced only after its new copy is written and checked, nothing is overwritten, and system and app folders are left out. `--dry-run` lists what would change, `--keep-originals` keeps the originals, and `--output-dir` saves the results elsewhere. Without them, `gfglock` does what the tab was last set to.

## Checking files

`verify` checks the password and the files without writing anything; `info` reads a file's header without a password.

## JSON output and exit status

`--json` prints JSON Lines (`start`, `progress`, `file`, `skipped`, `error`, `warning`, and a closing `done`) for scripts. The exit status is `0` when every file was done, `1` when some failed, `2` when the input, password, folders, or free space can't be used, and `130` after Ctrl+C (files in progress stay unchanged).

## Full reference

`gfglock --help` and `gfglock COMMAND --help` describe every option. [skills/gfglock/references](../skills/gfglock/references/) has the full reference: [commands.md](../skills/gfglock/references/commands.md) for every command, option, and settings key, and [json-events.md](../skills/gfglock/references/json-events.md) for the JSON events. [For AI Coding Agents](../readme.md#for-ai-coding-agents) in the README covers the Agent Skill.
