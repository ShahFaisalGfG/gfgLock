# desktop.py - what gfgLock's window asks of the desktop, with a Windows and a Linux side
#
#   open_path(path)        open a file or folder with its usual program; OSError when it can't
#   open_apart(path)       the same through another process, for a file this process serves itself
#   show_in_folder(path)   the file manager, with the file selected
#   choose_app(path)       the system's list of apps to open a file with (only where CHOOSES_APPS)
#   print_file(path)       print a text file; OSError without a printer
#   system_theme()         "light" or "dark"
#   animations_on()        False when the user turned animations off
#   caps_lock_on()
#   keep_awake(on)         no sleep while a run goes on
#   SessionWatcher(call)   calls back when the screen locks, the user signs out, or the PC goes to sleep
#   QuitSignals(quit)      closes the app the usual way when the system asks it to end
# Unlike the rest of the package, these may use Qt: only the window needs them.

from __future__ import annotations

import sys

if sys.platform == "win32":
    from gfglock.system.desktop_windows import (CHOOSES_APPS, QuitSignals, SessionWatcher, animations_on, caps_lock_on, choose_app,
                                                keep_awake, open_apart, open_path, print_file, show_in_folder,
                                                system_theme)
else:
    from gfglock.system.desktop_linux import (CHOOSES_APPS, QuitSignals, SessionWatcher, animations_on, caps_lock_on, choose_app,
                                              keep_awake, open_apart, open_path, print_file, show_in_folder,
                                              system_theme)

__all__ = ["CHOOSES_APPS", "QuitSignals", "SessionWatcher", "animations_on", "caps_lock_on", "choose_app", "keep_awake",
           "open_apart", "open_path", "print_file", "show_in_folder", "system_theme"]
