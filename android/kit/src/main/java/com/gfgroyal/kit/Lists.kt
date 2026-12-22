package com.gfgroyal.kit

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.tween
import androidx.compose.foundation.clickable
import androidx.compose.foundation.selection.toggleable
import androidx.compose.ui.semantics.Role
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.delay

/** The most items that wait their turn in a [staggeredEntrance]; later ones come in with the last. */
private const val STAGGER_LIMIT = 8
private const val STAGGER_STEP_MS = 45L

/**
 * A list item that rises and fades in shortly after the one before it ([index] in the list). With
 * motion off it simply appears.
 */
@Composable
fun Modifier.staggeredEntrance(index: Int): Modifier {
    val motion = GfgTheme.effects.motion
    val shown = remember { Animatable(if (motion) 0f else 1f) }
    val rise = with(LocalDensity.current) { 24.dp.toPx() }
    LaunchedEffect(Unit) {
        if (!motion) return@LaunchedEffect
        delay(index.coerceAtMost(STAGGER_LIMIT) * STAGGER_STEP_MS)
        shown.animateTo(1f, tween(GfgMotion.LONG, easing = FastOutSlowInEasing))
    }
    return graphicsLayer {
        alpha = shown.value
        translationY = (1f - shown.value) * rise
    }
}

/** A group of settings: a small heading over one rounded card (like Android 15's settings). */
@Composable
fun SettingsSection(title: String, modifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) {
    Column(modifier.fillMaxWidth().padding(vertical = 6.dp)) {
        Text(title, style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary,
            modifier = Modifier.padding(start = 16.dp, bottom = 6.dp))
        TintedCard(Modifier.fillMaxWidth(), content = content)
    }
}

/**
 * One row in a [SettingsSection]: an optional [icon], the [title] and [subtitle], and a [trailing] control.
 * A row that turns something on or off passes [toggled], so TalkBack reads it as a switch and its state.
 */
@Composable
fun SettingsRow(
    title: String,
    modifier: Modifier = Modifier,
    subtitle: String? = null,
    icon: ImageVector? = null,
    divider: Boolean = false,
    toggled: Boolean? = null,
    onClick: (() -> Unit)? = null,
    trailing: @Composable (() -> Unit)? = null,
) {
    if (divider) HorizontalDivider(Modifier.padding(start = if (icon != null) 56.dp else 16.dp), color = GfgTheme.colors.hairline)
    val touch = when {
        onClick == null -> Modifier
        toggled != null -> Modifier.toggleable(value = toggled, role = Role.Switch) { onClick() }
        else -> Modifier.clickable(onClick = onClick)
    }
    Row(
        modifier.fillMaxWidth().then(touch).heightIn(min = 52.dp)
            .padding(horizontal = 16.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(16.dp),
    ) {
        if (icon != null) {
            Box(Modifier.size(24.dp), contentAlignment = Alignment.Center) {
                Icon(icon, contentDescription = null, tint = MaterialTheme.colorScheme.primary)
            }
        }
        Column(Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.bodyLarge)
            if (subtitle != null) {
                Text(subtitle, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
        trailing?.invoke()
    }
}
