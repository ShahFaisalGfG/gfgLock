// Previews.kt - the picture beside each file in the browser: an app's icon for an APK, a thumbnail for
// pictures and videos, a song's cover, and an icon by kind for the rest. An encrypted file only ever
// gets the icon of the kind it was. A folder in Pictures, Movies, or Music shows its newest file's.

package io.github.shahfaisalgfg.gfglock.ui

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.media.MediaMetadataRetriever
import android.media.ThumbnailUtils
import android.os.Build
import android.provider.MediaStore
import android.util.LruCache
import android.util.Size
import android.webkit.MimeTypeMap
import androidx.annotation.DrawableRes
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.core.graphics.drawable.toBitmap
import androidx.core.net.toUri
import com.gfgroyal.kit.GfgShapes
import io.github.shahfaisalgfg.gfglock.R
import io.github.shahfaisalgfg.gfglock.browse.FileKind
import io.github.shahfaisalgfg.gfglock.browse.Item
import io.github.shahfaisalgfg.gfglock.files.FileSystemDocumentStore
import java.io.File
import java.util.Locale
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.sync.Semaphore
import kotlinx.coroutines.sync.withPermit
import kotlinx.coroutines.withContext

/** The MIME type a name's extension gives, or one for its kind (older Androids don't know every format). */
fun mimeOf(name: String): String =
    MimeTypeMap.getSingleton().getMimeTypeFromExtension(name.substringAfterLast('.', "").lowercase(Locale.ROOT)) ?: when (FileKind.of(name)) {
        FileKind.IMAGE -> "image/*"
        FileKind.VIDEO -> "video/*"
        FileKind.AUDIO -> "audio/*"
        else -> "application/octet-stream"
    }

/** [item]'s picture, [size] square, or filling its box when that is null. */
@Composable
fun Preview(item: Item, size: Dp?) {
    val kind = FileKind.of(item)
    val box = if (size != null) Modifier.size(size) else Modifier.fillMaxSize()
    rememberPicture(if (item.isDir) item.covers else listOf(item))?.let { image ->
        // An app's icon keeps its own shape; photos and covers fill the square.
        val fit = if (kind == FileKind.APP) ContentScale.Fit else ContentScale.Crop
        Image(image, contentDescription = null, contentScale = fit, modifier = if (kind == FileKind.APP && size == null) box.padding(8.dp) else box.clip(GfgShapes.field))
        return
    }
    val scheme = MaterialTheme.colorScheme
    val tint = when {
        item.encrypted -> Status.protected
        kind == FileKind.FOLDER -> scheme.primary
        kind == FileKind.OTHER -> quiet()
        else -> scheme.tertiary
    }
    Box(box.clip(GfgShapes.field).background(tint.copy(alpha = 0.14f)), contentAlignment = Alignment.Center) {
        Icon(icon(iconOf(kind)), contentDescription = null, tint = tint, modifier = Modifier.size((size ?: 56.dp) * 0.5f))
    }
}

/** The picture of the first of [files] that has one, or null until it is read and where none has. */
@Composable
private fun rememberPicture(files: List<Item>): ImageBitmap? {
    val context = LocalContext.current
    val plain = files.filterNot { it.encrypted }
    val picture by produceState(plain.firstNotNullOfOrNull(Thumbnails::cached), plain) {
        value = plain.firstOrNull()?.let(Thumbnails::cached) ?: withContext(Dispatchers.IO) {
            plain.firstNotNullOfOrNull { Thumbnails.load(context, it, FileSystemDocumentStore.fileOrNull(it.id), FileKind.of(it)) }
        }
    }
    return picture
}

@DrawableRes
private fun iconOf(kind: FileKind): Int = when (kind) {
    FileKind.FOLDER -> R.drawable.ic_folder
    FileKind.IMAGE -> R.drawable.ic_image
    FileKind.VIDEO -> R.drawable.ic_movie
    FileKind.AUDIO -> R.drawable.ic_music
    FileKind.APP, FileKind.APP_BUNDLE -> R.drawable.ic_android
    FileKind.PDF -> R.drawable.ic_pdf
    FileKind.DOCUMENT -> R.drawable.ic_description
    FileKind.ARCHIVE -> R.drawable.ic_archive
    FileKind.OTHER -> R.drawable.ic_file
}

/** Pictures made once per file and kept while the app runs (a few MB at most). */
private object Thumbnails {
    private val cache = object : LruCache<String, ImageBitmap>(8 * 1024 * 1024) {
        override fun sizeOf(key: String, value: ImageBitmap) = value.width * value.height * 4
    }
    private val edge = Size(256, 256)
    private const val APP_ICON = 144

    // Reading a large APK or video is slow: a folder full of them is read a few at a time.
    private val turns = Semaphore(3)

    // A file changed in place gets a new picture.
    private fun key(item: Item) = "${item.id}@${item.modifiedMs}"

    fun cached(item: Item): ImageBitmap? = cache.get(key(item))

    suspend fun load(context: Context, item: Item, file: File?, kind: FileKind): ImageBitmap? = turns.withPermit {
        val bitmap = runCatching {
            when (kind) {
                FileKind.IMAGE, FileKind.VIDEO -> thumbnail(context, item, file, video = kind == FileKind.VIDEO)
                FileKind.AUDIO -> cover(context, item, file)
                FileKind.APP -> file?.let { appIcon(context, it) }
                else -> null
            }
        }.getOrNull()
        bitmap?.asImageBitmap()?.also { cache.put(key(item), it) }
    }

    private fun thumbnail(context: Context, item: Item, file: File?, video: Boolean): Bitmap? = when {
        Build.VERSION.SDK_INT >= 29 && file != null ->
            if (video) ThumbnailUtils.createVideoThumbnail(file, edge, null) else ThumbnailUtils.createImageThumbnail(file, edge, null)
        Build.VERSION.SDK_INT >= 29 -> context.contentResolver.loadThumbnail(item.id.toUri(), edge, null)
        file != null && video -> @Suppress("DEPRECATION") ThumbnailUtils.createVideoThumbnail(file.path, MediaStore.Images.Thumbnails.MINI_KIND)
        file != null -> decodeSmall { options -> BitmapFactory.decodeFile(file.path, options) }
        else -> null
    }

    /** The cover inside a song, or null when it has none. */
    private fun cover(context: Context, item: Item, file: File?): Bitmap? {
        val reader = MediaMetadataRetriever()
        val bytes = try {
            if (file != null) reader.setDataSource(file.path) else reader.setDataSource(context, item.id.toUri())
            reader.embeddedPicture
        } finally {
            reader.release()
        } ?: return null
        return decodeSmall { options -> BitmapFactory.decodeByteArray(bytes, 0, bytes.size, options) }
    }

    /** The icon of the app inside an APK. Android reads it from the file, which isn't installed or run. */
    private fun appIcon(context: Context, file: File): Bitmap? {
        val app = context.packageManager.getPackageArchiveInfo(file.path, 0)?.applicationInfo ?: return null
        // Where the icon is read from; without these Android looks for an installed app and finds its default icon.
        app.sourceDir = file.path
        app.publicSourceDir = file.path
        if (app.icon == 0) return null
        return app.loadIcon(context.packageManager).toBitmap(APP_ICON, APP_ICON)
    }

    /** A picture decoded at about the thumbnail's size, not its full size. */
    private fun decodeSmall(decode: (BitmapFactory.Options) -> Bitmap?): Bitmap? {
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        decode(bounds)
        var sample = 1
        while (bounds.outWidth / (sample * 2) >= edge.width && bounds.outHeight / (sample * 2) >= edge.height) sample *= 2
        return decode(BitmapFactory.Options().apply { inSampleSize = sample })
    }
}
