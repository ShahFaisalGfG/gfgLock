# system - everything gfgLock asks of the operating system, with a Windows and a Linux side
#
# The rest of the code calls these names and never looks at the platform itself:
#   files:     check_removable, rename_new, sync_folder, copy_download_mark, keep_rights,
#              open_unbuffered, private_folder, skip_indexing, name_length, name_problem,
#              clean_name, protected_folders, is_system_file, is_system_folder
#   memory:    available_memory, drive_of, program_environment, launch_arguments
#   marks:     Mark (a name some process holds; it goes with the process), hold_app_marks, release_app_marks
#   processes: hold_process, process_of, let_go, is_running, started_at, parent_of, program_of, HELPERS
#   folders:   local_folder, settings_folder
#   program:   note_program (where Media Downloader finds a gfgLock that no installer put there)
# windows.py and linux.py define the same names; both use the standard library only, as gfgLock's
# command line does. What needs Qt is in desktop.py, and the channel between two launches in channel.py.

from __future__ import annotations

import sys

if sys.platform == "win32":
    from gfglock.system.windows import (HELPERS, Mark, available_memory, check_removable, clean_name,
                                        copy_download_mark, drive_of, hold_app_marks, hold_process, is_running,
                                        is_system_file, is_system_folder, keep_rights, launch_arguments, let_go,
                                        local_folder, name_length, name_problem, note_program, open_unbuffered, parent_of,
                                        private_folder, process_of, program_environment, program_of,
                                        protected_folders, release_app_marks, rename_new, settings_folder,
                                        skip_indexing, started_at, sync_folder, window_program)
else:
    from gfglock.system.linux import (HELPERS, Mark, available_memory, check_removable, clean_name,
                                      copy_download_mark, drive_of, hold_app_marks, hold_process, is_running,
                                      is_system_file, is_system_folder, keep_rights, launch_arguments, let_go,
                                      local_folder, name_length, name_problem, note_program, open_unbuffered, parent_of,
                                      private_folder, process_of, program_environment, program_of,
                                      protected_folders, release_app_marks, rename_new, settings_folder,
                                      skip_indexing, started_at, sync_folder, window_program)

ON_WINDOWS = sys.platform == "win32"
# How messages name the system's own parts.
SYSTEM_NAME = "Windows" if ON_WINDOWS else "Linux"
FILE_MANAGER = "File Explorer" if ON_WINDOWS else "the file manager"
TRASH = "Recycle Bin" if ON_WINDOWS else "trash"

__all__ = ["FILE_MANAGER", "ON_WINDOWS", "SYSTEM_NAME", "TRASH", "HELPERS", "Mark", "available_memory",
           "check_removable", "clean_name", "copy_download_mark", "drive_of", "hold_app_marks", "hold_process",
           "is_running", "is_system_file", "is_system_folder", "keep_rights", "launch_arguments", "let_go",
           "local_folder", "name_length", "name_problem", "note_program", "open_unbuffered", "parent_of", "private_folder",
           "process_of", "program_environment", "program_of", "protected_folders", "release_app_marks",
           "rename_new", "settings_folder", "skip_indexing", "started_at", "sync_folder", "window_program"]
