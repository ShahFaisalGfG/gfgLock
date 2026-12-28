# gfgLock.spec - the Linux build: the window (gfgLock) and the command line (gfglock) in one folder.
#
# Both programs share _internal, so the command line starts without unpacking anything. Run it
# through scripts/linux/build.sh.

import re
from pathlib import Path

ROOT = Path(SPECPATH).parent.parent  # noqa: F821 - PyInstaller's own name

# What a distribution must supply itself. The graphics driver, the fonts' settings, and the sound
# system are the PC's own, and a driver newer than this build needs the PC's newer C++ library
# (AppImage's excludelist says the same).
SYSTEM_LIBRARIES = re.compile(
    r"lib(stdc\+\+|gcc_s|GL|EGL|GLX|OpenGL|GLdispatch|GLESv2|glapi|drm|gbm|va|va-drm|va-x11|vdpau|X11|X11-xcb|xcb"
    r"|wayland-client|asound|pulse|pulsecommon.*|jack|pipewire-.*|fontconfig|freetype|harfbuzz|expat|z|com_err"
    r"|glib-2\.0|gthread-2\.0|gio-2\.0|gobject-2\.0|gmodule-2\.0|dbus-1|systemd|udev|selinux|mount|blkid|uuid)(-[\d.]+)?\.so(\.\d+)*")
# What only the sound system's own library uses, and Qt's parts for a PC without a desktop, for an
# on-screen keyboard, and for PDF pictures.
UNUSED = re.compile(
    r".*/plugins/(egldeviceintegrations/.*|generic/.*|platforms/libq(eglfs|linuxfb|minimal|minimalegl|vkkhrdisplay|vnc)\.so"
    r"|imageformats/libqpdf\.so|platforminputcontexts/libqtvirtualkeyboardplugin\.so)"
    r"|(.*/)?lib(Qt6(Pdf|VirtualKeyboard\w*|EglFS\w*|EglFsKms\w*)|sndfile|vorbis|vorbisenc|ogg|FLAC|opus|mp3lame|mpg123|asyncns|gcrypt"
    r"|gpg-error|apparmor|cap)\.so(\.\d+)*")
# Windows' side of the modules that have one per system (tests/test_build_lists.py keeps this complete).
OTHER_SYSTEM = [
    "gfglock.services.media_foundation", "gfglock.services.update_windows", "gfglock.services.vault_winfsp",
    "gfglock.system.channel_windows", "gfglock.system.desktop_windows", "gfglock.system.windows",
]
# Python's parts for typing in a terminal (readline's library is under the GPL) and for building packages.
NOT_USED = ["readline", "curses", "_curses", "setuptools", "pkg_resources"]
CORE = str(ROOT / "gfglock" / "core")


def analysis(script, **options):
    """What one program needs, without the libraries every distribution has."""
    found = Analysis([str(ROOT / "gfglock" / script)],  # noqa: F821
                     pathex=[str(ROOT), CORE], hiddenimports=["gfglock_native"],
                     hookspath=[str(ROOT / "hooks")], **options)
    # The links to the libraries are among the data.
    found.binaries, found.datas = (
        [entry for entry in entries if not SYSTEM_LIBRARIES.fullmatch(Path(entry[0]).name) and not UNUSED.fullmatch(entry[0])]
        for entries in (found.binaries, found.datas))
    return found


window = analysis("__main__.py", excludes=[*OTHER_SYSTEM, *NOT_USED],
                  runtime_hooks=[str(ROOT / "hooks" / "pyi_rth_certificates.py")],
                  datas=[(str(ROOT / "gfglock" / "qml"), "gfglock/qml"), (str(ROOT / "gfglock" / "assets"), "gfglock/assets")])
command = analysis("cli.py", excludes=[*OTHER_SYSTEM, *NOT_USED, "PySide6", "shiboken6"],
                   runtime_hooks=[str(ROOT / "hooks" / "pyi_rth_certificates.py")],
                   datas=[(str(ROOT / "skills" / "gfglock"), "skills/gfglock")])
programs = [EXE(PYZ(found.pure), found.scripts, [], exclude_binaries=True, name=name, strip=False, upx=False)  # noqa: F821
            for name, found in (("gfgLock", window), ("gfglock", command))]
COLLECT(*programs, window.binaries, window.datas, command.binaries, command.datas, name="gfgLock", strip=False, upx=False)  # noqa: F821
