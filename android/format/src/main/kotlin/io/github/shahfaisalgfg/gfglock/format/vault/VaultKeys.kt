// VaultKeys.kt - a vault's keys (gfglock/core/vault/keys.py): wrapping, sub-keys, the recovery key,
// and sealing to the vault's public key.
//
// A vault has one random master key. The password (through Argon2id) and the recovery key (through
// HKDF) each wrap it, so changing either rewrites a few bytes of the header and no file. Every other
// key is derived from the master key with HKDF and a fixed label.
//
// The recovery key is 32 random bytes shown as 14 groups of four Crockford base32 characters: 52
// characters carry the key and the last 4 a check, so a mistyped group is caught before any
// decryption is tried. Reading treats I and L as 1 and O as 0.

package io.github.shahfaisalgfg.gfglock.format.vault

import io.github.shahfaisalgfg.gfglock.format.AesGcm
import io.github.shahfaisalgfg.gfglock.format.Argon2id
import io.github.shahfaisalgfg.gfglock.format.AuthenticationException
import io.github.shahfaisalgfg.gfglock.format.GfgLockException
import io.github.shahfaisalgfg.gfglock.format.KdfGate
import io.github.shahfaisalgfg.gfglock.format.KdfParams
import io.github.shahfaisalgfg.gfglock.format.hkdfSha256
import io.github.shahfaisalgfg.gfglock.format.passwordBytes
import io.github.shahfaisalgfg.gfglock.format.randomBytes
import io.github.shahfaisalgfg.gfglock.format.sha256
import io.github.shahfaisalgfg.gfglock.format.toHex
import java.math.BigInteger
import java.security.SecureRandom
import java.util.Locale
import org.bouncycastle.crypto.agreement.X25519Agreement
import org.bouncycastle.crypto.params.X25519PrivateKeyParameters
import org.bouncycastle.crypto.params.X25519PublicKeyParameters

/** A password, recovery key, or wrapped key that doesn't open; the message suits the user. */
public class VaultKeyException(message: String, cause: Throwable? = null) : GfgLockException(message, cause)

/** The vault key functions, shared by the header, blobs, and index. */
public object VaultKeys {
    public const val KEY_SIZE: Int = 32
    public const val NONCE_SIZE: Int = 12
    public const val TAG_SIZE: Int = 16
    public const val WRAPPED_SIZE: Int = NONCE_SIZE + KEY_SIZE + TAG_SIZE
    public const val PUBLIC_KEY_SIZE: Int = 32
    public const val RECOVERY_ALPHABET: String = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
    private const val RECOVERY_DATA_CHARS = 52 // 256 bits in 5-bit characters, the last padded with 4 zero bits
    private const val RECOVERY_CHECK_CHARS = 4
    private const val RECOVERY_GROUP = 4
    private val random = SecureRandom()

    /** A fresh random 256-bit key. */
    public fun newKey(): ByteArray = randomBytes(KEY_SIZE)

    /** A key for one purpose, derived from [master] with HKDF-SHA256. */
    public fun subkey(master: ByteArray, label: ByteArray, salt: ByteArray? = null): ByteArray = hkdfSha256(master, salt, label)

    /** nonce | AES-256-GCM ciphertext | tag. */
    public fun seal(key: ByteArray, plaintext: ByteArray, aad: ByteArray): ByteArray {
        val nonce = randomBytes(NONCE_SIZE)
        return nonce + AesGcm(key).seal(nonce, plaintext, aad)
    }

    /** The plaintext of [seal]'s output; [VaultKeyException] with [message] when it doesn't open. */
    public fun openSealed(key: ByteArray, sealed: ByteArray, aad: ByteArray, message: String): ByteArray {
        if (sealed.size < NONCE_SIZE + TAG_SIZE) throw VaultKeyException(message)
        try {
            return AesGcm(key).open(sealed.copyOf(NONCE_SIZE), sealed, aad, NONCE_SIZE, sealed.size - NONCE_SIZE)
        } catch (error: AuthenticationException) {
            throw VaultKeyException(message, error)
        }
    }

    /** The key that wraps the master key for this password. */
    public fun passwordKek(password: String, kdf: KdfParams, salt: ByteArray, argon2: Argon2id): ByteArray {
        kdf.check()
        return KdfGate.derive(argon2, passwordBytes(password), salt, kdf)
    }

    /** The key that wraps the master key for this recovery key. */
    public fun recoveryKek(recoveryKey: ByteArray, vaultId: ByteArray): ByteArray =
        subkey(recoveryKey, "gfgLock vault recovery slot".toByteArray(), salt = vaultId)

    // ── The recovery key as text ──────────────────────────────────────

    /** A fresh recovery key (32 random bytes). */
    public fun newRecoveryKey(): ByteArray = randomBytes(KEY_SIZE)

    /** The key as 14 groups of four characters, the last group a check: ABCD-EFGH-... */
    public fun formatRecoveryKey(key: ByteArray): String {
        require(key.size == KEY_SIZE) { "a recovery key is 32 bytes" }
        val text = base32(key, RECOVERY_DATA_CHARS) + check(key)
        return text.chunked(RECOVERY_GROUP).joinToString("-")
    }

    /** The key from its text, ignoring spaces, hyphens, and case; [VaultKeyException] when it is mistyped. */
    public fun parseRecoveryKey(text: String): ByteArray {
        val chars = StringBuilder()
        for (c in text.uppercase(Locale.ROOT)) {
            if (c == '-' || Character.isWhitespace(c) || Character.isSpaceChar(c)) continue
            chars.append(
                when (c) {
                    'O' -> '0'
                    'I', 'L' -> '1'
                    else -> c
                },
            )
        }
        if (chars.length != RECOVERY_DATA_CHARS + RECOVERY_CHECK_CHARS || chars.any { it !in RECOVERY_ALPHABET }) {
            throw VaultKeyException("That isn't a recovery key: it has 14 groups of four letters and numbers")
        }
        var value = BigInteger.ZERO
        for (c in chars.substring(0, RECOVERY_DATA_CHARS)) {
            value = value.shiftLeft(5).or(BigInteger.valueOf(RECOVERY_ALPHABET.indexOf(c).toLong()))
        }
        if (value.toInt() and 0xF != 0) throw VaultKeyException("That recovery key has a mistyped group; check each one")
        val key = toFixedBytes(value.shiftRight(4), KEY_SIZE)
        if (check(key) != chars.substring(RECOVERY_DATA_CHARS)) {
            throw VaultKeyException("That recovery key has a mistyped group; check each one")
        }
        return key
    }

    private fun base32(data: ByteArray, chars: Int): String {
        val value = BigInteger(1, data).shiftLeft(chars * 5 - data.size * 8)
        return buildString {
            for (i in 0 until chars) append(RECOVERY_ALPHABET[value.shiftRight(5 * (chars - 1 - i)).toInt() and 31])
        }
    }

    private fun check(key: ByteArray): String =
        base32(sha256("gfgLock recovery key check".toByteArray(), key).copyOf(3), 5).substring(0, RECOVERY_CHECK_CHARS)

    private fun toFixedBytes(value: BigInteger, size: Int): ByteArray {
        val raw = value.toByteArray()
        return when {
            raw.size == size -> raw
            raw.size > size -> raw.copyOfRange(raw.size - size, raw.size)
            else -> ByteArray(size - raw.size) + raw
        }
    }

    // ── Sealing to the vault's public key (adding files while it is locked) ──

    /** (private, public) raw X25519 keys. */
    public fun newKeyPair(): Pair<ByteArray, ByteArray> {
        val private = X25519PrivateKeyParameters(random)
        return private.encoded to private.generatePublicKey().encoded
    }

    /** (ephemeral public key, shared key) for sealing something only the vault's private key opens. */
    public fun sealTo(publicKey: ByteArray, label: ByteArray): Pair<ByteArray, ByteArray> {
        val ephemeral = X25519PrivateKeyParameters(random)
        val ephemeralPublic = ephemeral.generatePublicKey().encoded
        val shared = exchange(ephemeral, publicKey)
        return ephemeralPublic to subkey(shared, label, salt = ephemeralPublic + publicKey)
    }

    /** The shared key [sealTo] gave the sender, recovered with the vault's private key. */
    public fun unsealKey(privateKey: ByteArray, ephemeralPublic: ByteArray, label: ByteArray): ByteArray {
        val private = X25519PrivateKeyParameters(privateKey, 0)
        val public = private.generatePublicKey().encoded
        return subkey(exchange(private, ephemeralPublic), label, salt = ephemeralPublic + public)
    }

    /** The public key that belongs to a raw private key. */
    public fun publicKeyOf(privateKey: ByteArray): ByteArray = X25519PrivateKeyParameters(privateKey, 0).generatePublicKey().encoded

    private fun exchange(private: X25519PrivateKeyParameters, publicKey: ByteArray): ByteArray {
        if (publicKey.size != PUBLIC_KEY_SIZE) throw VaultKeyException("a vault key has the wrong size")
        val agreement = X25519Agreement()
        agreement.init(private)
        val shared = ByteArray(agreement.agreementSize)
        try {
            agreement.calculateAgreement(X25519PublicKeyParameters(publicKey, 0), shared, 0)
        } catch (error: IllegalStateException) { // an all-zero result, as the desktop's library refuses
            throw VaultKeyException("a vault key is invalid", error)
        }
        return shared
    }

    /** A short, comparable name for a vault's public key (other apps pin it). */
    public fun fingerprint(publicKey: ByteArray): String =
        sha256("gfgLock vault public key".toByteArray(), publicKey).toHex().substring(0, 32)
}
