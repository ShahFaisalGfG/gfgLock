# run_status.py - what Windows shows and does while files are encrypted or decrypted: the run's progress
# on the taskbar button, and no sleep until it ends (the screen can still turn off)

from __future__ import annotations

import ctypes
import sys
from collections.abc import Callable, Sequence
from typing import Any

from gfglock.services.taskbar import NORMAL, TaskbarProgress

_ES_CONTINUOUS = 0x80000000
_ES_SYSTEM_REQUIRED = 0x00000001


def keep_awake(on: bool) -> None:
    """Stop Windows from sleeping on its own, or let it again."""
    if sys.platform != "win32":
        return
    flags = _ES_CONTINUOUS | (_ES_SYSTEM_REQUIRED if on else 0)
    ctypes.windll.kernel32.SetThreadExecutionState(ctypes.c_uint(flags))


class RunStatus:
    """Follows the tabs' runs (their `busy` and `progress`)."""

    def __init__(self, controllers: Sequence[Any], taskbar: TaskbarProgress | None = None,
                 awake: Callable[[bool], None] = keep_awake) -> None:
        self._controllers = controllers
        self._taskbar = taskbar or TaskbarProgress()
        self._awake = awake
        self._running = False
        for controller in controllers:
            controller.busyChanged.connect(self._update)
            controller.runChanged.connect(self._update)

    def attach(self, hwnd: int) -> None:
        """Show the progress on this window's taskbar button."""
        self._taskbar.attach(hwnd)

    def _update(self) -> None:
        busy = [controller for controller in self._controllers if controller.busy]
        if bool(busy) != self._running:
            self._running = bool(busy)
            self._awake(self._running)
        if busy:
            self._taskbar.update(sum(controller.progress for controller in busy) / len(busy), NORMAL)
        else:
            self._taskbar.update(None)

    def close(self) -> None:
        """Let Windows sleep again and clear the taskbar button."""
        if self._running:
            self._running = False
            self._awake(False)
        self._taskbar.close()
