# The container gfgLock for Linux is built and tested in. Ubuntu 22.04's C library is old enough for
# every distribution gfgLock supports. Its own Python is 3.10, so Python 3.12 is compiled from Ubuntu
# 24.04's source package, which Ubuntu keeps patched. One of its patches uses a header that pyexpat.c
# may include only with Py_BUILD_CORE_MODULE set, which Ubuntu's own build does.
FROM ubuntu:22.04

ENV DEBIAN_FRONTEND=noninteractive LANG=C.UTF-8
RUN printf 'deb-src http://archive.ubuntu.com/ubuntu noble main\ndeb-src http://archive.ubuntu.com/ubuntu noble-updates main\ndeb-src http://security.ubuntu.com/ubuntu noble-security main\n' > /etc/apt/sources.list.d/noble-src.list \
 && apt-get update && apt-get install -y --no-install-recommends \
    build-essential cmake ninja-build pkg-config dpkg-dev ca-certificates file patchelf \
    libssl-dev zlib1g-dev libbz2-dev liblzma-dev libffi-dev libsqlite3-dev libreadline-dev uuid-dev \
    fuse3 attr dbus xvfb xauth desktop-file-utils shared-mime-info squashfs-tools \
    libgl1 libegl1 libopengl0 libglib2.0-0 libdbus-1-3 libfontconfig1 libfreetype6 libxkbcommon0 libxkbcommon-x11-0 \
    libx11-xcb1 libxrandr2 libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-randr0 libxcb-render-util0 \
    libxcb-shape0 libxcb-sync1 libxcb-xfixes0 libxcb-xinerama0 libxcb-xkb1 libwayland-client0 libwayland-cursor0 \
    libwayland-egl1 libpulse0 libasound2 libva2 libva-drm2 libva-x11-2 libdrm2 libgbm1 libnss3

RUN mkdir /tmp/python && cd /tmp/python && apt-get source python3.12 && cd python3.12-* \
 && sed -i '1i #define Py_BUILD_CORE_MODULE 1' Modules/pyexpat.c \
 && mkdir -p /opt/python && cp Lib/ensurepip/_bundled/pip-*.whl /opt/python/ \
 && ./configure --prefix=/opt/python --enable-shared --without-ensurepip \
        LDFLAGS="-Wl,-rpath,/opt/python/lib" > /tmp/configure.log \
 && (make -j4 > /tmp/make.log 2>&1 && make altinstall > /tmp/install.log 2>&1 || { tail -n 25 /tmp/make.log; tail -n 25 /tmp/install.log; exit 1; }) \
 && ln -s python3.12 /opt/python/bin/python3 && rm -rf /tmp/python /opt/python/lib/python3.12/test

ENV PATH=/opt/python/bin:$PATH
COPY requirements.txt /tmp/requirements.txt
# Ubuntu's Python leaves pip out of its install; its source still carries pip's package, which runs as it is.
RUN echo /opt/python/lib > /etc/ld.so.conf.d/python.conf && ldconfig \
 && PYTHONPATH=$(ls /opt/python/pip-*.whl) python3 -m pip install --no-cache-dir --root-user-action=ignore \
        /opt/python/pip-*.whl -r /tmp/requirements.txt
# What an AppImage starts with: it mounts the app packed behind it (https://github.com/AppImage/type2-runtime).
ADD --chmod=644 --checksum=sha256:2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d \
    https://github.com/AppImage/type2-runtime/releases/download/20251108/runtime-x86_64 /opt/appimage-runtime
RUN useradd -m -s /bin/bash tester
WORKDIR /src
