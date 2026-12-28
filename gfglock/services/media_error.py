# media_error.py - what both sides of media_frame.py share

from __future__ import annotations

from collections.abc import Callable

Read = Callable[[int, int], bytes]
# The largest frame taken: 8K video, uncompressed.
MAX_PICTURE = 160 * 1024 * 1024


class MediaError(Exception):
    """This media can't be read here."""
