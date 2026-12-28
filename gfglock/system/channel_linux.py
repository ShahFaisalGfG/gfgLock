# channel_linux.py - the Linux side of gfglock.system.channel: a socket in this user's runtime folder

from __future__ import annotations

import fcntl
import os
import select
import socket
import struct
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager

assert sys.platform != "win32"  # tells pyright whose code this is

from gfglock.system.linux import runtime_folder

_CREDENTIALS = struct.Struct("3i")  # struct ucred: process, user, group
_LOCK_STEP_S = 0.05


def address(prefix: str) -> str:
    """The path of this user's socket; the folder it is in is closed to everyone else."""
    return os.path.join(runtime_folder(), f"{prefix}.socket")


def own_account() -> str:
    return str(os.geteuid())


def _credentials(sock: socket.socket) -> tuple[int, int]:
    """(process, user) at the other end; the kernel noted them as the connection was made."""
    pid, uid, _gid = _CREDENTIALS.unpack(sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, _CREDENTIALS.size))
    return pid, uid


@contextmanager
def _borrowed(handle: int) -> Iterator[socket.socket]:
    """A socket object on a handle that stays its owner's."""
    sock = socket.socket(fileno=os.dup(handle))
    try:
        yield sock
    finally:
        sock.close()


def peer_account(handle: int) -> str:
    """The account at the other end of a socket, or "" if unknown."""
    try:
        with _borrowed(handle) as sock:
            return str(_credentials(sock)[1])
    except OSError:
        return ""


def peer_process(handle: int) -> int:
    """The id of the process at the other end of a socket, or 0 if unknown."""
    try:
        with _borrowed(handle) as sock:
            return _credentials(sock)[0]
    except OSError:
        return 0


def peer_waits(handle: int) -> bool:
    """True while the other end, whose data has all been read, is still connected."""
    poller = select.poll()
    poller.register(handle, select.POLLRDHUP)
    return not poller.poll(0)


class Connection:
    """This end of a connection to the window."""

    def __init__(self, sock: socket.socket) -> None:
        self._sock = sock

    def owner(self) -> str:
        """The account whose process serves it."""
        return str(_credentials(self._sock)[1])

    def send(self, data: bytes, deadline: float) -> bool:
        """Send all of it before the deadline (time.monotonic()); False when that didn't work."""
        try:
            self._sock.settimeout(max(0.001, deadline - time.monotonic()))
            self._sock.sendall(data)
            return True
        except OSError:
            return False

    def receive(self, limit: int, deadline: float) -> bytes:
        """What comes next, at most `limit` bytes; b"" when the other end closed or time ran out."""
        try:
            self._sock.settimeout(max(0.001, deadline - time.monotonic()))
            return self._sock.recv(limit)
        except OSError:
            return b""

    def close(self) -> None:
        self._sock.close()


def connect(path: str, timeout_ms: int) -> Connection | None:
    """A connection to the window listening there, or None when there is none."""
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock.settimeout(timeout_ms / 1000)
        sock.connect(path)
        return Connection(sock)
    except OSError:
        sock.close()
        return None


@contextmanager
def alone(name: str, timeout_ms: int) -> Iterator[bool]:
    """Hold a name nobody else of this user holds meanwhile, waiting for whoever has it; False when the wait
    was too long."""
    handle = os.open(os.path.join(runtime_folder(), f"{name}.lock"), os.O_CREAT | os.O_RDWR | os.O_CLOEXEC, 0o600)
    deadline = time.monotonic() + timeout_ms / 1000
    try:
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                owned = True
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    owned = False
                    break
                time.sleep(_LOCK_STEP_S)
        yield owned
    finally:
        os.close(handle)


def clear_address(path: str) -> None:
    """Remove the socket of a window that ended by force: nobody can listen there while its file stays."""
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass


def may_come_forward() -> None:
    """The desktop decides which window comes to the front."""
