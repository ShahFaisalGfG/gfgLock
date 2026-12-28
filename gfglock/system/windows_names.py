# windows_names.py - which file names Windows can have
#
# Apart from windows.py because it runs on every system: gfgLock for Android keeps the same rules, and
# the files that check it (scripts/make_test_vectors.py) are made on Linux as well.

from __future__ import annotations

_INVALID_NAME_CHARS = frozenset('<>:"/\\|?*')
_RESERVED_NAMES = frozenset(
    ["CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$", "CLOCK$"]
    + [f"{port}{digit}" for port in ("COM", "LPT") for digit in "0123456789¹²³"]
)


def name_length(name: str) -> int:
    """The length of a file name as the 255 limit counts it: in UTF-16 code units."""
    return len(name.encode("utf-16-le", "surrogatepass")) // 2


def name_problem(name: str) -> bool:
    """True for a name no file here can have: one with a character or ending Windows refuses, or a device's."""
    return (any(ch in _INVALID_NAME_CHARS for ch in name) or name[-1:] in (" ", ".")
            or name.split(".")[0].rstrip(" ").upper() in _RESERVED_NAMES)


def clean_name(name: str) -> str:
    """A name from another system made fit for Windows: "a:b." becomes "a_b", and "NUL.txt" "NUL_.txt"."""
    name = "".join("_" if ch in _INVALID_NAME_CHARS else ch for ch in name).rstrip(" .")
    device, dot, rest = name.partition(".")
    return f"{device.rstrip(' ')}_{dot}{rest}" if device.rstrip(" ").upper() in _RESERVED_NAMES else name
