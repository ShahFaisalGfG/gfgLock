// Previews.kt - the picture beside each file in the browser: an app's icon for an APK, a thumbnail for
// pictures and videos, a song's cover, and an icon by kind for the rest. An encrypted file only ever
// gets the icon of the kind it was. A folder in Pictures, Movies, or Music shows its newest file's. A
// file in an unlocked vault is decrypted in memory as its picture is read; nothing is written to storage.

package io.github.shahfaisalgfg.gfglock.ui

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.ImageDecoder
import android.media.MediaMetadataRetriever
import android.media.ThumbnailUtils
import android.os.Build
import android.provider.MediaStore
import android.util.Size
import android.webkit.MimeTypeMap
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
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.core.graphics.drawable.toBitmap
import androidx.core.net.toUri
import com.gfgroyal.kit.GfgIcons
import com.gfgroyal.kit.GfgShapes
import com.gfgroyal.kit.decodeSmall
import com.gfgroyal.kit.sampleSize
import com.gfgroyal.kit.smallPicture
import io.github.shahfaisalgfg.gfglock.browse.FileKind
import io.github.shahfaisalgfg.gfglock.browse.Item
import io.github.shahfaisalgfg.gfglock.browse.PictureCache
import io.github.shahfaisalgfg.gfglock.files.FileSystemDocumentStore
import io.github.shahfaisalgfg.gfglock.vaults.VaultDocumentsProvider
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

/** The pictures of the phone's own files, kept while the app runs. */
val phonePictures = PictureCache()

/** [item]'s picture, [size] square, or filling its box when that is null; [pictures] keeps it once made. */
@Composable
fun Preview(item: Item, size: Dp?, pictures: PictureCache = phonePictures) {
    val kind = FileKind.of(item)
    val box = if (size != null) Modifier.size(size) else Modifier.fillMaxSize()
    rememberPicture(if (item.isDir) item.covers else listOf(item), pictures)?.let { image ->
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
        Icon(iconOf(kind), contentDescription = null, tint = tint, modifier = Modifier.size((size ?: 56.dp) * 0.5f))
    }
}

/** The picture of the first of [files] that has one, or null until it is read and where none has. */
@Composable
private fun rememberPicture(files: List<Item>, pictures: PictureCache): ImageBitmap? {
    val context = LocalContext.current
    val plain = files.filterNot { it.encrypted }
    val picture by produceState(plain.firstNotNullOfOrNull { pictures.get(Thumbnails.key(it)) }, plain) {
        value = plain.firstOrNull()?.let { pictures.get(Thumbnails.key(it)) } ?: withContext(Dispatchers.IO) {
            plain.firstNotNullOfOrNull { Thumbnails.load(context, it, FileSystemDocumentStore.fileOrNull(it.id), FileKind.of(it), pictures) }
        }
    }
    return picture
}

internal fun iconOf(kind: FileKind): ImageVector = when (kind) {
    FileKind.FOLDER -> GfgIcons.Folder
    FileKind.IMAGE -> GfgIcons.Image
    FileKind.VIDEO -> GfgIcons.Video
    FileKind.AUDIO -> GfgIcons.Music
    FileKind.APP, FileKind.APP_BUNDLE -> GfgIcons.App
    FileKind.PDF -> GfgIcons.Pdf
    FileKind.DOCUMENT -> GfgIcons.Document
    FileKind.ARCHIVE -> GfgIcons.Archive
    FileKind.OTHER -> GfgIcons.File
}

/** Makes the pictures. */
private object Thumbnails {
    private const val EDGE = 256
    private val edge = Size(EDGE, EDGE)
    private const val APP_ICON = 144

    // Reading a large APK or video is slow: a folder full of them is read a few at a time.
    private val turns = Semaphore(3)

    /** Where a cache keeps [item]'s picture. A file changed in place gets a new one. */
    fun key(item: Item) = "${item.id}@${item.modifiedMs}"

    suspend fun load(context: Context, item: Item, file: File?, kind: FileKind, pictures: PictureCache): ImageBitmap? = turns.withPermit {
        val bitmap = runCatching {
            when (kind) {
                FileKind.IMAGE, FileKind.VIDEO -> thumbnail(context, item, file, video = kind == FileKind.VIDEO)
                FileKind.AUDIO -> mediaPicture(context, item, file, video = false)
                FileKind.APP -> file?.let { appIcon(context, it) }
                else -> null
            }
        }.getOrNull()
        bitmap?.asImageBitmap()?.also { pictures.put(key(item), it) }
    }

    private fun thumbnail(context: Context, item: Item, file: File?, video: Boolean): Bitmap? = when {
        Build.VERSION.SDK_INT >= 29 && file != null ->
            if (video) ThumbnailUtils.createVideoThumbnail(file, edge, null) else ThumbnailUtils.createImageThumbnail(file, edge, null)
        item.id.toUri().authority == VaultDocumentsProvider.AUTHORITY -> vaultThumbnail(context, item, video)
        Build.VERSION.SDK_INT >= 29 -> context.contentResolver.loadThumbnail(item.id.toUri(), edge, null)
        file != null && video -> @Suppress("DEPRECATION") ThumbnailUtils.createVideoThumbnail(file.path, MediaStore.Images.Thumbnails.MINI_KIND)
        file != null -> decodeSmall(EDGE) { options -> BitmapFactory.decodeFile(file.path, options) }
        else -> null
    }

    /** The picture of a file in an unlocked vault, whose provider makes none for other apps to keep. */
    private fun vaultThumbnail(context: Context, item: Item, video: Boolean): Bitmap? = when {
        video -> mediaPicture(context, item, null, video = true)
        // Unlike BitmapFactory, turns a photo the way it was taken.
        Build.VERSION.SDK_INT >= 28 -> ImageDecoder.decodeBitmap(ImageDecoder.createSource(context.contentResolver, item.id.toUri())) { decoder, info, _ ->
            decoder.allocator = ImageDecoder.ALLOCATOR_SOFTWARE
            decoder.setTargetSampleSize(sampleSize(info.size.width, info.size.height, EDGE))
        }
        else -> decodeSmall(EDGE) { options -> context.contentResolver.openInputStream(item.id.toUri())?.use { BitmapFactory.decodeStream(it, null, options) } }
    }

    /** A vault's video as its cover or a frame from inside it, or a song's cover; null when there is none. */
    private fun mediaPicture(context: Context, item: Item, file: File?, video: Boolean): Bitmap? {
        val reader = MediaMetadataRetriever()
        return try {
            if (file != null) reader.setDataSource(file.path) else reader.setDataSource(context, item.id.toUri())
            reader.smallPicture(EDGE, video)
        } finally {
            reader.release()
        }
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
}
