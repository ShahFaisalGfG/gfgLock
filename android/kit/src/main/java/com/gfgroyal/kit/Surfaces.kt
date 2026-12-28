package com.gfgroyal.kit

import androidx.compose.animation.core.withInfiniteAnimationFrameMillis
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxScope
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.material3.ripple
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.PointerEventType
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.blur
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import dev.chrisbanes.haze.HazeStyle
import dev.chrisbanes.haze.HazeTint
import dev.chrisbanes.haze.hazeEffect
import dev.chrisbanes.haze.hazeSource
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.sin

/** Once around the aurora's loop. */
private const val DRIFT_MILLIS = 20_000f
/** How long it drifts after a touch, and how gently it starts and rests. */
private const val AWAKE_MILLIS = 4_000L
private const val EASE_MILLIS = 700f

/**
 * The screen's background: the theme's surface with two or three soft blobs of the brand hues that
 * drift on a 20-second loop for a few seconds after a touch, then rest, as each step draws the whole
 * window again and would wear the battery on a screen nobody touches. They are plain radial gradients, so every phone draws them; with motion
 * off they hold still. So they do for as long as [still] says, as over a web page or a video.
 */
@Composable
fun AuroraBackground(modifier: Modifier = Modifier, still: Boolean = false, content: @Composable BoxScope.() -> Unit) {
    val colors = GfgTheme.colors
    val surface = MaterialTheme.colorScheme.background
    val strength = if (colors.dark) 0.34f else 0.20f
    var phase by remember { mutableFloatStateOf(0.15f) }
    val drifts = GfgTheme.effects.motion && !still
    var touches by remember { mutableIntStateOf(0) }
    val speed = remember { floatArrayOf(0f) }
    if (drifts) {
        LaunchedEffect(touches) {
            val start = withInfiniteAnimationFrameMillis { it }
            var last = start
            do {
                withInfiniteAnimationFrameMillis { now ->
                    val target = if (now - start < AWAKE_MILLIS) 1f else 0f
                    speed[0] += (target - speed[0]) * ((now - last) / EASE_MILLIS).coerceAtMost(1f)
                    phase = (phase + speed[0] * (now - last) / DRIFT_MILLIS) % 1f
                    last = now
                }
            } while (last - start < AWAKE_MILLIS || speed[0] > 0.01f)
        }
    }
    Box(
        modifier.then(if (drifts) Modifier.onTouch { touches++ } else Modifier).drawBehind {
            drawRect(surface)
            val turn = phase * 2 * PI.toFloat()
            fun blob(color: Color, cx: Float, cy: Float, radius: Float) = drawCircle(
                Brush.radialGradient(listOf(color.copy(alpha = strength), color.copy(alpha = 0f)), Offset(cx, cy), radius),
                radius = radius,
                center = Offset(cx, cy),
            )
            val w = size.width
            val h = size.height
            blob(colors.auroraA, w * (0.15f + 0.10f * cos(turn)), h * (0.10f + 0.05f * sin(turn)), w * 0.85f)
            blob(colors.auroraB, w * (0.95f - 0.12f * sin(turn)), h * (0.32f + 0.06f * cos(turn)), w * 0.75f)
            blob(colors.auroraA, w * (0.35f + 0.10f * sin(turn)), h * (0.92f - 0.04f * cos(turn)), w * 0.70f)
        },
        content = content,
    )
}

/** Calls [touched] as a finger comes down anywhere in it, which the content still gets. */
private fun Modifier.onTouch(touched: () -> Unit): Modifier = pointerInput(Unit) {
    awaitPointerEventScope {
        while (true) if (awaitPointerEvent(PointerEventPass.Initial).type == PointerEventType.Press) touched()
    }
}

/** Marks the content glass blurs (the screen behind the bars): put it on the scrolling content. */
@Composable
fun Modifier.glassSource(): Modifier {
    val haze = LocalHazeState.current ?: return this
    return this.hazeSource(haze)
}

/**
 * Frosted glass: the [glassSource] content behind it, blurred and tinted, with a 1 dp edge. Glass that
 * sits inside that content (a field on the page) passes [blurBehind] false and keeps the tint without
 * the blur, since a layer can't blur itself. Without blur it is Aurora's solid tinted surface with a
 * hairline and a soft shadow.
 */
@Composable
fun GlassSurface(
    modifier: Modifier = Modifier,
    shape: Shape = GfgShapes.card,
    shadow: Dp = 12.dp,
    blurBehind: Boolean = true,
    content: @Composable BoxScope.() -> Unit,
) {
    val colors = GfgTheme.colors
    val haze = LocalHazeState.current
    val frosted = if (GfgTheme.effects.blur && blurBehind && haze != null) {
        Modifier.shadow(shadow, shape, ambientColor = colors.auroraA, spotColor = colors.auroraA).clip(shape)
            .hazeEffect(haze, HazeStyle(MaterialTheme.colorScheme.surface, HazeTint(colors.glass), 28.dp, 0.06f))
            .border(1.dp, colors.glassHairline, shape)
    } else if (GfgTheme.effects.blur) {
        Modifier.shadow(shadow, shape, ambientColor = colors.auroraA, spotColor = colors.auroraA).clip(shape)
            .background(colors.glass).border(1.dp, colors.glassHairline, shape)
    } else {
        Modifier.shadow(shadow, shape, ambientColor = colors.auroraA, spotColor = colors.auroraA).clip(shape)
            .background(colors.glassSolid).border(1.dp, colors.hairline, shape)
    }
    CompositionLocalProvider(LocalContentColor provides MaterialTheme.colorScheme.onSurface) {
        Box(modifier.then(frosted), content = content)
    }
}

/**
 * A list card: a solid brand-tinted surface with a 1 dp hairline and 24 dp corners. Lists stay solid, never
 * blurred. A card with [onClick] ripples and shrinks a little under the finger; TalkBack reads
 * [onClickLabel] ("Open <title>") and [onLongClickLabel]; [onLongClick] opens the card's menu, or picks the card.
 */
@Composable
fun TintedCard(
    modifier: Modifier = Modifier,
    onClick: (() -> Unit)? = null,
    onClickLabel: String? = null,
    onLongClick: (() -> Unit)? = null,
    onLongClickLabel: String = "More options",
    shape: Shape = GfgShapes.card,
    color: Color = MaterialTheme.colorScheme.surfaceContainerLow,
    content: @Composable ColumnScope.() -> Unit,
) {
    val border = androidx.compose.foundation.BorderStroke(1.dp, GfgTheme.colors.hairline)
    val text = MaterialTheme.colorScheme.onSurface
    val interaction = remember { MutableInteractionSource() }
    val pressed by interaction.collectIsPressedAsState()
    val scale by animateFloatAsState(if (pressed) 0.97f else 1f, GfgMotion.bouncy(), label = "card press")
    val haptics = LocalHapticFeedback.current
    val touch = if (onClick != null || onLongClick != null) {
        Modifier.graphicsLayer { scaleX = scale; scaleY = scale }.clip(shape).combinedClickable(
            interactionSource = interaction,
            indication = ripple(),
            onClickLabel = onClickLabel,
            onLongClickLabel = if (onLongClick != null) onLongClickLabel else null,
            onLongClick = onLongClick?.let { menu -> { haptics.performHapticFeedback(HapticFeedbackType.LongPress); menu() } },
            onClick = { onClick?.invoke() },
        )
    } else {
        Modifier
    }
    Surface(modifier = modifier.then(touch), shape = shape, color = color, contentColor = text, border = border) { Column(content = content) }
}

/** The first card on a home screen: the brand gradient, white text, and the screen's main action. */
@Composable
fun HeroCard(modifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) {
    val colors = GfgTheme.colors
    Box(
        modifier.shadow(16.dp, GfgShapes.hero, ambientColor = colors.heroStart, spotColor = colors.heroStart)
            .clip(GfgShapes.hero)
            .background(Brush.linearGradient(listOf(colors.heroStart, colors.heroEnd)))
            .drawBehind {
                // A soft highlight in the top corner, so the gradient reads as lit glass rather than flat paint.
                drawCircle(
                    Brush.radialGradient(listOf(Color.White.copy(alpha = 0.16f), Color.Transparent), Offset(size.width * 0.9f, 0f), size.width * 0.6f),
                    radius = size.width * 0.6f,
                    center = Offset(size.width * 0.9f, 0f),
                )
            },
    ) {
        CompositionLocalProvider(LocalContentColor provides colors.onHero) {
            Column(Modifier.padding(16.dp), content = content)
        }
    }
}

/**
 * A cover picture as a background: blurred, under a surface tint that keeps text on it readable. Without
 * blur, a wash of the picture's main colour (androidx Palette) stands in; without a picture, the aurora.
 */
@Composable
fun ArtworkBackdrop(artwork: ImageBitmap?, modifier: Modifier = Modifier, content: @Composable BoxScope.() -> Unit) {
    val colors = GfgTheme.colors
    val surface = MaterialTheme.colorScheme.surface
    val blur = GfgTheme.effects.blur
    val wash = rememberMainColour(if (blur) null else artwork)
    Box(modifier) {
        when {
            artwork != null && blur -> Image(
                artwork,
                contentDescription = null,
                contentScale = ContentScale.Crop,
                modifier = Modifier.matchParentSize().blur(48.dp),
            )
            else -> Box(
                Modifier.matchParentSize().background(
                    Brush.verticalGradient(listOf(wash ?: colors.auroraA, wash ?: colors.auroraB)),
                ),
            )
        }
        // The tint that keeps text readable: never thinner than glass, thicker towards the bottom.
        Box(Modifier.matchParentSize().background(Brush.verticalGradient(listOf(colors.glass, surface.copy(alpha = 0.92f)))))
        content()
    }
}
