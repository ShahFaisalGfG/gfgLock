package com.gfgroyal.kit

import android.view.accessibility.AccessibilityManager
import android.view.accessibility.AccessibilityManager.TouchExplorationStateChangeListener
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.Stable
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.nestedscroll.NestedScrollConnection
import androidx.compose.ui.input.nestedscroll.NestedScrollSource
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp

/**
 * Bars that make room: they leave when the content is scrolled down by [hideAfter] pixels, and come back
 * when it is scrolled up by [showAfter], at its top, and on [show]. Give one to [LargeTitleScaffold], whose
 * lists report their scrolling by themselves; other content calls [scrolled].
 */
@Stable
class HidingBars(private val hideAfter: Float, private val showAfter: Float) {
    /** The bars are away, or on their way out. */
    var hidden by mutableStateOf(false)
        private set

    /** How far they have gone: 0 on show, 1 away. Read it while drawing or placing, not while composing. */
    val gone: Float get() = progress.floatValue
    internal val progress = mutableFloatStateOf(0f)

    /** The bars stay, whatever is scrolled: a screen reader needs them where they were. */
    var pinned = false
        set(value) {
            field = value
            if (value) show()
        }

    private var travelled = 0f

    fun show() {
        travelled = 0f
        hidden = false
    }

    /** The content was scrolled by [down] pixels, or back up by a negative number. */
    fun scrolled(down: Float) {
        if (pinned || down == 0f) return
        if ((down > 0) != (travelled > 0)) travelled = 0f
        travelled += down
        if (travelled > hideAfter) hidden = true else if (travelled < -showAfter) hidden = false
    }

    internal val connection = object : NestedScrollConnection {
        override fun onPostScroll(consumed: Offset, available: Offset, source: NestedScrollSource): Offset {
            // Pulled down with nothing left to scroll: the top.
            if (available.y > 0 && consumed.y == 0f) show() else scrolled(-consumed.y)
            return Offset.Zero
        }
    }
}

/** A [HidingBars] for this screen, which stays on show while a screen reader is on. */
@Composable
fun rememberHidingBars(): HidingBars {
    val density = LocalDensity.current
    val bars = remember(density) { with(density) { HidingBars(24.dp.toPx(), 12.dp.toPx()) } }
    val context = LocalContext.current
    DisposableEffect(bars, context) {
        val reader = context.getSystemService(AccessibilityManager::class.java)
        val listener = TouchExplorationStateChangeListener { bars.pinned = it }
        bars.pinned = reader?.isTouchExplorationEnabled == true
        reader?.addTouchExplorationStateChangeListener(listener)
        onDispose { reader?.removeTouchExplorationStateChangeListener(listener) }
    }
    val gone = animateFloatAsState(if (bars.hidden) 1f else 0f, GfgMotion.gentle(), label = "bars")
    LaunchedEffect(bars, gone) { snapshotFlow { gone.value }.collect { bars.progress.floatValue = it } }
    return bars
}

/** A bottom bar of [height] that fades as the [bars] leave; away, it can't be tapped by accident. */
@Composable
fun HidingBar(bars: HidingBars, height: Dp, content: @Composable () -> Unit) {
    val away by remember(bars) { derivedStateOf { bars.gone == 1f } }
    Box(Modifier.graphicsLayer { alpha = 1f - bars.gone }) {
        if (away) Spacer(Modifier.navigationBarsPadding().height(height)) else content()
    }
}
