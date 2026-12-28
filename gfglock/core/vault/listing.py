# listing.py - what the app shows of a vault: one folder, a kind of file, or a search, in the chosen order
#
# The Android app lists a vault the same way (browse/Listing.kt, FileKind.kt). A folder shows its own
# items, folders first; a kind (videos, music, pictures) or a search shows everything under it.

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Sequence

from gfglock.core.vault.index import Entry

MEDIA_KINDS = ("video", "audio", "image")
_HIDDEN = 0x2  # FILE_ATTRIBUTE_HIDDEN
# The same extensions as qml/components/FileKind.js (tests/test_vault_listing.py compares them).
_EXTENSIONS = {
    "image": "jpg jpeg jpe png gif webp bmp heic heif avif svg dng ico tif tiff psd",
    "video": "mp4 m4v mkv webm mov avi 3gp 3gpp ts mpg mpeg flv wmv",
    "audio": "mp3 m4a aac opus ogg oga flac wav wma amr mid midi",
}
_KIND_OF = {extension: kind for kind, extensions in _EXTENSIONS.items() for extension in extensions.split()}


def kind_of(entry: Entry) -> str:
    """"folder", "video", "audio", "image", or "file"."""
    return "folder" if entry.is_dir else _KIND_OF.get(entry.name.rpartition(".")[2].lower(), "file")


def is_hidden(entry: Entry) -> bool:
    """Hidden by Windows' attribute, or by a name that starts with a dot."""
    return bool(entry.attributes & _HIDDEN) or entry.name.startswith(".")


def natural_key(name: str) -> list[tuple[int, int, str]]:
    """A sort key that puts "Part 2" before "Part 10"."""
    parts = re.split(r"([0-9]+)", name.casefold())
    return [(0, int(part), "") if part.isdecimal() else (1, 0, part) for part in parts if part]


def under(path: str, folder: str) -> bool:
    """True for anything inside a folder, at any depth ("" is the vault itself)."""
    return not folder or path.casefold().startswith(folder.casefold() + "/")


def arrange(entries: Iterable[Entry], folder: str = "", kind: str = "", query: str = "", sort: str = "name",
            show_hidden: bool = False) -> list[Entry]:
    """The entries to show, sorted: a folder's own, or all that is under it for a `kind` or a `query`."""
    every = list(entries)
    words = query.casefold().split()
    top = folder.casefold()
    deep = bool(kind or words)
    # Something in a hidden folder is as hidden as the folder.
    hidden = [] if show_hidden else [entry.path for entry in every if entry.is_dir and is_hidden(entry)]
    shown = [entry for entry in every
             if (under(entry.path, folder) if deep else entry.parent.casefold() == top)
             and (not kind or kind_of(entry) == kind)
             and all(word in entry.name.casefold() for word in words)
             and (show_hidden or not is_hidden(entry))
             and not (deep and any(under(entry.path, path) and under(path, folder) for path in hidden))]
    shown.sort(key=lambda entry: natural_key(entry.name))
    if sort == "date":
        shown.sort(key=lambda entry: -entry.mtime_ns)
    elif sort == "size":
        shown.sort(key=lambda entry: -entry.size)
    shown.sort(key=lambda entry: not entry.is_dir)
    return shown


def child_counts(entries: Iterable[Entry], show_hidden: bool = False) -> Counter[str]:
    """How many items each folder shows, by its path in lower case."""
    return Counter(entry.parent.casefold() for entry in entries if show_hidden or not is_hidden(entry))


def topmost(paths: Sequence[str]) -> list[str]:
    """The chosen paths without those inside a chosen folder, which go with it."""
    return [path for path in paths if not any(other != path and under(path, other) for other in paths)]
