# recycle_linux.py - move files and folders to the trash, as the freedesktop.org trash rules say
#
# https://specifications.freedesktop.org/trash-spec: the trash of a drive is on that drive, so nothing is
# copied. Standard library only, as gfgLock's command line is.

from __future__ import annotations

import os
import stat
import sys
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from gfglock.system import drive_of
from gfglock.utils.logging import reason, write_log

assert sys.platform != "win32"  # tells pyright whose code this is


def recycle(paths: Sequence[Path]) -> list[Path]:
    """Move files and folders to the trash; returns the ones that couldn't be moved."""
    left = []
    for path in paths:
        try:
            whole = os.path.abspath(path)  # without links in its folder: that is where the drive's trash belongs
            _to_trash(Path(os.path.realpath(os.path.dirname(whole))) / os.path.basename(whole))
        except OSError as error:
            write_log(f"Couldn't move {path} to the trash: {reason(error)}", "critical")
            left.append(path)
    return left


def _to_trash(path: Path) -> None:
    device = os.lstat(path).st_dev
    trash, base = _trash_for(path, device)
    files, info = trash / "files", trash / "info"
    for folder in (files, info):
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    shown = str(path if base is None else path.relative_to(base))
    note = f"[Trash Info]\nPath={quote(shown, errors='surrogateescape')}\n" \
           f"DeletionDate={datetime.now().isoformat(timespec='seconds')}\n"
    number = 1
    while True:
        name = path.name if number == 1 else f"{path.stem}.{number}{path.suffix}"
        try:
            # The note comes first: making it claims the name.
            with open(info / f"{name}.trashinfo", "x", encoding="utf-8") as writer:
                writer.write(note)
        except FileExistsError:
            number += 1
            continue
        break
    try:
        if os.path.lexists(files / name):
            raise FileExistsError(f"{name} is in the trash without its note")
        os.rename(path, files / name)
    except OSError:
        (info / f"{name}.trashinfo").unlink(missing_ok=True)
        raise


def _trash_for(path: Path, device: int) -> tuple[Path, Path | None]:
    """The trash for a file, and the folder its note names the file from (None: by its whole path)."""
    data = os.environ.get("XDG_DATA_HOME", "")
    home = Path(data) if os.path.isabs(data) else Path.home() / ".local" / "share"
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.stat(home).st_dev == device:
        return home / "Trash", None
    top = Path(drive_of(str(path.parent)))
    shared = top / ".Trash"
    try:
        about = os.lstat(shared)
        if stat.S_ISDIR(about.st_mode) and about.st_mode & stat.S_ISVTX:
            return shared / str(os.getuid()), top
    except OSError:
        pass
    return top / f".Trash-{os.getuid()}", top


__all__ = ["recycle"]
