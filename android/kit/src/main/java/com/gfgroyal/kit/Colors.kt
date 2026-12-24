package com.gfgroyal.kit

import androidx.compose.material3.ColorScheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Immutable
import androidx.compose.ui.graphics.Color
import kotlin.math.pow

/**
 * An app's brand: its accent for light and dark backgrounds (the desktop app's colours) and a second
 * "aurora" hue, deep (under white text on the hero card) and bright (for the dark background's blobs).
 * Every other colour is made from these, so the two apps differ only here.
 */
@Immutable
data class Brand(
    val seedLight: Color,
    val seedDark: Color,
    val auroraDeep: Color,
    val auroraBright: Color,
) {
    companion object {
        /** gfgRoyal Media Downloader: rose with violet. */
        val Rose = Brand(Color(0xFFBE123C), Color(0xFFFB7185), Color(0xFF6D28D9), Color(0xFFA78BFA))

        /** gfgLock: blue with teal. */
        val Blue = Brand(Color(0xFF0B62C4), Color(0xFF5AA9FF), Color(0xFF0F766E), Color(0xFF2DD4BF))
    }
}

/** The colours Material's scheme has no slot for: glass, hairlines, the aurora blobs, and the hero card. */
@Immutable
data class GfgColors(
    /** Frosted glass's tint over blurred content; opaque enough that text on it keeps 4.5:1. */
    val glass: Color,
    /** Glass where blur is off: Aurora's solid tinted surface. */
    val glassSolid: Color,
    /** The 1 dp edge of glass. */
    val glassHairline: Color,
    /** The 1 dp edge of cards and fields. */
    val hairline: Color,
    val auroraA: Color,
    val auroraB: Color,
    val heroStart: Color,
    val heroEnd: Color,
    val onHero: Color,
    val dark: Boolean,
)

/** [a] moved towards [b] by [t] (0 to 1), channel by channel in sRGB; alpha comes from [a]. */
fun mix(a: Color, b: Color, t: Float): Color = Color(
    red = a.red + (b.red - a.red) * t,
    green = a.green + (b.green - a.green) * t,
    blue = a.blue + (b.blue - a.blue) * t,
    alpha = a.alpha,
)

/** [top] drawn over the opaque [bottom], as the screen shows it. */
fun over(top: Color, bottom: Color): Color = Color(
    red = top.red * top.alpha + bottom.red * (1 - top.alpha),
    green = top.green * top.alpha + bottom.green * (1 - top.alpha),
    blue = top.blue * top.alpha + bottom.blue * (1 - top.alpha),
    alpha = 1f,
)

/** WCAG relative luminance of an opaque colour. */
fun luminance(color: Color): Double {
    fun channel(c: Float): Double = if (c <= 0.04045f) c / 12.92 else ((c + 0.055) / 1.055).pow(2.4)
    return 0.2126 * channel(color.red) + 0.7152 * channel(color.green) + 0.0722 * channel(color.blue)
}

/** WCAG contrast ratio between two opaque colours, from 1 to 21; body text needs 4.5. */
fun contrast(a: Color, b: Color): Double {
    val (light, dark) = luminance(a).let { la -> luminance(b).let { lb -> if (la > lb) la to lb else lb to la } }
    return (light + 0.05) / (dark + 0.05)
}

private val Black = Color(0xFF000000)
private val White = Color(0xFFFFFFFF)
private val NightBase = Color(0xFF0E0D10)
private val Grey = Color(0xFF808080)

/** The Material colour scheme for [brand] on a light or dark background. */
fun colorSchemeFor(brand: Brand, dark: Boolean): ColorScheme = if (dark) darkScheme(brand) else lightScheme(brand)

private fun lightScheme(b: Brand): ColorScheme {
    val seed = b.seedLight
    val paper = mix(White, seed, 0.025f)
    val ink = mix(Black, seed, 0.12f)
    return lightColorScheme(
        primary = seed,
        onPrimary = White,
        primaryContainer = mix(White, seed, 0.14f),
        onPrimaryContainer = mix(Black, seed, 0.55f),
        inversePrimary = b.seedDark,
        secondary = mix(ink, seed, 0.45f),
        onSecondary = White,
        secondaryContainer = mix(White, seed, 0.10f),
        onSecondaryContainer = mix(Black, seed, 0.40f),
        tertiary = b.auroraDeep,
        onTertiary = White,
        tertiaryContainer = mix(White, b.auroraDeep, 0.14f),
        onTertiaryContainer = mix(Black, b.auroraDeep, 0.50f),
        background = paper,
        onBackground = ink,
        surface = paper,
        onSurface = ink,
        surfaceVariant = mix(White, seed, 0.08f),
        onSurfaceVariant = mix(mix(Black, White, 0.30f), seed, 0.15f),
        surfaceTint = seed,
        inverseSurface = mix(Black, seed, 0.15f),
        inverseOnSurface = mix(White, seed, 0.06f),
        error = Color(0xFFBA1A1A),
        onError = White,
        errorContainer = Color(0xFFFFDAD6),
        onErrorContainer = Color(0xFF410002),
        outline = mix(Grey, seed, 0.12f),
        outlineVariant = mix(White, seed, 0.16f),
        scrim = Black,
        surfaceBright = paper,
        surfaceDim = mix(White, seed, 0.10f),
        surfaceContainerLowest = White,
        surfaceContainerLow = mix(White, seed, 0.035f),
        surfaceContainer = mix(White, seed, 0.05f),
        surfaceContainerHigh = mix(White, seed, 0.07f),
        surfaceContainerHighest = mix(White, seed, 0.09f),
    )
}

private fun darkScheme(b: Brand): ColorScheme {
    val seed = b.seedDark
    val base = mix(NightBase, b.seedLight, 0.07f)
    return darkColorScheme(
        primary = seed,
        onPrimary = mix(Black, b.seedLight, 0.40f),
        primaryContainer = mix(Black, b.seedLight, 0.55f),
        onPrimaryContainer = mix(White, seed, 0.18f),
        inversePrimary = b.seedLight,
        secondary = mix(White, seed, 0.35f),
        onSecondary = mix(Black, b.seedLight, 0.35f),
        secondaryContainer = mix(base, seed, 0.22f),
        onSecondaryContainer = mix(White, seed, 0.15f),
        tertiary = b.auroraBright,
        onTertiary = mix(Black, b.auroraDeep, 0.40f),
        tertiaryContainer = mix(Black, b.auroraDeep, 0.50f),
        onTertiaryContainer = mix(White, b.auroraBright, 0.20f),
        background = base,
        onBackground = mix(White, seed, 0.08f),
        surface = base,
        onSurface = mix(White, seed, 0.08f),
        surfaceVariant = mix(base, seed, 0.16f),
        onSurfaceVariant = mix(White, seed, 0.22f),
        surfaceTint = seed,
        inverseSurface = mix(White, seed, 0.08f),
        inverseOnSurface = base,
        error = Color(0xFFFFB4AB),
        onError = Color(0xFF690005),
        errorContainer = Color(0xFF93000A),
        onErrorContainer = Color(0xFFFFDAD6),
        outline = mix(Color(0xFF8E8E93), seed, 0.15f),
        outlineVariant = mix(base, seed, 0.22f),
        scrim = Black,
        surfaceBright = mix(base, seed, 0.14f),
        surfaceDim = base,
        surfaceContainerLowest = mix(Black, b.seedLight, 0.04f),
        surfaceContainerLow = mix(base, seed, 0.05f),
        surfaceContainer = mix(base, seed, 0.075f),
        surfaceContainerHigh = mix(base, seed, 0.11f),
        surfaceContainerHighest = mix(base, seed, 0.15f),
    )
}

/** The smallest tint opacity glass gets: text on it keeps 4.5:1 over white or black content behind it. */
const val GLASS_ALPHA_LIGHT = 0.80f
const val GLASS_ALPHA_DARK = 0.74f

/** The extended colours for [brand] on a light or dark background, alongside [scheme]. */
fun gfgColorsFor(brand: Brand, scheme: ColorScheme, dark: Boolean): GfgColors = GfgColors(
    glass = scheme.surface.copy(alpha = if (dark) GLASS_ALPHA_DARK else GLASS_ALPHA_LIGHT),
    glassSolid = if (dark) scheme.surfaceContainerHigh else scheme.surfaceContainerLowest,
    glassHairline = if (dark) White.copy(alpha = 0.12f) else White.copy(alpha = 0.70f),
    hairline = if (dark) White.copy(alpha = 0.08f) else Black.copy(alpha = 0.07f),
    auroraA = if (dark) brand.seedDark else brand.seedLight,
    auroraB = if (dark) brand.auroraDeep else brand.auroraBright,
    heroStart = brand.seedLight,
    heroEnd = brand.auroraDeep,
    onHero = White,
    dark = dark,
)
