// OpenWith.kt - gfgLock's own default apps: the sheet that asks which app opens a type of file, and the
// choices in Settings. Android's defaults are left alone.

package io.github.shahfaisalgfg.gfglock.ui

import androidx.compose.foundation.Image
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.core.graphics.drawable.toBitmap
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.gfgroyal.kit.GfgIcons
import com.gfgroyal.kit.GfgSwitch
import com.gfgroyal.kit.GlassSheet
import com.gfgroyal.kit.SettingsRow
import com.gfgroyal.kit.SettingsSection
import io.github.shahfaisalgfg.gfglock.R
import io.github.shahfaisalgfg.gfglock.Settings
import io.github.shahfaisalgfg.gfglock.browse.FileKind
import io.github.shahfaisalgfg.gfglock.browse.OpenType

/** Asks which app opens a type of file, when [Opener] has that question. */
@Composable
fun OpenWithSheet(say: (String) -> Unit) {
    val request = Opener.asking.collectAsStateWithLifecycle().value ?: return
    val context = LocalContext.current
    val settings = remember { Settings(context) }
    val apps = remember(request) { Opener.apps(context, request.name) }
    // A default that can't open this one file stays the default for the others.
    var always by remember(request) {
        val chosen = settings.openers[request.type]
        mutableStateOf(!request.once && (chosen == null || Opener.apps(context, OpenType.example(request.type)).none { it.key == chosen }))
    }
    val failed = stringResource(R.string.no_app_opens)
    val pick = { app: OpenerApp? ->
        Opener.ask(null)
        if (request.file == null || always) settings.setOpener(request.type, app?.key)
        if (app != null && request.file != null && !Opener.openIn(context, app, request)) say(failed)
    }
    GlassSheet({ Opener.ask(null) }) {
        Text(titleOf(request.type), style = MaterialTheme.typography.titleLarge,
            modifier = Modifier.padding(horizontal = 24.dp, vertical = 8.dp))
        Column(Modifier.weight(1f, fill = false).verticalScroll(rememberScrollState())) {
            apps.forEach { app ->
                AppRow(app.label, onClick = { pick(app) }) {
                    Image(remember(app) { app.icon.toBitmap(ICON_PX, ICON_PX).asImageBitmap() }, contentDescription = null, Modifier.size(40.dp))
                }
            }
            if (request.file == null) {
                AppRow(stringResource(R.string.ask_every_time), onClick = { pick(null) }) {
                    Icon(GfgIcons.OpenOutside, contentDescription = null, Modifier.size(40.dp).padding(8.dp), tint = MaterialTheme.colorScheme.primary)
                }
            }
        }
        if (request.file != null) {
            SettingsRow(stringResource(R.string.always_use_app), Modifier.padding(horizontal = 8.dp), toggled = always, onClick = { always = !always }) {
                GfgSwitch(always, null)
            }
        }
        Spacer(Modifier.size(12.dp))
    }
}

@Composable
private fun AppRow(label: String, onClick: () -> Unit, picture: @Composable () -> Unit) {
    Row(Modifier.fillMaxWidth().clickable(onClick = onClick).heightIn(min = 60.dp).padding(horizontal = 24.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically) {
        picture()
        Spacer(Modifier.width(16.dp))
        Text(label, style = MaterialTheme.typography.bodyLarge)
    }
}

/** Settings' "Open with": the app for videos, music, and pictures, and for each other type one was chosen for. */
@Composable
fun OpenWithSection() {
    val context = LocalContext.current
    val asking by Opener.asking.collectAsStateWithLifecycle()
    // Read again once a choice was made (its sheet has gone).
    val chosen = remember(asking == null) {
        Settings(context).openers.mapNotNull { (type, key) ->
            Opener.apps(context, OpenType.example(type)).firstOrNull { it.key == key }?.let { type to it.label }
        }.toMap()
    }
    SettingsSection(stringResource(R.string.open_with)) {
        (MEDIA + (chosen.keys - MEDIA).sorted()).forEachIndexed { index, type ->
            SettingsRow(labelOf(type), subtitle = chosen[type] ?: stringResource(R.string.ask_every_time), icon = iconOf(FileKind.of(OpenType.example(type))),
                divider = index > 0, onClick = { Opener.ask(OpenRequest(type)) })
        }
    }
}

@Composable
private fun titleOf(type: String): String = when (type) {
    OpenType.VIDEOS -> stringResource(R.string.open_videos_with)
    OpenType.MUSIC -> stringResource(R.string.open_music_with)
    OpenType.PICTURES -> stringResource(R.string.open_pictures_with)
    "." -> stringResource(R.string.open_with)
    else -> stringResource(R.string.open_type_with, type)
}

@Composable
private fun labelOf(type: String): String = when (type) {
    OpenType.VIDEOS -> stringResource(R.string.videos)
    OpenType.MUSIC -> stringResource(R.string.music)
    OpenType.PICTURES -> stringResource(R.string.pictures)
    "." -> stringResource(R.string.other_files)
    else -> stringResource(R.string.files_of_type, type)
}

private const val ICON_PX = 144
private val MEDIA = listOf(OpenType.VIDEOS, OpenType.MUSIC, OpenType.PICTURES)
