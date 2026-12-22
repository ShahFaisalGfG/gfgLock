// Crypto.kt - the primitives every format here is built from: randomness, SHA-256, HMAC, HKDF,
// PBKDF2, and the two AEADs (AES-256-GCM and ChaCha20-Poly1305) as one-shot seal and open.
//
// AES-GCM comes from the platform (javax.crypto). ChaCha20-Poly1305 comes from the platform where
// it exists (Java 11+, Android 9+) and from Bouncy Castle's pure-Java code below that.

package io.github.shahfaisalgfg.gfglock.format

import java.security.GeneralSecurityException
import java.security.MessageDigest
import java.security.NoSuchAlgorithmException
import java.security.SecureRandom
import javax.crypto.AEADBadTagException
import javax.crypto.Cipher
import javax.crypto.Mac
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.IvParameterSpec
import javax.crypto.spec.SecretKeySpec
import org.bouncycastle.crypto.InvalidCipherTextException
import org.bouncycastle.crypto.params.AEADParameters
import org.bouncycastle.crypto.params.KeyParameter
import org.bouncycastle.crypto.modes.ChaCha20Poly1305 as BcChaCha20Poly1305

internal const val KEY_SIZE = 32
internal const val TAG_SIZE = 16
internal const val AEAD_NONCE_SIZE = 12

private val random = SecureRandom()

/** Fresh random bytes from the platform's secure generator. */
internal fun randomBytes(size: Int): ByteArray = ByteArray(size).also { random.nextBytes(it) }

internal fun sha256(vararg parts: ByteArray): ByteArray {
    val digest = MessageDigest.getInstance("SHA-256")
    parts.forEach(digest::update)
    return digest.digest()
}

internal fun hmacSha256(key: ByteArray, vararg parts: ByteArray): ByteArray {
    val mac = Mac.getInstance("HmacSHA256")
    mac.init(hmacKey(key))
    parts.forEach(mac::update)
    return mac.doFinal()
}

// HMAC pads a short key with zero bytes, so an empty key (which SecretKeySpec refuses) is the same
// key as a single zero byte.
private fun hmacKey(key: ByteArray): SecretKeySpec = SecretKeySpec(if (key.isEmpty()) ByteArray(1) else key, "HmacSHA256")

/** HKDF-SHA256 (RFC 5869). A null salt means HashLen zero bytes, as in Python's `cryptography`. */
internal fun hkdfSha256(ikm: ByteArray, salt: ByteArray?, info: ByteArray, length: Int = KEY_SIZE): ByteArray {
    val prk = hmacSha256(salt ?: ByteArray(32), ikm)
    val out = ByteArray(length)
    var previous = ByteArray(0)
    var done = 0
    var counter = 1
    while (done < length) {
        previous = hmacSha256(prk, previous, info, byteArrayOf(counter.toByte()))
        val take = minOf(previous.size, length - done)
        previous.copyInto(out, done, 0, take)
        done += take
        counter++
    }
    return out
}

/** PBKDF2-HMAC-SHA256 over raw bytes (the platform's PBKDF2 takes chars and encodes them its own way). */
internal fun pbkdf2Sha256(password: ByteArray, salt: ByteArray, iterations: Int, length: Int): ByteArray {
    val mac = Mac.getInstance("HmacSHA256")
    mac.init(hmacKey(password))
    val out = ByteArray(length)
    var block = 1
    var done = 0
    while (done < length) {
        mac.update(salt)
        mac.update(byteArrayOf((block ushr 24).toByte(), (block ushr 16).toByte(), (block ushr 8).toByte(), block.toByte()))
        var u = mac.doFinal()
        val t = u.copyOf()
        repeat(iterations - 1) {
            u = mac.doFinal(u)
            for (i in t.indices) t[i] = (t[i].toInt() xor u[i].toInt()).toByte()
        }
        val take = minOf(t.size, length - done)
        t.copyInto(out, done, 0, take)
        done += take
        block++
    }
    return out
}

internal fun ByteArray.toHex(): String = joinToString("") { "%02x".format(it.toInt() and 0xff) }

internal fun hexToBytes(text: String): ByteArray {
    require(text.length % 2 == 0) { "odd hex length" }
    return ByteArray(text.length / 2) { i ->
        val hi = Character.digit(text[2 * i], 16)
        val lo = Character.digit(text[2 * i + 1], 16)
        require(hi >= 0 && lo >= 0) { "not hex" }
        (hi shl 4 or lo).toByte()
    }
}

/** Thrown by [Aead.open] when the tag doesn't match (a wrong key, or changed data). */
internal class AuthenticationException : GeneralSecurityException("authentication failed")

/** An AEAD with a 12-byte nonce and a 16-byte tag appended to the ciphertext. */
internal interface Aead {
    fun seal(nonce: ByteArray, plaintext: ByteArray, aad: ByteArray, offset: Int = 0, length: Int = plaintext.size): ByteArray
    fun open(nonce: ByteArray, sealed: ByteArray, aad: ByteArray, offset: Int = 0, length: Int = sealed.size): ByteArray
}

/** AES-256-GCM from the platform. A new Cipher per call: GCM refuses to reuse one with the same key and nonce. */
internal class AesGcm(key: ByteArray) : Aead {
    private val key = SecretKeySpec(key.copyOf(), "AES")

    init {
        require(key.size == KEY_SIZE) { "key must be 32 bytes" }
    }

    override fun seal(nonce: ByteArray, plaintext: ByteArray, aad: ByteArray, offset: Int, length: Int): ByteArray {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, key, GCMParameterSpec(TAG_SIZE * 8, nonce))
        cipher.updateAAD(aad)
        return cipher.doFinal(plaintext, offset, length)
    }

    override fun open(nonce: ByteArray, sealed: ByteArray, aad: ByteArray, offset: Int, length: Int): ByteArray {
        if (length < TAG_SIZE) throw AuthenticationException()
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, key, GCMParameterSpec(TAG_SIZE * 8, nonce))
        cipher.updateAAD(aad)
        try {
            return cipher.doFinal(sealed, offset, length)
        } catch (error: AEADBadTagException) {
            throw AuthenticationException()
        }
    }
}

/** ChaCha20-Poly1305 (RFC 8439): the platform's where it has one, else Bouncy Castle's. */
internal class ChaChaPoly(key: ByteArray, private val usePlatform: Boolean = PLATFORM_CHACHA) : Aead {
    private val key = key.copyOf()

    init {
        require(key.size == KEY_SIZE) { "key must be 32 bytes" }
    }

    override fun seal(nonce: ByteArray, plaintext: ByteArray, aad: ByteArray, offset: Int, length: Int): ByteArray =
        if (usePlatform) platform(Cipher.ENCRYPT_MODE, nonce, plaintext, aad, offset, length)
        else bouncyCastle(true, nonce, plaintext, aad, offset, length)

    override fun open(nonce: ByteArray, sealed: ByteArray, aad: ByteArray, offset: Int, length: Int): ByteArray {
        if (length < TAG_SIZE) throw AuthenticationException()
        return if (usePlatform) platform(Cipher.DECRYPT_MODE, nonce, sealed, aad, offset, length)
        else bouncyCastle(false, nonce, sealed, aad, offset, length)
    }

    private fun platform(mode: Int, nonce: ByteArray, input: ByteArray, aad: ByteArray, offset: Int, length: Int): ByteArray {
        val cipher = Cipher.getInstance("ChaCha20-Poly1305")
        cipher.init(mode, SecretKeySpec(key, "ChaCha20"), IvParameterSpec(nonce))
        cipher.updateAAD(aad)
        try {
            return cipher.doFinal(input, offset, length)
        } catch (error: AEADBadTagException) {
            throw AuthenticationException()
        }
    }

    private fun bouncyCastle(encrypt: Boolean, nonce: ByteArray, input: ByteArray, aad: ByteArray, offset: Int, length: Int): ByteArray {
        val cipher = BcChaCha20Poly1305()
        cipher.init(encrypt, AEADParameters(KeyParameter(key), TAG_SIZE * 8, nonce, aad))
        val out = ByteArray(cipher.getOutputSize(length))
        var written = cipher.processBytes(input, offset, length, out, 0)
        try {
            written += cipher.doFinal(out, written)
        } catch (error: InvalidCipherTextException) {
            throw AuthenticationException()
        }
        return if (written == out.size) out else out.copyOf(written)
    }

    companion object {
        /** True where javax.crypto has ChaCha20-Poly1305 (Java 11+, Android 9+). */
        val PLATFORM_CHACHA: Boolean = try {
            Cipher.getInstance("ChaCha20-Poly1305")
            true
        } catch (error: NoSuchAlgorithmException) {
            false
        } catch (error: GeneralSecurityException) {
            false
        }
    }
}
