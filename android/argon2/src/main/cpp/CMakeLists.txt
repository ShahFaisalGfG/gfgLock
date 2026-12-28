# The PHC reference Argon2 (portable ref.c, no SIMD) plus the JNI bridge, one shared library.
cmake_minimum_required(VERSION 3.22.1)
project(gfgargon2 C)

add_library(gfgargon2 SHARED
    gfgargon2_jni.c
    phc-argon2/src/argon2.c
    phc-argon2/src/core.c
    phc-argon2/src/encoding.c
    phc-argon2/src/ref.c
    phc-argon2/src/thread.c
    phc-argon2/src/blake2/blake2b.c
)
target_include_directories(gfgargon2 PRIVATE phc-argon2/include phc-argon2/src)
target_compile_options(gfgargon2 PRIVATE -O3 -fvisibility=hidden)
# 16 KB pages (Android 15+ devices may use them).
target_link_options(gfgargon2 PRIVATE "-Wl,-z,max-page-size=16384" "-Wl,-z,common-page-size=16384")
