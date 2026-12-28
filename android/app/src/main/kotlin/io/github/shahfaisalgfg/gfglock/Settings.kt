// Settings.kt - the app's preferences: where results go, the encryption method, the key setting,
// whether originals are deleted, the privacy option, and what the file browser remembers.

package io.github.shahfaisalgfg.gfglock

import android.content.Context
import android.net.Uri
import androidx.core.content.edit
import androidx.core.net.toUri
import io.github.shahfaisalgfg.gfglock.browse.SortBy
import io.github.shahfaisalgfg.gfglock.files.BatchOptions
import io.github.shahfaisalgfg.gfglock.format.Algorithm
import io.github.shahfaisalgfg.gfglock.format.KdfParams
import org.json.JSONArray
import org.json.JSONObject

/** The two Argon2id settings offered for new files. Both are stored in each file, so any gfgLock opens either. */
enum class KeySetting(val params: KdfParams) {
    /** The desktop's default: 256 MiB, 3 passes, 4 lanes. */
    STANDARD(KdfParams.DEFAULT),

    /** For phones that can't spare 256 MiB: 64 MiB, 3 passes, 4 lanes. */
    LIGHT(KdfParams(64 * 1024, 3, 4)),
}

/** A file this app encrypted lately: its address (file:// or content://) and name. */
data class RecentFile(val id: String, val name: String)

class Settings(context: Context) {
    private val prefs = context.getSharedPreferences("settings", Context.MODE_PRIVATE)

    /** The folder results go to (a document tree), or null to put them next to the originals. */
    var outputTree: Uri?
        get() = prefs.getString(OUTPUT, null)?.toUri()
        set(value) = prefs.edit { putString(OUTPUT, value?.toString()) }

    var algorithm: Algorithm
        get() = runCatching { Algorithm.valueOf(prefs.getString(ALGORITHM, null) ?: "") }.getOrDefault(Algorithm.GCM)
        set(value) = prefs.edit { putString(ALGORITHM, value.name) }

    var keySetting: KeySetting
        get() = runCatching { KeySetting.valueOf(prefs.getString(KEY, null) ?: "") }.getOrDefault(KeySetting.STANDARD)
        set(value) = prefs.edit { putString(KEY, value.name) }

    var deleteOriginals: Boolean
        get() = prefs.getBoolean(DELETE, true)
        set(value) = prefs.edit { putBoolean(DELETE, value) }

    /** Debug builds only: every screen gets the fallbacks older or slower phones get (no blur, no motion). */
    var forceSimpleEffects: Boolean
        get() = prefs.getBoolean(SIMPLE, false)
        set(value) = prefs.edit { putBoolean(SIMPLE, value) }

    /** Hide gfgLock's screens in recent apps and block screenshots (FLAG_SECURE on every window). */
    var secureWindows: Boolean
        get() = prefs.getBoolean(SECURE, true)
        set(value) = prefs.edit { putBoolean(SECURE, value) }

    /** The folder new vaults go into (a path), or null for the default (see VaultLocation). */
    var vaultFolder: String?
        get() = prefs.getString(VAULTS, null)
        set(value) = prefs.edit { putString(VAULTS, value) }

    /** Folders added to the browser through the system picker (document trees), when All files access is off. */
    var addedFolders: List<Uri>
        get() = prefs.getStringSet(ADDED, emptySet()).orEmpty().sorted().map { it.toUri() }
        set(value) = prefs.edit { putStringSet(ADDED, value.map { it.toString() }.toSet()) }

    var browserGrid: Boolean
        get() = prefs.getBoolean(GRID, false)
        set(value) = prefs.edit { putBoolean(GRID, value) }

    var browserSort: SortBy
        get() = runCatching { SortBy.valueOf(prefs.getString(SORT, null) ?: "") }.getOrDefault(SortBy.NAME)
        set(value) = prefs.edit { putString(SORT, value.name) }

    /** A vault's files as a grid, and their order; the phone's folders have their own. */
    var vaultGrid: Boolean
        get() = prefs.getBoolean(VAULT_GRID, false)
        set(value) = prefs.edit { putBoolean(VAULT_GRID, value) }

    var vaultSort: SortBy
        get() = runCatching { SortBy.valueOf(prefs.getString(VAULT_SORT, null) ?: "") }.getOrDefault(SortBy.NAME)
        set(value) = prefs.edit { putString(VAULT_SORT, value.name) }

    /** Delete the originals of files added to a vault. */
    var removeOriginals: Boolean
        get() = prefs.getBoolean(REMOVE, true)
        set(value) = prefs.edit { putBoolean(REMOVE, value) }

    var showHidden: Boolean
        get() = prefs.getBoolean(HIDDEN, false)
        set(value) = prefs.edit { putBoolean(HIDDEN, value) }

    /** The vaults whose recovery key the user said they saved ("I saved it"). */
    var recoverySaved: Set<String>
        get() = prefs.getStringSet(RECOVERY, emptySet()).orEmpty()
        set(value) = prefs.edit { putStringSet(RECOVERY, value) }

    /** The paths of encrypted files the browser has listed, for the security status count. */
    var encryptedSeen: Set<String>
        get() = prefs.getStringSet(SEEN, emptySet()).orEmpty()
        set(value) = prefs.edit { putStringSet(SEEN, value.take(MAX_SEEN).toSet()) }

    /** The last files this app encrypted, newest first. */
    val recent: List<RecentFile>
        get() = runCatching {
            val array = JSONArray(prefs.getString(RECENT, "[]"))
            List(array.length()) { array.getJSONObject(it).let { item -> RecentFile(item.getString("id"), item.getString("name")) } }
        }.getOrDefault(emptyList())

    /** Put [files] at the top of [recent], keeping the newest [MAX_RECENT]. */
    fun addRecent(files: List<RecentFile>) {
        if (files.isEmpty()) return
        val kept = (files.reversed() + recent).distinctBy { it.id }.take(MAX_RECENT)
        val array = JSONArray()
        kept.forEach { array.put(JSONObject().put("id", it.id).put("name", it.name)) }
        prefs.edit { putString(RECENT, array.toString()) }
    }

    /** Forget recent files that no longer exist. */
    fun pruneRecent(exists: (RecentFile) -> Boolean) {
        val kept = recent.filter(exists)
        val array = JSONArray()
        kept.forEach { array.put(JSONObject().put("id", it.id).put("name", it.name)) }
        prefs.edit { putString(RECENT, array.toString()) }
    }

    /** The apps the user chose to open files in: an OpenType, and the app's key (see ui/Opener.kt). A type without one is asked about. */
    val openers: Map<String, String>
        get() = prefs.all.filterKeys { it.startsWith(OPENER) }.entries.associate { it.key.removePrefix(OPENER) to it.value.toString() }

    fun setOpener(type: String, key: String?) = prefs.edit { putString(OPENER + type, key) }

    /** The options a new batch runs with. */
    fun batchOptions(): BatchOptions = BatchOptions(algorithm, keySetting.params, deleteOriginals)

    private companion object {
        const val OUTPUT = "output_tree"
        const val ALGORITHM = "algorithm"
        const val KEY = "key_setting"
        const val DELETE = "delete_originals"
        const val SIMPLE = "force_simple_effects"
        const val SECURE = "secure_windows"
        const val VAULTS = "vault_folder"
        const val ADDED = "added_folders"
        const val GRID = "browser_grid"
        const val SORT = "browser_sort"
        const val HIDDEN = "show_hidden"
        const val VAULT_GRID = "vault_grid"
        const val VAULT_SORT = "vault_sort"
        const val REMOVE = "vault_remove_originals"
        const val RECOVERY = "recovery_saved"
        const val SEEN = "encrypted_seen"
        const val RECENT = "recent"
        const val OPENER = "opener_"
        const val MAX_RECENT = 10
        const val MAX_SEEN = 5000
    }
}
