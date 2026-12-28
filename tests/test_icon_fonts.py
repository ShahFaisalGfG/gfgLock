"""The bundled Fluent System Icons hold every glyph Theme.fluentIcons names, and every icon that can be
chosen (a page tab, a Preferences section, the Show the password toggle) has a filled form."""

import re
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QML = ROOT / "gfglock" / "qml"
FONTS = ROOT / "gfglock" / "assets" / "fonts"
THEME = (QML / "components" / "Theme.qml").read_text(encoding="utf-8")
# The windows whose tabs or Preferences sections list their icons.
CHOSEN_FILES = ['main.qml', 'PreferencesWindow.qml']


def _map_body(name: str) -> str:
    """The text between the braces of one of Theme's map properties."""
    match = re.search(r"property var " + name + r": \(\{(.*?)\n    \}\)", THEME, re.S)
    assert match, f"Theme.{name} not found"
    return match.group(1)


def _fluent_icons() -> dict[str, tuple[int, int]]:
    """Theme.fluentIcons: each name's outlined and filled code point."""
    pairs = re.findall(r'^\s*(\w+): \["\\u([0-9A-F]{4})", "\\u([0-9A-F]{4})"\]', _map_body("fluentIcons"), re.M)
    return {name: (int(outlined, 16), int(filled, 16)) for name, outlined, filled in pairs}


def _code_points(path: Path) -> set[int]:
    """The characters a TrueType font draws, from its cmap's format 4 subtable. Read without Qt, so
    the test runs whatever application object earlier tests left behind."""
    data = path.read_bytes()
    tables = struct.unpack_from(">H", data, 4)[0]
    cmap = next((offset for index in range(tables)
                 for tag, _sum, offset, _size in [struct.unpack_from(">4sIII", data, 12 + 16 * index)]
                 if tag == b"cmap"), None)
    assert cmap is not None, f"{path.name} has no cmap table"
    points: set[int] = set()
    for index in range(struct.unpack_from(">H", data, cmap + 2)[0]):
        start = cmap + struct.unpack_from(">HHI", data, cmap + 4 + 8 * index)[2]
        if struct.unpack_from(">H", data, start)[0] != 4:
            continue
        count = struct.unpack_from(">H", data, start + 6)[0] // 2
        ends = struct.unpack_from(f">{count}H", data, start + 14)
        firsts = struct.unpack_from(f">{count}H", data, start + 16 + 2 * count)
        deltas = struct.unpack_from(f">{count}h", data, start + 16 + 4 * count)
        offsets_at = start + 16 + 6 * count
        offsets = struct.unpack_from(f">{count}H", data, offsets_at)
        for segment, (first, last) in enumerate(zip(firsts, ends)):
            for code in range(first, last + 1):
                if offsets[segment] == 0:
                    glyph = (code + deltas[segment]) & 0xFFFF
                else:
                    at = offsets_at + 2 * segment + offsets[segment] + 2 * (code - first)
                    glyph = struct.unpack_from(">H", data, at)[0]
                    glyph = (glyph + deltas[segment]) & 0xFFFF if glyph else 0
                if glyph and code != 0xFFFF:
                    points.add(code)
    return points


def _chosen_icons() -> set[str]:
    """The icons of the windows' tabs and Preferences sections."""
    used: set[str] = set()
    for name in CHOSEN_FILES:
        used |= set(re.findall(r'(?:\bicon|"icon"): "(\w+)"', (QML / name).read_text(encoding="utf-8")))
    return used


def test_bundled_fonts_hold_every_mapped_glyph():
    icons = _fluent_icons()
    assert icons, "Theme.fluentIcons is empty or unreadable"
    for index, style in enumerate(("Regular", "Filled")):
        drawn = _code_points(FONTS / f"FluentSystemIcons-{style}.ttf")
        assert drawn, f"FluentSystemIcons-{style}.ttf maps no characters"
        missing = [name for name, points in icons.items() if points[index] not in drawn]
        assert not missing, f"FluentSystemIcons-{style}.ttf lacks {missing}"


def test_mapped_icons_keep_a_segoe_fallback():
    """Until the fonts load, or if they can't, a selectable icon falls back to its Segoe glyph."""
    segoe = set(re.findall(r'^\s*"?(\w+)"?: "', _map_body("icons"), re.M))
    assert set(_fluent_icons()) <= segoe


def test_every_chosen_icon_has_a_filled_form():
    """An unmapped tab or section icon would stay outlined while chosen."""
    missing = _chosen_icons() - set(_fluent_icons())
    assert not missing, f"add to Theme.fluentIcons (Media Downloader's scripts/make_icon_fonts.py): {sorted(missing)}"

def test_linux_has_every_icon():
    """Linux has no Segoe icon font, so an icon left out of the map would be blank there."""
    names = set(re.findall(r'^\s*"?(\w+)"?: "', _map_body("icons"), re.M))
    assert not names - set(_fluent_icons())
