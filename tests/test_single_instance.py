# test_single_instance.py - one window per user session: delivery, buffering, busy windows, races

import json
import os
import subprocess
import sys
import threading
import time
import uuid

import pytest
import shiboken6
from PySide6.QtCore import QByteArray, QMetaMethod
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from gfglock.system import channel
from gfglock.utils import app_pipe, single_instance
from gfglock.utils.single_instance import LaunchRequest, SingleInstance

if sys.platform == "win32":
    from msvcrt import get_osfhandle as _handle_of
else:
    def _handle_of(descriptor: int) -> int:
        """A pipe's descriptor is its handle on Linux."""
        return descriptor

_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# A launch in its own process, as Explorer starts one. argv: role prefix tag notice [seconds count].
# "send" forwards and exits; "launch" forwards, or becomes the window and collects every launch's
# path until it has `count` of them and every sender has hung up: a window that exits sooner drops
# an answer a slow sender hasn't read yet, and that sender opens a second window, as it should when
# the window quits. PySide6 holds the GIL inside QLocalSocket's waitFor* calls,
# so a sender on a thread of the test process would stall the window's event loop: senders are
# separate processes, as they are in use. Each prints "forwarding" as it starts to forward, after
# Python and PySide6 have loaded (up to a few seconds on a busy PC), and its report last.
_LAUNCHER = r"""
import json, os, sys, time
from PySide6.QtCore import QCoreApplication
from PySide6.QtNetwork import QLocalSocket
from gfglock.utils import paths
paths._data_dir = os.environ["GFGLOCK_TEST_DATA"]
from gfglock.utils.single_instance import LaunchRequest, SingleInstance

role, prefix, tag, notice = sys.argv[1:5]
app = QCoreApplication([])
instance = SingleInstance(prefix)
started = time.monotonic()
print("forwarding", flush=True)
forwarded = instance.try_forward(LaunchRequest("encrypt", (tag,), notice))
waited = time.monotonic() - started
if forwarded or role == "send":
    print(json.dumps({"forwarded": forwarded, "waited": waited}), flush=True)
    sys.exit(0)
received = [tag]
instance.filesReceived.connect(lambda mode, paths: received.extend(paths))
instance.attach()
def settled():
    connected = QLocalSocket.LocalSocketState.ConnectedState
    return (len(received) >= int(sys.argv[6])
            and not any(sock.state() == connected for sock in instance.findChildren(QLocalSocket)))
deadline = time.monotonic() + float(sys.argv[5])
while time.monotonic() < deadline and not settled():
    app.processEvents()
    time.sleep(0.005)
instance.close()
print(json.dumps({"forwarded": False, "received": received}), flush=True)
"""

# A pipe that accepts connections and never answers: a window whose event loop is stuck.
_SILENT_WINDOW = r"""
import sys, time
from PySide6.QtCore import QCoreApplication
from PySide6.QtNetwork import QLocalServer
app = QCoreApplication([])
server = QLocalServer()
server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
print("listening" if server.listen(sys.argv[1]) else "failed", flush=True)
time.sleep(60)
"""

# A pipe that takes each request and hangs up without answering: a window that is closing.
_CLOSING_WINDOW = r"""
import sys, time
from PySide6.QtCore import QCoreApplication
from PySide6.QtNetwork import QLocalServer
app = QCoreApplication([])
server = QLocalServer()
server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
print("listening" if server.listen(sys.argv[1]) else "failed", flush=True)
deadline = time.monotonic() + 60
while time.monotonic() < deadline:
    if server.waitForNewConnection(100):
        sock = server.nextPendingConnection()
        if sock.waitForReadyRead(5000):
            sock.readAll()
        sock.abort()
"""


@pytest.fixture
def prefix() -> str:
    """A name prefix of its own, so a test never reaches a gfgLock window open on this PC."""
    return f"gfgLockTest-{uuid.uuid4().hex[:12]}"


@pytest.fixture
def make_instance(qapp, prefix):
    """Factory for SingleInstance objects with the test's prefix, closed on teardown."""
    created: list[SingleInstance] = []

    def factory() -> SingleInstance:
        instance = SingleInstance(prefix)
        created.append(instance)
        return instance

    yield factory
    for instance in created:
        instance.close()


@pytest.fixture
def run_script(isolated_data):
    """Start a Python script in its own process from the repo root; all are stopped on teardown."""
    started: list[subprocess.Popen] = []
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "GFGLOCK_TEST_DATA": str(isolated_data)}

    def start(script: str, *args: str) -> subprocess.Popen:
        proc = subprocess.Popen([sys.executable, "-c", script, *args], cwd=_REPO, env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        started.append(proc)
        return proc

    yield start
    for proc in started:
        if proc.poll() is None:
            proc.kill()
        proc.communicate()


@pytest.fixture
def launch(run_script, prefix):
    """Start a launch process with the test's prefix: launch(role, tag, *extra, notice="")."""
    def start(role: str, tag: str, *extra: str, notice: str = "") -> subprocess.Popen:
        return run_script(_LAUNCHER, role, prefix, tag, notice, *extra)

    return start


class _Recorder:
    """Collects every argument tuple emitted by a connected Qt signal."""

    def __init__(self):
        self.calls = []

    def __call__(self, *args):
        self.calls.append(args)


class _FakeSocket:
    """A later launch's connection holding one request, whose answer can't be seen going out."""

    def __init__(self, data: bytes, handle: int):
        self._data, self._handle = data, handle
        self.sent: list[bytes] = []

    def readAll(self) -> QByteArray:
        return QByteArray(self._data)

    def socketDescriptor(self) -> int:
        return self._handle

    def write(self, data: bytes) -> None:
        self.sent.append(data)

    def waitForBytesWritten(self, _ms: int) -> bool:
        return False


def _pump_until(qapp, done, timeout_s: float = 60.0) -> bool:
    """Process Qt events until done() is true or the timeout passes."""
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        qapp.processEvents()
        if done():
            return True
        time.sleep(0.005)
    return False


def _result(qapp, proc: subprocess.Popen) -> dict:
    """Keep the window's event loop running until the launch process ends, then return its report."""
    finished = _pump_until(qapp, lambda: proc.poll() is not None)
    if not finished:
        proc.kill()
    out, err = proc.communicate()
    assert finished, f"the launch process didn't finish: {out} {err}"
    assert proc.returncode == 0, err
    return json.loads(out.strip().splitlines()[-1])


def _window(make_instance, attach: bool = True):
    """A SingleInstance that became the window, recording what it delivers."""
    window = make_instance()
    assert window.try_forward(LaunchRequest()) is False
    files, activations, notices = _Recorder(), _Recorder(), _Recorder()
    window.filesReceived.connect(files)
    window.activationRequested.connect(activations)
    window.noticeReceived.connect(notices)
    if attach:
        window.attach()
    return window, files, activations, notices


class TestLaunchRequest:
    def test_round_trip(self):
        request = LaunchRequest("decrypt", ("C:\\a b\\x.gfglock", "D:\\Teachers'"), "1 item couldn't be found.")
        assert LaunchRequest.decode(request.encode().rstrip(b"\n")) == request

    def test_encoding_is_one_line(self):
        encoded = LaunchRequest("encrypt", ("C:\\x",), "two\nlines").encode()
        assert encoded.endswith(b"\n") and encoded.count(b"\n") == 1

    @pytest.mark.parametrize("line", [b"not json", b"[1, 2]", b'{"mode": 1}', b'{"paths": "C:\\\\x"}',
                                      b'{"paths": [1]}', b'{"notice": null}'])
    def test_anything_else_is_refused(self, line):
        with pytest.raises(ValueError):
            LaunchRequest.decode(line)


class TestNames:
    @pytest.mark.skipif(sys.platform != "win32", reason="a named pipe")
    def test_the_pipe_belongs_to_this_user_and_session(self, qapp):
        from gfglock.system import channel_windows

        sid = app_pipe.own_account()
        assert sid.startswith("S-1-")
        assert SingleInstance()._address == f"gfgLock-{sid}-{channel_windows._session_id()}"

    @pytest.mark.skipif(sys.platform == "win32", reason="a socket file")
    def test_the_socket_is_in_a_folder_closed_to_others(self, qapp):
        address = SingleInstance()._address
        about = os.stat(os.path.dirname(address))
        assert (about.st_mode & 0o777, about.st_uid) == (0o700, os.geteuid())
        assert os.path.basename(address) == "gfgLock.socket"


class TestDelivery:
    def test_first_send_is_delivered(self, qapp, make_instance, launch):
        window, files, activations, _ = _window(make_instance)
        report = _result(qapp, launch("send", "C:\\one.txt"))
        assert report["forwarded"] is True
        assert files.calls == [("encrypt", ["C:\\one.txt"])]
        assert len(activations.calls) == 1

    def test_notice_is_passed_on(self, qapp, make_instance, launch):
        window, _, _, notices = _window(make_instance)
        assert _result(qapp, launch("send", "C:\\one.txt", notice="2 items couldn't be found."))["forwarded"]
        assert notices.calls == [("2 items couldn't be found.",)]

    def test_launches_while_loading_wait_for_attach_in_order(self, qapp, make_instance, launch):
        window, files, activations, _ = _window(make_instance, attach=False)
        for tag in ("C:\\first.txt", "C:\\second.txt"):
            assert _result(qapp, launch("send", tag))["forwarded"] is True
        assert files.calls == [] and activations.calls == []
        window.attach()
        assert files.calls == [("encrypt", ["C:\\first.txt"]), ("encrypt", ["C:\\second.txt"])]
        assert len(activations.calls) == 2

    def test_busy_window_still_gets_the_files(self, qapp, make_instance, launch):
        window, files, _, _ = _window(make_instance)
        proc = launch("send", "C:\\busy.txt")
        # The window's event loop stays blocked, as during a long call on the GUI thread, until the
        # sender has been forwarding for 2 s: timed from its start, a slow start on a busy PC
        # would use up the wait.
        assert proc.stdout is not None and proc.stdout.readline().strip() == "forwarding"
        time.sleep(2)
        report = _result(qapp, proc)
        assert report["forwarded"] is True
        assert report["waited"] > 1.5  # it waited for the busy window instead of giving up
        assert files.calls == [("encrypt", ["C:\\busy.txt"])]

    @pytest.mark.parametrize("connected", [True, False])
    def test_a_request_is_kept_only_when_its_sender_was_there_for_the_answer(self, make_instance, connected):
        """A sender hangs up once it has the answer, so a failed wait for the write says nothing. One that
        had stopped waiting opened its own window, and taking its request too would open the files twice."""
        window, files, _, _ = _window(make_instance)
        reading, writing = os.pipe()
        sock = _FakeSocket(LaunchRequest("encrypt", ("C:\\one.txt",)).encode(), _handle_of(reading))
        if not connected:
            os.close(writing)
        window._inboxes[sock] = bytearray()
        window._read(sock)
        assert files.calls == ([("encrypt", ["C:\\one.txt"])] if connected else [])
        assert sock.sent == ([b"OK\n"] if connected else [])
        os.close(reading)
        if connected:
            os.close(writing)

    def test_simultaneous_launches_make_one_window(self, qapp, launch):
        tags = [f"C:\\file {index}.txt" for index in range(4)]
        procs = [launch("launch", tag, "45", "4") for tag in tags]
        reports = [_result(qapp, proc) for proc in procs]
        windows = [report for report in reports if not report["forwarded"]]
        assert len(windows) == 1
        assert sorted(windows[0]["received"]) == sorted(tags)


class TestFallbacks:
    def test_without_a_window_this_launch_becomes_it(self, make_instance):
        instance = make_instance()
        assert instance.try_forward(LaunchRequest("encrypt", ("C:\\a.txt",))) is False
        assert instance._server is not None and instance._server.isListening()

    def test_unanswered_launch_opens_its_own_window(self, make_instance, run_script, monkeypatch):
        sender = make_instance()
        silent = run_script(_SILENT_WINDOW, sender._address)
        assert silent.stdout is not None and silent.stdout.readline().strip() == "listening"
        monkeypatch.setattr(single_instance, "_ANSWER_MS", 300)
        logged = _Recorder()
        monkeypatch.setattr(single_instance, "write_log", logged)
        assert sender.try_forward(LaunchRequest("encrypt", ("C:\\a.txt",))) is False
        assert sender._server is None  # a window exists, so this one doesn't listen as well
        assert len(logged.calls) == 1 and "didn't answer in" in logged.calls[0][0]

    def test_window_that_hangs_up_is_logged_as_closing(self, make_instance, run_script, monkeypatch):
        """A window that closes before answering is named as such, and the launch goes on at once."""
        sender = make_instance()
        closing = run_script(_CLOSING_WINDOW, sender._address)
        assert closing.stdout is not None and closing.stdout.readline().strip() == "listening"
        logged = _Recorder()
        monkeypatch.setattr(single_instance, "write_log", logged)
        monkeypatch.setattr(single_instance, "_ANSWER_MS", 60_000)
        started = time.monotonic()
        assert sender.try_forward(LaunchRequest("encrypt", ("C:\\a.txt",))) is False
        assert time.monotonic() - started < single_instance._ANSWER_MS / 1000
        assert logged.calls == [("The open gfgLock window closed the connection without answering; "
                                 "opening a new window", "critical")]

    def test_window_closing_with_a_sender_connected_raises_nothing(self, qapp, prefix, monkeypatch):
        """The app can quit while a later launch is still connected to its window."""
        errors: list[BaseException] = []
        monkeypatch.setattr(sys, "excepthook", lambda _kind, error, _trace: errors.append(error))
        window = SingleInstance(prefix)
        assert window.try_forward(LaunchRequest()) is False
        sender = QLocalSocket()
        sender.connectToServer(window._address)
        assert sender.waitForConnected(2000)
        assert _pump_until(qapp, lambda: bool(window.findChildren(QLocalSocket)))
        window.close()
        shiboken6.delete(window)  # as the app's objects are destroyed on exit
        qapp.processEvents()
        sender.abort()
        assert errors == []

    def test_pipe_served_by_another_account_gets_nothing(self, qapp, make_instance, monkeypatch):
        sender = make_instance()
        squatter = QLocalServer()
        assert squatter.listen(sender._address)
        monkeypatch.setattr(single_instance.channel, "peer_account", lambda pipe: "S-1-5-21-1-2-3-1001")
        try:
            assert sender.try_forward(LaunchRequest("encrypt", ("C:\\secret.txt",))) is False
            assert _pump_until(qapp, squatter.hasPendingConnections)
            assert squatter.nextPendingConnection().readAll().data() == b""
        finally:
            squatter.close()

    def test_close_hangs_up_on_a_sender_still_connected(self, make_instance):
        """Its socket must not be left to report the hang-up while it is being destroyed."""
        window = make_instance()
        assert window.try_forward(LaunchRequest()) is False and window._server is not None
        sender = QLocalSocket()
        sender.connectToServer(window._address)
        assert sender.waitForConnected(2000)
        window._server.waitForNewConnection(2000)
        (accepted,) = window._server.findChildren(QLocalSocket)
        assert accepted.state() == QLocalSocket.LocalSocketState.ConnectedState
        window.close()
        assert accepted.state() == QLocalSocket.LocalSocketState.UnconnectedState
        # Handlers left on it can crash the process when the window is freed.
        for signal in (accepted.readyRead, accepted.disconnected):
            assert not accepted.isSignalConnected(QMetaMethod.fromSignal(signal))
        sender.abort()

    def test_close_frees_the_name_for_a_new_window(self, make_instance):
        first = make_instance()
        assert first.try_forward(LaunchRequest()) is False
        first.close()
        second = make_instance()
        assert second.try_forward(LaunchRequest()) is False
        assert second._server is not None and second._server.isListening()


class TestMutexes:
    def test_a_held_name_makes_a_second_holder_wait(self):
        name = f"gfgLockTest-{uuid.uuid4().hex}"
        order: list[str] = []
        entered, release = threading.Event(), threading.Event()

        def first():
            with channel.alone(name, 30_000):
                order.append("first in")
                entered.set()
                release.wait(10)
                order.append("first out")

        def second():
            with channel.alone(name, 30_000):
                order.append("second in")

        holder = threading.Thread(target=first)
        holder.start()
        assert entered.wait(10)
        waiter = threading.Thread(target=second)
        waiter.start()
        waiter.join(0.3)
        assert waiter.is_alive()  # still waiting for the first holder
        release.set()
        holder.join(10)
        waiter.join(10)
        assert order == ["first in", "first out", "second in"]


# The command line's side, without Qt as gfglock.exe ships.
_ASK_VAULT = r"""
import json, os, sys
sys.modules["PySide6"] = sys.modules["shiboken6"] = None
from gfglock.utils import paths
paths._data_dir = os.environ["GFGLOCK_TEST_DATA"]
from gfglock.cli_vaults import ask_vault

answer = ask_vault(json.loads(sys.argv[2]), float(sys.argv[3]), sys.argv[1])
if answer and "text" in answer:
    answer["text"] = len(answer["text"])  # a long line would wait for the test to read it
print(json.dumps(answer), flush=True)
"""


def test_a_vault_request_gets_its_answer_and_leaves_the_window_where_it_is(qapp, make_instance, run_script, prefix):
    window = make_instance()
    assert window.try_forward(LaunchRequest()) is False  # nobody listening: this one serves the pipe
    window.attach()
    requests, activations = [], _Recorder()
    window.activationRequested.connect(activations)
    window.vaultRequested.connect(lambda request, reply: (requests.append(request), reply({"ok": True, "echo": request})))
    proc = run_script(_ASK_VAULT, prefix, json.dumps({"action": "status", "asker": 7}), "20")
    assert _pump_until(qapp, lambda: proc.poll() is not None)
    out, err = proc.communicate()
    # The window learns from Windows which process asked, whatever the request says.
    asked = {"action": "status", "asker": requests[0]["asker"]}
    assert json.loads(out.strip().splitlines()[-1]) == {"ok": True, "echo": asked}, err
    assert requests == [asked] and asked["asker"] not in (0, 7, os.getpid()) and activations.calls == []


def test_a_gfglock_without_a_window_answers_vaults_and_opens_one_for_a_launch(qapp, make_instance, run_script, launch, prefix):
    held = make_instance()
    assert held.try_forward(LaunchRequest()) is False
    wanted, activations = [], _Recorder()
    held.windowWanted.connect(lambda: wanted.append(1))
    held.activationRequested.connect(activations)
    held.vaultRequested.connect(lambda _request, reply: reply({"ok": True}))
    held.attach_vaults()
    asking = run_script(_ASK_VAULT, prefix, json.dumps({"action": "status"}), "20")
    assert _pump_until(qapp, lambda: asking.poll() is not None)
    assert json.loads(asking.communicate()[0].strip().splitlines()[-1]) == {"ok": True} and wanted == []
    later = launch("send", "a.txt")
    assert _pump_until(qapp, lambda: later.poll() is not None)
    assert wanted and activations.calls == []  # its window is only now being made
    held.attach()
    assert len(activations.calls) == 1


def test_a_vault_request_with_no_window_running_says_so(run_script, prefix):
    proc = run_script(_ASK_VAULT, prefix, json.dumps({"action": "status"}), "20")
    out, err = proc.communicate(timeout=60)
    assert out.strip().splitlines()[-1] == "null", err


def test_a_window_that_never_answers_ends_the_wait_and_long_answers_arrive_whole(qapp, make_instance, run_script, prefix):
    window = make_instance()
    window.try_forward(LaunchRequest())
    window.attach()
    asked = []
    window.vaultRequested.connect(lambda request, reply: (asked.append(request),
                                                          reply({"ok": True, "text": "x" * 200_000}) if request["long"] else None))
    silent = run_script(_ASK_VAULT, prefix, json.dumps({"long": False}), "1")
    assert _pump_until(qapp, lambda: silent.poll() is not None)
    assert json.loads(silent.communicate()[0]) == {"ok": False, "message": "gfgLock didn't answer in time."}
    asking = run_script(_ASK_VAULT, prefix, json.dumps({"long": True, "password": "p" * 20_000}), "20")
    assert _pump_until(qapp, lambda: asking.poll() is not None)
    assert json.loads(asking.communicate()[0])["text"] == 200_000 and len(asked[1]["password"]) == 20_000
