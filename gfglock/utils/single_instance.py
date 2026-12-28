# single_instance.py - one gfgLock window per user session; later launches hand their files to it
#
# The first launch listens on a local channel (gfglock/system/channel.py: a named pipe, or a socket on Linux). A later launch connects, sends its request as one line
# of JSON, and exits once the window answers "OK"; with no answer within _ANSWER_MS it opens its own
# window, so its files are never lost. The window answers at once but holds the requests until it
# has loaded (attach()), and drops a request whose sender stopped waiting, which has already opened
# the files itself.
# Two launches can find nobody listening at the same time, so channel.alone turns "try to send,
# else listen" into one step: simultaneous launches (several files opened with Enter) end with one
# window. The channel is this user's own, only this user may connect, and a sender writes only to
# one served by its own account, so another account can't take the name and read the paths.
#
# The command line also asks the window about vaults over the same channel (utils/app_pipe.py):
# one {"vault": {...}} line, answered with one JSON line once the work is done (unlocking runs
# Argon2id and mounts the drive), never with "OK". Those requests don't bring the window forward. Each
# is handed on with "asker", the id of the process that sent it, whatever the line itself says.

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from functools import partial
from typing import Any

import shiboken6
from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from gfglock.core.locks import hold_app_mutexes, release_app_mutexes
from gfglock.system import channel
from gfglock.utils.app_pipe import APP_PREFIX, BACKGROUND_MODE, left_ms, own_account
from gfglock.utils.logging import write_log

__all__ = ["BACKGROUND_MODE", "LaunchRequest", "SingleInstance", "hold_app_mutexes", "release_app_mutexes"]

_CONNECT_MS = 2000
_ANSWER_MS = 10_000      # how long a later launch waits for the window to take its request
_LOCK_MS = 30_000        # longer than one sender holds the lock: connect + _ANSWER_MS
_ACK_WRITE_MS = 1000
_ACK = b"OK\n"
# The second is what a socket gives whose window ended by force.
_NOBODY_LISTENS = (QLocalSocket.LocalSocketError.ServerNotFoundError, QLocalSocket.LocalSocketError.ConnectionRefusedError)


@dataclass(frozen=True)
class LaunchRequest:
    """What one launch asks for: a mode, the existing paths it was given, and a notice to show ("" if none)."""

    mode: str = ""
    paths: tuple[str, ...] = ()
    notice: str = ""

    def encode(self) -> bytes:
        """The request as one line of JSON (json.dumps escapes any newline inside a value)."""
        return json.dumps({"mode": self.mode, "paths": list(self.paths), "notice": self.notice}).encode("utf-8") + b"\n"

    @classmethod
    def decode(cls, line: bytes) -> LaunchRequest:
        """Parse a line written by encode(); raises ValueError for anything else."""
        payload = json.loads(line)
        if not isinstance(payload, dict):
            raise ValueError("the message is not a JSON object")
        mode, paths, notice = payload.get("mode", ""), payload.get("paths", []), payload.get("notice", "")
        if not (isinstance(mode, str) and isinstance(notice, str) and isinstance(paths, list)
                and all(isinstance(path, str) for path in paths)):
            raise ValueError("the message has fields of the wrong type")
        return cls(mode, tuple(paths), notice)


class SingleInstance(QObject):
    """Routes later launches to the first gfgLock window of this user session."""

    # A later launch's files, as (mode, paths).
    filesReceived = Signal(str, list)
    # Every later launch, with or without files: the window comes to the front.
    activationRequested = Signal()
    # A message a later launch has for the user (paths it couldn't find, say).
    noticeReceived = Signal(str)
    # A vault request from the command line: (request, reply), where reply(answer) sends one JSON answer.
    vaultRequested = Signal(dict, object)
    # A later launch waits for attach(): a gfgLock without a window opens one now.
    windowWanted = Signal()

    def __init__(self, prefix: str = APP_PREFIX, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._account = own_account()
        self._address = channel.address(prefix)
        self._launch_name = f"{prefix}-instance"
        self._server: QLocalServer | None = None
        self._inboxes: dict[QLocalSocket, bytearray] = {}
        self._pending: list[LaunchRequest] = []
        self._pending_vault: list[tuple[dict, Any]] = []
        self._attached = False
        self._takes_vaults = False

    def try_forward(self, request: LaunchRequest) -> bool:
        """Hand the launch to the open gfgLock window and return True, or return False to open a window.

        With no window to hand it to, this process starts listening for later launches.
        """
        with channel.alone(self._launch_name, _LOCK_MS) as alone:
            if not alone:
                write_log("Another gfgLock launch takes long; going on without waiting for it", "critical")
            sock = QLocalSocket()
            sock.connectToServer(self._address)
            if not sock.waitForConnected(_CONNECT_MS):
                if sock.error() in _NOBODY_LISTENS:
                    channel.clear_address(self._address)
                    self._listen()
                else:
                    write_log(f"The open gfgLock window can't be reached ({sock.errorString()}); "
                              "opening a new window", "critical")
                return False
            try:
                return self._send(sock, request)
            finally:
                sock.abort()

    def attach(self) -> None:
        """Deliver the launches that arrived while the window was loading, in order, then each as it comes."""
        self._attached = True
        pending, self._pending = self._pending, []
        for request in pending:
            self._deliver(request)
        self.attach_vaults()

    def attach_vaults(self) -> None:
        """Hand on vault requests, those that waited first; launches still wait for attach()."""
        self._takes_vaults = True
        vault_pending, self._pending_vault = self._pending_vault, []
        for payload, reply in vault_pending:
            self.vaultRequested.emit(payload, reply)

    def close(self) -> None:
        """Stop listening for later launches (on exit)."""
        if self._server is not None:
            self._server.close()
            # A sender still connected is hung up on now, and its handlers go first: they hold this object
            # and the socket, and freeing those together after the hang-up can crash the process.
            for sock in self._server.findChildren(QLocalSocket):
                sock.readyRead.disconnect()
                sock.disconnected.disconnect()
                sock.abort()
            self._inboxes.clear()
            self._server = None

    # ── Sending (a later launch) ─────────────────────────────────────────────

    def _send(self, sock: QLocalSocket, request: LaunchRequest) -> bool:
        """Write the request and wait for the window's answer; False when it doesn't come in time."""
        if not self._account or channel.peer_account(int(sock.socketDescriptor())) != self._account:
            write_log("The gfgLock channel isn't served by this account; opening a new window", "critical")
            return False
        channel.may_come_forward()  # lets the open window come to the front
        deadline = time.monotonic() + _ANSWER_MS / 1000
        sock.write(request.encode())
        while sock.bytesToWrite() > 0:
            if not sock.waitForBytesWritten(left_ms(deadline)):
                return _gave_up(sock)
        # The answer can arrive while the write is still being waited on; it is then already
        # buffered, and waitForReadyRead() only waits for more, so read before every wait.
        answer = bytearray(sock.readAll().data())
        while b"\n" not in answer:
            if not sock.waitForReadyRead(left_ms(deadline)):
                return _gave_up(sock)
            answer += sock.readAll().data()
        return bytes(answer).startswith(_ACK)

    # ── Receiving (the window) ───────────────────────────────────────────────

    def _listen(self) -> None:
        """Start the server later launches connect to; only this user's processes may connect."""
        server = QLocalServer(self)
        server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        server.newConnection.connect(self._accept)
        if server.listen(self._address):
            self._server = server
        else:
            write_log(f"Could not listen for later gfgLock launches: {server.errorString()}", "critical")
            server.deleteLater()

    def _accept(self) -> None:
        """Take every waiting connection; each one carries a single request line."""
        server = self._server
        while server is not None and server.hasPendingConnections():
            sock = server.nextPendingConnection()
            self._inboxes[sock] = bytearray()
            sock.readyRead.connect(partial(self._read, sock))
            sock.disconnected.connect(partial(self._closed, sock))

    def _read(self, sock: QLocalSocket) -> None:
        """Collect bytes until the request line is complete, then answer and queue it."""
        inbox = self._inboxes.get(sock)
        if inbox is None:
            return
        inbox += sock.readAll().data()
        line, complete, _rest = inbox.partition(b"\n")
        if not complete:
            return
        del self._inboxes[sock]
        if self._take_vault_request(sock, bytes(line)):
            return
        try:
            request = LaunchRequest.decode(bytes(line))
        except ValueError as error:
            write_log(f"Could not read a message from another gfgLock launch: {error}", "critical")
            sock.disconnectFromServer()
            return
        # Asked before answering: a sender hangs up as soon as it has the answer, and the wait below
        # then fails just as it does for one that had stopped waiting, whose request must be dropped.
        if not channel.peer_waits(int(sock.socketDescriptor())):
            write_log("A later gfgLock launch stopped waiting and opened its own window", "general")
            return
        sock.write(_ACK)
        sock.waitForBytesWritten(_ACK_WRITE_MS)
        if self._attached:
            self._deliver(request)
        elif request.mode != BACKGROUND_MODE:
            self._pending.append(request)
            self.windowWanted.emit()

    def _take_vault_request(self, sock: QLocalSocket, line: bytes) -> bool:
        """A command line's {"vault": {...}} request: handed on with a way to answer it. False for a launch."""
        try:
            payload = json.loads(line)
        except ValueError:
            return False
        if not isinstance(payload, dict) or not isinstance(payload.get("vault"), dict):
            return False
        reply = partial(_answer, sock)
        request = {**payload["vault"], "asker": channel.peer_process(int(sock.socketDescriptor()))}
        if self._takes_vaults:
            self.vaultRequested.emit(request, reply)
        else:
            self._pending_vault.append((request, reply))
        return True

    def _closed(self, sock: QLocalSocket) -> None:
        """Handle what a sender wrote just before hanging up, then free its socket."""
        if not shiboken6.isValid(sock):
            # The window is closing with this sender still connected, and the socket's own
            # destructor reported the hang-up: there is nothing left to read or to free.
            self._inboxes.pop(sock, None)
            return
        self._read(sock)
        self._inboxes.pop(sock, None)
        sock.deleteLater()

    def _deliver(self, request: LaunchRequest) -> None:
        """Bring the window forward and hand it the request's files and notice."""
        if request.mode == BACKGROUND_MODE:
            return
        self.activationRequested.emit()
        if request.mode and request.paths:
            self.filesReceived.emit(request.mode, list(request.paths))
        if request.notice:
            self.noticeReceived.emit(request.notice)


def _answer(sock: QLocalSocket, answer: dict) -> None:
    """Send a vault request's answer, unless the command line already hung up."""
    if not shiboken6.isValid(sock) or sock.state() != QLocalSocket.LocalSocketState.ConnectedState:
        return
    sock.write(json.dumps(answer).encode("utf-8") + b"\n")
    sock.waitForBytesWritten(_ACK_WRITE_MS)
    sock.disconnectFromServer()


def _gave_up(sock: QLocalSocket) -> bool:
    """Log why the window didn't take the request and return False (open a new window): it didn't
    answer in time, or it hung up first (it was closing)."""
    if sock.state() == QLocalSocket.LocalSocketState.ConnectedState:
        reason = f"didn't answer in {_ANSWER_MS // 1000} s ({sock.errorString()})"
    else:
        reason = "closed the connection without answering"
    write_log(f"The open gfgLock window {reason}; opening a new window", "critical")
    return False


