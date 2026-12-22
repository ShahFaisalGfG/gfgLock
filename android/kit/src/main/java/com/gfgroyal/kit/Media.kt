package com.gfgroyal.kit

import android.graphics.Bitmap
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.unit.dp
import androidx.palette.graphics.Palette
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** A list thumbnail's corners, shared by video thumbnails and [VinylCover] so rows line up. */
val ThumbnailShape = RoundedCornerShape(14.dp)

/**
 * A song in a list: its cover in the middle of a black record (faint grooves, a centre hole, a sheen),
 * on a 16:9 tile tinted from the cover's colour, the same size as a video's thumbnail. [cover] draws the
 * picture into the modifier it is given (the app loads it). With [spinning] the record turns slowly, as
 * while the song plays; with motion off it holds still. Only lists use the disc: players, sheets, and the
 * file itself keep the square cover.
 */
@Composable
fun VinylCover(
    artwork: ImageBitmap?,
    modifier: Modifier = Modifier,
    spinning: Boolean = false,
    cover: @Composable (Modifier) -> Unit,
) {
    val main = rememberMainColour(artwork)
    val surface = MaterialTheme.colorScheme.surfaceVariant
    val tile = main?.let { mix(surface, it, 0.55f) } ?: surface
    val turn by if (spinning && GfgTheme.effects.motion) {
        rememberInfiniteTransition(label = "vinyl").animateFloat(0f, 360f, infiniteRepeatable(tween(8_000, easing = LinearEasing)), label = "spin")
    } else {
        remember { mutableFloatStateOf(0f) }
    }
    BoxWithConstraints(modifier.aspectRatio(16f / 9f).clip(ThumbnailShape).background(tile), contentAlignment = Alignment.Center) {
        val disc = maxHeight * 0.9f
        Box(
            Modifier.size(disc).rotate(turn).clip(CircleShape).background(Color(0xFF0B0B0D))
                .drawWithContent {
                    // Grooves, under the label.
                    val radius = size.minDimension / 2
                    var ring = radius * 0.94f
                    while (ring > radius * 0.6f) {
                        drawCircle(Color.White.copy(alpha = 0.06f), ring, style = Stroke(width = 1f))
                        ring -= radius * 0.07f
                    }
                    drawContent()
                    // A sheen across the record and the hole in the middle, over the label.
                    drawCircle(
                        Brush.linearGradient(listOf(Color.White.copy(alpha = 0.16f), Color.Transparent, Color.White.copy(alpha = 0.08f)),
                            Offset.Zero, Offset(size.width, size.height)),
                        radius,
                    )
                    drawCircle(Color(0xFF0B0B0D), radius * 0.08f)
                    drawCircle(Color.White.copy(alpha = 0.25f), radius * 0.08f, style = Stroke(width = 1.5f))
                },
            contentAlignment = Alignment.Center,
        ) {
            cover(Modifier.size(disc * 0.56f).clip(CircleShape))
        }
    }
}

/**
 * The most telling colour of a picture (its vibrant swatch, else its dominant one, from androidx Palette),
 * worked out off the main thread; null while it is found or without a picture.
 */
@Composable
fun rememberMainColour(artwork: ImageBitmap?): Color? {
    val colour by produceState<Color?>(null, artwork) {
        value = if (artwork == null) null else withContext(Dispatchers.Default) { mainColour(artwork) }
    }
    return colour
}

internal fun mainColour(artwork: ImageBitmap): Color? {
    val source = artwork.asAndroidBitmap()
    val readable = if (source.config == Bitmap.Config.HARDWARE) source.copy(Bitmap.Config.ARGB_8888, false) else source
    val palette = Palette.from(readable).maximumColorCount(12).generate()
    val swatch = palette.vibrantSwatch ?: palette.dominantSwatch ?: return null
    return Color(swatch.rgb)
}
