// Kdf.kt - turning a password into a key: Argon2id costs (stored in every v2 header and vault
// header), the password's bytes, and the Argon2id implementations.
//
// The app derives with the native PHC reference code (the :argon2 module, 4 threads, memory
// outside the Java heap). BouncyCastleArgon2 is the pure-Java reference used by the tests on the PC.
// A phone has far less memory than a PC, so derivations run one at a time (desktop: a 1 GiB budget).

package io.github.shahfaisalgfg.gfglock.format

import java.nio.ByteBuffer
import java.nio.CharBuffer
import java.nio.charset.CharacterCodingException
import java.nio.charset.CodingErrorAction
import java.text.Normalizer
import org.bouncycastle.crypto.generators.Argon2BytesGenerator
import org.bouncycastle.crypto.params.Argon2Parameters

/** Argon2id cost settings, stored in every header so they can rise in later versions. */
public data class KdfParams(
    val memoryKib: Int = 256 * 1024,
    val iterations: Int = 3,
    val lanes: Int = 4,
) {
    /** Throws [FormatException] unless the costs are within what a header may ask for. */
    public fun check() {
        if (lanes !in 1..16) throw FormatException("unsupported key derivation lanes")
        if (iterations !in 1..10) throw FormatException("unsupported key derivation iterations")
        if (memoryKib < 8 * lanes || memoryKib > 1024 * 1024) throw FormatException("unsupported key derivation memory")
    }

    public companion object {
        /** The desktop's default: 256 MiB, 3 passes, 4 lanes. */
        public val DEFAULT: KdfParams = KdfParams()
    }
}

/** Argon2id (version 0x13) with no secret key or associated data, giving a 32-byte key. */
public fun interface Argon2id {
    /** The key for this secret, salt, and costs. Throws [OutOfMemoryError] when the memory can't be had. */
    public fun derive(secret: ByteArray, salt: ByteArray, params: KdfParams): ByteArray
}

/** Bouncy Castle's single-threaded Argon2id on the Java heap: the reference the tests compare against. */
public object BouncyCastleArgon2 : Argon2id {
    override fun derive(secret: ByteArray, salt: ByteArray, params: KdfParams): ByteArray {
        val generator = Argon2BytesGenerator()
        generator.init(
            Argon2Parameters.Builder(Argon2Parameters.ARGON2_id)
                .withVersion(Argon2Parameters.ARGON2_VERSION_13)
                .withSalt(salt)
                .withMemoryAsKB(params.memoryKib)
                .withIterations(params.iterations)
                .withParallelism(params.lanes)
                .build(),
        )
        val out = ByteArray(KEY_SIZE)
        generator.generateBytes(secret, out)
        return out
    }
}

/** Runs derivations one at a time, so two runs never ask a phone for 512 MiB at once. */
internal object KdfGate {
    private val lock = Any()

    fun derive(argon2: Argon2id, secret: ByteArray, salt: ByteArray, params: KdfParams): ByteArray =
        synchronized(lock) { argon2.derive(secret, salt, params) }
}

/**
 * The password as Argon2id input: NFC-normalized UTF-8, so the same text always gives one key.
 * Text that isn't valid Unicode (a lone surrogate) is refused, as the desktop refuses it.
 */
public fun passwordBytes(password: String): ByteArray = strictUtf8(Normalizer.normalize(password, Normalizer.Form.NFC))

/** The text as UTF-8; IllegalArgumentException for a lone surrogate (Python's encode raises there). */
internal fun strictUtf8(text: String): ByteArray {
    val encoder = Charsets.UTF_8.newEncoder()
        .onMalformedInput(CodingErrorAction.REPORT)
        .onUnmappableCharacter(CodingErrorAction.REPORT)
    try {
        val buffer: ByteBuffer = encoder.encode(CharBuffer.wrap(text))
        return ByteArray(buffer.remaining()).also { buffer.get(it) }
    } catch (error: CharacterCodingException) {
        throw IllegalArgumentException("the password contains characters that can't be used", error)
    }
}

/** UTF-8 bytes as text, or null when they aren't valid UTF-8. */
internal fun decodeUtf8OrNull(raw: ByteArray): String? {
    val decoder = Charsets.UTF_8.newDecoder()
        .onMalformedInput(CodingErrorAction.REPORT)
        .onUnmappableCharacter(CodingErrorAction.REPORT)
    return try {
        decoder.decode(ByteBuffer.wrap(raw)).toString()
    } catch (error: CharacterCodingException) {
        null
    }
}
