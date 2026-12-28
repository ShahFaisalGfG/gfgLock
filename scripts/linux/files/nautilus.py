"""Encrypt with gfgLock and Decrypt with gfgLock in GNOME Files (needs the python3-nautilus package)."""

import subprocess

from gi.repository import GObject, Nautilus

PROGRAM = "/opt/gfgLock/gfgLock"
ENDINGS = (".gfglock", ".gfgcha", ".gfglck")


class GfgLockMenu(GObject.GObject, Nautilus.MenuProvider):
    """The menu items for the selected files and folders."""

    def get_file_items(self, *args):
        # Nautilus 43 and later passes the files alone; before it, the window came first.
        files = args[-1]
        paths = [file.get_location().get_path() for file in files]
        if not paths or None in paths:  # on a server or in the trash, without a path
            return []
        locked = any(file.is_directory() or file.get_name().lower().endswith(ENDINGS) for file in files)
        plain = any(file.is_directory() or not file.get_name().lower().endswith(ENDINGS) for file in files)
        return ([self._item("encrypt", "Encrypt with gfgLock", paths)] if plain else []) + (
            [self._item("decrypt", "Decrypt with gfgLock", paths)] if locked else [])

    def get_background_items(self, *args):
        return []

    def _item(self, mode, label, paths):
        item = Nautilus.MenuItem(name=f"GfgLock::{mode}", label=label, icon="gfglock")
        item.connect("activate", lambda _item: subprocess.Popen([PROGRAM, mode, *paths], start_new_session=True))
        return item
