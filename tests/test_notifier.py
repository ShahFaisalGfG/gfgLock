import inspect

import pytest
from PySide6.QtWidgets import QApplication

from gfglock.controllers import encrypt_ctrl
from gfglock.controllers.app_ctrl import AppController
from gfglock.models import file_model
from gfglock.controllers import update_ctrl
from gfglock.services import folder_scanner, notifier, update_feed, update_install, worker
from gfglock.utils import logging as log_mod


@pytest.fixture(scope="session", autouse=True)
def qt_app():
    """Share one QApplication with the rest of the suite."""
    return QApplication.instance() or QApplication([])


class TestNotify:
    """notify sends a notification to the main window's NotificationCard (main.qml)."""

    def test_the_window_gets_each_notification(self):
        sent: list[tuple[str, str]] = []
        notifier.notifications().posted.connect(lambda title, body: sent.append((title, body)))
        notifier.notify("Encryption complete", "All 3 files encrypted in 2.0 s.")
        notifier.notify("Check complete", "2 files are intact.")
        assert sent == [("Encryption complete", "All 3 files encrypted in 2.0 s."),
                        ("Check complete", "2 files are intact.")]

    def test_the_window_finds_them_on_app_controller(self):
        assert AppController().notifications is notifier.notifications()


class TestNoBareProgramNames:
    """Nothing in the run pipeline starts a program by a bare name, which Windows would look up in
    the app's own folder and the current folder first (A3)."""

    @pytest.mark.parametrize("module", [notifier, encrypt_ctrl, worker, folder_scanner, file_model, log_mod,
                                        update_ctrl, update_feed, update_install])
    def test_no_subprocess(self, module):
        source = inspect.getsource(module)
        assert "subprocess" not in source and "Popen" not in source and "os.system" not in source
