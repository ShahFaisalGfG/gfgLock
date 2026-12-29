# cli_vaults.py - `gfglock vault ...`: vaults from the command line (and for Media Downloader)
#
# Commands that need no password: list, info, and add (which seals files into the inbox of a vault
# that takes files while locked; an open vault takes them in within seconds, a locked one at its
# next unlock; a sealed vault refuses). A locked vault's header keeps its name sealed, so names come
# from gfgLock's list of vaults.
# Commands with the password: create, files, export, repair, password, and recover. An open vault is
# held by a running gfgLock, with its drive, its auto-lock, and locking with Windows: `vault unlock`
# with a password option sends the password there over its private pipe (starting gfgLock without a
# window when it isn't running) and prints the result; without one, it opens gfgLock on the vault's
# unlock dialog. `vault lock`, `keep-open`, and `set` ask it too. A vault that is open is never
# changed here (repair and recover refuse), so it never has two writers.
#
# Media Downloader's Vaults tab does everything through these commands.
#
# With --json each command prints one JSON object with "ok" and "exit_code".

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from gfglock import system
from gfglock.config.defaults import VaultDefaults
from gfglock.core import locks, passwords
from gfglock.core.vault.index import VaultPathError
from gfglock.core.vault.registry import KnownVault, VaultList, default_vault_folder
from gfglock.core.vault.vault import DEFAULT_INBOX_FOLDER, Vault, VaultError, is_vault
from gfglock.services import recycle, vault_drive, winfsp
from gfglock.system import ON_WINDOWS, TRASH
from gfglock.utils import paths
from gfglock.utils.app_pipe import BACKGROUND_MODE, ask_vault

# What follows "vault" in the window's launch arguments to open its Create a vault dialog (main.qml's
# onFilesOpened reads them).
NEW_VAULT = "new"
NEW_VAULT_TAKES_LOCKED_FILES = "new-takes-locked-files"

EXIT_OK, EXIT_FAILED, EXIT_INVALID = 0, 1, 2


class VaultInputError(Exception):
    """A vault name or folder the command can't use (exit status 2)."""


def add_vault_commands(commands: argparse._SubParsersAction, output: argparse.ArgumentParser,
                       secret: argparse.ArgumentParser) -> None:
    """The `vault` command and its actions."""
    vault = commands.add_parser(
        "vault", help="vaults: virtual encrypted partitions with their own password",
        description="Vaults are folders whose files are always stored encrypted. Once the gfgLock window unlocks one, "
                    "other programs can use its files. VAULT is a vault's name, its id, or its folder.")
    actions = vault.add_subparsers(dest="vault_action", required=True, metavar="ACTION")
    actions.add_parser("list", parents=[output], help="the vaults gfgLock knows, and which are open")
    info = actions.add_parser("info", parents=[output], help="a vault's name, id, kind, key fingerprint, and state (no password)")
    info.add_argument("vault", metavar="VAULT")
    create = actions.add_parser("create", parents=[output, secret], help="make a new vault",
                                description="Make a new vault and print its recovery key, shown this once. It is "
                                            "sealed (nothing can be added without its password) unless "
                                            "--takes-locked-files.")
    create.add_argument("name", nargs="?", metavar="NAME", help="the vault's name (not with --window)")
    create.add_argument("--takes-locked-files", action="store_true",
                        help="let files be added while it is locked (`vault add`, Media Downloader)")
    create.add_argument("--window", action="store_true",
                        help="open gfgLock's Create a vault dialog instead, where the recovery key is saved or printed")
    create.add_argument("--folder", metavar="DIR", help="where its encrypted folder goes (default: the first free %%USERPROFILE%%\\.gfglock\\Vaults\\Vault N)")
    create.add_argument("--recovery-key-file", metavar="FILE",
                        help="write the recovery key to this new file instead of printing it")
    add = actions.add_parser("add", parents=[output], help="encrypt files into a vault, locked or not (no password)",
                             description="Seal files into a vault that takes files while locked, for its key alone. A "
                                         "locked vault takes them in at its next unlock; an open one within seconds. "
                                         "A sealed vault refuses.")
    add.add_argument("vault", metavar="VAULT")
    add.add_argument("paths", nargs="+", metavar="PATH", help="files to add")
    add.add_argument("--into", metavar="FOLDER", default=DEFAULT_INBOX_FOLDER,
                     help=f"the vault folder they go into (default: {DEFAULT_INBOX_FOLDER})")
    add.add_argument("--move", action="store_true", help="delete each original once it is sealed")
    add.add_argument("--pin", metavar="FINGERPRINT",
                     help="refuse unless the vault's key has this fingerprint (from `vault info`)")
    files = actions.add_parser("files", parents=[output, secret], help="list a vault's files")
    files.add_argument("vault", metavar="VAULT")
    files.add_argument("folder", nargs="?", default="", metavar="FOLDER", help="a folder inside the vault")
    export = actions.add_parser("export", parents=[output, secret], help="save a decrypted copy of a vault file")
    export.add_argument("vault", metavar="VAULT")
    export.add_argument("item", metavar="ITEM", help="the file's path inside the vault, such as Docs/notes.txt")
    export.add_argument("--to", required=True, metavar="DIR", help="the folder the copy goes to")
    check = actions.add_parser("check", parents=[output, secret], help="check a vault's password (nothing is opened)",
                               description="Check that the password opens the vault. Only its key is tried: nothing "
                                           "in the vault is read or changed, so it works while gfgLock has it open.")
    check.add_argument("vault", metavar="VAULT")
    repair = actions.add_parser("repair", parents=[output, secret], help="rebuild a vault's list of files from its files")
    repair.add_argument("vault", metavar="VAULT")
    unlock = actions.add_parser(
        "unlock", parents=[output, secret], help="unlock a vault in gfgLock (with a password option), or open its dialog",
        description="With a password option, gfgLock (started without a window if it isn't running) unlocks the "
                    "vault and keeps it open until it locks. Without one, gfgLock opens on the vault's unlock dialog.")
    unlock.add_argument("vault", metavar="VAULT")
    unlock.add_argument("--share-with", type=int, default=0, metavar="PID",
                        help="let this running program, and those it starts, use the files of a vault that isn't shown "
                             "as a drive; without a gfgLock window, the vault locks when the program ends")
    share = actions.add_parser(
        "share", parents=[output], help="let other programs open one file of an open vault",
        description="Let any program open one file of an open vault until the vault locks. Works for a program "
                    "that `vault unlock --share-with` let in, and for any program when the vault shows as a drive.")
    share.add_argument("vault", metavar="VAULT")
    share.add_argument("item", metavar="ITEM", help="the file's path in the vault, with / between folders")
    lock = actions.add_parser("lock", parents=[output], help="lock an open vault (or every one)")
    target = lock.add_mutually_exclusive_group(required=True)
    target.add_argument("vault", nargs="?", metavar="VAULT")
    target.add_argument("--all", action="store_true", help="lock every open vault")
    lock.add_argument("--force", action="store_true",
                      help="lock even while programs have its files open for writing (unsaved changes there are lost)")
    keep = actions.add_parser("keep-open", parents=[output], help="give an open vault one more auto-lock period")
    keep.add_argument("vault", metavar="VAULT")
    choices = actions.add_parser("set", parents=[output], help="change how a vault opens and locks")
    choices.add_argument("vault", metavar="VAULT")
    choices.add_argument("--auto-lock", metavar="MINUTES", type=_auto_lock,
                         help="lock after this many minutes without use: "
                              f"{', '.join(map(str, VaultDefaults.AUTO_LOCK_CHOICES))} (0 is never), or default for the setting's")
    choices.add_argument("--show-drive", choices=_ON_OFF, help="show it as a drive while it is unlocked, from the next unlock")
    choices.add_argument("--close-files", choices=_ON_OFF, help="close files open from it when it locks, instead of waiting")
    choices.add_argument("--app-changes", choices=_ON_OFF, help="let the programs its files are opened in change them")
    choices.add_argument("--takes-locked-files", choices=_ON_OFF,
                         help="let files be added while it is locked, or seal it (the vault must be open)")
    register = actions.add_parser("register", parents=[output], help="add an existing vault folder to the list")
    register.add_argument("folder", metavar="FOLDER")
    unregister = actions.add_parser("unregister", parents=[output], help="lock a vault and take it off the list (its folder stays)")
    unregister.add_argument("vault", metavar="VAULT")
    delete = actions.add_parser("delete", parents=[output], help=f"lock a vault and move its folder to the {TRASH}")
    delete.add_argument("vault", metavar="VAULT")
    two_lines = argparse.ArgumentParser(add_help=False)
    two_lines.add_argument("--password-stdin", action="store_true", help="read both from stdin, one line each, in that order")
    two_lines.set_defaults(password_env="", password_file="")
    change = actions.add_parser("password", parents=[output, two_lines], help="change a vault's password",
                                description="Change a vault's password: the current one, then the new one.")
    change.add_argument("vault", metavar="VAULT")
    recover = actions.add_parser("recover", parents=[output, two_lines], help="set a new password with the recovery key",
                                 description="Set a locked vault's new password: its recovery key, then the new password. "
                                             "Prints the new recovery key, shown this once; the old one stops working.")
    recover.add_argument("vault", metavar="VAULT")
    support = actions.add_parser("winfsp", parents=[output], help="whether what vaults open through is installed: WinFsp, or FUSE 3 on Linux")
    support.add_argument("--install", action="store_true",
                         help="download WinFsp from its publisher and install it (Windows asks for administrator approval)")


_ON_OFF = ("on", "off")


def _auto_lock(text: str) -> int:
    """--auto-lock's value: -1 for "default"."""
    if text == "default":
        return -1
    if text.isdigit() and int(text) in VaultDefaults.AUTO_LOCK_CHOICES:
        return int(text)
    raise argparse.ArgumentTypeError(f"use {', '.join(map(str, VaultDefaults.AUTO_LOCK_CHOICES))}, or default")


def run_vault(args: argparse.Namespace, as_json: bool, read_password) -> int:
    """Carry out one `vault` action; `read_password(args, confirm)` reads the password as the other commands do."""
    vaults = VaultList()
    action = args.vault_action
    try:
        if action == "list":
            rows = [_row(known) for known in vaults.load()]
            answer = _ask_window({"action": "status"}, start=False, wait_s=_STATUS_WAIT_S) if any(r["open"] for r in rows) else {}
            for row in rows:
                row.update(_opened(next((v for v in answer.get("vaults", []) if v.get("vault_id") == row["vault_id"]), {})))
            notices = [str(text) for text in answer.get("notices", [])]
            # "window" is False while gfgLock only holds vaults open, so the caller warns before one locks.
            return _reply(as_json, {"vaults": rows, "notices": notices, "window": bool(answer.get("window")),
                                    "can_mount": vault_drive.can_mount(),
                                    "winfsp": vault_drive.can_mount()},  # its name before Linux
                          "\n".join([*map(_line, rows), *notices]) or "No vaults yet.")
        if action == "register":
            known = vaults.add(Path(args.folder).resolve())
            _reread()
            return _reply(as_json, {"vault_id": known.vault_id, "name": known.name, "folder": known.folder},
                          f"{known.name} is in the list.")
        if action == "winfsp":
            return _winfsp(as_json, args.install)
        if action == "create":
            return _create(args, as_json, vaults, read_password)
        if action == "lock" and args.all:
            return _lock(as_json, "all", args.force, "Every vault")
        folder, known = _find(vaults, args.vault)
        name = known.name if known is not None else folder.name
        if action == "info":
            locked = Vault.open(folder)
            data = {"name": name, "vault_id": locked.vault_id, "folder": str(folder),
                    "takes_locked_files": locked.takes_locked_files, "fingerprint": locked.fingerprint,
                    "open": locks.vault_held(locked.vault_id), "waiting_files": locked.pending_inbox(),
                    "listed": known is not None}
            return _reply(as_json, data, "\n".join(f"{k}: {v}" for k, v in data.items()))
        if action == "add":
            return _add(args, as_json, folder, name)
        if action in ("unregister", "delete"):
            return _take_away(as_json, vaults, folder, known, name, delete=action == "delete")
        if action == "set":
            return _set(args, as_json, vaults, folder, known, name)
        if action == "keep-open":
            answer = _ask_window({"action": "extend", "vault_id": Vault.open(folder).vault_id}, start=False)
            return _reply(as_json, _opened(answer), f"{name}: {answer.get('message', '')}", EXIT_OK if answer.get("ok") else EXIT_FAILED)
        if action in ("password", "recover"):
            return _new_password(args, as_json, folder, name, read_password)
        if action == "unlock":
            locked = Vault.open(folder)
            if known is None:
                vaults.add(folder)
            if not (args.password_stdin or args.password_env or args.password_file):
                _launch_window(["vault", locked.vault_id])
                return _reply(as_json, {"vault_id": locked.vault_id, "name": name},
                              f"gfgLock opened on {name}'s unlock dialog.")
            password = read_password(args, False)
            answer = _ask_window({"action": "unlock", "vault_id": locked.vault_id, "password": password,
                                  "share_with": args.share_with}, start=True)
            data = {k: v for k, v in answer.items() if k not in ("ok", "message")}
            return _reply(as_json, data, f"{name}: {answer.get('message', '')}",
                          EXIT_OK if answer.get("ok") else EXIT_FAILED)
        if action == "lock":
            locked = Vault.open(folder)
            return _lock(as_json, locked.vault_id, args.force, name)
        if action == "share":
            answer = _ask_window({"action": "share", "vault_id": Vault.open(folder).vault_id, "item": args.item}, start=False)
            return _reply(as_json, {k: v for k, v in answer.items() if k not in ("ok", "message")},
                          str(answer.get("message", "")), EXIT_OK if answer.get("ok") else EXIT_FAILED)
        password = read_password(args, False)
        locked = Vault.open(folder)
        if action == "check":
            if locked.check_password(password):
                return _reply(as_json, {"vault_id": locked.vault_id, "name": name,
                                        "takes_locked_files": locked.takes_locked_files,
                                        "fingerprint": locked.fingerprint}, f"The password opens {name}.")
            return _reply(as_json, {"error": "wrong_password"}, "Wrong password.", EXIT_FAILED)
        if action == "repair" and locks.vault_held(locked.vault_id):
            raise VaultInputError(f"{name} is open in gfgLock. Lock it there first.")
        try:
            vault = locked.unlock(password, reading=locks.vault_held(locked.vault_id))
        except VaultError as error:
            return _reply(as_json, {}, _sentence(str(error)), EXIT_FAILED)
        try:
            if action == "files":
                rows = [{"path": e.path, "name": e.name, "folder": e.is_dir, "size": e.size}
                        for e in vault.index.children(args.folder)]
                text = "\n".join(f"{'[folder] ' if r['folder'] else ''}{r['path']}" + ("" if r["folder"] else f"  {r['size']} bytes")
                                 for r in rows) or "This folder is empty."
                waiting = locked.pending_inbox()
                if waiting:
                    text += f"\n{waiting} added file{' waits' if waiting == 1 else 's wait'} for the next unlock in gfgLock."
                return _reply(as_json, {"items": rows, "waiting_files": waiting}, text)
            if action == "export":
                target = Path(args.to)
                target.mkdir(parents=True, exist_ok=True)
                out = vault.export(args.item, target)
                return _reply(as_json, {"output": str(out)}, f"Saved {out}")
            found, bad = vault.repair()
            return _reply(as_json, {"files": found, "unreadable": bad},
                          f"Rebuilt the list: {found} files" + (f"; {bad} couldn't be read." if bad else "."),
                          EXIT_FAILED if bad else EXIT_OK)
        finally:
            # files and export only read: saving the index here could race a gfgLock window that
            # has the vault open, so only repair (refused while it is open) saves.
            if action == "repair":
                vault.close()
    except VaultInputError as error:
        return _reply(as_json, {}, str(error), EXIT_INVALID)
    except (VaultError, VaultPathError) as error:
        return _reply(as_json, {}, _sentence(str(error)), EXIT_FAILED)
    except OSError as error:
        return _reply(as_json, {}, f"{getattr(error, 'strerror', None) or error}.", EXIT_FAILED)


def _create(args: argparse.Namespace, as_json: bool, vaults: VaultList, read_password) -> int:
    if args.window:
        _launch_window(["vault", NEW_VAULT_TAKES_LOCKED_FILES if args.takes_locked_files else NEW_VAULT])
        return _reply(as_json, {}, "gfgLock opened on its Create a vault dialog.")
    name = (args.name or "").strip()
    if not name:
        raise VaultInputError("Give the vault a name.")
    folder = Path(args.folder) if args.folder else default_vault_folder()
    password = read_password(args, True)
    key_file = Path(args.recovery_key_file) if args.recovery_key_file else None
    if key_file is not None:
        with open(key_file, "x", encoding="utf-8"):  # before the vault is made; never replaces an existing file
            pass
    try:
        vault, key = Vault.create(folder, name, password, takes_locked_files=args.takes_locked_files)
        if key_file is not None:
            with open(key_file, "w", encoding="utf-8") as handle:
                handle.write(f"gfgLock recovery key\nVault: {name}\nVault id: {vault.vault_id}\nRecovery key: {key}\n")
                handle.flush()
                os.fsync(handle.fileno())
    except BaseException:
        if key_file is not None:
            key_file.unlink(missing_ok=True)
        raise
    vault.close()
    vaults.add(folder, name)
    data: dict[str, Any] = {"name": name, "vault_id": vault.vault_id, "folder": str(folder),
                            "takes_locked_files": vault.takes_locked_files, "fingerprint": vault.fingerprint}
    if key_file is not None:
        data["recovery_key_file"] = str(key_file)
        text = f"Created {name} in {folder}. Its recovery key is in {key_file}; keep it somewhere safe."
    else:
        data["recovery_key"] = key
        text = f"Created {name} in {folder}.\nRecovery key (shown once, keep it somewhere safe):\n{key}"
    return _reply(as_json, data, text)


def _add(args: argparse.Namespace, as_json: bool, folder: Path, name: str) -> int:
    locked = Vault.open(folder)
    added, failed = [], []
    for item in args.paths:
        source = Path(item)
        if not source.is_file():
            failed.append({"path": str(source), "message": "Folders can't be added; give the files in it."
                           if source.is_dir() else "The file wasn't found."})
            continue
        try:
            locked.add_locked(source, into=args.into, pinned=args.pin or "")
        except (VaultError, VaultPathError) as error:
            failed.append({"path": str(source), "message": _sentence(str(error))})
            if "key changed" in str(error) or not locked.takes_locked_files:
                break
            continue
        except OSError as error:
            failed.append({"path": str(source), "message": f"{getattr(error, 'strerror', None) or error}."})
            continue
        if args.move:
            try:
                source.unlink()
            except OSError as error:
                failed.append({"path": str(source), "message": f"Sealed, but the original couldn't be deleted: {error}"})
        added.append(str(source))
    code = EXIT_OK if not failed else EXIT_FAILED
    text = f"Added {len(added)} file{'s' if len(added) != 1 else ''} to {name}." + \
        "".join(f"\n{f['path']}: {f['message']}" for f in failed)
    return _reply(as_json, {"added": added, "failed": failed, "vault_id": locked.vault_id}, text, code)


def _take_away(as_json: bool, vaults: VaultList, folder: Path, known: KnownVault | None, name: str, delete: bool) -> int:
    """Lock a vault and take it off the list; with `delete`, its folder goes to the Recycle Bin (the trash on Linux)."""
    # Only a folder that holds a vault is ever moved: the list is a file anyone can edit.
    if delete and (not is_vault(folder) or folder.parent == folder):
        raise VaultInputError("That folder isn't a vault, so it wasn't deleted.")
    vault_id = known.vault_id if known is not None else Vault.open(folder).vault_id
    _ask_window({"action": "lock", "vault_id": vault_id, "force": True}, start=False)
    if locks.vault_held(vault_id):
        return _reply(as_json, {}, f"{name} is still open. Lock it first.", EXIT_FAILED)
    if delete and not recycle.to_recycle_bin(folder.resolve()):
        return _reply(as_json, {}, f"{name} couldn't be moved to the {TRASH}. Close any program using its folder, "
                                   "then try again.", EXIT_FAILED)
    vaults.remove(vault_id)
    _reread()
    return _reply(as_json, {"vault_id": vault_id}, f"{name} is in the {TRASH}." if delete else f"{name} is off the list.")


def _set(args: argparse.Namespace, as_json: bool, vaults: VaultList, folder: Path, known: KnownVault | None, name: str) -> int:
    changes: dict[str, object] = {}
    if args.auto_lock is not None:
        changes["auto_lock_minutes"] = args.auto_lock
    for option in ("show_drive", "close_files", "app_changes"):
        if getattr(args, option):
            changes[option] = getattr(args, option) == "on"
    if not changes and not args.takes_locked_files:
        raise VaultInputError("Say what to change, such as --auto-lock 30.")
    vault_id = Vault.open(folder).vault_id
    if args.takes_locked_files:
        # First, as it can fail: it is kept in the vault itself, by the gfgLock that has it open.
        answer = _ask_window({"action": "kind", "vault_id": vault_id, "on": args.takes_locked_files == "on"}, start=False)
        if not answer.get("ok"):
            closed = answer.get("error") == "not_running"
            return _reply(as_json, {}, "Unlock the vault first." if closed else str(answer.get("message", "")), EXIT_FAILED)
    if changes:
        if known is None:
            vaults.add(folder)
        vaults.update(vault_id, **changes)
        _reread()
    return _reply(as_json, {"vault_id": vault_id}, f"{name} is changed.")


def _new_password(args: argparse.Namespace, as_json: bool, folder: Path, name: str, read_password) -> int:
    """`vault password` and `vault recover`: a proof, then the new password."""
    recovering = args.vault_action == "recover"
    proof = read_password(args, False, "Recovery key: " if recovering else "Current password: ")
    new = read_password(args, True, "New password: ")
    problem = passwords.unusable(new)
    if problem:
        raise VaultInputError(problem)
    locked = Vault.open(folder)
    if locks.vault_held(locked.vault_id):
        if recovering:
            raise VaultInputError(f"{name} is open. Lock it first.")
        answer = _ask_window({"action": "password", "vault_id": locked.vault_id, "password": proof, "new_password": new}, start=False)
        return _reply(as_json, {}, str(answer.get("message", "")), EXIT_OK if answer.get("ok") else EXIT_FAILED)
    vault = locked.recover(proof) if recovering else locked.unlock(proof)
    try:
        vault.change_password(new)
        if not recovering:
            return _reply(as_json, {"vault_id": vault.vault_id}, f"{name}'s password changed.")
        key = vault.new_recovery_key()
        return _reply(as_json, {"vault_id": vault.vault_id, "name": name, "recovery_key": key},
                      f"{name} has its new password.\nNew recovery key (shown once, keep it somewhere safe):\n{key}")
    finally:
        vault.close()


def _winfsp(as_json: bool, install: bool) -> int:
    name = vault_drive.NEEDS
    message = f"{name} is installed." if vault_drive.can_mount() else f"{name} isn't installed."
    if install and not vault_drive.can_mount():
        if not ON_WINDOWS:
            return _reply(as_json, {"installed": False}, f"{message} {vault_drive.HOW_TO_INSTALL}", EXIT_FAILED)
        try:
            winfsp.install(winfsp.download(Path(paths.updates_dir())))
            message = "WinFsp is installed."
        except winfsp.WinFspError as error:
            return _reply(as_json, {"installed": False}, str(error), EXIT_FAILED)
    return _reply(as_json, {"installed": vault_drive.can_mount()}, message)


def _reread() -> None:
    """Have a running gfgLock read the list of vaults again."""
    _ask_window({"action": "reread"}, start=False, wait_s=_STATUS_WAIT_S)


def _find(vaults: VaultList, text: str) -> tuple[Path, KnownVault | None]:
    """The vault's folder (a listed vault by name or id, or any vault folder) and its list entry."""
    try:
        known = vaults.find(text)
        return Path(known.folder), known
    except VaultError as error:
        if is_vault(Path(text)):
            folder = Path(text).resolve()
            return folder, next((k for k in vaults.load() if Path(k.folder).resolve() == folder), None)
        raise VaultInputError(_sentence(str(error)) + " See `gfglock vault list`.") from error


def _row(known: KnownVault) -> dict[str, Any]:
    """A listed vault; `found` is false, with the reason in `problem`, when its folder or header can't be used."""
    found, takes, problem, waiting = is_vault(Path(known.folder)), False, "", 0
    if not found:
        problem = "folder missing"
    else:
        try:
            vault = Vault.open(Path(known.folder))
            takes, waiting = vault.takes_locked_files, vault.pending_inbox()
        except VaultError as error:
            found, problem = False, str(error)
    return {"name": known.name, "vault_id": known.vault_id, "folder": known.folder,
            "open": locks.vault_held(known.vault_id), "found": found, "takes_locked_files": takes, "problem": problem,
            "waiting_files": waiting, "show_drive": known.show_drive, "auto_lock_minutes": known.auto_lock_minutes,
            "close_files": known.close_files, "app_changes": known.app_changes}


def _opened(state: dict[str, Any]) -> dict[str, Any]:
    """What the running gfgLock says of a vault it has open: its drive ("X:", "" without one), the folder with
    its files ("" when this program may not read them there), how it is open (drive, folder, or copies), how
    much is in it, and when it locks (None for never)."""
    return {"drive": str(state.get("drive") or ""), "path": str(state.get("path") or ""), "mode": str(state.get("mode") or ""),
            "files": state.get("files", 0), "size": state.get("size", 0), "minutes": state.get("minutes", 0),
            "seconds_left": state.get("seconds_left"), "locking": state.get("locking") is True}


def _line(row: dict[str, Any]) -> str:
    state = "open" + (f" as {row['drive']}" if row["drive"] else "") if row["open"] else \
        "locked" if row["found"] else row["problem"]
    kind = "" if not row["found"] else ", takes files while locked" if row["takes_locked_files"] else ", sealed"
    return f"{row['name']}  ({state}{kind})  {row['folder']}"


def _reply(as_json: bool, data: dict[str, Any], text: str, code: int = EXIT_OK) -> int:
    if as_json:
        print(json.dumps({**data, "ok": code == EXIT_OK, "exit_code": code, "message": text.splitlines()[0] if text else ""}),
              flush=True)
    else:
        print(text, file=sys.stdout if code == EXIT_OK else sys.stderr, flush=True)
    return code


def _lock(as_json: bool, vault_id: str, force: bool, name: str) -> int:
    """Ask the running gfgLock to lock; with no gfgLock running, no vault is open."""
    answer = _ask_window({"action": "lock", "vault_id": vault_id, "force": force}, start=False)
    if answer.get("error") == "not_running":
        return _reply(as_json, {"locked": [], "waiting": []}, "gfgLock isn't running, so no vault is open.")
    data = {k: v for k, v in answer.items() if k not in ("ok", "message")}
    return _reply(as_json, data, f"{name}: {answer.get('message', '')}", EXIT_OK if answer.get("ok") else EXIT_FAILED)


_START_WAIT_S = 45
_UNLOCK_WAIT_S = 120
_STATUS_WAIT_S = 5


def _ask_window(request: dict[str, Any], start: bool, wait_s: float = _UNLOCK_WAIT_S) -> dict[str, Any]:
    """Send a vault request to the running gfgLock (starting it without a window first when `start`) and return
    its answer; {"ok": False, "error": "not_running"} when there is none to ask."""
    answer = ask_vault(request, wait_s)
    if answer is None and start:
        _launch_window([BACKGROUND_MODE])
        deadline = time.monotonic() + _START_WAIT_S
        while answer is None and time.monotonic() < deadline:
            time.sleep(0.5)
            answer = ask_vault(request, wait_s)
    if answer is None:
        return {"ok": False, "error": "not_running",
                "message": "gfgLock didn't start in time." if start else "gfgLock isn't running."}
    return answer


def _launch_window(arguments: list[str]) -> None:
    """Start (or reach) the gfgLock window with these arguments."""
    if getattr(sys, "frozen", False):
        command = [system.window_program(sys.executable), *arguments]
    else:
        command = [sys.executable, "-m", "gfglock", *arguments]
    # Apart from this command, so that closing the terminal doesn't close the window.
    apart: dict[str, Any] = ({"creationflags": getattr(subprocess, "DETACHED_PROCESS", 0)} if ON_WINDOWS else
                             {"start_new_session": True, "stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL,
                              "stderr": subprocess.DEVNULL, "env": system.program_environment()})
    subprocess.Popen(command, close_fds=True, **apart)


def _sentence(text: str) -> str:
    text = text.strip()
    return (text[:1].upper() + text[1:]).rstrip(".") + "." if text else text
