# cli_vaults.py - `gfglock vault ...`: vaults from the command line (and for Media Downloader)
#
# Commands that need no password: list, info, and add (which seals files into the inbox of a vault
# that takes files while locked; an open vault takes them in within seconds, a locked one at its
# next unlock; a sealed vault refuses). A locked vault's header keeps its name sealed, so names come
# from gfgLock's list of vaults.
# Commands with the password: create, files, export, and repair. Unlocking and locking belong to
# the gfgLock window, which holds the vault's drive, its auto-lock, and locking with Windows:
# `vault unlock` with a password option sends the password to the running gfgLock over its private
# pipe (starting it minimized when it isn't running) and prints the result; without one, it opens
# gfgLock on the vault's unlock dialog. `vault lock` asks the window to lock. A vault the window has
# open is never changed here (repair refuses), so it never has two writers.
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

from gfglock.core import locks
from gfglock.core.vault.index import VaultPathError
from gfglock.core.vault.registry import KnownVault, VaultList, default_vault_folder
from gfglock.core.vault.vault import DEFAULT_INBOX_FOLDER, Vault, VaultError, is_vault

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
        description="Vaults are folders whose files are always stored encrypted. Unlocked in the gfgLock window "
                    "they open as a drive in File Explorer. VAULT is a vault's name, its id, or its folder.")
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
        description="With a password option, gfgLock (started minimized if it isn't running) unlocks the vault and "
                    "keeps it open, as a drive or with temporary copies, until it locks. Without one, gfgLock opens "
                    "on the vault's unlock dialog.")
    unlock.add_argument("vault", metavar="VAULT")
    lock = actions.add_parser("lock", parents=[output], help="lock an open vault (or every one)")
    target = lock.add_mutually_exclusive_group(required=True)
    target.add_argument("vault", nargs="?", metavar="VAULT")
    target.add_argument("--all", action="store_true", help="lock every open vault")
    lock.add_argument("--force", action="store_true",
                      help="lock even while programs have its files open for writing (unsaved changes there are lost)")


def run_vault(args: argparse.Namespace, as_json: bool, read_password) -> int:
    """Carry out one `vault` action; `read_password(args, confirm)` reads the password as the other commands do."""
    vaults = VaultList()
    action = args.vault_action
    try:
        if action == "list":
            return _reply(as_json, {"vaults": [_row(known) for known in vaults.load()]},
                          "\n".join(_line(known) for known in vaults.load()) or "No vaults yet.")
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
        if action == "unlock":
            locked = Vault.open(folder)
            if known is None:
                vaults.add(folder)
            if not (args.password_stdin or args.password_env or args.password_file):
                _launch_window(["vault", locked.vault_id])
                return _reply(as_json, {"vault_id": locked.vault_id, "name": name},
                              f"gfgLock opened on {name}'s unlock dialog.")
            password = read_password(args, False)
            answer = _ask_window({"action": "unlock", "vault_id": locked.vault_id, "password": password}, start=True)
            data = {k: v for k, v in answer.items() if k not in ("ok", "message")}
            return _reply(as_json, data, f"{name}: {answer.get('message', '')}",
                          EXIT_OK if answer.get("ok") else EXIT_FAILED)
        if action == "lock":
            locked = Vault.open(folder)
            return _lock(as_json, locked.vault_id, args.force, name)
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
            vault = locked.unlock(password)
        except VaultError as error:
            return _reply(as_json, {}, _sentence(str(error)), EXIT_FAILED)
        try:
            if action == "files":
                rows = [{"path": e.path, "name": e.name, "folder": e.is_dir, "size": e.size}
                        for e in vault.index.children(args.folder)]
                text = "\n".join(f"{'[folder] ' if r['folder'] else ''}{r['path']}" + ("" if r["folder"] else f"  {r['size']} bytes")
                                 for r in rows) or "This folder is empty."
                return _reply(as_json, {"items": rows}, text)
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
    vault, key = Vault.create(folder, name, password, takes_locked_files=args.takes_locked_files)
    vault.close()
    vaults.add(folder, name)
    data: dict[str, Any] = {"name": name, "vault_id": vault.vault_id, "folder": str(folder),
                            "takes_locked_files": vault.takes_locked_files, "fingerprint": vault.fingerprint}
    if args.recovery_key_file:
        key_file = Path(args.recovery_key_file)
        with open(key_file, "x", encoding="utf-8") as handle:  # never replaces an existing file
            handle.write(f"gfgLock recovery key\nVault: {name}\nVault id: {vault.vault_id}\nRecovery key: {key}\n")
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
            failed.append({"path": str(source), "message": "Not a file."})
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
    found, takes, problem = is_vault(Path(known.folder)), False, ""
    if not found:
        problem = "folder missing"
    else:
        try:
            takes = Vault.open(Path(known.folder)).takes_locked_files
        except VaultError as error:
            found, problem = False, str(error)
    return {"name": known.name, "vault_id": known.vault_id, "folder": known.folder,
            "open": locks.vault_held(known.vault_id), "found": found, "takes_locked_files": takes, "problem": problem}


def _line(known: KnownVault) -> str:
    row = _row(known)
    state = "open" if row["open"] else "locked" if row["found"] else row["problem"]
    kind = "" if not row["found"] else ", takes files while locked" if row["takes_locked_files"] else ", sealed"
    return f"{known.name}  ({state}{kind})  {known.folder}"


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


def _ask_window(request: dict[str, Any], start: bool) -> dict[str, Any]:
    """Send a vault request to the running gfgLock (starting it minimized first when `start`) and return
    its answer; {"ok": False, "error": "not_running"} when there is none to ask."""
    from PySide6.QtCore import QCoreApplication  # Qt only for the commands that talk to the window

    from gfglock.utils.single_instance import BACKGROUND_MODE, SingleInstance

    _app = QCoreApplication.instance() or QCoreApplication([])  # QLocalSocket needs one
    pipe = SingleInstance()
    answer = pipe.ask_vault(request, _UNLOCK_WAIT_S)
    if answer is None and start:
        _launch_window([BACKGROUND_MODE])
        deadline = time.monotonic() + _START_WAIT_S
        while answer is None and time.monotonic() < deadline:
            time.sleep(0.5)
            answer = pipe.ask_vault(request, _UNLOCK_WAIT_S)
    if answer is None:
        return {"ok": False, "error": "not_running",
                "message": "gfgLock didn't start in time." if start else "gfgLock isn't running."}
    return answer


def _launch_window(arguments: list[str]) -> None:
    """Start (or reach) the gfgLock window with these arguments."""
    if getattr(sys, "frozen", False):
        exe = Path(sys.executable)
        window = exe.parent.parent / "gfgLock.exe" if exe.parent.name.lower() == "bin" else exe
        command = [str(window), *arguments]
    else:
        command = [sys.executable, "-m", "gfglock", *arguments]
    subprocess.Popen(command, close_fds=True, creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))


def _sentence(text: str) -> str:
    text = text.strip()
    return (text[:1].upper() + text[1:]).rstrip(".") + "." if text else text
