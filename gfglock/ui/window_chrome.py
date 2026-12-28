# window_chrome.py - the Windows 11 frame for the app's QML windows: Mica, the native shadow and
# rounded corners, Snap Layouts on Maximize, and Windows' own moving, resizing, and maximizing
#
# Every AppWindow keeps Qt.FramelessWindowHint (Qt draws no frame) and calls attach(). The window
# then gets the frame styles back (WS_THICKFRAME, WS_CAPTION, WS_MINIMIZEBOX, WS_MAXIMIZEBOX), so
# DWM draws its shadow and rounded corners and Windows snaps, maximizes, and animates it, while
# this filter answers:
#   WM_NCCALCSIZE  the whole window is client area; a maximized window is inset by the frame that
#                  Windows pushes past the screen's edge, and leaves a pixel for a hidden taskbar;
#   WM_NCHITTEST   the resize edges, the caption (the title bar minus its buttons), and HTMAXBUTTON
#                  over Maximize, which is what makes Windows 11 show Snap Layouts there;
#   the non-client mouse messages over HTMAXBUTTON, whose hover, press, and click go to QML.
# Mica is DWMWA_SYSTEMBACKDROP_TYPE behind a transparent QML window, on Windows 11 22H2 and later
# with Transparency effects on; elsewhere the window keeps its solid background. Nothing here runs
# off Windows or on Qt's offscreen platform (tests), where QML keeps drawing its own title bar.

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes
from dataclasses import dataclass, field
from typing import Any

from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication, QObject, QRectF, Property, Signal, Slot
from PySide6.QtGui import QGuiApplication, QWindow

from gfglock.utils.logging import write_log

_GWL_STYLE = -16
_WS_THICKFRAME = 0x00040000
_WS_CAPTION = 0x00C00000
_WS_MINIMIZEBOX = 0x00020000
_WS_MAXIMIZEBOX = 0x00010000
_WS_SYSMENU = 0x00080000

_WM_NCCALCSIZE = 0x0083
_WM_NCHITTEST = 0x0084
_WM_NCMOUSEMOVE = 0x00A0
_WM_NCLBUTTONDOWN = 0x00A1
_WM_NCLBUTTONUP = 0x00A2
_WM_NCLBUTTONDBLCLK = 0x00A3
_WM_NCMOUSELEAVE = 0x02A2
_WM_MOUSEMOVE = 0x0200

_HTCLIENT, _HTCAPTION, _HTMAXBUTTON = 1, 2, 9
_HTLEFT, _HTRIGHT, _HTTOP, _HTTOPLEFT, _HTTOPRIGHT = 10, 11, 12, 13, 14
_HTBOTTOM, _HTBOTTOMLEFT, _HTBOTTOMRIGHT = 15, 16, 17

_SM_CXSIZEFRAME, _SM_CYSIZEFRAME, _SM_CXPADDEDBORDER = 32, 33, 92
_SWP_FRAMECHANGED = 0x0020
_SWP_NOMOVE, _SWP_NOSIZE, _SWP_NOZORDER, _SWP_NOACTIVATE = 0x0002, 0x0001, 0x0004, 0x0010
_SW_MAXIMIZE, _SW_RESTORE = 3, 9
_TME_LEAVE, _TME_NONCLIENT = 0x00000002, 0x00000010

_DWMWA_USE_IMMERSIVE_DARK_MODE = 20
_DWMWA_SYSTEMBACKDROP_TYPE = 38
_DWMSBT_MAINWINDOW = 2  # Mica
_MICA_BUILD = 22621  # Windows 11 22H2, the first with DWMWA_SYSTEMBACKDROP_TYPE

_ABM_GETSTATE, _ABM_GETAUTOHIDEBAREX = 0x00000004, 0x0000000B
_ABS_AUTOHIDE = 0x0000001
_ABE_LEFT, _ABE_TOP, _ABE_RIGHT, _ABE_BOTTOM = 0, 1, 2, 3
_MONITOR_DEFAULTTONEAREST = 2

# How far in from each edge a press starts a resize (logical pixels), where no frame is drawn.
RESIZE_BORDER = 6


class _MSG(ctypes.Structure):
    _fields_ = [("hwnd", wintypes.HWND), ("message", wintypes.UINT), ("wParam", wintypes.WPARAM),
                ("lParam", wintypes.LPARAM), ("time", wintypes.DWORD), ("pt", wintypes.POINT)]


class _NCCALCSIZE_PARAMS(ctypes.Structure):
    _fields_ = [("rgrc", wintypes.RECT * 3), ("lppos", ctypes.c_void_p)]


class _MARGINS(ctypes.Structure):
    _fields_ = [("left", ctypes.c_int), ("right", ctypes.c_int), ("top", ctypes.c_int), ("bottom", ctypes.c_int)]


class _TRACKMOUSEEVENT(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("dwFlags", wintypes.DWORD), ("hwndTrack", wintypes.HWND),
                ("dwHoverTime", wintypes.DWORD)]


class _APPBARDATA(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("hWnd", wintypes.HWND), ("uCallbackMessage", wintypes.UINT),
                ("uEdge", wintypes.UINT), ("rc", wintypes.RECT), ("lParam", wintypes.LPARAM)]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD)]


@dataclass
class _Frame:
    """What hit-testing needs to know about one window, in its logical pixels."""

    window: QWindow
    caption: float = 0.0
    buttons: list[QRectF] = field(default_factory=list)  # in the caption, but clicked, not dragged
    maximize: QRectF = field(default_factory=QRectF)
    hovered: bool = False
    pressed: bool = False


def supported() -> bool:
    """True where the native frame can be used: Windows, on a real screen (not Qt's offscreen platform)."""
    return sys.platform == "win32" and QGuiApplication.platformName() == "windows"


def _windows_build() -> int:
    return sys.getwindowsversion().build if sys.platform == "win32" else 0


def _transparency_effects() -> bool:
    """Windows' Settings > Personalization > Colors > Transparency effects."""
    if sys.platform != "win32":
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            value, _ = winreg.QueryValueEx(key, "EnableTransparency")
        return value != 0
    except OSError:
        return True


def mica_available() -> bool:
    """True when windows can show Mica: Windows 11 22H2 or later with Transparency effects on."""
    return supported() and _windows_build() >= _MICA_BUILD and _transparency_effects()


def hit_test(x: float, y: float, width: float, height: float, resizable: bool, caption: float,
             buttons: list[QRectF], maximize: QRectF) -> int:
    """What Windows should treat the point (in the window's logical pixels) as: a resize edge (only
    while `resizable`), Maximize, the caption (the title bar's height minus its buttons), or content."""
    if resizable:
        left, right = x < RESIZE_BORDER, x >= width - RESIZE_BORDER
        top, bottom = y < RESIZE_BORDER, y >= height - RESIZE_BORDER
        edges = {(True, True, False, False): _HTTOPLEFT, (True, False, True, False): _HTTOPRIGHT,
                 (False, True, False, True): _HTBOTTOMLEFT, (False, False, True, True): _HTBOTTOMRIGHT,
                 (False, True, False, False): _HTLEFT, (False, False, True, False): _HTRIGHT,
                 (True, False, False, False): _HTTOP, (False, False, False, True): _HTBOTTOM}
        edge = edges.get((top, left, right, bottom))
        if edge is not None:
            return edge
    if not maximize.isEmpty() and maximize.contains(x, y):
        return _HTMAXBUTTON
    if y < caption and not any(button.contains(x, y) for button in buttons):
        return _HTCAPTION
    return _HTCLIENT


class WindowChrome(QObject, QAbstractNativeEventFilter):
    """The native frame for every attached window; QML reads `active`, `mica`, and the Maximize
    button's state, and tells it where the title bar and its buttons are."""

    changed = Signal()
    # Maximize's hover and press while Windows owns it (HTMAXBUTTON): (window, hovered, pressed).
    maximizeButton = Signal(QObject, bool, bool)

    _user32: Any  # Windows only
    _dwm: Any

    def __init__(self, parent: QObject | None = None) -> None:
        QObject.__init__(self, parent)
        QAbstractNativeEventFilter.__init__(self)
        self._frames: dict[int, _Frame] = {}
        self._active = supported()
        self._mica = mica_available()
        if self._active and sys.platform == "win32":
            self._user32 = ctypes.windll.user32
            self._dwm = ctypes.windll.dwmapi
            self._user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
            self._user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
            self._user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
            self._user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
            self._user32.MonitorFromWindow.restype = wintypes.HMONITOR
            self._user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
            app = QCoreApplication.instance()
            if app is not None:
                app.installNativeEventFilter(self)

    # ── QML ───────────────────────────────────────────────────────────

    @Property(bool, notify=changed)
    def active(self) -> bool:
        """True when Windows draws the frame: QML then drops its own border and resize handles."""
        return self._active

    @Property(bool, notify=changed)
    def mica(self) -> bool:
        """True when windows show Mica: QML then leaves the window's background transparent."""
        return self._mica

    @Slot(QObject)
    def attach(self, window: QObject) -> None:
        """Give a window the native frame: whenever it opens, as a closed one comes back as a new native
        window, and after its flags change, which resets its styles."""
        if not self._active or not isinstance(window, QWindow):
            return
        hwnd = int(window.winId())
        if hwnd not in self._frames:
            before = next((key for key, frame in self._frames.items() if frame.window is window), None)
            frame = _Frame(window) if before is None else self._frames.pop(before)
            self._frames[hwnd] = frame
            if before is None:
                window.destroyed.connect(lambda _=None: self._forget(frame))
        style = self._user32.GetWindowLongPtrW(hwnd, _GWL_STYLE)
        # No WS_SYSMENU: with it, DWM draws its own minimize, maximize, and close buttons into the
        # extended frame, under the window's.
        wanted = (style | _WS_THICKFRAME | _WS_CAPTION | _WS_MINIMIZEBOX | _WS_MAXIMIZEBOX) & ~_WS_SYSMENU
        # Read as a property: transientParent() ties the owner's Python object to this window, and a
        # window that destroys itself on closing (Preferences, say) would take the owner's with it.
        if window.property("transientParent") is not None:
            wanted &= ~_WS_MINIMIZEBOX  # Windows would shrink it to a stub of a title bar
        if wanted != style:
            self._user32.SetWindowLongPtrW(hwnd, _GWL_STYLE, wanted)
        if self._mica:
            margins = _MARGINS(-1, -1, -1, -1)
            self._dwm.DwmExtendFrameIntoClientArea(wintypes.HWND(hwnd), ctypes.byref(margins))
            backdrop = ctypes.c_int(_DWMSBT_MAINWINDOW)
            self._dwm.DwmSetWindowAttribute(wintypes.HWND(hwnd), _DWMWA_SYSTEMBACKDROP_TYPE,
                                            ctypes.byref(backdrop), ctypes.sizeof(backdrop))
        # Windows works the client area out again with the new styles.
        self._user32.SetWindowPos(hwnd, None, 0, 0, 0, 0, _SWP_FRAMECHANGED | _SWP_NOMOVE | _SWP_NOSIZE
                                  | _SWP_NOZORDER | _SWP_NOACTIVATE)

    def _forget(self, gone: _Frame) -> None:
        self._frames = {hwnd: frame for hwnd, frame in self._frames.items() if frame is not gone}

    @Slot(QObject, bool)
    def setDark(self, window: QObject, dark: bool) -> None:
        """Mica and the window's frame follow the app's light or dark theme."""
        if not self._active or not isinstance(window, QWindow):
            return
        value = ctypes.c_int(1 if dark else 0)
        self._dwm.DwmSetWindowAttribute(wintypes.HWND(int(window.winId())), _DWMWA_USE_IMMERSIVE_DARK_MODE,
                                        ctypes.byref(value), ctypes.sizeof(value))

    @Slot(QObject, float, list, QRectF)
    def setTitleBar(self, window: QObject, caption: float, buttons: list, maximize: QRectF) -> None:
        """Where the window's title bar ends, its buttons (clicked, not dragged), and Maximize, in the
        window's logical pixels."""
        if not self._active or not isinstance(window, QWindow):
            return
        frame = self._frames.get(int(window.winId()))
        if frame is not None:
            frame.caption = caption
            frame.buttons = [QRectF(rect) for rect in buttons]
            frame.maximize = QRectF(maximize)

    @Slot(QObject)
    def toggleMaximize(self, window: QObject) -> None:
        """Maximize or restore the window the way Windows does (with its animation)."""
        if self._active and isinstance(window, QWindow):
            hwnd = int(window.winId())
            self._user32.ShowWindow(hwnd, _SW_RESTORE if self._user32.IsZoomed(hwnd) else _SW_MAXIMIZE)

    # ── Windows messages ──────────────────────────────────────────────

    def nativeEventFilter(self, event_type, message):  # noqa: N802 - Qt's name
        if event_type not in (b"windows_generic_MSG", "windows_generic_MSG"):
            return False, 0
        msg = _MSG.from_address(int(message))
        frame = self._frames.get(int(msg.hwnd or 0))
        if frame is None:
            return False, 0
        try:
            if msg.message == _WM_NCCALCSIZE and msg.wParam:
                self._calc_size(msg)
                return True, 0
            if msg.message == _WM_NCHITTEST:
                return True, self._hit_test(frame, msg)
            return self._maximize_mouse(frame, msg)
        except (OSError, ValueError) as error:  # never let an exception reach the window procedure
            write_log(f"The window frame couldn't handle message {msg.message:#x}: {error}", "critical")
            return False, 0

    def _calc_size(self, msg: _MSG) -> None:
        """The client area is the whole window; a maximized one is inset by the frame that hangs off the
        screen, and gives a hidden taskbar one pixel to be revealed from."""
        if not self._user32.IsZoomed(msg.hwnd):
            return
        params = _NCCALCSIZE_PARAMS.from_address(msg.lParam)
        rect = params.rgrc[0]
        dpi = self._user32.GetDpiForWindow(msg.hwnd) or 96
        pad = self._user32.GetSystemMetricsForDpi(_SM_CXPADDEDBORDER, dpi)
        rect.left += self._user32.GetSystemMetricsForDpi(_SM_CXSIZEFRAME, dpi) + pad
        rect.right -= self._user32.GetSystemMetricsForDpi(_SM_CXSIZEFRAME, dpi) + pad
        rect.top += self._user32.GetSystemMetricsForDpi(_SM_CYSIZEFRAME, dpi) + pad
        rect.bottom -= self._user32.GetSystemMetricsForDpi(_SM_CYSIZEFRAME, dpi) + pad
        edge = self._hidden_taskbar_edge(msg.hwnd)
        if edge == _ABE_BOTTOM:
            rect.bottom -= 1
        elif edge == _ABE_TOP:
            rect.top += 1
        elif edge == _ABE_LEFT:
            rect.left += 1
        elif edge == _ABE_RIGHT:
            rect.right -= 1
        params.rgrc[0] = rect

    def _hidden_taskbar_edge(self, hwnd: int) -> int:
        """The edge of this window's screen where a hidden (auto-hide) taskbar waits, or -1."""
        if sys.platform != "win32":
            return -1
        shell32 = ctypes.windll.shell32
        data = _APPBARDATA(cbSize=ctypes.sizeof(_APPBARDATA))
        if not shell32.SHAppBarMessage(_ABM_GETSTATE, ctypes.byref(data)) & _ABS_AUTOHIDE:
            return -1
        info = _MONITORINFO(cbSize=ctypes.sizeof(_MONITORINFO))
        self._user32.GetMonitorInfoW(self._user32.MonitorFromWindow(hwnd, _MONITOR_DEFAULTTONEAREST), ctypes.byref(info))
        for edge in (_ABE_BOTTOM, _ABE_TOP, _ABE_LEFT, _ABE_RIGHT):
            data = _APPBARDATA(cbSize=ctypes.sizeof(_APPBARDATA), uEdge=edge, rc=info.rcMonitor)
            if shell32.SHAppBarMessage(_ABM_GETAUTOHIDEBAREX, ctypes.byref(data)):
                return edge
        return -1

    def _hit_test(self, frame: _Frame, msg: _MSG) -> int:
        """What is under the pointer: a resize edge, Maximize, the caption, or the window's content."""
        if frame.window.visibility() == QWindow.Visibility.FullScreen:
            return _HTCLIENT  # the player's full screen: no edges, no caption
        rect = wintypes.RECT()
        self._user32.GetWindowRect(msg.hwnd, ctypes.byref(rect))
        x = ctypes.c_short(msg.lParam & 0xFFFF).value - rect.left
        y = ctypes.c_short((msg.lParam >> 16) & 0xFFFF).value - rect.top
        ratio = frame.window.devicePixelRatio() or 1.0
        resizable = not self._user32.IsZoomed(msg.hwnd) and frame.window.minimumSize() != frame.window.maximumSize()
        return hit_test(x / ratio, y / ratio, (rect.right - rect.left) / ratio, (rect.bottom - rect.top) / ratio,
                        resizable, frame.caption, frame.buttons, frame.maximize)

    def _maximize_mouse(self, frame: _Frame, msg: _MSG) -> tuple[bool, int]:
        """Hover, press, and click on Maximize, which Windows owns while it is HTMAXBUTTON."""
        over = msg.wParam == _HTMAXBUTTON
        if msg.message == _WM_NCMOUSEMOVE:
            if over and not frame.hovered:
                track = _TRACKMOUSEEVENT(ctypes.sizeof(_TRACKMOUSEEVENT), _TME_LEAVE | _TME_NONCLIENT, msg.hwnd, 0)
                self._user32.TrackMouseEvent(ctypes.byref(track))
            self._set_maximize(frame, over, frame.pressed and over)
            return (True, 0) if over else (False, 0)
        if msg.message in (_WM_NCMOUSELEAVE, _WM_MOUSEMOVE):
            self._set_maximize(frame, False, False)
            return False, 0
        if msg.message in (_WM_NCLBUTTONDOWN, _WM_NCLBUTTONDBLCLK) and over:
            self._set_maximize(frame, True, True)
            return True, 0  # Windows would otherwise draw and run its own old-style button
        if msg.message == _WM_NCLBUTTONUP and over:
            clicked = frame.pressed
            self._set_maximize(frame, True, False)
            if clicked:
                self.toggleMaximize(frame.window)
            return True, 0
        return False, 0

    def _set_maximize(self, frame: _Frame, hovered: bool, pressed: bool) -> None:
        if (hovered, pressed) != (frame.hovered, frame.pressed):
            frame.hovered, frame.pressed = hovered, pressed
            self.maximizeButton.emit(frame.window, hovered, pressed)
