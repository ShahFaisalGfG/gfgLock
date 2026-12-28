#!/bin/sh
# Build gfgLock for Linux: the native engine, the app folder, the AppImage, and the .deb, in build/linux/.
#
# Run it in the container (scripts/linux/Dockerfile), whose Ubuntu 22.04 libraries are old enough for
# every distribution gfgLock supports:
#   docker build -f scripts/linux/Dockerfile -t gfg-linux .
#   docker run --rm -v "$PWD:/src" gfg-linux sh scripts/linux/build.sh
set -eu
cd "$(dirname "$0")/../.."
files=scripts/linux/files
out=build/linux
version=$(python3 scripts/read_meta.py | python3 -c 'import json, sys; print(json.load(sys.stdin)["Version"])')

if [ -e gfglock/config/update_staging.py ]; then
    echo "gfglock/config/update_staging.py is a local test file; delete it first." >&2
    exit 1
fi
rm -rf "$out"
mkdir -p "$out"
# Off the mounted folder: gfgLock and gfglock differ only in case, which a folder of Windows can't hold.
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

sh scripts/linux/build_native.sh
python3 -m PyInstaller --noconfirm --clean --distpath "$work/dist" --workpath "$work/pyinstaller" \
    scripts/linux/gfgLock.spec
app="$work/dist/gfgLock"
strip --strip-unneeded "$app/_internal/libpython3.12.so.1.0"
mkdir "$app/licenses"
cp -r licenses/. "$app/licenses/"
# The licence of each library the build took from this system.
mkdir "$app/licenses/Linux"
for library in "$app"/_internal/lib*.so*; do
    package=$(dpkg -S "*/$(basename "$library")" 2>/dev/null | head -n 1 | cut -d: -f1)
    if [ -n "$package" ]; then cp -L "/usr/share/doc/$package/copyright" "$app/licenses/Linux/$package.txt"; fi
done
cp LICENSE "$app/LICENSE.txt"
cp THIRD_PARTY_NOTICES.md "$app/"
python3 scripts/make_readme_html.py --repo-url https://github.com/ShahFaisalGfG/gfgLock \
    --sibling LICENSE=LICENSE.txt --out-dir "$app/docs"

echo "Checking the build"
if find "$app" -xtype l | grep .; then echo "These links lead nowhere"; exit 1; fi
if find "$app" -name 'libreadline*' | grep .; then echo "GPL library in the build"; exit 1; fi
QT_QPA_PLATFORM=offscreen timeout 180 "$app/gfgLock" --self-test "$work/self-test.txt" || { cat "$work/self-test.txt"; exit 1; }
cat "$work/self-test.txt"
[ "$("$app/gfglock" --version)" = "gfglock $version" ]
"$app/gfglock" skill show --json > /dev/null

icons() {  # icons <folder>: the app's icon in the sizes desktops look for
    for size in 16 24 32 48 256; do
        install -Dm644 "gfglock/assets/icons/Square44x44Logo.targetsize-$size.png" "$1/hicolor/${size}x$size/apps/gfglock.png"
    done
}

echo "Packing the AppImage"
appdir="$work/AppDir"
cp -r "$app" "$appdir"
install -m755 "$files/AppRun" "$appdir/AppRun"
install -m644 "$files/gfglock.desktop" "$appdir/gfglock.desktop"
install -m644 gfglock/assets/icons/Square44x44Logo.targetsize-256.png "$appdir/gfglock.png"
ln -s gfglock.png "$appdir/.DirIcon"
desktop-file-validate "$appdir/gfglock.desktop"
appimage="$out/gfgLock_${version}_x86_64.AppImage"
mksquashfs "$appdir" "$work/app.squashfs" -root-owned -noappend -comp zstd -Xcompression-level 19 -quiet -no-progress
cat /opt/appimage-runtime "$work/app.squashfs" > "$appimage"
chmod 755 "$appimage"

echo "Packing the .deb"
deb="$work/deb"
mkdir -p "$deb/opt" "$deb/usr/bin" "$deb/DEBIAN"
cp -r "$app" "$deb/opt/gfgLock"
ln -s /opt/gfgLock/gfglock "$deb/usr/bin/gfglock"
sed 's|^Exec=gfgLock|Exec=/opt/gfgLock/gfgLock|' "$files/gfglock.desktop" > "$work/gfglock.desktop"
install -Dm644 "$work/gfglock.desktop" "$deb/usr/share/applications/gfglock.desktop"
install -Dm644 "$files/gfglock.xml" "$deb/usr/share/mime/packages/gfglock.xml"
install -Dm644 "$files/dolphin.desktop" "$deb/usr/share/kio/servicemenus/gfglock.desktop"
install -Dm644 "$files/nemo-encrypt.nemo_action" "$deb/usr/share/nemo/actions/gfglock-encrypt.nemo_action"
install -Dm644 "$files/nemo-decrypt.nemo_action" "$deb/usr/share/nemo/actions/gfglock-decrypt.nemo_action"
install -Dm644 "$files/nautilus.py" "$deb/usr/share/nautilus-python/extensions/gfglock.py"
install -Dm644 LICENSE "$deb/usr/share/doc/gfglock/copyright"
icons "$deb/usr/share/icons"
desktop-file-validate "$deb/usr/share/applications/gfglock.desktop"
sed -e "s/@VERSION@/$version/" -e "s/@SIZE@/$(du -sk "$deb/opt" | cut -f1)/" "$files/control" > "$deb/DEBIAN/control"
chmod -R u=rwX,go=rX "$deb"
dpkg-deb --root-owner-group -Zxz --build "$deb" "$out/gfglock_${version}_amd64.deb"

ls -l "$out"
