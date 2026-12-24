// V1.kt - decrypting files made by gfgLock 3.1 and older (py_cipher.decrypt_stream_v1); they are
// never written any more.
//
// Layout: salt(16) | nonce(12) or iv(16) | u32 chunk field (ignored) | E(name + NUL + data) |
// tag(16, AEAD only), keyed with PBKDF2-HMAC-SHA256(UTF-8 password, salt, 200000). The method comes
// from the extension: .gfglock AES-256-GCM, .gfgcha ChaCha20-Poly1305, .gfglck AES-256-CFB (no tag,
// so a wrong password only shows as a stored name that isn't a name).
//
// The whole body is one AEAD message, so plaintext is written before the tag at the end is checked:
// write to a temporary file and keep it only when this returns.

package io.github.shahfaisalgfg.gfglock.format

import java.io.ByteArrayOutputStream
import java.io.InputStream
import java.io.OutputStream
import org.bouncycastle.crypto.InvalidCipherTextException
import org.bouncycastle.crypto.engines.AESEngine
import org.bouncycastle.crypto.modes.CFBBlockCipher
import org.bouncycastle.crypto.modes.ChaCha20Poly1305
import org.bouncycastle.crypto.modes.GCMBlockCipher
import org.bouncycastle.crypto.params.AEADParameters
import org.bouncycastle.crypto.params.KeyParameter
import org.bouncycastle.crypto.params.ParametersWithIV

/** The three v1 methods, their IV sizes, and their extensions. */
public enum class V1Algorithm(public val ivSize: Int, public val tagSize: Int, public val extension: String) {
    GCM(12, TAG_SIZE, ".gfglock"),
    CHACHA(12, TAG_SIZE, ".gfgcha"),
    CFB(16, 0, ".gfglck"),
}

/** Decrypting v1 files. */
public object V1 {
    public const val ITERATIONS: Int = 200_000
    public const val SALT_SIZE: Int = 16
    public const val CHUNK_FIELD_SIZE: Int = 4
    public const val MAX_NAME_BYTES: Int = 4096
    private const val BLOCK = 1 shl 20

    /** The v1 method for a file name's extension (any case), or null. */
    public fun algorithmFor(fileName: String): V1Algorithm? =
        V1Algorithm.entries.firstOrNull { fileName.lowercase(java.util.Locale.ROOT).endsWith(it.extension) }

    /** Bytes a v1 file adds around its encrypted name and data: salt, IV, chunk field, and tag. */
    public fun overhead(algorithm: V1Algorithm): Int = SALT_SIZE + algorithm.ivSize + CHUNK_FIELD_SIZE + algorithm.tagSize

    /** A v1 file's key: PBKDF2-HMAC-SHA256 of the password's UTF-8 (not normalized, as 3.1 did). */
    public fun deriveKey(password: String, salt: ByteArray): ByteArray =
        pbkdf2Sha256(strictUtf8(password), salt, ITERATIONS, KEY_SIZE)

    /** Decrypt a v1 file from [input] into [output]; returns the stored name's raw bytes (untrusted). */
    public fun decrypt(
        input: InputStream,
        output: OutputStream,
        algorithm: V1Algorithm,
        password: String,
        cancel: CancelSignal? = null,
        progress: ((Long) -> Unit)? = null,
    ): ByteArray {
        cancel.check()
        val head = ByteArray(SALT_SIZE + algorithm.ivSize + CHUNK_FIELD_SIZE)
        if (readUpTo(input, head, 0, head.size) != head.size) throw CipherException(TOO_SMALL)
        val key = deriveKey(password, head.copyOf(SALT_SIZE))
        val iv = head.copyOfRange(SALT_SIZE, SALT_SIZE + algorithm.ivSize)
        val cipher = V1Stream(algorithm, key, iv)
        val splitter = NameSplitter(output)
        val buffer = ByteArray(BLOCK)
        var body = 0L
        while (true) {
            cancel.check()
            val n = input.read(buffer)
            if (n < 0) break
            body += n
            splitter.write(cipher.update(buffer, n))
            progress?.invoke(head.size + body)
        }
        // Python checks the size first; a stream's size is known only here, before the tag is judged.
        if (body < algorithm.tagSize + 1) throw CipherException(TOO_SMALL)
        splitter.write(cipher.finish())
        if (!splitter.found) throw CipherException(V1_BAD_NAME)
        return splitter.name.toByteArray()
    }

    /** One v1 body as a stream: GCM and ChaCha hold back the last 16 bytes as the tag. */
    private class V1Stream(private val algorithm: V1Algorithm, key: ByteArray, iv: ByteArray) {
        private val gcm = if (algorithm == V1Algorithm.GCM) GCMBlockCipher.newInstance(AESEngine.newInstance()) else null
        private val chacha = if (algorithm == V1Algorithm.CHACHA) ChaCha20Poly1305() else null
        private val cfb = if (algorithm == V1Algorithm.CFB) CFBBlockCipher.newInstance(AESEngine.newInstance(), 128) else null

        init {
            when (algorithm) {
                V1Algorithm.GCM -> gcm!!.init(false, AEADParameters(KeyParameter(key), TAG_SIZE * 8, iv))
                V1Algorithm.CHACHA -> chacha!!.init(false, AEADParameters(KeyParameter(key), TAG_SIZE * 8, iv))
                V1Algorithm.CFB -> cfb!!.init(false, ParametersWithIV(KeyParameter(key), iv))
            }
        }

        fun update(data: ByteArray, length: Int): ByteArray = when (algorithm) {
            V1Algorithm.GCM -> ByteArray(gcm!!.getUpdateOutputSize(length)).let { it.copyOf(gcm.processBytes(data, 0, length, it, 0)) }
            V1Algorithm.CHACHA -> ByteArray(chacha!!.getUpdateOutputSize(length)).let { it.copyOf(chacha.processBytes(data, 0, length, it, 0)) }
            V1Algorithm.CFB -> ByteArray(length).also { cfb!!.processBytes(data, 0, length, it, 0) }
        }

        fun finish(): ByteArray = try {
            when (algorithm) {
                V1Algorithm.GCM -> ByteArray(gcm!!.getOutputSize(0)).let { it.copyOf(gcm.doFinal(it, 0)) }
                V1Algorithm.CHACHA -> ByteArray(chacha!!.getOutputSize(0)).let { it.copyOf(chacha.doFinal(it, 0)) }
                V1Algorithm.CFB -> ByteArray(0)
            }
        } catch (error: InvalidCipherTextException) {
            throw CipherException(AUTH_FAILED)
        }
    }

    /** Passes v1 plaintext on once the stored name and its NUL have been taken off. */
    private class NameSplitter(private val output: OutputStream) {
        val name = ByteArrayOutputStream()
        var found = false

        fun write(plain: ByteArray) {
            if (found) {
                output.write(plain)
                return
            }
            val nul = plain.indexOf(0)
            name.write(plain, 0, if (nul < 0) plain.size else nul)
            if (name.size() > MAX_NAME_BYTES) throw CipherException(V1_BAD_NAME)
            if (nul >= 0) {
                found = true
                output.write(plain, nul + 1, plain.size - nul - 1)
            }
        }
    }
}
