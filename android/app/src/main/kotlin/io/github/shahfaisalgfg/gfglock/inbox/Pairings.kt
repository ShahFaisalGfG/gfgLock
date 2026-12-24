// Pairings.kt - which apps may add files to which vaults, and how an app is recognised: by its
// package name and the SHA-256 of its signing certificate, both recorded when the user paired it.
// An app reinstalled under the same name by someone else has another certificate and is refused.

package io.github.shahfaisalgfg.gfglock.inbox

import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.content.edit
import java.security.MessageDigest
import org.json.JSONArray
import org.json.JSONObject

/** One app allowed to add files to one vault, pinned to the vault key's fingerprint. */
data class Pairing(val packageName: String, val certificate: String, val vaultId: String, val fingerprint: String)

class Pairings(private val context: Context) {
    private val prefs = context.getSharedPreferences("pairings", Context.MODE_PRIVATE)

    @Synchronized
    fun all(): List<Pairing> {
        val array = runCatching { JSONArray(prefs.getString(KEY, "[]")) }.getOrDefault(JSONArray())
        return List(array.length()) { i ->
            val item = array.getJSONObject(i)
            Pairing(item.getString("package"), item.getString("certificate"), item.getString("vault_id"), item.getString("fingerprint"))
        }
    }

    @Synchronized
    fun add(pairing: Pairing) {
        val kept = all().filterNot { it.packageName == pairing.packageName && it.vaultId == pairing.vaultId } + pairing
        save(kept)
    }

    @Synchronized
    fun remove(packageName: String, vaultId: String) = save(all().filterNot { it.packageName == packageName && it.vaultId == vaultId })

    /** The pairings of [packageName] whose certificate is the one the app is signed with now. */
    fun forCaller(packageName: String): List<Pairing> {
        val certificates = signingCertificates(packageName)
        return all().filter { it.packageName == packageName && it.certificate in certificates }
    }

    private fun save(list: List<Pairing>) {
        val array = JSONArray()
        list.forEach {
            array.put(JSONObject().put("package", it.packageName).put("certificate", it.certificate)
                .put("vault_id", it.vaultId).put("fingerprint", it.fingerprint))
        }
        prefs.edit { putString(KEY, array.toString()) }
    }

    /** SHA-256 (hex) of each certificate [packageName] is signed with now; empty when it isn't installed. */
    fun signingCertificates(packageName: String): Set<String> {
        val pm = context.packageManager
        val signatures = try {
            if (Build.VERSION.SDK_INT >= 28) {
                val info = pm.getPackageInfo(packageName, PackageManager.GET_SIGNING_CERTIFICATES).signingInfo ?: return emptySet()
                if (info.hasMultipleSigners()) info.apkContentsSigners else info.signingCertificateHistory.takeLast(1).toTypedArray()
            } else {
                @Suppress("DEPRECATION")
                pm.getPackageInfo(packageName, PackageManager.GET_SIGNATURES).signatures
            }
        } catch (error: PackageManager.NameNotFoundException) {
            return emptySet()
        } ?: return emptySet()
        return signatures.map { signature ->
            MessageDigest.getInstance("SHA-256").digest(signature.toByteArray()).joinToString("") { "%02x".format(it.toInt() and 0xff) }
        }.toSet()
    }

    private companion object {
        const val KEY = "pairings"
    }
}
