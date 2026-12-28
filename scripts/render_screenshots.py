"""Render gfgLock's window offscreen in each of its main states, as PNG files.

Used to check the layout at small and large sizes in both themes, and to refresh the README's
screenshots. Nothing touches your settings or files: the app runs on a temporary data folder and
sample files in a temporary folder, with a fast key derivation so the runs finish at once.

    python scripts/render_screenshots.py --readme
    python scripts/render_screenshots.py --out build/renders --size 820x560 --size 1920x1040 --theme light --theme dark

--readme renders the screenshots readme.md shows into screenshots/, under the names it uses: a name
ending in _dark is the dark theme, any other the light one.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
# The offscreen platform finds no fonts unless it is told where Windows keeps them.
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "Fonts"))
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QCoreApplication, QObject, QThreadPool  # noqa: E402
from PySide6.QtGui import QFont, QGuiApplication  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine  # noqa: E402
from PySide6.QtQuick import QQuickWindow  # noqa: E402
from PySide6.QtQuickControls2 import QQuickStyle  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from gfglock.utils import paths  # noqa: E402

# Sample files, as a user might have them: (path inside the Documents folder, size in bytes).
SAMPLES = [("Budget 2026.xlsx", 40_960), ("Client contract.docx", 96_051), ("Passport scan.jpg", 2_306_867),
           ("Tax return 2025.pdf", 1_887_437), ("Family photos/Beach day.jpg", 4_194_304),
           ("Family photos/Birthday.jpg", 3_670_016)]
PASSWORD = "correct horse battery staple"
SETTLE_S = 0.4
# Every state rendered, in order; each is saved as <state><suffix>.png.
STATES = ("encrypt_empty", "encrypt_ready", "encrypt_options", "encrypt_done", "decrypt_wrong_password",
          "decrypt_done", "vaults", "vaults_grid", "vault_files", "vault_recovery_key", "about", "preferences")
# The README's screenshots: their window size, and where their sample files go, so the rows show a
# short path (C:\gfgLock demo\Documents).
README = ROOT / "readme.md"
README_SHOTS = ROOT / "screenshots"
README_SIZE = (1000, 720)
README_SAMPLES = Path(os.environ.get("SystemDrive", "C:") + os.sep) / "gfgLock demo"


def _settle(seconds: float = SETTLE_S) -> None:
    """Let Qt deliver queued signals, run timers, and lay out for a moment."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        time.sleep(0.01)


def _wait_idle(controller: QObject, timeout: float = 60.0) -> None:
    """Wait for a tab's scan and run to end."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        if not controller.property("busy") and not controller.property("scanning"):
            QThreadPool.globalInstance().waitForDone(500)
            _settle()
            return
        time.sleep(0.02)
    raise TimeoutError("the run did not finish in time")


class Renderer:
    """Builds the app's controllers and window the way app.py does, on a temporary data folder."""

    def __init__(self, data_dir: Path, theme: str) -> None:
        paths._data_dir = str(data_dir)  # settings and logs go to the temporary folder
        data_dir.mkdir(parents=True, exist_ok=True)
        from gfglock.utils.settings import get_default_settings, save_settings

        settings = get_default_settings()
        settings["theme"] = theme
        save_settings(settings)
        from gfglock import app as app_module
        from gfglock.controllers import encrypt_ctrl
        from gfglock.controllers.app_ctrl import AppController
        from gfglock.controllers.prefs_ctrl import PrefsController
        from gfglock.controllers.update_ctrl import UpdateController
        from gfglock.controllers.vault_files_ctrl import VaultFilesController
        from gfglock.controllers.vaults_ctrl import VaultsController
        from gfglock.core.format_v2 import KdfParams, KeyRing
        from gfglock.core.vault.registry import VaultList
        from gfglock.services.vaults import VaultService

        cheap = KdfParams(memory_kib=64, iterations=1, lanes=1)
        encrypt_ctrl.KeyRing = lambda password: KeyRing(password, cheap)  # type: ignore[assignment]
        self.app_ctrl = AppController()
        self.encrypt = encrypt_ctrl.EncryptController("encrypt")
        self.decrypt = encrypt_ctrl.EncryptController("decrypt")
        self.prefs = PrefsController()
        self.prefs.set_run_controllers([self.encrypt, self.decrypt])
        self.updates = UpdateController(app_module._update_config())
        # Vaults on a list and copies folder of their own, inside the temporary data folder.
        self.vaults = VaultsController(VaultService(VaultList(data_dir / "vaults.json"), data_dir / "Open"))
        self.vault_files = VaultFilesController(self.vaults)
        self.prefs.settingsChanged.connect(self.vault_files.look)
        self.cheap_kdf = cheap
        self.engine = QQmlApplicationEngine()
        context = self.engine.rootContext()
        for name, controller in (("appController", self.app_ctrl), ("encryptController", self.encrypt),
                                 ("decryptController", self.decrypt), ("prefsController", self.prefs),
                                 ("updateController", self.updates), ("vaultsController", self.vaults),
                                 ("vaultFiles", self.vault_files)):
            context.setContextProperty(name, controller)
        qml = ROOT / "gfglock" / "qml"
        self.engine.addImportPath(str(qml))
        self.engine.load(str(qml / "main.qml"))
        if not self.engine.rootObjects():
            raise RuntimeError("main.qml failed to load")
        self.window: QQuickWindow = self.engine.rootObjects()[0]  # type: ignore[assignment]
        _settle()

    def find(self, class_name: str = "", **properties: object) -> list[QObject]:
        """Objects in the window whose class name contains class_name and whose properties match."""
        found = []
        for obj in self.window.findChildren(QObject):
            if class_name and class_name not in obj.metaObject().className():
                continue
            if all(obj.property(key) == value for key, value in properties.items()):
                found.append(obj)
        return found

    def show_tab(self, index: int) -> None:
        """Switch to the Encrypt (0) or Decrypt (1) tab."""
        self.window.setProperty("currentTab", index)
        _settle()

    def type_password(self, encrypting: bool, password: str) -> None:
        """Type the password (twice when encrypting) into the tab's boxes."""
        for field in self.find(label="Password", showStrength=encrypting):
            field.setProperty("text", password)
        if encrypting:
            for field in self.find(label="Confirm password"):
                field.setProperty("text", password)
        _settle()

    def resize(self, width: int, height: int) -> None:
        """Give the window a size; a large one stands in for maximized."""
        self.window.setWidth(width)
        self.window.setHeight(height)
        _settle()

    def save(self, path: Path) -> None:
        """Render the window and save it."""
        _settle()
        path.parent.mkdir(parents=True, exist_ok=True)
        if not self.window.grabWindow().save(str(path)):
            raise OSError(f"couldn't save {path}")
        print(path)

    def save_preferences(self, path: Path, width: int, height: int) -> None:
        """Open Preferences, render it, and close it again."""
        self.window.metaObject().invokeMethod(self.window, "openPreferences")
        _settle()
        prefs = [window for window in QGuiApplication.topLevelWindows()
                 if isinstance(window, QQuickWindow) and window.title() == "Preferences"]
        if not prefs:
            raise RuntimeError("Preferences didn't open")
        window = prefs[0]
        window.setWidth(min(width, 820))
        window.setHeight(min(height, 600))
        _settle()
        path.parent.mkdir(parents=True, exist_ok=True)
        window.grabWindow().save(str(path))
        print(path)
        window.close()
        _settle()


def render(out: Path, sizes: list[tuple[int, int]], themes: list[str], samples: Path | None) -> None:
    """Render every state at every size and theme into out, as <state>_<theme>_<width>x<height>.png.

    The sample files go in samples (removed afterwards when the script made it), or in a temporary
    folder under build: the system temp folder is inside AppData, which encrypting leaves alone.
    """
    (ROOT / "build").mkdir(exist_ok=True)
    made = samples is not None and not samples.exists()
    try:
        for theme in themes:
            for width, height in sizes:
                suffix = f"_{theme}_{width}x{height}"
                with tempfile.TemporaryDirectory(prefix="render-", dir=ROOT / "build") as temp:
                    folder = (samples or Path(temp)) / "Documents"
                    for name, size in SAMPLES:
                        (folder / name).parent.mkdir(parents=True, exist_ok=True)
                        (folder / name).write_bytes(os.urandom(size))
                    try:
                        _render_states(out, suffix, folder, Path(temp) / "data", theme, width, height)
                    finally:
                        shutil.rmtree(folder, ignore_errors=True)
    finally:
        if made and samples is not None:
            shutil.rmtree(samples, ignore_errors=True)


def readme_shots(readme: Path = README) -> dict[str, tuple[str, str]]:
    """The screenshots readme shows, as {file name: (state, theme)}; a "_dark" name is the dark theme."""
    shots = {}
    for name in re.findall(r"\./screenshots/([\w-]+)\.png", readme.read_text(encoding="utf-8")):
        state = name.removesuffix("_dark")
        if state not in STATES:
            raise SystemExit(f"{readme.name} shows screenshots/{name}.png, but there is no state named {state} "
                             f"(the states: {', '.join(STATES)})")
        shots[f"{name}.png"] = (state, "dark" if name.endswith("_dark") else "light")
    return shots


def render_readme(samples: Path | None) -> None:
    """Render the screenshots readme.md shows into screenshots/, under the names it uses."""
    shots = readme_shots()
    themes = [theme for theme in ("light", "dark") if any(shot[1] == theme for shot in shots.values())]
    width, height = README_SIZE
    (ROOT / "build").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="readme-", dir=ROOT / "build") as temp:
        render(Path(temp), [README_SIZE], themes, samples or README_SAMPLES)
        README_SHOTS.mkdir(exist_ok=True)
        for name, (state, theme) in shots.items():
            shutil.copyfile(Path(temp) / f"{state}_{theme}_{width}x{height}.png", README_SHOTS / name)
            print(README_SHOTS / name)


def _render_states(out: Path, suffix: str, folder: Path, data: Path, theme: str, width: int, height: int) -> None:
    """Render each state of one window size and theme."""

    def shot(state: str) -> Path:
        assert state in STATES, state
        return out / f"{state}{suffix}.png"

    renderer = Renderer(data, theme)
    renderer.resize(width, height)
    renderer.save(shot("encrypt_empty"))

    renderer.encrypt.addFiles([str(folder)])
    _wait_idle(renderer.encrypt)
    renderer.type_password(True, PASSWORD)
    renderer.save(shot("encrypt_ready"))
    pages = renderer.find(_optionsOpen=False)
    for page in pages:
        page.setProperty("_optionsOpen", True)
    renderer.save(shot("encrypt_options"))
    for page in pages:
        page.setProperty("_optionsOpen", False)

    renderer.encrypt.start(PASSWORD, False, "")
    _wait_idle(renderer.encrypt)
    renderer.save(shot("encrypt_done"))

    renderer.show_tab(1)
    renderer.decrypt.addFiles([str(folder)])
    _wait_idle(renderer.decrypt)
    renderer.type_password(False, "wrong password")
    renderer.decrypt.start("wrong password", False, "")
    _wait_idle(renderer.decrypt)
    renderer.save(shot("decrypt_wrong_password"))

    renderer.type_password(False, PASSWORD)
    renderer.decrypt.start(PASSWORD, False, "")
    _wait_idle(renderer.decrypt)
    renderer.save(shot("decrypt_done"))

    _render_vaults(renderer, folder, data, shot)

    about = renderer.find("Dialog", title="About gfgLock")[0]
    about.metaObject().invokeMethod(about, "open")
    renderer.save(shot("about"))
    about.metaObject().invokeMethod(about, "close")
    renderer.save_preferences(shot("preferences"), width, height)
    renderer.engine.deleteLater()
    _settle()


def _render_vaults(renderer: Renderer, folder: Path, data: Path, shot) -> None:
    """The Vaults tab with an open sealed vault and a locked one that takes files while locked, an open
    vault's files, and the recovery-key step."""
    from gfglock.core.vault.vault import Vault
    from gfglock.services import vault_drive

    service = renderer.vaults.service
    vault_drive.mount_folder = lambda *_args: None  # a render serves no files
    personal, _key = Vault.create(data / "Vaults" / "Personal", "Personal", PASSWORD, renderer.cheap_kdf)
    for name, _size in SAMPLES:
        personal.add_file(folder / name, name)
    service.adopt(personal)
    downloads, key = Vault.create(data / "Vaults" / "Downloads", "Downloads", PASSWORD, renderer.cheap_kdf,
                                  takes_locked_files=True)
    downloads.close()
    service.vault_list.add(data / "Vaults" / "Downloads", "Downloads")
    renderer.vaults.changed.emit()
    renderer.vault_files.close()
    renderer.show_tab(2)
    renderer.save(shot("vaults"))
    renderer.prefs.rememberVaultListView(True)
    renderer.save(shot("vaults_grid"))
    renderer.prefs.rememberVaultListView(False)
    renderer.vault_files.open(personal.vault_id)
    renderer.save(shot("vault_files"))
    renderer.vault_files.close()
    dialog = renderer.find("Dialog", title="Save the recovery key for ")[0]
    for name, value in (("vaultId", personal.vault_id), ("vaultName", "Personal"), ("key", key)):
        dialog.setProperty(name, value)
    dialog.metaObject().invokeMethod(dialog, "open")
    renderer.save(shot("vault_recovery_key"))
    dialog.metaObject().invokeMethod(dialog, "close")
    service.lock_all()
    renderer.show_tab(0)


def _size(text: str) -> tuple[int, int]:
    width, _, height = text.lower().partition("x")
    return int(width), int(height)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--readme", action="store_true",
                        help=f"render the screenshots readme.md shows into screenshots/ "
                             f"({README_SIZE[0]}x{README_SIZE[1]}, sample files in {README_SAMPLES})")
    parser.add_argument("--out", type=Path, default=ROOT / "build" / "renders", help="folder for the PNG files")
    parser.add_argument("--size", type=_size, action="append", help="window size, such as 820x560 (repeatable)")
    parser.add_argument("--theme", choices=("light", "dark"), action="append", help="theme (repeatable)")
    parser.add_argument("--samples", type=Path,
                        help="make the sample files in DIR/Documents, so the rows show a tidy path (removed after)")
    args = parser.parse_args()
    if args.readme and (args.size or args.theme or args.out != parser.get_default("out")):
        parser.error("--readme takes its size, themes, and folder from readme.md; leave out --size, --theme, and --out")
    QQuickStyle.setStyle("GfglockStyle")  # as app.py: Material with the app's own tooltip
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    # The offscreen platform's font list names Windows' variable Segoe UI differently; its static
    # sibling looks the same at these sizes.
    QFont.insertSubstitution("Segoe UI Variable Text", "Segoe UI")
    if args.readme:
        render_readme(args.samples)
    else:
        render(args.out, args.size or [(820, 560)], args.theme or ["light"], args.samples)


if __name__ == "__main__":
    main()
