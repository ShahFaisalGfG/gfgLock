# media_frame.py - a video's picture, and how long a video or song is
#
# The media comes through a read function, not a file, so a vault's video is shown without anything
# decrypted being written to the disk. Windows reads it with a part of its own, Media Foundation
# (media_foundation.py); on Linux Qt does (media_qt.py). Which frame is shown is decided in
# video_frame.py, not by whatever makes a file manager's previews on a PC.

import sys

from PySide6.QtGui import QImage

from gfglock.services.media_error import MediaError, Read

if sys.platform == "win32":
    from gfglock.services.media_foundation import media_facts
else:
    def media_facts(read: Read, size: int, name: str, picture: bool) -> tuple[QImage | None, float]:
        """media_qt.media_facts. Qt Multimedia needs the system's sound library: a PC without one shows no
        pictures of videos, and everything else in gfgLock works."""
        try:
            from gfglock.services import media_qt
        except ImportError as error:
            raise MediaError(f"Qt Multimedia can't be loaded: {error}") from error
        return media_qt.media_facts(read, size, name, picture)

__all__ = ["MediaError", "media_facts"]
