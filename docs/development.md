# Development

How to set up gfgLock for development, run it from source, test it, build the installers, sign releases, and contribute. [dev_setup.md](../dev_setup.md) covers each build script, the tests, and the update signing key in more detail, and the [command reference](../skills/gfglock/references/commands.md) lists every `gfglock` command.

[Back to the README](../readme.md)

## Prerequisites

- Python 3.12 (from python.org, with its `include` and `libs` folders)
- PowerShell 7.2+
- [Visual Studio 2022 Build Tools](https://visualstudio.microsoft.com/downloads/) - *Desktop development with C++* workload, including the C++ CMake tools. A newer Visual Studio isn't used: the app ships the Visual C++ runtime that PySide6 and Python bring, and code built with a newer compiler isn't supported on it
- [Inno Setup 6.7+](https://jrsoftware.org/isinfo.php)

## Development Setup

```powershell
# 1. Clone the repository
git clone https://github.com/ShahFaisalGfG/gfgLock.git
cd gfgLock

# 2. Create and activate a virtual environment
python -m venv .venv
.venv\Scripts\Activate.ps1

# 3. Install Python dependencies
pip install -r requirements.txt

# 4. Run directly (no native build required)
python -m gfglock

# The command line, and the tests (offscreen, so no window opens)
python -m gfglock.cli --help
$env:QT_QPA_PLATFORM = "offscreen"; python -m pytest
```

`python scripts\render_screenshots.py --readme` makes the README's screenshots: it renders the window offscreen in each state the [README](../readme.md) shows, in both themes, and saves them to `screenshots\`. With `--out`, `--size`, and `--theme` it renders every state at any size for a closer look.

## Full Build - Native Extension + All Installers

```powershell
.\scripts\build.ps1
```

This single script runs `scripts\build_native.ps1` (bootstraps vcpkg, installs OpenSSL through it, and builds the CMake project), then PyInstaller bundling (the app, and the command line `bin\gfglock.exe` beside it), Inno Setup compilation, and the portable exe. Each build runs the app's `--self-test`, and `gfglock --version`, before it counts as done. The installers land in `build\installer\` and the portable exe in `build\`. See [dev_setup.md](../dev_setup.md) for the individual scripts (`build_installer.ps1 -Kind User|System`, `build_portable.ps1`).

> **First-run note:** vcpkg is downloaded from GitHub as a source archive of the pinned commit, and it then downloads and builds OpenSSL - internet access is required for the first build only.

Every exe and native module the build makes carries gfgLock's name as its product name and the version from `pyproject.toml`.

## Signing Releases

The release workflow signs through SignPath when the repository has the variables `SIGNPATH_ORGANIZATION_ID`, `SIGNPATH_PROJECT_SLUG`, and `SIGNPATH_POLICY_SLUG` and the secret `SIGNPATH_API_TOKEN`; without them it publishes unsigned files. The policy releases are signed under is the README's [Code Signing Policy](../readme.md#code-signing-policy). Each release makes two signing requests, and each waits up to two hours for approval in SignPath:

1. `gfgLock.exe`, the command line `bin\gfglock.exe`, and the Explorer extension `gfglock_shell.dll`, before the installers are built from them.
2. Both installers and the portable exe.

The SignPath project takes its artifact configurations from `.signpath/artifact-configurations/`: `programs.xml` under the slug `programs` and `packages.xml` under `packages`. Both accept a file only when its product name is gfgLock and its product version is the release's.

## Contributing

Contributions of all kinds are welcome - bug reports, fixes, new features, translations, or just improving a sentence in the docs.

1. **Fork** the repository and clone your fork
2. Create a feature branch: `git checkout -b feature/your-feature`
3. Make your changes and ensure:
   - `pyright` passes on all edited Python files
   - `qmllint` passes on all edited `.qml` files
4. Commit with a clear message and open a **Pull Request** targeting the `dev` branch

For significant changes, please [open an issue](https://github.com/ShahFaisalGfG/gfgLock/issues) first to discuss the approach - it saves time for everyone and increases the chance your PR gets merged quickly.

Not sure where to start? Look for issues tagged [`good first issue`](https://github.com/ShahFaisalGfG/gfgLock/issues?q=is%3Aopen+label%3A%22good+first+issue%22).
