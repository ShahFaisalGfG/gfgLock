# test_run_status.py - while a run goes, the PC stays awake and the taskbar button shows the progress

from PySide6.QtCore import QObject, Signal

from gfglock.services.run_status import RunStatus


class FakeTab(QObject):
    busyChanged = Signal()
    runChanged = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.busy = False
        self.progress = 0.0

    def run(self, busy: bool, progress: float = 0.0) -> None:
        self.busy, self.progress = busy, progress
        self.busyChanged.emit()


class FakeTaskbar:
    def __init__(self) -> None:
        self.shown: list = []
        self.closed = False

    def update(self, fraction, state=0) -> None:
        self.shown.append(fraction)

    def close(self) -> None:
        self.closed = True


def test_runs_keep_the_pc_awake_until_the_last_one_ends():
    tabs, taskbar, awake = [FakeTab(), FakeTab()], FakeTaskbar(), []
    status = RunStatus(tabs, taskbar, awake.append)
    tabs[0].run(True, 0.2)
    tabs[1].run(True, 0.6)
    assert awake == [True] and taskbar.shown == [0.2, 0.4]
    tabs[0].run(False)
    tabs[1].progress = 0.9
    tabs[1].runChanged.emit()
    assert awake == [True] and taskbar.shown[-1] == 0.9
    tabs[1].run(False)
    assert awake == [True, False] and taskbar.shown[-1] is None
    status.close()
    assert awake == [True, False] and taskbar.closed


def test_closing_during_a_run_lets_the_pc_sleep_again():
    tab, taskbar, awake = FakeTab(), FakeTaskbar(), []
    status = RunStatus([tab], taskbar, awake.append)
    tab.run(True)
    status.close()
    assert awake == [True, False] and taskbar.closed
