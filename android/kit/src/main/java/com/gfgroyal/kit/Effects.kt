package com.gfgroyal.kit

import android.app.ActivityManager
import android.content.Context
import android.os.Build
import android.provider.Settings
import androidx.compose.runtime.Composable
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.remember
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.platform.LocalContext

/**
 * Which effects this phone gets. [blur] is frosted glass and blurred cover art (Android 12 and later,
 * not on low-RAM phones, not with animations off); without it glass is a solid tinted surface and cover
 * art becomes a wash of its main colour. [motion] is springs, shape morphs, and drifting colour; without
 * it they become plain fades or hold still.
 */
@Immutable
data class Effects(val blur: Boolean, val motion: Boolean) {
    companion object {
        /** Everything on: what previews and tests assume. */
        val Full = Effects(blur = true, motion = true)
    }
}

/** API level where Compose can blur (RenderEffect): Android 12. */
const val BLUR_MIN_SDK = 31

/**
 * The effects for a phone: its Android [sdk] level, whether Android counts it as [lowRam], whether
 * [animationsOn] (Developer options' animator duration scale above 0), and the debug-only
 * [forceSimple] switch, which turns every fallback on.
 */
fun chooseEffects(sdk: Int, lowRam: Boolean, animationsOn: Boolean, forceSimple: Boolean): Effects = Effects(
    blur = sdk >= BLUR_MIN_SDK && !lowRam && animationsOn && !forceSimple,
    motion = animationsOn && !forceSimple,
)

/** This phone's effects; read once per [forceSimple] value, since none of the inputs change while the app runs. */
@Composable
fun rememberEffects(forceSimple: Boolean): Effects {
    val context = LocalContext.current
    return remember(forceSimple) {
        chooseEffects(Build.VERSION.SDK_INT, isLowRam(context), animationsOn(context), forceSimple)
    }
}

private fun isLowRam(context: Context): Boolean =
    context.getSystemService(ActivityManager::class.java)?.isLowRamDevice ?: false

private fun animationsOn(context: Context): Boolean =
    Settings.Global.getFloat(context.contentResolver, Settings.Global.ANIMATOR_DURATION_SCALE, 1f) > 0f

/** The effects in force, set by [GfgTheme]. */
val LocalEffects = staticCompositionLocalOf { Effects.Full }
