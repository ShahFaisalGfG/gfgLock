"""Each build leaves out the other system's modules, which its analysis would otherwise follow.

PyInstaller reads every import whichever system it is under, so without these lists the Windows build
would carry Qt's Linux parts, and the Linux build stubs that can't load.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _modules_of(system: str) -> set[str]:
    """The modules that start with the assert naming their system."""
    line = f'assert sys.platform {"==" if system == "windows" else "!="} "win32"'
    return {".".join(path.relative_to(ROOT).with_suffix("").parts) for path in (ROOT / "gfglock").rglob("*.py")
            if any(text.startswith(line) for text in path.read_text(encoding="utf-8").splitlines())}


def test_the_linux_build_leaves_out_every_windows_module() -> None:
    spec = (ROOT / "scripts" / "linux" / "gfgLock.spec").read_text(encoding="utf-8")
    listed = set(re.findall(r'"(gfglock\.[\w.]+)"', spec[spec.index("OTHER_SYSTEM = ["):spec.index("CORE =")]))
    assert listed == _modules_of("windows") != set()


def test_the_windows_build_leaves_out_every_linux_module() -> None:
    script = (ROOT / "scripts" / "bundle.ps1").read_text(encoding="utf-8")
    block = script[script.index("$OtherSystem = @("):]
    listed = set(re.findall(r'"(gfglock\.[\w.]+)"', block[:block.index(")")]))
    # Qt reads media on Linux only; the module itself would run on Windows too.
    assert listed == _modules_of("linux") | {"gfglock.services.media_qt"}
    assert script.count("Get-OtherSystemArgs") == 3  # its definition, the app, and the command line
