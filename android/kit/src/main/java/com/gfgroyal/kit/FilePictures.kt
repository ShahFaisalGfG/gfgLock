package com.gfgroyal.kit

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.media.MediaMetadataRetriever
import android.os.Build
import androidx.core.graphics.scale

/** Where to look in a video, as parts of its length: it often opens with a logo, a title card, or a black screen. */
internal val PLACES = listOf(0.2, 0.35, 0.5, 0.65, 0.1)

/** The part of a picture outside its main tone that is enough to see. */
private const val ENOUGH = 0.5
private const val SMALL_WIDTH = 64
private const val SMALL_HEIGHT = 36

/** A video's cover, or a frame from inside it, or a song's cover: about [edge] pixels large, read in memory. Null for none. */
fun MediaMetadataRetriever.smallPicture(edge: Int, video: Boolean): Bitmap? {
    embeddedPicture?.let { bytes -> decodeSmall(edge) { BitmapFactory.decodeByteArray(bytes, 0, bytes.size, it) } }?.let { return it }
    if (!video) return null
    val length = extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)?.toLongOrNull() ?: 0
    return bestFrame(length * 1000, { at ->
        if (Build.VERSION.SDK_INT >= 27) getScaledFrameAtTime(at, MediaMetadataRetriever.OPTION_CLOSEST_SYNC, edge, edge) else getFrameAtTime(at)
    }) { detail(tonesOf(it)) }
}

/** A picture decoded at about [edge] pixels, not its full size. */
fun decodeSmall(edge: Int, decode: (BitmapFactory.Options) -> Bitmap?): Bitmap? {
    val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
    decode(bounds)
    return decode(BitmapFactory.Options().apply { inSampleSize = sampleSize(bounds.outWidth, bounds.outHeight, edge) })
}

/** How many times smaller a picture can be read and still fill [edge] pixels. */
fun sampleSize(width: Int, height: Int, edge: Int): Int {
    var sample = 1
    while (width / (sample * 2) >= edge && height / (sample * 2) >= edge) sample *= 2
    return sample
}

/**
 * The first frame of a video [length] long with enough to see, else the one with the most, else its first
 * frame. The desktop apps choose the same way (services/video_frame.py).
 */
internal fun <T : Any> bestFrame(length: Long, frameAt: (Long) -> T?, detailOf: (T) -> Double): T? {
    var best: T? = null
    var most = -1.0
    for (place in if (length > 0) PLACES else emptyList()) {
        val frame = frameAt((length * place).toLong()) ?: continue
        val seen = detailOf(frame)
        if (seen >= ENOUGH) return frame
        if (seen > most) {
            best = frame
            most = seen
        }
    }
    return best ?: frameAt(0)
}

/** How much there is to see, from 0 (one flat tone) to 1: the part of [tones] (0 to 255) outside the main one. */
internal fun detail(tones: IntArray): Double {
    if (tones.isEmpty()) return 0.0
    val counts = IntArray(16)
    for (tone in tones) counts[tone shr 4]++
    // Two neighbours together: a flat background can fall on the border between them.
    return 1 - (0 until 15).maxOf { counts[it] + counts[it + 1] } / tones.size.toDouble()
}

private fun tonesOf(frame: Bitmap): IntArray {
    val small = frame.scale(SMALL_WIDTH, SMALL_HEIGHT)
    val pixels = IntArray(SMALL_WIDTH * SMALL_HEIGHT)
    small.getPixels(pixels, 0, SMALL_WIDTH, 0, 0, SMALL_WIDTH, SMALL_HEIGHT)
    return IntArray(pixels.size) { at -> pixels[at].let { (299 * (it shr 16 and 255) + 587 * (it shr 8 and 255) + 114 * (it and 255)) / 1000 } }
}
