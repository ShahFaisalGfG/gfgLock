package com.gfgroyal.kit

import android.app.Activity
import android.view.View
import androidx.core.splashscreen.SplashScreen.Companion.installSplashScreen

private const val BACKGROUND_FADE_MS = 220L
/** Shorter than the background's: the icon is gone before the page behind it is in full view. */
private const val ICON_FADE_MS = 130L

/**
 * Lets the launch screen fade into the app's own background instead of cutting to it. Call it before
 * `super.onCreate`. The icon gets a fade of its own: Android draws an animated one on a separate surface, which
 * the fade of the view around it leaves solid over the page until it disappears at once.
 */
fun Activity.installLaunchScreen() {
    installSplashScreen().setOnExitAnimationListener { splash ->
        splash.iconView.fade(ICON_FADE_MS)
        splash.view.fade(BACKGROUND_FADE_MS).withEndAction(splash::remove)
    }
}

private fun View.fade(millis: Long) = animate().alpha(0f).setDuration(millis)
