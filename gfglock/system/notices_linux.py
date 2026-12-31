"""The app's notifications as the desktop's own. On Wayland a program can't place a window in the screen's
corner or keep it from taking the keyboard, so NotificationCard.qml hands its text here and shows its own card
only when the desktop has no notifications.

The calls go through libdbus, which Qt's D-Bus module needs too: PySide can't send the unsigned number
that a notification is known by. The same file is kept in every gfgRoyal app.
"""

import ctypes
import os
import sys
from ctypes import POINTER, byref, c_char_p, c_int, c_int32, c_uint32, c_void_p
from html import escape

from PySide6.QtCore import QObject, QSocketNotifier, Signal, Slot

assert sys.platform != "win32"  # tells pyright whose code this is

_SERVICE = b"org.freedesktop.Notifications"
_PATH = b"/org/freedesktop/Notifications"
_SESSION_BUS = 0
_REPLY, _ERROR, _SIGNAL = 2, 3, 4  # DBUS_MESSAGE_TYPE_...
_STRING, _UINT32, _INT32, _VARIANT, _ARRAY, _ENTRY = (ord(letter) for letter in "suivae")
_ITERATOR = ctypes.c_char * 256  # a DBusMessageIter, which is 72 bytes, with room to spare
_ACTIONS = {"primary", "secondary", "default"}

# Each function's result and arguments; without them ctypes cuts pointers to 32 bits.
_FUNCTIONS = {
    "dbus_bus_get_private": (c_void_p, c_int, c_void_p),
    "dbus_connection_set_exit_on_disconnect": (None, c_void_p, c_uint32),
    "dbus_bus_add_match": (None, c_void_p, c_char_p, c_void_p),
    "dbus_connection_get_unix_fd": (c_uint32, c_void_p, POINTER(c_int)),
    "dbus_connection_send": (c_uint32, c_void_p, c_void_p, POINTER(c_uint32)),
    "dbus_connection_flush": (None, c_void_p),
    "dbus_connection_read_write": (c_uint32, c_void_p, c_int),
    "dbus_connection_pop_message": (c_void_p, c_void_p),
    "dbus_connection_close": (None, c_void_p),
    "dbus_connection_unref": (None, c_void_p),
    "dbus_message_new_method_call": (c_void_p, c_char_p, c_char_p, c_char_p, c_char_p),
    "dbus_message_unref": (None, c_void_p),
    "dbus_message_get_type": (c_int, c_void_p),
    "dbus_message_get_member": (c_char_p, c_void_p),
    "dbus_message_get_reply_serial": (c_uint32, c_void_p),
    "dbus_message_iter_init": (c_uint32, c_void_p, c_void_p),
    "dbus_message_iter_init_append": (None, c_void_p, c_void_p),
    "dbus_message_iter_append_basic": (c_uint32, c_void_p, c_int, c_void_p),
    "dbus_message_iter_open_container": (c_uint32, c_void_p, c_int, c_char_p, c_void_p),
    "dbus_message_iter_close_container": (c_uint32, c_void_p, c_void_p),
    "dbus_message_iter_get_arg_type": (c_int, c_void_p),
    "dbus_message_iter_get_basic": (None, c_void_p, c_void_p),
    "dbus_message_iter_next": (c_uint32, c_void_p),
}


def _library() -> ctypes.CDLL | None:
    try:
        library = ctypes.CDLL("libdbus-1.so.3")
        for name, (result, *arguments) in _FUNCTIONS.items():
            function = getattr(library, name)
            function.restype, function.argtypes = result, arguments
    except (OSError, AttributeError):
        return None
    return library


class DesktopNotices(QObject):
    """Shows notifications and tells what the user did with them. Each has a key, its sender's name for it:
    showing one again replaces it."""

    pressed = Signal(str, str)  # key, and "primary", "secondary", or "default" for the notification itself
    showing = Signal(bool)  # True just before the first one appears, False once none is left
    refused = Signal(str)  # the desktop has no notifications: the app shows this one itself

    def __init__(self, app_name: str, desktop_entry: str, icon: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._app_name, self._desktop_entry, self._icon = app_name, desktop_entry, icon
        self._library = _library()
        self._connection = 0
        self._reader: QSocketNotifier | None = None
        self._sent: dict[int, str] = {}  # keys by the number of the call that waits for its answer
        self._shown: dict[str, int] = {}  # the desktop's numbers by key
        self._any = False

    @Slot(str, str, str, str, str, bool, int, result=bool)
    def show(self, key: str, heading: str, text: str, primary: str, secondary: str, clickable: bool,
             duration_ms: int) -> bool:
        """Show a notification with up to two buttons; False when there is no way to ask the desktop."""
        if not self._connect():
            return False
        actions = []
        for name, label in (("default", self._app_name if clickable else ""), ("primary", primary), ("secondary", secondary)):
            if label:
                actions += [name, label]
        values = [(_STRING, self._app_name), (_UINT32, self._shown.get(key, 0)), (_STRING, self._icon),
                  (_STRING, heading), (_STRING, escape(text, quote=False)), (_ARRAY, actions),
                  (_ENTRY, {"desktop-entry": self._desktop_entry}), (_INT32, duration_ms)]
        self._sent = {number: other for number, other in self._sent.items() if other != key}
        if not self._any:
            self._any = True
            self.showing.emit(True)
        self._sent[self._call(b"Notify", values)] = key
        return True

    @Slot(str)
    def dismiss(self, key: str) -> None:
        """Take a notification back; one that is gone already is left alone."""
        self._sent = {number: other for number, other in self._sent.items() if other != key}
        number = self._shown.pop(key, 0)
        if number:
            self._call(b"CloseNotification", [(_UINT32, number)])
        self._tell()

    @Slot()
    def stop(self) -> None:
        """Take every notification back and leave the bus, as the app ends."""
        for key in list(self._shown):
            self.dismiss(key)
        self._disconnect()

    def _tell(self) -> None:
        if self._any and not self._sent and not self._shown:
            self._any = False
            self.showing.emit(False)

    def _connect(self) -> bool:
        if self._connection:
            return True
        library = self._library
        connection = library.dbus_bus_get_private(_SESSION_BUS, None) if library is not None else None
        if library is None or not connection:
            return False
        library.dbus_connection_set_exit_on_disconnect(connection, 0)
        library.dbus_bus_add_match(connection, b"type='signal',interface='" + _SERVICE + b"'", None)
        descriptor = c_int(-1)
        library.dbus_connection_get_unix_fd(connection, byref(descriptor))
        self._connection = connection
        self._reader = QSocketNotifier(descriptor.value, QSocketNotifier.Type.Read, self)
        self._reader.activated.connect(self._read)
        return True

    def _disconnect(self) -> None:
        if self._reader is not None:
            self._reader.setEnabled(False)
            self._reader.deleteLater()
            self._reader = None
        if self._connection and self._library is not None:
            self._library.dbus_connection_close(self._connection)
            self._library.dbus_connection_unref(self._connection)
        self._connection = 0
        self._shown.clear()
        self._sent.clear()
        self._tell()

    def _call(self, method: bytes, values: list[tuple[int, object]]) -> int:
        """Send a call without waiting for its answer; the call's number."""
        library = self._library
        assert library is not None
        message = library.dbus_message_new_method_call(_SERVICE, _PATH, _SERVICE, method)
        place = _ITERATOR()
        library.dbus_message_iter_init_append(message, place)
        for kind, value in values:
            self._append(place, kind, value)
        number = c_uint32()
        library.dbus_connection_send(self._connection, message, byref(number))
        library.dbus_connection_flush(self._connection)
        library.dbus_message_unref(message)
        return number.value

    def _append(self, place: ctypes.Array, kind: int, value: object) -> None:
        """Add one argument: text, a number, a list of texts, or a dictionary of texts."""
        library = self._library
        assert library is not None
        if isinstance(value, str):
            library.dbus_message_iter_append_basic(place, kind, byref(c_char_p(value.replace("\0", "").encode("utf-8", "replace"))))
        elif isinstance(value, int):
            library.dbus_message_iter_append_basic(place, kind, byref((c_uint32 if kind == _UINT32 else c_int32)(value)))
        elif isinstance(value, dict):
            entries, entry, variant = _ITERATOR(), _ITERATOR(), _ITERATOR()
            library.dbus_message_iter_open_container(place, _ARRAY, b"{sv}", entries)
            for name, text in value.items():
                library.dbus_message_iter_open_container(entries, _ENTRY, None, entry)
                self._append(entry, _STRING, name)
                library.dbus_message_iter_open_container(entry, _VARIANT, b"s", variant)
                self._append(variant, _STRING, text)
                library.dbus_message_iter_close_container(entry, variant)
                library.dbus_message_iter_close_container(entries, entry)
            library.dbus_message_iter_close_container(place, entries)
        elif isinstance(value, list):
            items = _ITERATOR()
            library.dbus_message_iter_open_container(place, _ARRAY, b"s", items)
            for text in value:
                self._append(items, _STRING, text)
            library.dbus_message_iter_close_container(place, items)

    def _read(self) -> None:
        """Take what the desktop sent."""
        library = self._library
        if library is None or not self._connection:
            return
        alive = library.dbus_connection_read_write(self._connection, 0)
        news = []
        while message := library.dbus_connection_pop_message(self._connection):
            news.append((library.dbus_message_get_type(message), library.dbus_message_get_member(message) or b"",
                         library.dbus_message_get_reply_serial(message), self._arguments(message)))
            library.dbus_message_unref(message)
        for kind, member, answered, values in news:
            self._take(kind, member, answered, values)
        if not alive:  # the session ends
            self._disconnect()

    def _arguments(self, message: int) -> list[str | int]:
        library = self._library
        assert library is not None
        found: list[str | int] = []
        place = _ITERATOR()
        more = library.dbus_message_iter_init(message, place)
        while more:
            kind = library.dbus_message_iter_get_arg_type(place)
            if kind == _STRING:
                text = c_char_p()
                library.dbus_message_iter_get_basic(place, byref(text))
                found.append((text.value or b"").decode("utf-8", "replace"))
            elif kind == _UINT32:
                number = c_uint32()
                library.dbus_message_iter_get_basic(place, byref(number))
                found.append(number.value)
            more = library.dbus_message_iter_next(place)
        return found

    def _take(self, kind: int, member: bytes, answered: int, values: list[str | int]) -> None:
        if kind in (_REPLY, _ERROR):
            key = self._sent.pop(answered, None)
            if kind == _ERROR:
                if key is not None:
                    self._tell()
                    self.refused.emit(key)
            elif values and isinstance(values[0], int):  # only Notify answers with a number
                if key is None:  # taken back before the desktop had shown it
                    self._call(b"CloseNotification", [(_UINT32, values[0])])
                else:
                    self._shown[key] = values[0]
            return
        if kind != _SIGNAL or not values:
            return
        key = next((name for name, number in self._shown.items() if number == values[0]), None)
        if key is None:
            return  # another program's
        if member == b"ActivationToken":  # lets the app's window come to the front; Qt reads it from here
            os.environ["XDG_ACTIVATION_TOKEN"] = str(values[1])
        elif member == b"ActionInvoked" and values[1] in _ACTIONS:
            self.dismiss(key)
            self.pressed.emit(key, str(values[1]))
        elif member == b"NotificationClosed":
            del self._shown[key]
            self._tell()
