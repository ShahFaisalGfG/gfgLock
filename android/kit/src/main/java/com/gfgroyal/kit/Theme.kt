package com.gfgroyal.kit

import android.app.Activity
import androidx.compose.animation.core.AnimationSpec
import androidx.compose.animation.core.FiniteAnimationSpec
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.snap
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.Typography
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.ReadOnlyComposable
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.remember
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.text.ExperimentalTextApi
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontVariation
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.view.WindowCompat
import dev.chrisbanes.haze.HazeState
import dev.chrisbanes.haze.rememberHazeState

/**
 * gfgRoyal Aurora: Material 3 in the app's [brand], with Manrope titles, the kit's shapes, and the
 * effects this phone can run ([forceSimple] turns every fallback on, for testing). The status and
 * navigation bar icons follow [dark].
 */
@Composable
fun GfgTheme(
    brand: Brand,
    dark: Boolean = isSystemInDarkTheme(),
    forceSimple: Boolean = false,
    content: @Composable () -> Unit,
) {
    val scheme = remember(brand, dark) { colorSchemeFor(brand, dark) }
    val colors = remember(brand, scheme, dark) { gfgColorsFor(brand, scheme, dark) }
    val effects = rememberEffects(forceSimple)
    val haze = rememberHazeState(blurEnabled = effects.blur)
    val view = LocalView.current
    if (!view.isInEditMode) {
        SideEffect {
            val window = (view.context as? Activity)?.window ?: return@SideEffect
            WindowCompat.getInsetsController(window, view).apply {
                isAppearanceLightStatusBars = !dark
                isAppearanceLightNavigationBars = !dark
            }
        }
    }
    CompositionLocalProvider(LocalGfgColors provides colors, LocalEffects provides effects, LocalHazeState provides haze) {
        MaterialTheme(colorScheme = scheme, typography = GfgTypography, shapes = GfgShapes.material) {
            // Text drawn straight on the aurora (titles, headings) takes the background's text colour.
            CompositionLocalProvider(LocalContentColor provides scheme.onBackground, content = content)
        }
    }
}

/** Shortcuts to the kit's values inside [GfgTheme]. */
object GfgTheme {
    val colors: GfgColors
        @Composable @ReadOnlyComposable get() = LocalGfgColors.current
    val effects: Effects
        @Composable @ReadOnlyComposable get() = LocalEffects.current
}

val LocalGfgColors = staticCompositionLocalOf { gfgColorsFor(Brand.Rose, colorSchemeFor(Brand.Rose, false), false) }

/** What glass blurs: the screen content marked with [glassSource]. Null outside [GfgTheme]. */
val LocalHazeState = staticCompositionLocalOf<HazeState?> { null }

@OptIn(ExperimentalTextApi::class)
private fun manrope(weight: Int) = Font(
    R.font.manrope,
    weight = FontWeight(weight),
    variationSettings = FontVariation.Settings(FontVariation.weight(weight)),
)

/** Manrope, the display and title face (SIL Open Font License 1.1, bundled as one variable font). */
val Manrope = FontFamily(manrope(500), manrope(600), manrope(700), manrope(800))

private val base = Typography()

/** Manrope for display, headline, title, and button text; body text stays on the system face. */
val GfgTypography = Typography(
    displayLarge = base.displayLarge.manrope(FontWeight.ExtraBold),
    displayMedium = base.displayMedium.manrope(FontWeight.ExtraBold),
    displaySmall = TextStyle(fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 36.sp, lineHeight = 42.sp, letterSpacing = (-0.6).sp),
    headlineLarge = TextStyle(fontFamily = Manrope, fontWeight = FontWeight.ExtraBold, fontSize = 32.sp, lineHeight = 38.sp, letterSpacing = (-0.4).sp),
    headlineMedium = TextStyle(fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 28.sp, lineHeight = 34.sp, letterSpacing = (-0.2).sp),
    headlineSmall = TextStyle(fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 24.sp, lineHeight = 30.sp),
    titleLarge = TextStyle(fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 21.sp, lineHeight = 27.sp),
    titleMedium = TextStyle(fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 17.sp, lineHeight = 23.sp),
    titleSmall = TextStyle(fontFamily = Manrope, fontWeight = FontWeight.SemiBold, fontSize = 15.sp, lineHeight = 21.sp),
    labelLarge = TextStyle(fontFamily = Manrope, fontWeight = FontWeight.Bold, fontSize = 14.sp, lineHeight = 20.sp, letterSpacing = 0.1.sp),
    labelMedium = base.labelMedium,
    labelSmall = base.labelSmall,
    bodyLarge = base.bodyLarge,
    bodyMedium = base.bodyMedium,
    bodySmall = base.bodySmall,
)

private fun TextStyle.manrope(weight: FontWeight) = copy(fontFamily = Manrope, fontWeight = weight)

/** The kit's corners: 8 dp chips, 16 dp fields and buttons, 24 dp cards, 28 dp sheets and the hero card. */
object GfgShapes {
    val chip = RoundedCornerShape(8.dp)
    val field = RoundedCornerShape(16.dp)
    val card = RoundedCornerShape(24.dp)
    val sheet = RoundedCornerShape(topStart = 28.dp, topEnd = 28.dp)
    val hero = RoundedCornerShape(28.dp)
    val pill = RoundedCornerShape(50)

    /** A tile's corners at rest, 28/28/28/8 (the small one at the bottom start). */
    val tile = RoundedCornerShape(topStart = 28.dp, topEnd = 28.dp, bottomEnd = 28.dp, bottomStart = 8.dp)

    val material = Shapes(
        extraSmall = RoundedCornerShape(8.dp),
        small = chip,
        medium = field,
        large = card,
        extraLarge = RoundedCornerShape(28.dp),
    )
}

/** The kit's motion: 83/167/250 ms steps and two springs; every spec snaps when motion is off. */
object GfgMotion {
    const val SHORT = 83
    const val MEDIUM = 167
    const val LONG = 250

    /** Lively, with a little overshoot: presses, the bar's blob, the segmented thumb. */
    @Composable
    @ReadOnlyComposable
    fun <T> bouncy(): AnimationSpec<T> =
        if (LocalEffects.current.motion) spring(dampingRatio = 0.62f, stiffness = Spring.StiffnessMediumLow) else snap()

    /** Settled, no overshoot: sizes and colours. */
    @Composable
    @ReadOnlyComposable
    fun <T> gentle(): AnimationSpec<T> =
        if (LocalEffects.current.motion) spring(dampingRatio = Spring.DampingRatioNoBouncy, stiffness = Spring.StiffnessMediumLow) else snap()

    /** A fade or tween of [millis]; kept with motion off, since a fade is the fallback itself. */
    fun <T> fade(millis: Int = MEDIUM): FiniteAnimationSpec<T> = tween(millis)
}
