// AboutScreen.kt - Settings > About: the app's version and author, and its update check, and its pages on GitHub.

package io.github.shahfaisalgfg.gfglock.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.gfgroyal.kit.AboutLink
import com.gfgroyal.kit.AboutPage
import com.gfgroyal.kit.GfgIcons
import com.gfgroyal.kit.PillButton
import com.gfgroyal.kit.PillKind
import io.github.shahfaisalgfg.gfglock.BuildConfig
import io.github.shahfaisalgfg.gfglock.R
import io.github.shahfaisalgfg.gfglock.updates.AppUpdates
import io.github.shahfaisalgfg.gfglock.updates.UpdateState

/** [say] shows a message when no app can open a link. */
@Composable
fun AboutScreen(update: UpdateState, onCheck: () -> Unit, say: (String) -> Unit, contentPadding: PaddingValues, onBack: () -> Unit) {
    val context = LocalContext.current
    val noBrowser = stringResource(R.string.no_browser)
    fun browse(url: String) {
        if (!Opener.browse(context, url)) say(noBrowser)
    }
    AboutPage(
        title = stringResource(R.string.about),
        name = stringResource(R.string.app_name),
        version = stringResource(R.string.version, BuildConfig.VERSION_NAME),
        author = stringResource(R.string.author),
        links = listOf(
            AboutLink(GfgIcons.Shield, stringResource(R.string.privacy_policy)) { browse("${AppUpdates.REPO_URL}/blob/main/PRIVACY.md") },
            // The Android app's own list: it includes software the desktop app doesn't.
            AboutLink(GfgIcons.Document, stringResource(R.string.licences), stringResource(R.string.licence)) {
                browse("${AppUpdates.REPO_URL}/blob/main/android/THIRD_PARTY_NOTICES.md")
            },
            AboutLink(GfgIcons.Bug, stringResource(R.string.report_problem)) { browse("${AppUpdates.REPO_URL}/issues/new") },
            AboutLink(GfgIcons.Code, stringResource(R.string.source_code)) { browse(AppUpdates.REPO_URL) },
        ),
        back = icon(R.drawable.ic_arrow_back),
        backLabel = stringResource(R.string.back),
        onBack = onBack,
        contentPadding = contentPadding,
    ) {
        val fromPlay = remember { AppUpdates.fromPlay(context) }
        UpdateControls(update, if (fromPlay) ({ browse(AppUpdates.PLAY_PAGE) }) else onCheck, onView = { browse(AppUpdates.releasePage(it)) })
    }
}

/** The update check's button, or the way to the new version, and how the last check ended. */
@Composable
private fun UpdateControls(update: UpdateState, onCheck: () -> Unit, onView: (String) -> Unit) {
    Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(6.dp)) {
        if (update is UpdateState.Available) {
            PillButton(stringResource(R.string.view_version, update.version), { onView(update.version) })
        } else {
            val checking = update == UpdateState.Checking
            PillButton(stringResource(if (checking) R.string.checking_updates else R.string.check_updates), onCheck, kind = PillKind.Tonal, enabled = !checking)
        }
        val note = when (update) {
            UpdateState.UpToDate -> R.string.up_to_date
            UpdateState.Failed -> R.string.update_check_failed
            else -> null
        }
        note?.let {
            Text(stringResource(it), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, textAlign = TextAlign.Center)
        }
    }
}
