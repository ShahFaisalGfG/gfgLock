# secret_clipboard.py - copy a secret (a vault's recovery key) without leaving it on the clipboard
#
# The same file is in gfgLock and gfgRoyal Media Downloader; keep the copies identical. Windows is told to
# keep the text out of the clipboard history and off the user's other devices, KDE to keep it out of its
# history. The text goes after CLEAR_AFTER_S, or with the app, unless something else was copied since.

from __future__ import annotations

from PySide6.QtCore import QMimeData, QObject, QTimer
from PySide6.QtGui import QGuiApplication

CLEAR_AFTER_S = 120

# Windows reads the first by its presence, and the other two as a DWORD of 0 ("no").
_WINDOWS = ("ExcludeClipboardContentFromMonitorProcessing", "CanIncludeInClipboardHistory", "CanUploadToCloudClipboard")


class SecretClipboard(QObject):
    """Puts one secret at a time on the clipboard and takes it off again."""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._text = ""
        self._timer = QTimer(self, singleShot=True, interval=CLEAR_AFTER_S * 1000)
        self._timer.timeout.connect(self.clear)

    def copy(self, text: str) -> None:
        """Copy the secret, marked as one."""
        data = QMimeData()
        data.setText(text)
        for name in _WINDOWS:
            data.setData(f'application/x-qt-windows-mime;value="{name}"', bytes(4))
        data.setData("x-kde-passwordManagerHint", b"secret")
        QGuiApplication.clipboard().setMimeData(data)
        self._text = text
        self._timer.start()

    def clear(self) -> None:
        """Empty the clipboard if the secret is still on it."""
        text, self._text = self._text, ""
        self._timer.stop()
        if text and QGuiApplication.clipboard().text() == text:
            QGuiApplication.clipboard().clear()


__all__ = ["CLEAR_AFTER_S", "SecretClipboard"]
