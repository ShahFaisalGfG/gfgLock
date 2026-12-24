package com.gfgroyal.kit

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.animateDpAsState
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.asPaddingValues
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBars
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.graphics.BlendMode
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.CompositingStrategy
import androidx.compose.ui.graphics.RectangleShape
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.IntOffset
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.lazy.grid.LazyGridState
import androidx.compose.foundation.ScrollState
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp

/** One destination in the [FloatingNavBar]. */
@Immutable
data class NavItem(val label: String, val icon: ImageVector)

/** The floating bar's height, without the space around it. */
val NAV_BAR_HEIGHT = 58.dp

/** The space at each side of a screen's content, and of the floating bar. */
val SCREEN_EDGE = 16.dp

/** The space between the floating bar and the bottom of the screen (or the gesture area). */
val NAV_BAR_GAP = 8.dp

/** How far the content fades out as it reaches the floating bar's bottom edge. */
private val FADE_BAND = 40.dp

/**
 * The bottom bar: a pill that floats above the content, glass on Android 12 and later, with an accent
 * blob behind the chosen destination that springs from tab to tab.
 */
@Composable
fun FloatingNavBar(items: List<NavItem>, selected: Int, onSelect: (Int) -> Unit, modifier: Modifier = Modifier) {
    val scheme = MaterialTheme.colorScheme
    val haptics = LocalHapticFeedback.current
    GlassSurface(
        modifier.navigationBarsPadding().padding(horizontal = SCREEN_EDGE, vertical = NAV_BAR_GAP).fillMaxWidth().height(NAV_BAR_HEIGHT),
        shape = GfgShapes.pill,
        shadow = 18.dp,
    ) {
        BoxWithConstraints(Modifier.fillMaxSize().padding(5.dp)) {
            val segment = maxWidth / items.size
            val blob by animateDpAsState(segment * selected, GfgMotion.bouncy(), label = "blob")
            Box(Modifier.offset { IntOffset(blob.roundToPx(), 0) }.width(segment).fillMaxHeight().clip(GfgShapes.pill).background(scheme.primaryContainer))
            Row(Modifier.fillMaxSize().selectableGroup()) {
                items.forEachIndexed { index, item ->
                    val chosen = index == selected
                    val tint by animateColorAsState(if (chosen) scheme.onPrimaryContainer else scheme.onSurfaceVariant, GfgMotion.fade(), label = "tab")
                    Column(
                        Modifier.weight(1f).fillMaxHeight().clip(GfgShapes.pill)
                            .selectable(selected = chosen, role = Role.Tab) {
                                if (!chosen) haptics.performHapticFeedback(HapticFeedbackType.SegmentTick)
                                onSelect(index)
                            },
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.Center,
                    ) {
                        Icon(item.icon, contentDescription = null, tint = tint, modifier = Modifier.size(22.dp))
                        Text(item.label, color = tint, style = MaterialTheme.typography.labelMedium, maxLines = 1)
                    }
                }
            }
        }
    }
}

/**
 * A screen over the aurora with a floating [bottomBar]. [content] gets the padding that keeps it clear of
 * the bars, and its scrolling list reports [collapsed] (see [titleScrolledAway]) once it runs under the
 * status bar, which then turns to glass. A screen the bottom bar doesn't name gives a [title]: its list
 * starts with [largeTitle], and the title moves into the glass. [bottomInset] is room for
 * something the bottom bar carries above itself (a mini player). The aurora and the content are what
 * the glass bars blur.
 */
@Composable
fun LargeTitleScaffold(
    collapsed: Boolean,
    modifier: Modifier = Modifier,
    title: String = "",
    bottomBar: @Composable () -> Unit = {},
    snackbarHost: @Composable () -> Unit = {},
    bottomInset: Dp = 0.dp,
    content: @Composable (PaddingValues) -> Unit,
) {
    val top = WindowInsets.statusBars.asPaddingValues().calculateTopPadding()
    val bottom = WindowInsets.navigationBars.asPaddingValues().calculateBottomPadding()
    val padding = remember(top, bottom, bottomInset) { PaddingValues(top = top, bottom = bottom + NAV_BAR_HEIGHT + NAV_BAR_GAP * 2 + 8.dp + bottomInset) }
    Box(modifier.fillMaxSize()) {
        AuroraBackground(Modifier.fillMaxSize().glassSource()) {
            Box(Modifier.fillMaxSize().fadeBelow(bottom + NAV_BAR_GAP)) { content(padding) }
        }
        AnimatedVisibility(
            visible = collapsed,
            enter = fadeIn(GfgMotion.fade()),
            exit = fadeOut(GfgMotion.fade()),
            modifier = Modifier.align(Alignment.TopCenter),
        ) {
            if (title.isEmpty()) {
                GlassSurface(Modifier.fillMaxWidth(), shape = RectangleShape, shadow = 0.dp) { Spacer(Modifier.fillMaxWidth().height(top)) }
            } else {
                GlassSurface(Modifier.fillMaxWidth(), shape = RoundedCornerShape(bottomStart = 24.dp, bottomEnd = 24.dp), shadow = 8.dp) {
                    Text(
                        title,
                        style = MaterialTheme.typography.titleMedium,
                        modifier = Modifier.statusBarsPadding().padding(horizontal = 20.dp, vertical = 8.dp).semantics { heading() },
                    )
                }
            }
        }
        Box(Modifier.align(Alignment.BottomCenter).padding(bottom = bottom + NAV_BAR_HEIGHT + NAV_BAR_GAP * 2 + bottomInset)) { snackbarHost() }
        Box(Modifier.align(Alignment.BottomCenter)) { bottomBar() }
    }
}

/**
 * Fades the content out over [FADE_BAND] so it is gone [edge] above the bottom of the screen. Lists scroll
 * under the floating bar, and without this they show through the gap between the bar and the screen's
 * bottom edge. The aurora behind stays, and the glass bar still blurs the content above its lower half.
 */
private fun Modifier.fadeBelow(edge: Dp): Modifier =
    graphicsLayer { compositingStrategy = CompositingStrategy.Offscreen }
        .drawWithContent {
            drawContent()
            val end = size.height - edge.toPx()
            drawRect(
                Brush.verticalGradient(listOf(Color.Black, Color.Transparent), startY = end - FADE_BAND.toPx(), endY = end),
                blendMode = BlendMode.DstIn,
            )
        }

/** The big page title, as a scrolling list's first item (key "large-title"). */
fun LazyListScope.largeTitle(title: String, subtitle: String? = null) {
    item(key = LARGE_TITLE_KEY) { LargeTitle(title, subtitle = subtitle) }
}

/** The page title with an optional [subtitle] and [actions] (icon buttons) at its end. */
@Composable
fun LargeTitle(title: String, modifier: Modifier = Modifier, subtitle: String? = null, actions: @Composable RowScope.() -> Unit = {}) {
    Column(modifier.fillMaxWidth().padding(top = 6.dp, bottom = 2.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(title, style = MaterialTheme.typography.headlineSmall, modifier = Modifier.weight(1f).semantics { heading() })
            actions()
        }
        if (subtitle != null) {
            Text(subtitle, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(top = 4.dp))
        }
    }
}

private const val LARGE_TITLE_KEY = "large-title"

/** True once a list's [largeTitle] has scrolled out of sight, so the collapsed bar shows. */
@Composable
fun LazyListState.titleScrolledAway(): Boolean {
    val threshold = with(LocalDensity.current) { 32.dp.roundToPx() }
    val away by remember(this, threshold) {
        derivedStateOf { firstVisibleItemIndex > 0 || firstVisibleItemScrollOffset > threshold }
    }
    return away
}

/** True once a grid's first item (its [LargeTitle]) has scrolled out of sight. */
@Composable
fun LazyGridState.titleScrolledAway(): Boolean {
    val threshold = with(LocalDensity.current) { 32.dp.roundToPx() }
    val away by remember(this, threshold) {
        derivedStateOf { firstVisibleItemIndex > 0 || firstVisibleItemScrollOffset > threshold }
    }
    return away
}

/** True once a scrolling page has moved its [LargeTitle] out of sight. */
@Composable
fun ScrollState.titleScrolledAway(): Boolean {
    val threshold = with(LocalDensity.current) { 40.dp.roundToPx() }
    val away by remember(this, threshold) { derivedStateOf { value > threshold } }
    return away
}
