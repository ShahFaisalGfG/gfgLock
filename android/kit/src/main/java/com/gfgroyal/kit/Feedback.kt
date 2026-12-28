package com.gfgroyal.kit

import android.os.Build
import android.view.WindowManager
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.repeatable
import androidx.compose.animation.core.tween
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.SheetState
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import androidx.compose.runtime.withFrameNanos
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathMeasure
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.asComposePath
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.nestedscroll.NestedScrollConnection
import androidx.compose.ui.input.nestedscroll.nestedScroll
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.semantics.ProgressBarRangeInfo
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.progressBarRangeInfo
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.Velocity
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.compose.ui.window.DialogWindowProvider
import androidx.graphics.shapes.CornerRounding
import androidx.graphics.shapes.Morph
import androidx.graphics.shapes.RoundedPolygon
import androidx.graphics.shapes.circle
import androidx.graphics.shapes.star
import androidx.graphics.shapes.toPath
import kotlin.math.roundToInt
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.flow.filter
import kotlinx.coroutines.launch

// The loader's shapes, each in the unit square: a circle, an eight-lobed cookie, and a six-petal flower.
private val LOADER_SHAPES: List<RoundedPolygon> by lazy {
    listOf(
        RoundedPolygon.circle(numVertices = 8).normalized(),
        RoundedPolygon.star(8, innerRadius = 0.78f, rounding = CornerRounding(0.18f), innerRounding = CornerRounding(0.18f)).normalized(),
        RoundedPolygon.star(6, innerRadius = 0.55f, rounding = CornerRounding(0.30f), innerRounding = CornerRounding(0.12f)).normalized(),
    )
}
private val LOADER_MORPHS: List<Morph> by lazy {
    LOADER_SHAPES.indices.map { Morph(LOADER_SHAPES[it], LOADER_SHAPES[(it + 1) % LOADER_SHAPES.size]) }
}

/**
 * A busy indicator that morphs between rounded shapes (circle, cookie, flower) as it turns, for "Reading
 * the link" and "Unlocking". With motion off it is Material's plain circular indicator.
 */
@Composable
fun MorphLoader(modifier: Modifier = Modifier, size: Dp = 48.dp, label: String = "Working") {
    val color = MaterialTheme.colorScheme.primary
    if (!GfgTheme.effects.motion) {
        CircularProgressIndicator(modifier.size(size).semantics { contentDescription = label }, color = color)
        return
    }
    val transition = rememberInfiniteTransition(label = "loader")
    val step by transition.animateFloat(
        initialValue = 0f,
        targetValue = LOADER_MORPHS.size.toFloat(),
        animationSpec = infiniteRepeatable(tween(650 * LOADER_MORPHS.size, easing = LinearEasing)),
        label = "morph",
    )
    val turn by transition.animateFloat(0f, 360f, infiniteRepeatable(tween(2600, easing = LinearEasing)), label = "turn")
    val androidPath = remember { android.graphics.Path() }
    Canvas(modifier.size(size).semantics { contentDescription = label }) {
        val index = step.toInt().coerceAtMost(LOADER_MORPHS.lastIndex)
        // Each morph eases in and out, so the shape rests a moment at each stop.
        val t = FastOutSlowInEasing.transform((step - index).coerceIn(0f, 1f))
        LOADER_MORPHS[index].toPath(t, androidPath.apply { rewind() })
        val path = androidPath.asComposePath()
        rotate(turn) {
            scale(this.size.width, this.size.height, pivot = Offset.Zero) { drawPath(path, Brush.linearGradient(listOf(color, color.copy(alpha = 0.7f)), Offset.Zero, Offset(1f, 1f))) }
        }
    }
}

/**
 * Progress as a ring (for a thumbnail's middle): [progress] from 0 to 1, or null while the size isn't
 * known yet (an arc that turns). [onImage] draws it in white over a picture; otherwise in the accent.
 */
@Composable
fun ProgressRing(progress: Float?, modifier: Modifier = Modifier, size: Dp = 52.dp, stroke: Dp = 5.dp, onImage: Boolean = true, label: String? = null) {
    val scheme = MaterialTheme.colorScheme
    val ring = if (onImage) Color.White else scheme.primary
    val track = if (onImage) Color.White.copy(alpha = 0.28f) else scheme.primary.copy(alpha = 0.18f)
    val shown by animateFloatAsState(progress ?: 0f, GfgMotion.gentle(), label = "ring")
    val spin by if (progress == null && GfgTheme.effects.motion) {
        rememberInfiniteTransition(label = "ring").animateFloat(0f, 360f, infiniteRepeatable(tween(1100, easing = LinearEasing)), label = "spin")
    } else {
        remember { mutableFloatStateOf(0f) }
    }
    Box(
        modifier.size(size).semantics {
            if (progress != null) progressBarRangeInfo = ProgressBarRangeInfo(progress.coerceIn(0f, 1f), 0f..1f)
            if (label != null) contentDescription = label
        },
        contentAlignment = Alignment.Center,
    ) {
        Canvas(Modifier.size(size)) {
            val width = stroke.toPx()
            val inset = width / 2
            val arcSize = Size(this.size.width - width, this.size.height - width)
            drawArc(track, 0f, 360f, false, Offset(inset, inset), arcSize, style = Stroke(width))
            if (progress == null) {
                drawArc(ring, spin - 90f, 90f, false, Offset(inset, inset), arcSize, style = Stroke(width, cap = StrokeCap.Round))
            } else {
                drawArc(ring, -90f, 360f * shown.coerceIn(0f, 1f), false, Offset(inset, inset), arcSize, style = Stroke(width, cap = StrokeCap.Round))
            }
        }
        if (progress != null) {
            // A dark disc behind the number keeps it readable over a busy thumbnail.
            if (onImage) Box(Modifier.size(size - stroke * 3).clip(CircleShape).background(Color.Black.copy(alpha = 0.55f)))
            Text("${(progress.coerceIn(0f, 1f) * 100).roundToInt()}%", color = ring, style = MaterialTheme.typography.labelMedium)
        }
    }
}

/** A tick in an accent circle that draws itself in when it first shows; shown whole with motion off. */
@Composable
fun SuccessCheck(modifier: Modifier = Modifier, size: Dp = 28.dp) {
    val scheme = MaterialTheme.colorScheme
    val motion = GfgTheme.effects.motion
    val drawn = remember { Animatable(if (motion) 0f else 1f) }
    LaunchedEffect(Unit) { if (motion) drawn.animateTo(1f, tween(GfgMotion.LONG * 2, easing = FastOutSlowInEasing)) }
    Canvas(modifier.size(size).semantics { contentDescription = "Done" }) {
        val pop = 0.85f + 0.15f * drawn.value
        scale(pop) { drawCircle(scheme.primary) }
        val w = this.size.width
        val h = this.size.height
        val tick = Path().apply {
            moveTo(w * 0.28f, h * 0.52f)
            lineTo(w * 0.44f, h * 0.67f)
            lineTo(w * 0.73f, h * 0.36f)
        }
        val measure = PathMeasure().apply { setPath(tick, false) }
        val part = Path()
        measure.getSegment(0f, measure.length * drawn.value, part, true)
        drawPath(part, scheme.onPrimary, style = Stroke(this.size.width * 0.1f, cap = StrokeCap.Round, join = StrokeJoin.Round))
    }
}

/** The small pictures [EmptyState] draws, one per kind of empty screen. */
enum class Illustration { Downloads, Library, Search, Vault, Files, Browser }

/** An empty screen: a brand-tinted picture, a headline, one line, and an optional button. */
@Composable
fun EmptyState(
    illustration: Illustration,
    title: String,
    body: String,
    modifier: Modifier = Modifier,
    actionLabel: String? = null,
    onAction: (() -> Unit)? = null,
) {
    Column(modifier.fillMaxWidth().padding(vertical = 16.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        IllustrationArt(illustration, Modifier.size(112.dp))
        Spacer(Modifier.height(10.dp))
        Text(title, style = MaterialTheme.typography.titleLarge, textAlign = TextAlign.Center)
        Spacer(Modifier.height(6.dp))
        Text(body, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant,
            textAlign = TextAlign.Center, modifier = Modifier.padding(horizontal = 24.dp))
        if (actionLabel != null && onAction != null) {
            Spacer(Modifier.height(16.dp))
            PillButton(actionLabel, onAction, kind = PillKind.Tonal)
        }
    }
}

/** How often an illustration floats up or down before it rests; odd, so it rests where the last one ends. */
private const val BOBS = 5

@Composable
private fun IllustrationArt(kind: Illustration, modifier: Modifier) {
    val scheme = MaterialTheme.colorScheme
    val colors = GfgTheme.colors
    // A few times, then it rests: moving for as long as the page is open would redraw the screen all that time.
    val bobbing = remember { Animatable(0f) }
    val bob by bobbing.asState()
    val motion = GfgTheme.effects.motion
    LaunchedEffect(motion) {
        if (motion) bobbing.animateTo(1f, repeatable(BOBS, tween(3200), RepeatMode.Reverse)) else bobbing.snapTo(0f)
    }
    Canvas(modifier) {
        val w = size.width
        drawCircle(Brush.radialGradient(listOf(colors.auroraA.copy(alpha = 0.35f), colors.auroraB.copy(alpha = 0.05f))), radius = w * 0.48f)
        val lift = -w * 0.03f * bob
        val card = scheme.surfaceContainerLowest
        val ink = scheme.primary
        when (kind) {
            Illustration.Downloads -> {
                drawRoundRect(card, Offset(w * 0.22f, w * 0.52f), Size(w * 0.56f, w * 0.24f), CornerRadius(w * 0.06f))
                drawRoundRect(ink.copy(alpha = 0.25f), Offset(w * 0.30f, w * 0.62f), Size(w * 0.40f, w * 0.05f), CornerRadius(w * 0.03f))
                arrow(ink, Offset(w * 0.5f, w * 0.18f + lift), w * 0.30f, w)
            }
            Illustration.Library -> {
                drawRoundRect(card.copy(alpha = 0.7f), Offset(w * 0.30f, w * 0.20f), Size(w * 0.44f, w * 0.50f), CornerRadius(w * 0.07f))
                drawRoundRect(card, Offset(w * 0.24f, w * 0.28f + lift), Size(w * 0.44f, w * 0.50f), CornerRadius(w * 0.07f))
                drawCircle(ink, w * 0.07f, Offset(w * 0.40f, w * 0.60f + lift))
                drawLine(ink, Offset(w * 0.47f, w * 0.40f + lift), Offset(w * 0.47f, w * 0.60f + lift), w * 0.035f, StrokeCap.Round)
                drawLine(ink, Offset(w * 0.47f, w * 0.40f + lift), Offset(w * 0.56f, w * 0.43f + lift), w * 0.035f, StrokeCap.Round)
            }
            Illustration.Search -> {
                drawCircle(card, w * 0.20f, Offset(w * 0.44f, w * 0.42f + lift))
                drawCircle(ink, w * 0.20f, Offset(w * 0.44f, w * 0.42f + lift), style = Stroke(w * 0.05f))
                drawLine(ink, Offset(w * 0.58f, w * 0.57f + lift), Offset(w * 0.74f, w * 0.73f + lift), w * 0.07f, StrokeCap.Round)
            }
            Illustration.Browser -> {
                drawRoundRect(card, Offset(w * 0.20f, w * 0.26f + lift), Size(w * 0.60f, w * 0.48f), CornerRadius(w * 0.07f))
                repeat(3) { dot -> drawCircle(ink.copy(alpha = 0.35f), w * 0.018f, Offset(w * (0.28f + dot * 0.06f), w * 0.33f + lift)) }
                drawLine(ink.copy(alpha = 0.18f), Offset(w * 0.20f, w * 0.39f + lift), Offset(w * 0.80f, w * 0.39f + lift), w * 0.012f)
                drawPath(Path().apply {
                    moveTo(w * 0.45f, w * 0.47f + lift)
                    lineTo(w * 0.45f, w * 0.65f + lift)
                    lineTo(w * 0.60f, w * 0.56f + lift)
                    close()
                }, ink)
            }
            Illustration.Vault, Illustration.Files -> {
                drawRoundRect(card, Offset(w * 0.28f, w * 0.40f + lift), Size(w * 0.44f, w * 0.36f), CornerRadius(w * 0.07f))
                if (kind == Illustration.Vault) {
                    drawArc(ink, 180f, 180f, false, Offset(w * 0.36f, w * 0.22f + lift), Size(w * 0.28f, w * 0.32f), style = Stroke(w * 0.05f))
                    drawCircle(ink, w * 0.045f, Offset(w * 0.5f, w * 0.56f + lift))
                } else {
                    repeat(3) { row ->
                        drawRoundRect(ink.copy(alpha = 0.3f), Offset(w * 0.34f, w * (0.48f + row * 0.08f) + lift), Size(w * 0.32f, w * 0.035f), CornerRadius(w * 0.02f))
                    }
                }
            }
        }
    }
}

private fun DrawScope.arrow(color: Color, top: Offset, length: Float, w: Float) {
    val stroke = w * 0.06f
    drawLine(color, top, Offset(top.x, top.y + length), stroke, StrokeCap.Round)
    drawLine(color, Offset(top.x - w * 0.11f, top.y + length - w * 0.11f), Offset(top.x, top.y + length), stroke, StrokeCap.Round)
    drawLine(color, Offset(top.x + w * 0.11f, top.y + length - w * 0.11f), Offset(top.x, top.y + length), stroke, StrokeCap.Round)
}

/**
 * Blurs what is behind this dialog or sheet window (Android 12 and later, when the phone allows
 * cross-window blur); returns whether it did, so the surface can be glass or stay solid.
 */
@Composable
fun rememberWindowBlur(radius: Dp = 40.dp): Boolean {
    val view = LocalView.current
    val window = (view.parent as? DialogWindowProvider)?.window
    val px = with(LocalDensity.current) { radius.roundToPx() }
    if (!GfgTheme.effects.blur || window == null || Build.VERSION.SDK_INT < BLUR_MIN_SDK) return false
    val wanted = window.windowManager.isCrossWindowBlurEnabled
    LaunchedEffect(window, wanted, px) {
        if (wanted) {
            window.addFlags(WindowManager.LayoutParams.FLAG_BLUR_BEHIND)
            window.attributes = window.attributes.apply { blurBehindRadius = px }
        }
    }
    return wanted
}

/** Keeps the speed left over when a list reaches its end from being handed to the sheet around it. */
private object KeepUpwardFling : NestedScrollConnection {
    override suspend fun onPostFling(consumed: Velocity, available: Velocity): Velocity =
        if (available.y < 0f) available else Velocity.Zero
}

/**
 * Brings the sheet up to the height its content has now. Content that grows while the sheet is still coming up
 * would leave it stopped at its first height, with the buttons at its foot out of sight. A second show() during
 * the first can send the sheet back down, so each waits until the sheet stands still.
 */
@OptIn(ExperimentalMaterial3Api::class)
private suspend fun SheetState.bringUp() = coroutineScope {
    do {
        var place = Float.NaN
        var still = 0
        while (still < STILL_FRAMES) {
            withFrameNanos { }
            val now = runCatching { requireOffset() }.getOrDefault(Float.NaN)
            still = if (now == place) still + 1 else 0
            place = now
        }
        // In a job of its own: a finger holding the sheet cancels it, and letting go settles the sheet.
        launch { show() }.join()
    } while (!isVisible)
}

private const val STILL_FRAMES = 5

/**
 * A bottom sheet on glass: the [artwork] (blurred, or its colour) or the aurora behind the content,
 * a drag handle, and 28 dp top corners. What is behind the sheet blurs where the phone allows it, unless
 * the sheet opens over another app ([overApp]), which stays in view.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun GlassSheet(onDismiss: () -> Unit, artwork: ImageBitmap? = null, overApp: Boolean = false, content: @Composable ColumnScope.() -> Unit) {
    val sheet = rememberModalBottomSheetState(skipPartiallyExpanded = true)
    var height by remember { mutableIntStateOf(0) }
    LaunchedEffect(sheet) { snapshotFlow { height }.filter { it > 0 }.collectLatest { sheet.bringUp() } }
    ModalBottomSheet(
        onDismissRequest = onDismiss,
        // A fast flick springs the sheet past its resting place, which would lift it off the screen's foot.
        modifier = Modifier.graphicsLayer { translationY = -runCatching { sheet.requireOffset() }.getOrDefault(0f).coerceAtMost(0f) }
            .windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Top)),
        sheetState = sheet,
        // The sheet's own top inset follows its position, so a sheet near the screen's height would keep
        // resizing and moving itself: the top is kept clear above, and the bottom inside the glass.
        contentWindowInsets = { WindowInsets(0) },
        shape = GfgShapes.sheet,
        containerColor = Color.Transparent,
        dragHandle = null,
        scrimColor = Color.Black.copy(alpha = if (overApp) 0.25f else if (GfgTheme.colors.dark) 0.55f else 0.38f),
    ) {
        if (!overApp) rememberWindowBlur()
        ArtworkBackdrop(artwork, Modifier.fillMaxWidth().clip(GfgShapes.sheet)) {
            Column(
                Modifier.fillMaxWidth().nestedScroll(KeepUpwardFling)
                    .windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Bottom)).onSizeChanged { height = it.height },
            ) {
                Box(Modifier.fillMaxWidth().padding(top = 10.dp, bottom = 6.dp), contentAlignment = Alignment.Center) {
                    Box(Modifier.width(40.dp).height(4.dp).clip(CircleShape).background(MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.5f)))
                }
                content()
            }
        }
    }
}

/** A dialog on glass (solid where blur is off): [title], [text], and the buttons in a row at the end. */
@Composable
fun GlassDialog(
    onDismiss: () -> Unit,
    title: String,
    text: @Composable (() -> Unit)? = null,
    buttons: @Composable () -> Unit,
) {
    // Android's own dialog width leaves a third of a phone's screen unused.
    Dialog(onDismissRequest = onDismiss, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        val blurred = rememberWindowBlur()
        val colors = GfgTheme.colors
        Column(
            Modifier.padding(horizontal = 20.dp).widthIn(max = 480.dp).fillMaxWidth().clip(GfgShapes.hero)
                .background(if (blurred) colors.glass else colors.glassSolid)
                .padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Text(title, style = MaterialTheme.typography.titleLarge)
            text?.invoke()
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp, Alignment.End)) { buttons() }
        }
    }
}

/** Short messages in the app's own colours, light or dark: a raised 16 dp card with a hairline in the accent. */
@Composable
fun GfgSnackbarHost(state: SnackbarHostState, modifier: Modifier = Modifier) {
    val scheme = MaterialTheme.colorScheme
    SnackbarHost(state, modifier.padding(horizontal = 20.dp)) { data ->
        Surface(
            Modifier.fillMaxWidth(),
            shape = GfgShapes.field,
            color = scheme.surfaceContainerHighest,
            contentColor = scheme.onSurface,
            border = BorderStroke(1.dp, scheme.primary.copy(alpha = 0.35f)),
            shadowElevation = 6.dp,
        ) {
            Text(data.visuals.message, style = MaterialTheme.typography.bodyMedium, modifier = Modifier.padding(horizontal = 16.dp, vertical = 14.dp))
        }
    }
}
