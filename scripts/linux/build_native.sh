#!/bin/sh
# Build gfgLock's native engine for Linux into gfglock/core/. Run it in the container (see Dockerfile).
set -eu
cd "$(dirname "$0")/../.."
cmake -S native -B build/native-linux -G Ninja -DCMAKE_BUILD_TYPE=Release \
    -DPython_EXECUTABLE="$(command -v python3)" -Dpybind11_DIR="$(python3 -m pybind11 --cmakedir)"
cmake --build build/native-linux
strip --strip-unneeded gfglock/core/gfglock_native.*.so
