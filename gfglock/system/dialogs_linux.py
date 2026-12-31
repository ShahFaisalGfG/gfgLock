"""The desktop's own file dialogs. Qt takes them from a plugin of the desktop's, which a packaged app doesn't
have for KDE and others, and shows a plain list of its own instead. The desktop portal opens the right dialog
on every desktop. The same file is kept in every gfgRoyal app that asks for files.
"""

import sys

from PySide6.QtDBus import QDBus, QDBusConnection, QDBusMessage

assert sys.platform != "win32"  # tells pyright whose code this is

_CONNECTION = "gfgroyal-dialogs"
_PORTAL = "org.freedesktop.portal.Desktop"
_PORTAL_PATH = "/org/freedesktop/portal/desktop"
_FILE_CHOOSER = "org.freedesktop.portal.FileChooser"
_CHOOSES_FOLDERS = 3  # the first version that does
_ANSWER_MS = 1000


def _portal_version() -> int:
    """The version of the portal's file dialog; 0 without one. It uses a connection of its own, as the
    shared one may only be made after the app object."""
    bus = QDBusConnection.connectToBus(QDBusConnection.BusType.SessionBus, _CONNECTION)
    try:
        question = QDBusMessage.createMethodCall(_PORTAL, _PORTAL_PATH, "org.freedesktop.DBus.Properties", "Get")
        question.setArguments([_FILE_CHOOSER, "version"])
        answer = bus.call(question, QDBus.CallMode.Block, _ANSWER_MS)
        if answer.type() != QDBusMessage.MessageType.ReplyMessage:
            return 0
        value = answer.arguments()[0]
        return int(value.variant() if hasattr(value, "variant") else value)
    finally:
        del bus
        QDBusConnection.disconnectFromBus(_CONNECTION)


def dialog_arguments() -> list[str]:
    """What to add to the app object's arguments. An environment variable would do the same, but every
    program the app starts would get it too."""
    return ["-platformtheme", "xdgdesktopportal"] if _portal_version() >= _CHOOSES_FOLDERS else []
