# app.py - application entry point: QApplication + QQmlApplicationEngine

import os
import re
import sys
import tempfile
from typing import Optional

from PySide6.QtCore import QSize, QThreadPool, QTimer
from PySide6.QtGui import QIcon, QWindow
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtWidgets import QApplication, QMessageBox

from gfglock import system
from gfglock.system.desktop import QuitSignals, dialog_arguments
from gfglock.ui.boot_thread import BootThread
from gfglock.ui.splash_screen import SplashScreen
from gfglock.ui.window_chrome import WindowChrome, mica_available
from gfglock.utils.helpers import resource_path
from gfglock.utils.install_choices import apply_install_choices
from gfglock.utils.logging import write_log
from gfglock.utils.self_test import run_self_test
from gfglock.utils.single_instance import BACKGROUND_MODE, LaunchRequest, SingleInstance, hold_app_mutexes

_MODES = ("encrypt", "decrypt")
VAULT_MODE = "vault"
CLI_ARGUMENT = "cli"
_SHUTDOWN_WAIT_MS = 2000
# Without a window: how often to see whether a vault is still wanted, and how many times in a row none
# must be open before gfgLock ends.
_KEEPER_MS = 3000
_IDLE_CHECKS = 10
_SELF_TEST_FLAG = "--self-test"
_UNREADABLE_LIST = f"The file list from {system.FILE_MANAGER} couldn't be read."
# The start-up failure dialog: what happened and what to do, with the technical reason last.
_STARTUP_FAILED = ("gfgLock couldn't open its window. Your files weren't touched.\n\n"
                   "Restart your PC and open gfgLock again. If it still doesn't open, install it again from "
                   "the download page (github.com/ShahFaisalGfG/gfgLock/releases), or report the problem there.\n\n"
                   "Details: {details}")
# Images loaded outside QML; the self-test checks they are bundled.
SPLASH_LOGO = "gfglock/assets/icons/Square310x310Logo.scale-100.png"
WINDOW_ICONS = {size: f"gfglock/assets/icons/Square44x44Logo.targetsize-{size}.png" for size in (16, 32, 48, 256)}


class _Startup:
    """Owns the splash screen and boot thread, then builds the window. Started by `gfglock vault unlock`, it
    holds vaults open without one, until a later launch wants the window or no vault is open any more."""

    def __init__(self, app: QApplication, instance: SingleInstance, launch: LaunchRequest) -> None:
        self._app = app
        self._instance = instance
        self._launch = launch
        self._engine: Optional[QQmlApplicationEngine] = None
        self._app_ctrl = None
        self._controllers: list = []
        self._prefs_ctrl = None
        self._update_ctrl = None
        self._vaults_ctrl = None
        self._vault_files = None
        self._run_status = None
        self._window_chrome: Optional[WindowChrome] = None

        self._splash: Optional[SplashScreen] = None
        self._keeper: Optional[QTimer] = None
        self._idle_checks = 0
        if launch.mode == BACKGROUND_MODE:
            self._hold_vaults()
        else:
            self._open_window()

    def _hold_vaults(self) -> None:
        """Answer vault requests with no window, splash screen, or taskbar button."""
        self._vaults().hold_quietly(True)
        self._instance.windowWanted.connect(self._open_window)
        self._instance.attach_vaults()
        self._keeper = QTimer()
        self._keeper.setInterval(_KEEPER_MS)
        self._keeper.timeout.connect(self._keep_or_quit)
        self._keeper.start()

    def _keep_or_quit(self) -> None:
        """Lock what nobody uses any more, and end once no vault has been open for a while."""
        vaults = self._vaults()
        vaults.service.lock_abandoned()
        self._idle_checks = self._idle_checks + 1 if vaults.idle else 0
        if self._idle_checks > _IDLE_CHECKS:
            self._app.quit()

    def _vaults(self):
        """The vaults' controller, made by whichever comes first: a request without a window, or the window."""
        if self._vaults_ctrl is None:
            # Not at the top: importing it loads the encryption engine, which the splash screen comes before.
            from gfglock.controllers.vaults_ctrl import VaultsController

            self._vaults_ctrl = VaultsController()
            self._instance.vaultRequested.connect(self._vaults_ctrl.handle_request)
        return self._vaults_ctrl

    def _open_window(self) -> None:
        """Show the splash screen and load the window; vaults that are open stay open."""
        if self._splash is not None:
            return
        if self._keeper is not None:
            self._keeper.stop()
        self._splash = SplashScreen(resource_path(SPLASH_LOGO))
        self._splash.show()

        self._boot = BootThread()
        self._boot.stage_changed.connect(self._splash.set_stage)
        self._boot.boot_ready.connect(self._on_ready)
        self._boot.boot_failed.connect(self._on_failed)
        self._boot.start()

    def _on_ready(self) -> None:
        """Build controllers and load the QML UI once boot has finished."""
        try:
            # Already imported by the boot thread, off the GUI thread.
            from gfglock.controllers.app_ctrl import AppController
            from gfglock.controllers.encrypt_ctrl import EncryptController
            from gfglock.controllers.prefs_ctrl import PrefsController
            from gfglock.controllers.update_ctrl import UpdateController
            from gfglock.controllers.vault_files_ctrl import VaultFilesController
            from gfglock.services.run_status import RunStatus

            icon = QIcon()
            for size, relative in WINDOW_ICONS.items():
                path = resource_path(relative)
                if os.path.isfile(path):
                    icon.addFile(path, QSize(size, size))
            if not icon.isNull():
                self._app.setWindowIcon(icon)

            app_ctrl = AppController()
            enc_ctrl = EncryptController("encrypt")
            dec_ctrl = EncryptController("decrypt")
            prefs_ctrl = PrefsController()
            prefs_ctrl.set_run_controllers([enc_ctrl, dec_ctrl])
            update_ctrl = UpdateController(_update_config())
            update_ctrl.set_busy_sources([enc_ctrl, dec_ctrl])
            prefs_ctrl.settingsChanged.connect(update_ctrl.preferencesChanged)
            vaults_ctrl = self._vaults()
            vaults_ctrl.hold_quietly(False)
            prefs_ctrl.settingsChanged.connect(vaults_ctrl.changed)
            vault_files = VaultFilesController(vaults_ctrl)
            prefs_ctrl.settingsChanged.connect(vault_files.look)

            # Windows' own frame and Mica for every AppWindow; Mica shows through a window whose
            # surface has an alpha channel, which Qt Quick sets up only when asked before any window.
            chrome = WindowChrome()
            if mica_available():
                QQuickWindow.setDefaultAlphaBuffer(True)
            engine = QQmlApplicationEngine()
            ctx = engine.rootContext()
            ctx.setContextProperty("appController", app_ctrl)
            ctx.setContextProperty("encryptController", enc_ctrl)
            ctx.setContextProperty("decryptController", dec_ctrl)
            ctx.setContextProperty("prefsController", prefs_ctrl)
            ctx.setContextProperty("updateController", update_ctrl)
            ctx.setContextProperty("vaultsController", vaults_ctrl)
            ctx.setContextProperty("vaultFiles", vault_files)
            ctx.setContextProperty("windowChrome", chrome)

            qml_dir = resource_path("gfglock/qml")
            engine.addImportPath(qml_dir)
            engine.load(os.path.join(qml_dir, "main.qml"))
            if not engine.rootObjects():
                self._on_failed("The user interface failed to load.")
                return

            # Kept alive for the app's lifetime - QML's context properties hold
            # only a weak reference, so a garbage-collected controller here
            # would leave bound QML text empty.
            self._engine = engine
            self._app_ctrl = app_ctrl
            self._controllers = [enc_ctrl, dec_ctrl]
            self._run_status = RunStatus(self._controllers)
            self._prefs_ctrl = prefs_ctrl
            self._update_ctrl = update_ctrl
            self._vault_files = vault_files
            # Kept until the process ends: it filters the windows' messages for as long as they exist.
            self._window_chrome = chrome
            # Later launches (another Explorer right-click) hand their files to this window; the
            # ones that arrived while it loaded are delivered by attach(), after this launch's own.
            self._instance.filesReceived.connect(app_ctrl.openFiles)
            self._instance.activationRequested.connect(app_ctrl.activateRequested)
            self._instance.noticeReceived.connect(app_ctrl.notice)
            root = engine.rootObjects()[0]
            window = root if isinstance(root, QWindow) else None
            if window is not None:
                self._run_status.attach(int(window.winId()))
            launch = self._launch
            if launch.mode and launch.paths:
                app_ctrl.openFiles(launch.mode, list(launch.paths))
            app_ctrl.show_notices(launch.notice)
            self._instance.attach()
            update_ctrl.start()
            if self._splash is not None:
                self._splash.close()
        except Exception as error:  # the start-up boundary: anything here would leave no window
            self._on_failed(f"The window couldn't be built: {error}")

    def _on_failed(self, message: str) -> None:
        """Log the failure, show it, and quit instead of hanging silently."""
        write_log(f"Startup failed: {message}", "critical", force=True)
        if self._splash is not None:
            self._splash.close()  # it stays on top, so a dialog shown under it couldn't be seen
        QMessageBox.critical(None, "gfgLock", _STARTUP_FAILED.format(details=message))
        self._app.exit(-1)

    def shutdown(self) -> None:
        """Stop background work, then release the QML scene before the controllers it referenced."""
        for controller in self._controllers:
            controller.shutdown()
        if self._run_status is not None:
            self._run_status.close()
        if self._vault_files is not None:
            self._vault_files.shutdown()
        if self._vaults_ctrl is not None:
            self._vaults_ctrl.shutdown()  # locks every open vault: its drive goes, copies are wiped
        if self._prefs_ctrl is not None:
            self._prefs_ctrl.shutdown()
        if self._update_ctrl is not None:
            self._update_ctrl.shutdown()
        if self._controllers:
            # Folder scans drain in each controller's own pool (its shutdown waits for them). A
            # stopped run and the speed test end within a block on the global pool; wait for them
            # so their threads don't outlive the objects they report to.
            QThreadPool.globalInstance().waitForDone(_SHUTDOWN_WAIT_MS)
        self._instance.close()
        self._engine = None
        self._app_ctrl = None
        self._controllers = []
        self._prefs_ctrl = None
        self._vaults_ctrl = None
        self._vault_files = None

    def install_update(self) -> None:
        """Hand a downloaded update to its installer; the last step before the process exits."""
        if self._update_ctrl is not None:
            self._update_ctrl.install_on_exit()
            self._update_ctrl = None


def _update_config():
    """The updater's settings for this copy: its feed and keys, state file, preferences, and log.

    The update modules were imported by the boot thread. A local staging build (scripts\\bundle.ps1
    -UpdateFeed) adds gfglock\\config\\update_staging.py, which points the feed at a test server
    with a test key; release builds never contain it.
    """
    from gfglock.config.defaults import AppInfo, UpdateDefaults, UpdateInfo
    from gfglock.controllers.update_ctrl import UpdaterConfig
    from gfglock.services.update_feed import UpdateSource
    from gfglock.services.update_install import STATE_FILE
    from gfglock.utils.paths import updates_dir
    from gfglock.utils.settings import get_settings_file, load_settings
    from gfglock.utils.single_instance import release_app_mutexes

    try:
        from gfglock.config import update_staging  # type: ignore[attr-defined]
    except ImportError:
        update_staging = None

    def read_prefs() -> tuple[bool, bool]:
        advanced = load_settings().get("advanced", {})
        return (bool(advanced.get("auto_check_updates", UpdateDefaults.AUTO_CHECK)),
                bool(advanced.get("auto_install_updates", UpdateDefaults.AUTO_INSTALL)))

    def allow_metered() -> bool:
        return bool(load_settings().get("advanced", {}).get("allow_metered_updates", UpdateDefaults.ALLOW_METERED))

    source = UpdateSource(
        app=AppInfo.APP_NAME,
        version=AppInfo.APP_VERSION,
        base_url=getattr(update_staging, "BASE_URL", UpdateInfo.REPO_URL),
        public_keys=tuple(getattr(update_staging, "PUBLIC_KEYS", UpdateInfo.PUBLIC_KEYS)),
        allow_local_http=update_staging is not None,
    )
    return UpdaterConfig(
        source=source,
        state_path=os.path.join(os.path.dirname(get_settings_file()), STATE_FILE),
        downloads_dir=updates_dir(),
        read_prefs=read_prefs,
        log=lambda message, error: write_log(message, "critical" if error else "general"),
        release_locks=release_app_mutexes,
        allow_metered=allow_metered,
    )


def main() -> None:
    """Start gfgLock: hand the launch to an open window, or show the splash and boot in the background."""
    if getattr(sys, "frozen", False) and system.ON_WINDOWS:
        _restore_argv()

    # `cli ...` runs the gfglock command line in this exe: the portable exe has no bin\gfglock.exe,
    # and Media Downloader drives a portable gfgLock this way (its output goes to the pipes it was given).
    if sys.argv[1:2] == [CLI_ARGUMENT]:
        from gfglock import cli

        sys.exit(cli.main(sys.argv[2:], in_app_exe=True))

    # Every QML control uses the Material style (as in CC-Gen-Ultimate) with the app's own tooltip
    # (gfglock/qml/GfglockStyle), found through the engine's import path. The bundle carries only that
    # style, so the self-test loads the screens with it too. Fusion styles the splash screen.
    QQuickStyle.setStyle("GfglockStyle")

    # `--self-test [REPORT_PATH]` verifies the build and exits 0 or 1 (used by the release workflow).
    if _SELF_TEST_FLAG in sys.argv:
        index = sys.argv.index(_SELF_TEST_FLAG)
        sys.exit(run_self_test(sys.argv[index + 1] if index + 1 < len(sys.argv) else None))

    if system.ON_WINDOWS:
        os.environ.setdefault("QT_QPA_PLATFORM", "windows")
    # High-DPI: let Qt handle scaling automatically
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
    # Qt's own 15000 moves a list less the faster the wheel turns: 34 pixels a notch, where a slow one gives 71.
    os.environ.setdefault("QT_QUICK_FLICKABLE_WHEEL_DECELERATION", "6000")

    app = QApplication(sys.argv + dialog_arguments())
    app.setDesktopFileName("gfglock")  # the menu entry the window belongs to on Linux
    app.setStyle("Fusion")

    # Explorer's "Encrypt/Decrypt with gfgLock" passes a mode and paths. When gfgLock is already
    # open, they go to that window and this launch ends.
    launch = parse_launch(sys.argv[1:])
    _leave_launch_folder()
    instance = SingleInstance()
    if instance.try_forward(launch):
        sys.exit(0)
    hold_app_mutexes()  # only a launch that opens a window; one that handed over its files has exited
    try:
        system.note_program()
    except OSError as error:
        write_log(f"Couldn't note where gfgLock is for Media Downloader: {error}", "critical")
    # Before anything reads the settings: the connections the installer was told to turn off.
    apply_install_choices()

    # Qt's automatic quit-on-last-window-closed can misfire the instant the
    # splash (a QWidget) closes while a QML window is the only one left open -
    # main.qml's root window quits explicitly on close instead (see main.qml).
    app.setQuitOnLastWindowClosed(False)

    startup = _Startup(app, instance, launch)
    ending = QuitSignals(app.quit)
    code = app.exec()
    startup.shutdown()
    ending.close()
    startup.install_update()
    sys.exit(code)


def parse_launch(args: list[str]) -> LaunchRequest:
    """The request in the command-line arguments: an optional mode, then paths or one "@list" file.

    Paths are kept exactly as given (a folder may end in an apostrophe) and made absolute; the
    ones that don't exist are left out and counted in the notice.
    """
    if not args:
        return LaunchRequest()
    if args[0].lower() == BACKGROUND_MODE:
        return LaunchRequest(BACKGROUND_MODE, (), "")
    if args[0].lower() == VAULT_MODE:
        # "vault <vault id>": open the Vaults tab with that vault's unlock dialog (gfglock vault unlock);
        # "vault new" or "vault new-takes-locked-files": its Create a vault dialog (cli_vaults.NEW_VAULT).
        return LaunchRequest(VAULT_MODE, tuple(args[1:2]), "")
    has_mode = args[0].lower() in _MODES
    # Without a mode (files dropped on the exe, Open with) the mode is encrypt; the window still
    # sends encrypted files to the Decrypt tab.
    mode = args[0].lower() if has_mode else _MODES[0]
    items = args[1:] if has_mode else args
    if len(items) == 1 and items[0].startswith("@"):
        listed = _read_list_file(items[0][1:])
        if listed is None:
            return LaunchRequest(mode, (), _UNREADABLE_LIST)
        items = listed
    else:
        items = _rejoin_split_path(items)
    paths = [os.path.abspath(item) for item in items]
    found = tuple(path for path in paths if os.path.exists(path))
    missing = len(paths) - len(found)
    notice = f"{missing} {'item' if missing == 1 else 'items'} couldn't be found." if missing else ""
    return LaunchRequest(mode, found, notice)


def _restore_argv() -> None:
    """Rebuild sys.argv from the Unicode command line; the frozen exe's own split can break long paths."""
    try:
        sys.argv = [sys.executable, *system.launch_arguments()]
    except OSError as error:
        write_log(f"Could not read the command line: {error}", "critical", force=True)


def _leave_launch_folder() -> None:
    """Make the exe's folder current, so nothing resolves against the folder gfgLock was started in.

    Explorer starts gfgLock in the folder being viewed, where a program started by bare name (or a
    DLL) could otherwise be picked up. Running from source keeps the current folder.
    """
    if not getattr(sys, "frozen", False):
        return
    try:
        os.chdir(os.path.dirname(os.path.abspath(sys.executable)))
    except OSError as error:
        write_log(f"Could not change the current folder: {error}", "critical", force=True)


def _is_shell_list_file(path: str) -> bool:
    """True for a file list the Explorer extension wrote: gfg<hex>.tmp in the temp folder."""
    folder, name = os.path.split(os.path.abspath(path))
    return (os.path.normcase(folder) == os.path.normcase(os.path.abspath(tempfile.gettempdir()))
            and re.fullmatch(r"gfg[0-9a-f]{1,4}\.tmp", name, re.IGNORECASE) is not None)


def _read_list_file(path: str) -> Optional[list[str]]:
    """The paths in an "@list" file (UTF-8, one per line), or None when it can't be read.

    Only the line ending is removed from each line. The Explorer extension's own list file
    (%TEMP%\\gfgXXXX.tmp) is deleted afterwards; "@" with any other file just reads it.
    """
    try:
        with open(path, encoding="utf-8-sig") as fh:
            lines = [line.rstrip("\r\n") for line in fh]
    except (OSError, ValueError) as error:  # UnicodeDecodeError is a ValueError
        write_log(f"Could not read the file list {path}: {error}", "critical")
        return None
    finally:
        if _is_shell_list_file(path) and os.path.exists(path):
            try:
                os.remove(path)
            except OSError as error:
                write_log(f"Could not remove the file list {path}: {error}", "critical")
    return [line for line in lines if line]


def _rejoin_split_path(items: list[str]) -> list[str]:
    """The arguments as given, or one path when an unquoted path was split at its spaces."""
    if len(items) < 2 or any(os.path.exists(item) for item in items):
        return items
    combined = " ".join(items)
    return [combined] if os.path.exists(combined) else items


if __name__ == "__main__":
    main()
