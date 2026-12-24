// BiometricKeys.kt - opt-in biometric unlock for a vault.
//
// The vault's master key is kept wrapped by an RSA key in the Android Keystore. Wrapping uses the
// public half, so each password unlock can store the key again without a prompt; unwrapping needs
// the private half, which the Keystore releases only after a strong biometric check, and which a
// new fingerprint or face enrolment destroys. The wrapped key is refused after a restart or 72
// hours, so the password is asked for again then.

package io.github.shahfaisalgfg.gfglock.vaults

import android.content.Context
import android.os.Build
import android.provider.Settings
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import androidx.core.content.edit
import java.security.KeyFactory
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.PrivateKey
import java.security.spec.MGF1ParameterSpec
import java.security.spec.X509EncodedKeySpec
import javax.crypto.Cipher
import javax.crypto.spec.OAEPParameterSpec
import javax.crypto.spec.PSource

class BiometricKeys(private val context: Context) {
    private val prefs = context.getSharedPreferences("biometric", Context.MODE_PRIVATE)
    private val keyStore = KeyStore.getInstance(KEYSTORE).apply { load(null) }

    /** Keep [master] for biometric unlock (makes the Keystore key the first time). */
    fun store(vaultId: String, master: ByteArray) {
        val alias = alias(vaultId)
        if (!keyStore.containsAlias(alias)) generate(alias)
        // The public key goes through the default provider: the Keystore's own refuses OAEP with SHA-256 here.
        val public = KeyFactory.getInstance("RSA").generatePublic(X509EncodedKeySpec(keyStore.getCertificate(alias).publicKey.encoded))
        val cipher = Cipher.getInstance(TRANSFORMATION).apply { init(Cipher.ENCRYPT_MODE, public, OAEP) }
        prefs.edit {
            putString("$vaultId.key", Base64.encodeToString(cipher.doFinal(master), Base64.NO_WRAP))
            putLong("$vaultId.time", System.currentTimeMillis())
            putInt("$vaultId.boot", bootCount())
        }
    }

    /** True when a kept key may be used now (same restart, within 72 hours). */
    fun usable(vaultId: String): Boolean {
        if (!prefs.contains("$vaultId.key") || !keyStore.containsAlias(alias(vaultId))) return false
        val age = System.currentTimeMillis() - prefs.getLong("$vaultId.time", 0)
        return age in 0 until MAX_AGE_MS && prefs.getInt("$vaultId.boot", -1) == bootCount()
    }

    /**
     * The cipher the biometric prompt unlocks. Throws KeyPermanentlyInvalidatedException (a
     * GeneralSecurityException) when a new enrolment destroyed the key.
     */
    fun decryptCipher(vaultId: String): Cipher =
        Cipher.getInstance(TRANSFORMATION).apply { init(Cipher.DECRYPT_MODE, keyStore.getKey(alias(vaultId), null) as PrivateKey, OAEP) }

    /** The master key, with the cipher the prompt authenticated. */
    fun unwrap(vaultId: String, cipher: Cipher): ByteArray =
        cipher.doFinal(Base64.decode(prefs.getString("$vaultId.key", null), Base64.NO_WRAP))

    /** Forget the kept key and the Keystore key. */
    fun forget(vaultId: String) {
        prefs.edit { remove("$vaultId.key"); remove("$vaultId.time"); remove("$vaultId.boot") }
        runCatching { keyStore.deleteEntry(alias(vaultId)) }
    }

    private fun generate(alias: String) {
        val spec = KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_DECRYPT or KeyProperties.PURPOSE_ENCRYPT)
            .setKeySize(2048)
            .setDigests(KeyProperties.DIGEST_SHA256, KeyProperties.DIGEST_SHA1)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_RSA_OAEP)
            .setUserAuthenticationRequired(true)
            .setInvalidatedByBiometricEnrollment(true)
            .apply {
                if (Build.VERSION.SDK_INT >= 30) {
                    setUserAuthenticationParameters(0, KeyProperties.AUTH_BIOMETRIC_STRONG)
                } else {
                    @Suppress("DEPRECATION")
                    setUserAuthenticationValidityDurationSeconds(-1)
                }
            }
            .build()
        KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_RSA, KEYSTORE).apply { initialize(spec) }.generateKeyPair()
    }

    private fun bootCount(): Int = Settings.Global.getInt(context.contentResolver, Settings.Global.BOOT_COUNT, -1)

    private fun alias(vaultId: String) = "gfglock-vault-$vaultId"

    private companion object {
        const val KEYSTORE = "AndroidKeyStore"
        const val TRANSFORMATION = "RSA/ECB/OAEPWithSHA-256AndMGF1Padding"
        const val MAX_AGE_MS = 72L * 60 * 60 * 1000
        val OAEP = OAEPParameterSpec("SHA-256", "MGF1", MGF1ParameterSpec.SHA1, PSource.PSpecified.DEFAULT)
    }
}
