"""What the Inno Setup scripts must keep to."""

from pathlib import Path

INSTALLER = Path(__file__).resolve().parents[1] / "installer"


def test_setup_starts_the_app_through_explorer() -> None:
    """Started by Setup itself, the app would inherit its RedirectionGuard, and Windows would refuse to
    open the folder a vault is served in (error 448)."""
    script = (INSTALLER / "common.iss").read_text(encoding="utf-8")
    assert '#define UpdateRelaunchFile "{win}\\explorer.exe"' in script
    assert script.index("#define UpdateRelaunchFile") < script.index('#include "update_support.iss"')
    started = [line for line in (script + (INSTALLER / "update_support.iss").read_text(encoding="utf-8")).splitlines()
               if line.startswith("Filename:") and "Flags: nowait" in line and "shellexec" not in line]
    assert len(started) == 2
    assert all(line.startswith('Filename: "{#UpdateRelaunchFile}"; Parameters: "{#UpdateRelaunchParams}"') for line in started)
