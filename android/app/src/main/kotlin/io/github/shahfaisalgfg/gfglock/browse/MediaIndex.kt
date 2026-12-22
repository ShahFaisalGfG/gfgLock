// MediaIndex.kt - the pictures, videos, or songs the phone's media index lists, for the Albums places,
// and the vaults on the phone: the index knows every file by name.
// Files gfgLock encrypted are in the index too, as ordinary files: without them a folder whose every
// picture was encrypted would vanish from Pictures.

package io.github.shahfaisalgfg.gfglock.browse

import android.content.Context
import android.net.Uri
import android.os.Environment
import android.provider.MediaStore
import io.github.shahfaisalgfg.gfglock.R
import io.github.shahfaisalgfg.gfglock.files.FileSystemDocumentStore
import io.github.shahfaisalgfg.gfglock.format.FileNames
import java.io.File

object MediaIndex {
    /** The folders holding files of [kind]; [seen] are encrypted files the browser has listed (file:// addresses). */
    fun albums(context: Context, kind: FileKind, showHidden: Boolean, seen: Set<String>): List<Item> {
        val files = files(context, kind) + encrypted(context, kind) + seen.mapNotNull { FileSystemDocumentStore.fileOrNull(it) }
            .filter { FileKind.of(it.name) == kind && it.isFile }.map { MediaFile(it.path, it.lastModified()) }
        val names = mapOf(Environment.getExternalStorageDirectory().path to context.getString(R.string.place_internal))
        return Albums.of(files.distinctBy { it.path }, showHidden, names).filter { FileSystemDocumentStore.fileOrNull(it.id)?.isDirectory == true }
    }

    /** The folders holding a file called [name], anywhere but in hidden folders. */
    fun foldersWith(context: Context, name: String): List<File> =
        query(context, MediaStore.Files.getContentUri("external"), "$PATH LIKE '%/$name'").map { it.path }.filter { "/." !in it }.mapNotNull { File(it).parentFile }

    private fun files(context: Context, kind: FileKind): List<MediaFile> = when (kind) {
        FileKind.IMAGE -> query(context, MediaStore.Images.Media.EXTERNAL_CONTENT_URI, null)
        FileKind.VIDEO -> query(context, MediaStore.Video.Media.EXTERNAL_CONTENT_URI, null)
        // Not ringtones and notification sounds.
        FileKind.AUDIO -> query(context, MediaStore.Audio.Media.EXTERNAL_CONTENT_URI, "${MediaStore.Audio.Media.IS_MUSIC} != 0")
        else -> emptyList()
    }

    private fun encrypted(context: Context, kind: FileKind): List<MediaFile> {
        val names = FileNames.ENCRYPTED_EXTENSIONS.joinToString(" OR ") { "$PATH LIKE '%$it'" }
        return query(context, MediaStore.Files.getContentUri("external"), names).filter { FileKind.of(it.path.substringAfterLast('/')) == kind }
    }

    @Suppress("DEPRECATION") // with file access the browser works with paths
    private const val PATH = MediaStore.MediaColumns.DATA

    private fun query(context: Context, from: Uri, where: String?): List<MediaFile> = runCatching {
        val files = ArrayList<MediaFile>()
        context.contentResolver.query(from, arrayOf(PATH, MediaStore.MediaColumns.DATE_MODIFIED), where, null, null)?.use { cursor ->
            while (cursor.moveToNext()) cursor.getString(0)?.let { files.add(MediaFile(it, cursor.getLong(1) * 1000)) }
        }
        files
    }.getOrDefault(emptyList())
}
