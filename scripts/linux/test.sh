#!/bin/sh
# Run the tests in the container (scripts/linux/Dockerfile) as an ordinary user, with vaults opened
# through FUSE as in the app. Build the native engine first (scripts/linux/build_native.sh):
#   docker run --rm --device /dev/fuse --cap-add SYS_ADMIN --security-opt apparmor=unconfined \
#       -v "$PWD:/src" gfg-linux sh scripts/linux/test.sh [PYTEST ARGUMENTS]
set -eu
mkdir /home/tester/src
tar -C /src --exclude=./.git --exclude=./.venv --exclude=./.vcpkg --exclude=./build --exclude=./dist --exclude=./native/build \
    --exclude=./android/build --exclude=./android/.gradle --exclude=./android/app/build --exclude=./android/argon2/build --exclude=./android/kit/build -cf - . | tar -C /home/tester/src -xf -
chown -R tester:tester /home/tester
chmod 666 /dev/fuse
cd /home/tester/src
exec runuser -u tester -- env HOME=/home/tester QT_QPA_PLATFORM=offscreen \
    dbus-run-session -- python3 -m pytest -q -p no:cacheprovider "$@"
