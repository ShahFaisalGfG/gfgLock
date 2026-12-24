# test_render_screenshots.py - scripts/render_screenshots.py --readme makes every screenshot readme.md shows

import importlib.util
import os

import pytest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _script():
    """The render script as a module (it sits outside the package)."""
    spec = importlib.util.spec_from_file_location("render_screenshots",
                                                  os.path.join(_ROOT, "scripts", "render_screenshots.py"))
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_every_readme_screenshot_is_a_state_the_script_renders():
    shots = _script().readme_shots()
    assert shots["encrypt_ready.png"] == ("encrypt_ready", "light")
    assert shots["encrypt_ready_dark.png"] == ("encrypt_ready", "dark")
    assert shots["preferences.png"] == ("preferences", "light")
    for name in shots:
        assert os.path.isfile(os.path.join(_ROOT, "screenshots", name)), name


def test_a_readme_screenshot_with_no_state_stops_the_run(tmp_path):
    readme = tmp_path / "readme.md"
    readme.write_text("![Settings](./screenshots/settings_dark.png)", encoding="utf-8")
    with pytest.raises(SystemExit, match="no state named settings"):
        _script().readme_shots(readme)
