// gfgargon2_jni.c - NativeArgon2.derive(): Argon2id (version 0x13) of a secret with a salt and costs.
//
// The secret is copied out of the Java array and wiped once used; the key is copied into a new Java
// array and wiped here. A failed allocation throws OutOfMemoryError, so the app can offer a lighter
// cost; any other Argon2 failure throws IllegalArgumentException with the library's text.

#include <jni.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#include "argon2.h"

static void wipe(void *data, size_t size) {
    volatile uint8_t *p = (volatile uint8_t *) data;
    while (size--) *p++ = 0;
}

static void throw_named(JNIEnv *env, const char *class_name, const char *message) {
    jclass type = (*env)->FindClass(env, class_name);
    if (type != NULL) (*env)->ThrowNew(env, type, message);
}

JNIEXPORT jbyteArray JNICALL
Java_io_github_shahfaisalgfg_gfglock_argon2_NativeArgon2_deriveNative(
        JNIEnv *env, jclass clazz, jbyteArray secret, jbyteArray salt, jint iterations, jint memory_kib,
        jint lanes, jint threads, jint length) {
    (void) clazz;
    jsize secret_size = (*env)->GetArrayLength(env, secret);
    jsize salt_size = (*env)->GetArrayLength(env, salt);
    if (length <= 0 || iterations <= 0 || memory_kib <= 0 || lanes <= 0 || threads <= 0) {
        throw_named(env, "java/lang/IllegalArgumentException", "Argon2id costs must be positive");
        return NULL;
    }
    uint8_t *pwd = malloc(secret_size > 0 ? (size_t) secret_size : 1);
    uint8_t *salt_bytes = malloc(salt_size > 0 ? (size_t) salt_size : 1);
    uint8_t *out = malloc((size_t) length);
    if (pwd == NULL || salt_bytes == NULL || out == NULL) {
        free(pwd);
        free(salt_bytes);
        free(out);
        throw_named(env, "java/lang/OutOfMemoryError", "no memory for Argon2id");
        return NULL;
    }
    (*env)->GetByteArrayRegion(env, secret, 0, secret_size, (jbyte *) pwd);
    (*env)->GetByteArrayRegion(env, salt, 0, salt_size, (jbyte *) salt_bytes);

    argon2_context context;
    memset(&context, 0, sizeof context);
    context.out = out;
    context.outlen = (uint32_t) length;
    context.pwd = pwd;
    context.pwdlen = (uint32_t) secret_size;
    context.salt = salt_bytes;
    context.saltlen = (uint32_t) salt_size;
    context.t_cost = (uint32_t) iterations;
    context.m_cost = (uint32_t) memory_kib;
    context.lanes = (uint32_t) lanes;
    context.threads = (uint32_t) (threads < lanes ? threads : lanes);
    context.version = ARGON2_VERSION_13;
    context.flags = ARGON2_FLAG_CLEAR_PASSWORD;

    int result = argon2_ctx(&context, Argon2_id);
    wipe(pwd, (size_t) secret_size);
    free(pwd);
    free(salt_bytes);

    jbyteArray key = NULL;
    if (result == ARGON2_OK) {
        key = (*env)->NewByteArray(env, length);
        if (key != NULL) (*env)->SetByteArrayRegion(env, key, 0, length, (const jbyte *) out);
    } else if (result == ARGON2_MEMORY_ALLOCATION_ERROR) {
        throw_named(env, "java/lang/OutOfMemoryError", argon2_error_message(result));
    } else {
        throw_named(env, "java/lang/IllegalArgumentException", argon2_error_message(result));
    }
    wipe(out, (size_t) length);
    free(out);
    return key;
}
