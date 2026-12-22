// Theme.kt - gfgLock in the shared gfgRoyal Aurora look (the :kit module) with its brand: the desktop's
// blue (#0b62c4 light, #5aa9ff dark) and teal as the second aurora hue. Light or dark follows the phone.
// gfgLock's own touch, so it reads as a security app at a glance: dark surfaces are a deep navy, and
// two status colours run through the app, teal for "protected" and amber for "open" or "attention".

package io.github.shahfaisalgfg.gfglock.ui

import androidx.annotation.DrawableRes
import androidx.compose.material3.ColorScheme
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.ReadOnlyComposable
import androidx.compose.runtime.remember
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.compositeOver
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.res.vectorResource
import com.gfgroyal.kit.Brand
import com.gfgroyal.kit.GfgTheme
import com.gfgroyal.kit.LocalGfgColors
import com.gfgroyal.kit.gfgColorsFor
import com.gfgroyal.kit.mix
import io.github.shahfaisalgfg.gfglock.BuildConfig

/** The app's theme. Debug builds can force the simple effects every older or slower phone gets. */
@Composable
fun GfgLockTheme(forceSimpleEffects: Boolean = false, content: @Composable () -> Unit) {
    GfgTheme(brand = Brand.Blue, forceSimple = BuildConfig.DEBUG && forceSimpleEffects) {
        val dark = GfgTheme.colors.dark
        val base = MaterialTheme.colorScheme
        val scheme = remember(base, dark) { if (dark) navy(base) else base }
        val colors = remember(scheme, dark) { gfgColorsFor(Brand.Blue, scheme, dark) }
        CompositionLocalProvider(LocalGfgColors provides colors) {
            MaterialTheme(colorScheme = scheme, typography = MaterialTheme.typography, shapes = MaterialTheme.shapes) {
                CompositionLocalProvider(LocalContentColor provides scheme.onBackground, content = content)
            }
        }
    }
}

/** The dark scheme moved onto deep navy (the kit's surfaces in the same steps towards the accent). */
private fun navy(scheme: ColorScheme): ColorScheme {
    val seed = scheme.primary
    return scheme.copy(
        background = NAVY,
        surface = NAVY,
        surfaceDim = NAVY,
        inverseOnSurface = NAVY,
        surfaceVariant = mix(NAVY, seed, 0.16f),
        surfaceBright = mix(NAVY, seed, 0.14f),
        surfaceContainerLowest = mix(Color.Black, NAVY, 0.6f),
        surfaceContainerLow = mix(NAVY, seed, 0.05f),
        surfaceContainer = mix(NAVY, seed, 0.075f),
        surfaceContainerHigh = mix(NAVY, seed, 0.11f),
        surfaceContainerHighest = mix(NAVY, seed, 0.15f),
        outlineVariant = mix(NAVY, seed, 0.22f),
        secondaryContainer = mix(NAVY, seed, 0.22f),
    )
}

/** The dark background; values-night/colors.xml's window_background matches it, so the splash doesn't flash. */
private val NAVY = Color(0xFF0A1222)

/** gfgLock's status colours: [protected] for locked and encrypted, [attention] for open or needing a look. */
object Status {
    val protected: Color
        @Composable @ReadOnlyComposable get() = if (GfgTheme.colors.dark) Color(0xFF2DD4BF) else Color(0xFF0F766E)

    val attention: Color
        @Composable @ReadOnlyComposable get() = if (GfgTheme.colors.dark) Color(0xFFFBBF24) else Color(0xFFB45309)

    /** A card that needs a look: [attention] laid over the card's own colour, so nothing behind it shows through. */
    val attentionCard: Color
        @Composable @ReadOnlyComposable get() = attention.copy(alpha = 0.14f).compositeOver(MaterialTheme.colorScheme.surfaceContainerLow)

    /** The status colours over the hero card's blue, in either theme. */
    val protectedOnHero = Color(0xFF5EEAD4)
    val attentionOnHero = Color(0xFFFCD34D)
}

/** One of the app's vector drawables as the ImageVector the kit's controls take. */
@Composable
fun icon(@DrawableRes id: Int): ImageVector = ImageVector.vectorResource(id)
