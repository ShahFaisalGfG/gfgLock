// VaultLocation.kt - where vaults are kept. With file access that is a folder on the phone's shared
// storage (Documents/gfgLock Vaults, or one the user chose), which stays when gfgLock is uninstalled.
// Without it only the app's private storage is left, which Android deletes with the app.

package io.github.shahfaisalgfg.gfglock.vaults

import android.content.Context
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.os.storage.StorageManager
import android.provider.DocumentsContract
import io.github.shahfaisalgfg.gfglock.R
import io.github.shahfaisalgfg.gfglock.Settings
import io.github.shahfaisalgfg.gfglock.browse.Listing
import io.github.shahfaisalgfg.gfglock.browse.Storage
import io.github.shahfaisalgfg.gfglock.format.vault.Vault
import java.io.File

object VaultLocation {
    private const val FOLDER = "gfgLock Vaults"
    private const val STORAGE_AUTHORITY = "com.android.externalstorage.documents"

    /** The app's private folder, which an uninstall deletes. */
    fun inApp(context: Context): File = File(context.filesDir, "vaults")

    /** Documents/gfgLock Vaults. */
    fun default(): File = File(Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOCUMENTS), FOLDER)

    /** Where a new vault goes now. */
    fun current(context: Context): File =
        if (!Storage.hasAccess(context)) inApp(context) else Settings(context).vaultFolder?.let(::File) ?: default()

    fun isInApp(context: Context, folder: File): Boolean = folder.path.startsWith(inApp(context).path)

    /** A folder as people know it: "Documents/gfgLock Vaults", "SD card/Vaults". */
    fun label(context: Context, folder: File): String {
        if (isInApp(context, folder)) return context.getString(R.string.in_app)
        for ((root, name) in roots(context)) {
            if (folder == root) return name
            if (folder.path.startsWith(root.path + "/")) {
                val inside = folder.path.removePrefix(root.path + "/")
                return if (root == Environment.getExternalStorageDirectory()) inside else "$name/$inside"
            }
        }
        return folder.path
    }

    /** A picked folder to keep vaults in; null for one that can't be written. A vault's own folder gives the one it is in. */
    fun fromTree(context: Context, tree: Uri): File? {
        val picked = folderOf(context, tree) ?: return null
        val location = if (Vault.isVault(picked)) picked.parentFile else picked
        return location?.takeIf { it.isDirectory && it.canWrite() && !Listing.isAppPrivate(it.path) }
    }

    /** The folder the system picker returned, as a path; null for one that isn't on the phone or a drive. */
    fun folderOf(context: Context, tree: Uri): File? = pathOf(context, tree.authority, DocumentsContract.getTreeDocumentId(tree))

    /** Where a picked file is on the phone or a drive; null when its address doesn't say. */
    fun fileOf(context: Context, document: Uri): File? =
        if (DocumentsContract.isDocumentUri(context, document)) pathOf(context, document.authority, DocumentsContract.getDocumentId(document)) else null

    private fun pathOf(context: Context, authority: String?, id: String): File? {
        if (id.startsWith("raw:")) return File(id.removePrefix("raw:")) // the Downloads provider's own paths
        if (authority != STORAGE_AUTHORITY) return null
        val (volume, inside) = split(id) ?: return null
        val root = when (volume) {
            "primary" -> Environment.getExternalStorageDirectory()
            "home" -> Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOCUMENTS)
            else -> roots(context).map { it.first }.firstOrNull { it.name.equals(volume, ignoreCase = true) } ?: return null
        }
        return if (inside.isEmpty()) root else File(root, inside)
    }

    /** "primary:Documents/Vaults" as its volume and path. */
    fun split(documentId: String): Pair<String, String>? {
        val colon = documentId.indexOf(':')
        return if (colon <= 0) null else documentId.substring(0, colon) to documentId.substring(colon + 1).trim('/')
    }

    private fun roots(context: Context): List<Pair<File, String>> {
        val phone = Environment.getExternalStorageDirectory() to context.getString(R.string.place_internal)
        val manager = context.getSystemService(StorageManager::class.java) ?: return listOf(phone)
        val drives = manager.storageVolumes.filter { !it.isPrimary }.mapNotNull { volume ->
            val folder = if (Build.VERSION.SDK_INT >= 30) volume.directory else volume.uuid?.let { File("/storage", it) }
            folder?.let { it to volume.getDescription(context) }
        }
        return listOf(phone) + drives
    }
}
