// KeepRunning.kt - asking for unrestricted battery use. Another app plays a vault's video by reading it
// through gfgLock, and many phones stop an app they save battery on soon after it leaves the screen,
// even with a vault open and its notification showing: the video then stops.

package io.github.shahfaisalgfg.gfglock.ui

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.lifecycle.compose.LifecycleResumeEffect
import com.gfgroyal.kit.GfgSwitch
import com.gfgroyal.kit.GlassDialog
import com.gfgroyal.kit.PillButton
import com.gfgroyal.kit.PillKind
import com.gfgroyal.kit.SettingsRow
import com.gfgroyal.kit.openBatterySettings
import com.gfgroyal.kit.runsFreely
import io.github.shahfaisalgfg.gfglock.R

/** Asks each time a vault is unlocked ([open] holds the unlocked ones' ids) until it is allowed; not while [busy] with another question. */
@Composable
fun KeepRunningQuestion(open: List<String>, busy: Boolean) {
    val context = LocalContext.current
    var seen by rememberSaveable { mutableStateOf(emptyList<String>()) }
    var asking by rememberSaveable { mutableStateOf(false) }
    LaunchedEffect(open) {
        if (open.any { it !in seen }) asking = !runsFreely(context)
        if (open.isEmpty()) asking = false
        seen = open
    }
    if (!asking || busy) return
    GlassDialog(
        onDismiss = { asking = false },
        title = stringResource(R.string.keep_running_title),
        text = { Text(stringResource(R.string.keep_running_text), style = MaterialTheme.typography.bodyMedium) },
        buttons = {
            PillButton(stringResource(R.string.not_now), { asking = false }, kind = PillKind.Ghost)
            PillButton(stringResource(R.string.allow), { asking = false; openBatterySettings(context, allowed = false) })
        },
    )
}

/** Settings' switch for it. */
@Composable
fun KeepRunningRow() {
    val context = LocalContext.current
    var allowed by remember { mutableStateOf(runsFreely(context)) }
    LifecycleResumeEffect(Unit) {
        allowed = runsFreely(context)
        onPauseOrDispose { }
    }
    SettingsRow(stringResource(R.string.run_in_background), icon = icon(R.drawable.ic_phone), divider = true, toggled = allowed,
        subtitle = if (allowed) null else stringResource(R.string.vault_videos_may_stop),
        onClick = { openBatterySettings(context, allowed) }) {
        GfgSwitch(allowed, null)
    }
}
