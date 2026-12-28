# media_frame.py - a video's picture, and how long a video or song is
#
# The media comes through a read function, not a file, so a vault's video is shown without anything
# decrypted being written to the disk. Windows reads it with a part of its own, Media Foundation
# (media_foundation.py); on Linux Qt does (media_qt.py). Which frame is shown is decided in
# video_frame.py, not by whatever makes a file manager's previews on a PC.

import sys

from gfglock.services.media_error import MediaError

if sys.platform == "win32":
    from gfglock.services.media_foundation import media_facts
else:
    from gfglock.services.media_qt import media_facts

__all__ = ["MediaError", "media_facts"]
