"""What the Vaults tab shows of a vault's files, and in which order."""

import re
from pathlib import Path

from gfglock.core.vault import listing
from gfglock.core.vault.index import Entry
from gfglock.core.vault.listing import arrange, child_counts, topmost

_FILE_KIND = Path(__file__).resolve().parents[1] / "gfglock" / "qml" / "components" / "FileKind.js"


def _file(path: str, size: int = 1, day: int = 1, attributes: int = 0) -> Entry:
    return Entry(path, "file", "00", size, day, day, attributes)


ENTRIES = [
    Entry("Trips", "dir"), Entry("Trips/2026", "dir"), Entry(".private", "dir"), Entry("Marked", "dir", attributes=2),
    _file("Part 10.mp4", 5, 3), _file("part 2.mp4", 9, 1), _file("Notes.txt", 7, 2),
    _file("Trips/2026/Beach part.JPG"), _file("Trips/song.mp3"),
    _file(".private/secret part.mp4"), _file("Marked/other part.mp4"), _file("hidden.txt", attributes=2),
]


def _paths(**options) -> list[str]:
    return [entry.path for entry in arrange(ENTRIES, **options)]


def test_a_folder_shows_its_own_items_folders_first_in_natural_order() -> None:
    assert _paths() == ["Trips", "Notes.txt", "part 2.mp4", "Part 10.mp4"]
    assert _paths(folder="trips") == ["Trips/2026", "Trips/song.mp3"]


def test_the_newest_or_largest_come_first_when_asked() -> None:
    assert _paths(sort="date") == ["Trips", "Part 10.mp4", "Notes.txt", "part 2.mp4"]
    assert _paths(sort="size") == ["Trips", "part 2.mp4", "Notes.txt", "Part 10.mp4"]


def test_a_kind_or_a_search_looks_through_every_folder_below() -> None:
    assert _paths(kind="image") == ["Trips/2026/Beach part.JPG"]
    assert _paths(kind="audio", folder="Trips/2026") == []
    assert _paths(query="PART") == ["Trips/2026/Beach part.JPG", "part 2.mp4", "Part 10.mp4"]
    assert _paths(query="part beach") == ["Trips/2026/Beach part.JPG"]


def test_hidden_items_and_what_is_in_hidden_folders_show_only_when_asked() -> None:
    assert _paths(kind="video") == ["part 2.mp4", "Part 10.mp4"]
    assert set(_paths(kind="video", show_hidden=True)) == {"part 2.mp4", "Part 10.mp4", ".private/secret part.mp4",
                                                           "Marked/other part.mp4"}
    assert {".private", "Marked", "hidden.txt"} <= set(_paths(show_hidden=True))
    # Someone who went into a hidden folder sees what is in it.
    assert _paths(folder=".private", kind="video") == [".private/secret part.mp4"]


def test_a_folder_counts_the_items_it_shows() -> None:
    assert child_counts(ENTRIES)["trips"] == 2 and child_counts(ENTRIES)[""] == 4
    assert child_counts(ENTRIES, show_hidden=True)[""] == 7


def test_what_is_inside_a_chosen_folder_goes_with_it() -> None:
    assert topmost(["Trips/2026/a.jpg", "Trips", "Trips 2", "b"]) == ["Trips", "Trips 2", "b"]


def test_media_kinds_have_the_same_extensions_as_the_icons() -> None:
    script = _FILE_KIND.read_text(encoding="utf-8")
    for kind, icon in (("image", "fileImage"), ("video", "fileVideo"), ("audio", "fileAudio")):
        match = re.search(rf'"{icon}": "([^"]+)"', script)
        assert match and match.group(1) == listing._EXTENSIONS[kind]
