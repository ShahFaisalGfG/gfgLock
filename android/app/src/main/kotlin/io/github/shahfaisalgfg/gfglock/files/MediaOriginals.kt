// MediaOriginals.kt - deleting photos, videos, and songs that came without permission to delete them:
// the system picker's Recent, Images, Videos, and Audio lists only let an app read. With all files
// access they can be deleted all the same; otherwise Android asks.

package io.github.shahfaisalgfg.gfglock.files

import android.content.ContentResolver
import android.content.ContentUris
import android.content.IntentSender
import android.net.Uri
import android.os.Build
import android.provider.DocumentsContract
import android.provider.MediaStore

object MediaOriginals {
    private const val DOCUMENTS = "com.android.providers.media.documents"

    /** The phone's own entry for a picked photo, video, or song; null for anything else. */
    fun entryOf(uri: Uri): Uri? {
        if (uri.authority != DOCUMENTS) return null
        val (kind, id) = DocumentsContract.getDocumentId(uri).split(':', limit = 2).let { it.first() to it.last().toLongOrNull() }
        val all = when (kind) {
            "image" -> MediaStore.Images.Media.EXTERNAL_CONTENT_URI
            "video" -> MediaStore.Video.Media.EXTERNAL_CONTENT_URI
            "audio" -> MediaStore.Audio.Media.EXTERNAL_CONTENT_URI
            else -> return null
        }
        return id?.let { ContentUris.withAppendedId(all, it) }
    }

    /** Delete [entry]; false when Android doesn't let this app do it by itself. */
    fun delete(resolver: ContentResolver, entry: Uri): Boolean = try {
        resolver.delete(entry, null, null) > 0
    } catch (error: SecurityException) {
        false
    }

    /** Android's own question whether [entries] may be deleted, or null before Android 11. */
    fun question(resolver: ContentResolver, entries: List<Uri>): IntentSender? =
        if (Build.VERSION.SDK_INT >= 30) MediaStore.createDeleteRequest(resolver, entries).intentSender else null
}
