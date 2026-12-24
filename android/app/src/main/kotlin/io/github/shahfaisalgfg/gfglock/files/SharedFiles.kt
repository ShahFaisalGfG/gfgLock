// SharedFiles.kt - the file behind one shared or picked from another app. Other apps hand over a
// content:// address, which can be read but names no folder and usually can't be deleted. With file
// access, gfgLock looks up which file that is, so the result can go next to it and the original can be
// deleted, as in the file browser.

package io.github.shahfaisalgfg.gfglock.files

import android.content.ContentResolver
import android.content.Context
import android.net.Uri
import android.os.ParcelFileDescriptor
import android.system.ErrnoException
import android.system.Os
import io.github.shahfaisalgfg.gfglock.browse.Storage
import java.io.File
import java.io.IOException

object SharedFiles {
    /** [uri] as a batch source: the file itself when gfgLock may reach it, else the address it came as. */
    fun describe(context: Context, uri: Uri): SourceFile =
        fileOf(context, uri)?.let(FileSystemDocumentStore::sourceOf) ?: SafDocumentStore.describe(context.contentResolver, uri)

    private fun fileOf(context: Context, uri: Uri): File? {
        if (!Storage.hasAccess(context)) return null
        return try {
            if (uri.scheme == ContentResolver.SCHEME_FILE) {
                uri.path?.let(::File)?.takeIf { it.isFile && it.canRead() && onStorage(it.canonicalPath) }
            } else {
                context.contentResolver.openFileDescriptor(uri, "r")?.use(::fileOf)
            }
        } catch (error: IOException) {
            null
        } catch (error: ErrnoException) {
            null
        } catch (error: SecurityException) {
            null
        }
    }

    /** The file an open descriptor reads, found by its path, when the size and date there are the same. */
    private fun fileOf(descriptor: ParcelFileDescriptor): File? {
        val path = storagePath(Os.readlink("/proc/self/fd/${descriptor.fd}")) ?: return null
        val file = File(path)
        if (!file.isFile || !file.canRead()) return null
        val opened = Os.fstat(descriptor.fileDescriptor)
        val found = Os.stat(path)
        return file.takeIf { opened.st_size == found.st_size && opened.st_mtime == found.st_mtime }
    }

    /**
     * A descriptor's path as apps reach it ("/storage/emulated/0/..."), or null for one outside shared
     * storage. Android serves the phone's storage from /data/media and /mnt/user underneath.
     */
    fun storagePath(link: String): String? {
        val path = UNDERLYING.fold(link) { text, (pattern, prefix) -> pattern.replaceFirst(text, prefix) }
        return path.takeIf(::onStorage)
    }

    private fun onStorage(path: String): Boolean = path.startsWith("/storage/") && "/../" !in path && !path.endsWith(" (deleted)")

    private val UNDERLYING = listOf(
        Regex("^/data/media/(\\d+)/") to "/storage/emulated/$1/",
        Regex("^/mnt/(?:user|pass_through)/\\d+/") to "/storage/",
        Regex("^/mnt/media_rw/") to "/storage/",
    )
}
