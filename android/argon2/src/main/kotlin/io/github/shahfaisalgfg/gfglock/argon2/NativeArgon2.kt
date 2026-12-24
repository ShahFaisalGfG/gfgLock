// NativeArgon2.kt - the app's Argon2id: the PHC reference code through JNI, one derivation using up
// to [threads] threads (4 by default, one per lane of the desktop's cost).

package io.github.shahfaisalgfg.gfglock.argon2

import io.github.shahfaisalgfg.gfglock.format.Argon2id
import io.github.shahfaisalgfg.gfglock.format.KdfParams

/** Argon2id in native code. Throws [OutOfMemoryError] when the device can't give the memory. */
public class NativeArgon2(private val threads: Int = 4) : Argon2id {
    override fun derive(secret: ByteArray, salt: ByteArray, params: KdfParams): ByteArray =
        deriveNative(secret, salt, params.iterations, params.memoryKib, params.lanes, threads, KEY_LENGTH)

    private companion object {
        const val KEY_LENGTH = 32

        init {
            System.loadLibrary("gfgargon2")
        }

        @JvmStatic
        external fun deriveNative(
            secret: ByteArray,
            salt: ByteArray,
            iterations: Int,
            memoryKib: Int,
            lanes: Int,
            threads: Int,
            length: Int,
        ): ByteArray
    }
}
