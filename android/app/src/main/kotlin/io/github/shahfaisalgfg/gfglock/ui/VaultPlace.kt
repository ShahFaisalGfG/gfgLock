// VaultPlace.kt - where new vaults go, as Settings, the new vault dialog, and the pairing screen show
// it and change it: file access first when it is off, then the system's folder picker.

package io.github.shahfaisalgfg.gfglock.ui

import android.content.Context
import android.content.Intent
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.wrapContentHeight
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.LifecycleResumeEffect
import com.gfgroyal.kit.GfgShapes
import io.github.shahfaisalgfg.gfglock.R
import io.github.shahfaisalgfg.gfglock.Settings
import io.github.shahfaisalgfg.gfglock.browse.Storage
import io.github.shahfaisalgfg.gfglock.vaults.VaultLocation

/**
 * The vault location as a screen shows it: its [label], whether it is [inApp] (no file access yet, so
 * an uninstall would delete vaults), and [change], which asks for file access or another folder.
 */
class VaultPlace(val label: String, val inApp: Boolean, val change: () -> Unit)

/** The vault location, kept current while shown; [say] shows a problem with a picked folder. */
@Composable
fun rememberVaultPlace(say: (String) -> Unit): VaultPlace {
    val context = LocalContext.current
    var folder by remember { mutableStateOf(VaultLocation.current(context)) }
    val unusable = stringResource(R.string.vault_location_unusable)
    // Back from the system's access page or its picker: the location may be another one.
    LifecycleResumeEffect(Unit) {
        folder = VaultLocation.current(context)
        onPauseOrDispose { }
    }
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { tree ->
        if (tree != null) {
            val picked = VaultLocation.fromTree(context, tree)
            if (picked == null) say(unusable) else Settings(context).vaultFolder = picked.path
            folder = VaultLocation.current(context)
        }
    }
    val permissions = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) {
        folder = VaultLocation.current(context)
    }
    return VaultPlace(VaultLocation.label(context, folder), VaultLocation.isInApp(context, folder)) {
        when {
            Storage.hasAccess(context) -> picker.launch(null)
            Build.VERSION.SDK_INT >= 30 -> openAccessSettings(context)
            else -> permissions.launch(Storage.LEGACY_PERMISSIONS)
        }
    }
}

/** A line saying where the vault goes, with the way to change it at its end. */
@Composable
fun VaultPlaceLine(place: VaultPlace, modifier: Modifier = Modifier) {
    Row(modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Text(
            if (place.inApp) stringResource(R.string.vault_in_app) else stringResource(R.string.saved_in, place.label),
            style = MaterialTheme.typography.bodyMedium,
            color = if (place.inApp) Status.attention else quiet(),
            maxLines = 2,
            overflow = TextOverflow.Ellipsis,
            modifier = Modifier.weight(1f),
        )
        Text(
            stringResource(if (place.inApp) R.string.allow_access else R.string.change),
            style = MaterialTheme.typography.labelLarge,
            color = MaterialTheme.colorScheme.primary,
            modifier = Modifier.clip(GfgShapes.pill).clickable(role = Role.Button, onClick = place.change).heightIn(min = 48.dp)
                .wrapContentHeight().padding(start = 12.dp, end = 4.dp),
        )
    }
}

/** The system's All files access page for gfgLock, or the list of every app's where that page is missing. */
fun openAccessSettings(context: Context) {
    if (Build.VERSION.SDK_INT < 30) return
    val opened = runCatching { context.startActivity(Storage.accessSettings(context)) }.isSuccess
    if (!opened) runCatching { context.startActivity(Storage.accessSettingsFallback().addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
}
