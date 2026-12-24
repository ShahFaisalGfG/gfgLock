package com.gfgroyal.kit

import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.core.graphics.drawable.toBitmap

/** One row of an [AboutPage]: what it opens, with an optional [detail] under its [label]. */
@Immutable
data class AboutLink(val icon: ImageVector, val label: String, val detail: String? = null, val onClick: () -> Unit)

private val ABOUT_ICON = 88.dp

/**
 * The app's About page, opened from its settings: its icon, [name], [version], and [author], the app's
 * [update] controls, and [links]. [back] is the back arrow's icon; [backLabel] names it for TalkBack.
 */
@Composable
fun AboutPage(
    title: String,
    name: String,
    version: String,
    author: String,
    links: List<AboutLink>,
    back: ImageVector,
    backLabel: String,
    onBack: () -> Unit,
    contentPadding: PaddingValues,
    update: @Composable () -> Unit = {},
) {
    Column(
        Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(contentPadding).padding(horizontal = SCREEN_EDGE),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            // The arrow itself, not the space around it, lines up with the page's edge.
            IconButton(onBack, Modifier.offset(x = (-12).dp)) { Icon(back, contentDescription = backLabel) }
            Text(title, style = MaterialTheme.typography.titleLarge, modifier = Modifier.offset(x = (-8).dp).semantics { heading() })
        }
        AppIcon(Modifier.padding(top = 8.dp).size(ABOUT_ICON))
        Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(name, style = MaterialTheme.typography.titleLarge, textAlign = TextAlign.Center)
            Text(version, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Text(author, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        update()
        TintedCard(Modifier.fillMaxWidth().padding(top = 6.dp)) {
            links.forEachIndexed { index, link ->
                SettingsRow(link.label, subtitle = link.detail, icon = link.icon, divider = index > 0, onClick = link.onClick)
            }
        }
    }
}

/** The app's launcher icon, in the shape the phone gives icons. */
@Composable
private fun AppIcon(modifier: Modifier) {
    val context = LocalContext.current
    val side = with(LocalDensity.current) { ABOUT_ICON.roundToPx() }
    val icon = remember(side) { context.packageManager.getApplicationIcon(context.applicationInfo).toBitmap(side, side).asImageBitmap() }
    Image(icon, contentDescription = null, modifier = modifier)
}
