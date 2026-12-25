package com.gfgroyal.kit

import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.animateDpAsState
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextRange
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.TextFieldValue
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp

/** A [PillButton]'s weight: the main action, a softer second one, a quiet one, the hero card's, or one that deletes. */
enum class PillKind { Primary, Tonal, Ghost, OnHero, Danger }

/**
 * A fully round button that shrinks a little under the finger (springing back) and ticks the phone's
 * haptics on a tap.
 */
@Composable
fun PillButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    kind: PillKind = PillKind.Primary,
    icon: ImageVector? = null,
    enabled: Boolean = true,
) {
    val scheme = MaterialTheme.colorScheme
    val colors = GfgTheme.colors
    val (container, content) = when (kind) {
        PillKind.Primary -> scheme.primary to scheme.onPrimary
        PillKind.Tonal -> scheme.secondaryContainer to scheme.onSecondaryContainer
        PillKind.Ghost -> Color.Transparent to scheme.primary
        PillKind.OnHero -> Color.White to colors.heroStart
        PillKind.Danger -> scheme.error to scheme.onError
    }
    val interaction = remember { MutableInteractionSource() }
    val pressed by interaction.collectIsPressedAsState()
    val scale by animateFloatAsState(if (pressed) 0.95f else 1f, GfgMotion.bouncy(), label = "press")
    val haptics = LocalHapticFeedback.current
    Surface(
        onClick = { haptics.performHapticFeedback(HapticFeedbackType.ContextClick); onClick() },
        modifier = modifier.heightIn(min = 48.dp).graphicsLayer { scaleX = scale; scaleY = scale },
        enabled = enabled,
        shape = GfgShapes.pill,
        color = if (enabled) container else scheme.onSurface.copy(alpha = 0.10f),
        contentColor = if (enabled) content else scheme.onSurface.copy(alpha = 0.40f),
        border = if (kind == PillKind.Ghost) BorderStroke(1.dp, scheme.outlineVariant) else null,
        interactionSource = interaction,
    ) {
        Row(
            Modifier.padding(horizontal = 16.dp, vertical = 10.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.Center,
        ) {
            if (icon != null) {
                Icon(icon, contentDescription = null, modifier = Modifier.size(20.dp))
                Spacer(Modifier.width(8.dp))
            }
            Text(text, style = MaterialTheme.typography.labelLarge, maxLines = 1)
        }
    }
}

/**
 * One pill holding every option, with a thumb that slides (springing) to the chosen one. Read by
 * TalkBack as a group of radio buttons.
 */
@Composable
fun <T> SegmentedPill(
    options: List<Pair<T, String>>,
    selected: T,
    onSelect: (T) -> Unit,
    modifier: Modifier = Modifier,
    onGlass: Boolean = false,
    icon: (@Composable (T) -> Unit)? = null,
) {
    val scheme = MaterialTheme.colorScheme
    val haptics = LocalHapticFeedback.current
    val index = options.indexOfFirst { it.first == selected }.coerceAtLeast(0)
    BoxWithConstraints(
        modifier.height(44.dp).clip(GfgShapes.pill)
            .background(if (onGlass) scheme.surface.copy(alpha = 0.55f) else scheme.surfaceContainerHigh)
            .border(1.dp, GfgTheme.colors.hairline, GfgShapes.pill)
            .padding(4.dp),
    ) {
        val segment = maxWidth / options.size
        val thumb by animateDpAsState(segment * index, GfgMotion.bouncy(), label = "thumb")
        Box(Modifier.offset { IntOffset(thumb.roundToPx(), 0) }.width(segment).fillMaxHeight().clip(GfgShapes.pill).background(scheme.primary))
        Row(Modifier.fillMaxWidth().fillMaxHeight().selectableGroup()) {
            options.forEachIndexed { i, (value, label) ->
                val chosen = i == index
                val color by animateColorAsState(if (chosen) scheme.onPrimary else scheme.onSurfaceVariant, GfgMotion.fade(), label = "label")
                Box(
                    Modifier.weight(1f).fillMaxHeight().clip(GfgShapes.pill)
                        .selectable(selected = chosen, role = Role.RadioButton) {
                            if (!chosen) haptics.performHapticFeedback(HapticFeedbackType.SegmentTick)
                            onSelect(value)
                        }.then(if (icon != null) Modifier.semantics { contentDescription = label } else Modifier),
                    contentAlignment = Alignment.Center,
                ) {
                    if (icon != null) CompositionLocalProvider(LocalContentColor provides color) { icon(value) }
                    else Text(label, color = color, style = MaterialTheme.typography.labelLarge, maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
            }
        }
    }
}

/** Material's switch in the kit's colours. */
@Composable
fun GfgSwitch(checked: Boolean, onCheckedChange: ((Boolean) -> Unit)?, modifier: Modifier = Modifier, enabled: Boolean = true) {
    val scheme = MaterialTheme.colorScheme
    Switch(
        checked = checked,
        onCheckedChange = onCheckedChange,
        modifier = modifier,
        enabled = enabled,
        colors = SwitchDefaults.colors(
            checkedThumbColor = scheme.onPrimary,
            checkedTrackColor = scheme.primary,
            uncheckedThumbColor = scheme.outline,
            uncheckedTrackColor = scheme.surfaceContainerHighest,
            uncheckedBorderColor = scheme.outlineVariant,
        ),
    )
}

/**
 * A round search field on glass (inside the page, so tinted rather than blurred): [leading] icon, the text,
 * and a [submitIcon] button that runs [onSubmit]. The keyboard's Go key runs [onEnter]: the same, unless the
 * button does something else, such as clearing the text. [whenEmpty] takes the button's place without text.
 * [quiet] draws the button as a plain icon. With [selectOnFocus], as in a browser's address bar, a tap on the
 * text selects all of it and the text starts at its beginning again when the field is left. A bar that
 * stays on the screen can be less than the usual [height]. [display] can draw the text in another way.
 */
@Composable
fun SearchPill(
    value: String,
    onValueChange: (String) -> Unit,
    placeholder: String,
    leading: ImageVector,
    submitIcon: ImageVector,
    submitLabel: String,
    onSubmit: () -> Unit,
    modifier: Modifier = Modifier,
    whenEmpty: (@Composable () -> Unit)? = null,
    quiet: Boolean = false,
    selectOnFocus: Boolean = false,
    onFocusChange: (Boolean) -> Unit = {},
    onEnter: () -> Unit = onSubmit,
    height: Dp = 54.dp,
    display: VisualTransformation = VisualTransformation.None,
) {
    val scheme = MaterialTheme.colorScheme
    var edited by remember { mutableStateOf(TextFieldValue(value, TextRange(if (selectOnFocus) 0 else value.length))) }
    val field = if (edited.text == value) edited else TextFieldValue(value, TextRange(if (selectOnFocus) 0 else value.length))
    // The tap that gives the field the focus also places the cursor, which would undo the selection.
    var tapped by remember { mutableStateOf(false) }
    GlassSurface(modifier.height(height), shape = GfgShapes.pill, shadow = 6.dp, blurBehind = false) {
        Row(Modifier.fillMaxWidth().fillMaxHeight().padding(start = 18.dp, end = 4.dp), verticalAlignment = Alignment.CenterVertically) {
            Icon(leading, contentDescription = null, tint = scheme.onSurfaceVariant)
            Spacer(Modifier.width(12.dp))
            Box(Modifier.weight(1f), contentAlignment = Alignment.CenterStart) {
                if (value.isEmpty()) {
                    Text(placeholder, color = scheme.onSurfaceVariant, style = MaterialTheme.typography.bodyLarge, maxLines = 1,
                        overflow = TextOverflow.Ellipsis)
                }
                BasicTextField(
                    value = field,
                    onValueChange = { next ->
                        edited = if (tapped && next.text == value) field.copy(selection = TextRange(0, value.length)) else next
                        tapped = false
                        if (next.text != value) onValueChange(next.text)
                    },
                    singleLine = true,
                    visualTransformation = display,
                    textStyle = MaterialTheme.typography.bodyLarge.copy(color = scheme.onSurface),
                    cursorBrush = SolidColor(scheme.primary),
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri, imeAction = ImeAction.Go),
                    keyboardActions = KeyboardActions(onGo = { if (value.isNotBlank()) onEnter() }),
                    modifier = Modifier.fillMaxWidth().onFocusChanged { focus ->
                        if (selectOnFocus) {
                            tapped = focus.isFocused
                            edited = TextFieldValue(value, TextRange(0, if (focus.isFocused) value.length else 0))
                        }
                        onFocusChange(focus.isFocused)
                    },
                )
            }
            val ready = value.isNotBlank()
            if (!ready && whenEmpty != null) whenEmpty() else IconButton(onClick = onSubmit, enabled = ready) {
                Box(
                    Modifier.size(40.dp).clip(GfgShapes.pill).background(if (ready && !quiet) scheme.primary else Color.Transparent),
                    contentAlignment = Alignment.Center,
                ) {
                    Icon(submitIcon, contentDescription = submitLabel, tint = when {
                        !ready -> scheme.onSurfaceVariant.copy(alpha = 0.6f)
                        quiet -> scheme.onSurfaceVariant
                        else -> scheme.onPrimary
                    })
                }
            }
        }
    }
}

/** A row of choice chips: the chosen one filled with an accent edge, the rest outlined. Scrolls sideways when they don't fit. */
@Composable
fun <T> ChipRow(options: List<Pair<T, String>>, selected: T, onSelect: (T) -> Unit, modifier: Modifier = Modifier) {
    val scheme = MaterialTheme.colorScheme
    val haptics = LocalHapticFeedback.current
    Row(modifier.horizontalScroll(rememberScrollState()).selectableGroup(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        options.forEach { (value, label) ->
            val chosen = value == selected
            val fill by animateColorAsState(if (chosen) scheme.primaryContainer else Color.Transparent, GfgMotion.fade(), label = "chip")
            Box(
                Modifier.height(36.dp).clip(GfgShapes.pill).background(fill)
                    .border(1.dp, if (chosen) scheme.primary else scheme.outlineVariant, GfgShapes.pill)
                    .selectable(selected = chosen, role = Role.RadioButton) {
                        if (!chosen) haptics.performHapticFeedback(HapticFeedbackType.SegmentTick)
                        onSelect(value)
                    }
                    .padding(horizontal = 16.dp),
                contentAlignment = Alignment.Center,
            ) {
                Text(label, style = MaterialTheme.typography.labelLarge, color = if (chosen) scheme.onPrimaryContainer else scheme.onSurfaceVariant)
            }
        }
    }
}

/** A text field in the kit's 16 dp shape, with the accent on focus. */
@Composable
fun GfgTextField(
    value: String,
    onValueChange: (String) -> Unit,
    label: String,
    modifier: Modifier = Modifier,
    isError: Boolean = false,
    keyboardOptions: KeyboardOptions = KeyboardOptions.Default,
    keyboardActions: KeyboardActions = KeyboardActions.Default,
    visualTransformation: VisualTransformation = VisualTransformation.None,
    trailingIcon: @Composable (() -> Unit)? = null,
) {
    val scheme = MaterialTheme.colorScheme
    OutlinedTextField(
        value = value,
        onValueChange = onValueChange,
        label = { Text(label) },
        singleLine = true,
        isError = isError,
        shape = GfgShapes.field,
        keyboardOptions = keyboardOptions,
        keyboardActions = keyboardActions,
        visualTransformation = visualTransformation,
        trailingIcon = trailingIcon,
        colors = OutlinedTextFieldDefaults.colors(
            focusedBorderColor = scheme.primary,
            unfocusedBorderColor = scheme.outlineVariant,
            focusedContainerColor = scheme.surface.copy(alpha = 0.6f),
            unfocusedContainerColor = scheme.surface.copy(alpha = 0.4f),
        ),
        modifier = modifier.fillMaxWidth(),
    )
}

/**
 * A large choice with the kit's asymmetric corners (28/28/28/8). Pressing it springs the corners the
 * other way round and back; the chosen tile is filled with the accent's container colour. A tile that
 * is an action rather than a choice (gfgLock's Encrypt and Decrypt) passes [role] Role.Button, so
 * TalkBack reads it as a button instead of a radio button.
 */
@Composable
fun ShapeTile(
    selected: Boolean,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    contentPadding: PaddingValues = PaddingValues(horizontal = 16.dp, vertical = 12.dp),
    role: Role = Role.RadioButton,
    content: @Composable ColumnScope.() -> Unit,
) {
    val scheme = MaterialTheme.colorScheme
    val haptics = LocalHapticFeedback.current
    val interaction = remember { MutableInteractionSource() }
    val pressed by interaction.collectIsPressedAsState()
    val small by animateDpAsState(if (pressed) 28.dp else 8.dp, GfgMotion.bouncy(), label = "corner small")
    val large by animateDpAsState(if (pressed) 12.dp else 28.dp, GfgMotion.bouncy(), label = "corner large")
    val shape = RoundedCornerShape(topStart = large, topEnd = 28.dp, bottomEnd = large, bottomStart = small)
    val fill by animateColorAsState(if (selected) scheme.primaryContainer else scheme.surfaceContainerLow, GfgMotion.fade(), label = "tile")
    val tap = {
        haptics.performHapticFeedback(HapticFeedbackType.SegmentTick)
        onClick()
    }
    Surface(
        modifier = modifier.then(
            if (role == Role.RadioButton) {
                Modifier.selectable(selected, interactionSource = interaction, indication = null, role = role, onClick = tap)
            } else {
                Modifier.clickable(interactionSource = interaction, indication = null, role = role, onClick = tap)
            },
        ),
        shape = shape,
        color = fill,
        contentColor = if (selected) scheme.onPrimaryContainer else scheme.onSurface,
        border = BorderStroke(if (selected) 2.dp else 1.dp, if (selected) scheme.primary else GfgTheme.colors.hairline),
    ) {
        Column(Modifier.padding(contentPadding), content = content)
    }
}

/** Content colour for text that sits on a [ShapeTile] but is secondary. */
@Composable
fun tileSecondary(): Color = LocalContentColor.current.copy(alpha = 0.72f)
