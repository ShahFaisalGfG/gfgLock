# notifier.py - desktop notifications, shown by the main window's NotificationCard

from PySide6.QtCore import QObject, Signal


class Notifications(QObject):
    """gfgLock's desktop notifications; main.qml shows each one on its NotificationCard, which sits at
    the bottom-right of the screen the window is on, above other windows."""

    # A notification: its heading and its text.
    posted = Signal(str, str)


_notifications: Notifications | None = None


def notifications() -> Notifications:
    """The app's one Notifications object (AppController makes it first, on the GUI thread)."""
    global _notifications
    if _notifications is None:
        _notifications = Notifications()
    return _notifications


def notify(title: str, body: str) -> None:
    """Show a desktop notification on the main window's card."""
    notifications().posted.emit(title, body)
