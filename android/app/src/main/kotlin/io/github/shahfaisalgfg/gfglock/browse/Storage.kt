// Storage.kt - what the file browser may read and where it starts: All files access on Android 11
// and newer, the storage permissions on 8 to 10, the phone's places (Download, Pictures, the SD card
// and USB drives), and folders added through the system picker when access is refused. Granted
// folders are listed through the Storage Access Framework into the same Items as paths.

package io.github.shahfaisalgfg.gfglock.browse

import android.Manifest
import android.content.ContentResolver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.os.storage.StorageManager
import android.provider.DocumentsContract
import android.provider.DocumentsContract.Document
import android.provider.Settings
import androidx.annotation.RequiresApi
import androidx.core.content.ContextCompat
import androidx.core.net.toUri
import io.github.shahfaisalgfg.gfglock.R
import io.github.shahfaisalgfg.gfglock.format.vault.VaultHeader
import java.io.File

/**
 * A place the browser starts from: [id] is a file:// URI, a granted tree's top document URI, or an
 * Albums address, and [freeBytes] the space left on a whole storage (-1 for a folder).
 */
data class Location(val label: String, val id: String, val kind: Kind, val freeBytes: Long = -1) {
    enum class Kind { INTERNAL, DOWNLOAD, DOCUMENTS, PICTURES, MOVIES, MUSIC, REMOVABLE, ADDED }
}

object Storage {
    /** The permissions Android 8 to 10 ask for; Android 11 and newer use All files access instead. */
    val LEGACY_PERMISSIONS = arrayOf(Manifest.permission.READ_EXTERNAL_STORAGE, Manifest.permission.WRITE_EXTERNAL_STORAGE)

    /** True when the browser can read and write the shared storage by path. */
    fun hasAccess(context: Context): Boolean =
        if (Build.VERSION.SDK_INT >= 30) {
            Environment.isExternalStorageManager()
        } else {
            LEGACY_PERMISSIONS.all { ContextCompat.checkSelfPermission(context, it) == PackageManager.PERMISSION_GRANTED }
        }

    /**
     * Download/gfgLock, where results go when there is no way to put them next to a file another app
     * handed over; null where the app may not write it (Android 8 to 10 without the storage permission).
     */
    fun downloadFolder(context: Context): File? =
        if (Build.VERSION.SDK_INT >= 30 || hasAccess(context)) {
            File(Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS), context.getString(R.string.app_name))
        } else {
            null
        }

    /** The system's All files access page for gfgLock (Android 11 and newer), where it is granted or taken back. */
    @RequiresApi(30)
    fun accessSettings(context: Context): Intent =
        Intent(Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION, "package:${context.packageName}".toUri())

    /** The page that lists every app's All files access, for phones without the per-app one. */
    @RequiresApi(30)
    fun accessSettingsFallback(): Intent = Intent(Settings.ACTION_MANAGE_ALL_FILES_ACCESS_PERMISSION)

    /** The places to start from: the phone's own folders and removable drives with access, then added folders. */
    fun locations(context: Context, access: Boolean, added: List<Uri>): List<Location> {
        val places = ArrayList<Location>()
        if (access) {
            places.add(location(context.getString(R.string.place_internal), Environment.getExternalStorageDirectory(), Location.Kind.INTERNAL))
            for ((folder, label, kind) in FOLDERS) {
                val dir = Environment.getExternalStoragePublicDirectory(folder)
                if (dir.isDirectory) places.add(location(context.getString(label), dir, kind))
            }
            for ((files, label, kind) in ALBUMS) {
                places.add(Location(context.getString(label), Albums.id(files), kind))
            }
            places.addAll(removable(context))
        }
        added.forEach { tree -> places.add(Location(treeName(context.contentResolver, tree), topDocument(tree).toString(), Location.Kind.ADDED)) }
        return places
    }

    private val FOLDERS = listOf(
        Triple(Environment.DIRECTORY_DOWNLOADS, R.string.place_download, Location.Kind.DOWNLOAD),
        Triple(Environment.DIRECTORY_DOCUMENTS, R.string.place_documents, Location.Kind.DOCUMENTS),
    )

    private val ALBUMS = listOf(
        Triple(FileKind.IMAGE, R.string.place_pictures, Location.Kind.PICTURES),
        Triple(FileKind.VIDEO, R.string.place_movies, Location.Kind.MOVIES),
        Triple(FileKind.AUDIO, R.string.place_music, Location.Kind.MUSIC),
    )

    private fun location(label: String, dir: File, kind: Location.Kind): Location {
        val whole = kind == Location.Kind.INTERNAL || kind == Location.Kind.REMOVABLE
        return Location(label, dir.toURI().toString(), kind, if (whole) dir.usableSpace else -1)
    }

    /**
     * SD cards and USB drives that are mounted. Android 11 gives a volume's folder; before that it is
     * found from the app's own folder on each drive (".../Android/data/<package>/files").
     */
    private fun removable(context: Context): List<Location> {
        val manager = context.getSystemService(StorageManager::class.java) ?: return emptyList()
        val volumes = manager.storageVolumes.filter { !it.isPrimary && it.state == Environment.MEDIA_MOUNTED }
        if (Build.VERSION.SDK_INT >= 30) {
            return volumes.mapNotNull { volume -> volume.directory?.let { location(volume.getDescription(context), it, Location.Kind.REMOVABLE) } }
        }
        val roots = context.getExternalFilesDirs(null).drop(1).filterNotNull().mapNotNull { dir ->
            generateSequence(dir) { it.parentFile }.firstOrNull { it.name == "Android" }?.parentFile
        }
        return roots.mapIndexed { index, root ->
            location(volumes.getOrNull(index)?.getDescription(context) ?: root.name, root, Location.Kind.REMOVABLE)
        }
    }

    /** The top folder of a granted tree, as a document URI. */
    fun topDocument(tree: Uri): Uri = DocumentsContract.buildDocumentUriUsingTree(tree, DocumentsContract.getTreeDocumentId(tree))

    private fun treeName(resolver: ContentResolver, tree: Uri): String =
        runCatching {
            resolver.query(topDocument(tree), arrayOf(Document.COLUMN_DISPLAY_NAME), null, null, null)
                ?.use { if (it.moveToFirst()) it.getString(0) else null }
        }.getOrNull() ?: DocumentsContract.getTreeDocumentId(tree).substringAfterLast(':').ifEmpty { "Folder" }

    /** The entries of a granted folder ([folder] is a tree document URI), or null when it can't be read. */
    fun children(resolver: ContentResolver, folder: Uri): List<Item>? {
        val tree = DocumentsContract.buildTreeDocumentUri(folder.authority, DocumentsContract.getTreeDocumentId(folder))
        val uri = DocumentsContract.buildChildDocumentsUriUsingTree(tree, DocumentsContract.getDocumentId(folder))
        val columns = arrayOf(Document.COLUMN_DOCUMENT_ID, Document.COLUMN_DISPLAY_NAME, Document.COLUMN_MIME_TYPE,
            Document.COLUMN_SIZE, Document.COLUMN_LAST_MODIFIED, Document.COLUMN_FLAGS)
        return runCatching {
            resolver.query(uri, columns, null, null, null)?.use { cursor ->
                val items = ArrayList<Item>()
                while (cursor.moveToNext()) {
                    val isDir = cursor.getString(2) == Document.MIME_TYPE_DIR
                    items.add(Item(
                        id = DocumentsContract.buildDocumentUriUsingTree(tree, cursor.getString(0)).toString(),
                        name = cursor.getString(1),
                        isDir = isDir,
                        size = if (isDir || cursor.isNull(3)) -1 else cursor.getLong(3),
                        modifiedMs = if (cursor.isNull(4)) -1 else cursor.getLong(4),
                        canDelete = cursor.getInt(5) and Document.FLAG_SUPPORTS_DELETE != 0,
                        folder = folder.toString(),
                    ))
                }
                items
            }
        }.getOrNull()
    }

    /** Every file under a granted folder, as [Listing.walk] takes them (hidden ones only when [showHidden]). */
    fun walkTree(resolver: ContentResolver, folder: Uri, showHidden: Boolean, encrypted: Boolean = false): List<Item> =
        walkFolders(resolver, folder, showHidden, encrypted).map { it.second }

    /** [walkTree] with the path of each file's folder inside [folder] ("" for its own files). */
    fun walkFolders(resolver: ContentResolver, folder: Uri, showHidden: Boolean, encrypted: Boolean = false): List<Pair<String, Item>> {
        val files = ArrayList<Pair<String, Item>>()
        val queue = ArrayDeque(listOf("" to folder))
        while (queue.isNotEmpty()) {
            val (path, place) = queue.removeFirst()
            val inside = children(resolver, place).orEmpty()
            if (inside.any { it.name in VaultHeader.NAMES }) continue
            for (item in inside.sortedBy { it.name }) {
                if (item.hidden && !showHidden) continue
                when {
                    item.isDir -> queue.add((if (path.isEmpty()) item.name else "$path/${item.name}") to item.id.toUri())
                    Listing.takes(item.name, encrypted) -> files.add(path to item)
                }
            }
        }
        return files
    }
}
