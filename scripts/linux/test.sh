#!/bin/sh
# Run the tests in the container (scripts/linux/Dockerfile) as an ordinary user, with vaults opened
# through FUSE as in the app. Build the native engine first (scripts/linux/build_native.sh):
#   docker run --rm --device /dev/fuse --cap-add SYS_ADMIN --security-opt apparmor=unconfined \
#       -v "$PWD:/src" gfg-linux sh scripts/linux/test.sh [PYTEST ARGUMENTS]
set -eu
cp -r /src /home/tester/src
chown -R tester:tester /home/tester
chmod 666 /dev/fuse
cd /home/tester/src
exec runuser -u tester -- env HOME=/home/tester QT_QPA_PLATFORM=offscreen \
    dbus-run-session -- python3 -m pytest -q -p no:cacheprovider "$@"
