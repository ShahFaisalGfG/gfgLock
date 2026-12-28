// SettingsScreen.kt - the Settings tab: the security checkup, how files are encrypted, where results
// go, and privacy, as grouped cards, and the About page.

package io.github.shahfaisalgfg.gfglock.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.ScrollState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import com.gfgroyal.kit.GfgIcons
import com.gfgroyal.kit.GfgSwitch
import com.gfgroyal.kit.GfgTheme
import com.gfgroyal.kit.SegmentedPill
import com.gfgroyal.kit.SettingsRow
import com.gfgroyal.kit.SettingsSection
import com.gfgroyal.kit.TintedCard
import io.github.shahfaisalgfg.gfglock.BuildConfig
import io.github.shahfaisalgfg.gfglock.KeySetting
import io.github.shahfaisalgfg.gfglock.R
import io.github.shahfaisalgfg.gfglock.browse.Check
import io.github.shahfaisalgfg.gfglock.browse.CheckItem
import io.github.shahfaisalgfg.gfglock.format.Algorithm
import io.github.shahfaisalgfg.gfglock.updates.UpdateState

@Composable
fun SettingsScreen(
    model: MainViewModel,
    state: HomeState,
    scrollState: ScrollState,
    contentPadding: PaddingValues,
    fileAccess: String,
    onFileAccess: () -> Unit,
    onChooseFolder: () -> Unit,
    checks: List<Check>,
    onFix: (CheckItem) -> Unit,
) {
    var about by rememberSaveable { mutableStateOf(false) }
    if (about) {
        BackHandler { about = false }
        AboutScreen(state.update, model::checkForUpdates, model::say, contentPadding, onBack = { about = false })
        return
    }

    Column(Modifier.fillMaxSize().verticalScroll(scrollState).padding(screenPadding(contentPadding))) {
        SettingsSection(stringResource(R.string.checkup_title)) { CheckupRows(checks, onFix) }

        SettingsSection(stringResource(R.string.encryption)) {
            OptionBlock(stringResource(R.string.method)) {
                SegmentedPill(
                    listOf(Algorithm.GCM to stringResource(R.string.method_gcm), Algorithm.CHACHA to stringResource(R.string.method_chacha)),
                    state.algorithm, model::setAlgorithm, Modifier.fillMaxWidth(),
                )
            }
            HorizontalDivider(Modifier.padding(start = 16.dp), color = GfgTheme.colors.hairline)
            OptionBlock(stringResource(R.string.key_setting)) {
                SegmentedPill(
                    listOf(KeySetting.STANDARD to stringResource(R.string.key_standard), KeySetting.LIGHT to stringResource(R.string.key_light)),
                    state.keySetting, model::setKeySetting, Modifier.fillMaxWidth(),
                )
            }
        }

        SettingsSection(stringResource(R.string.tab_files)) {
            OptionBlock(stringResource(R.string.save_to)) {
                // Choosing a folder opens the system picker; tapping the chosen one picks another.
                SegmentedPill(
                    listOf(false to stringResource(R.string.same_folder), true to (state.folderName ?: stringResource(R.string.choose_folder))),
                    state.folderName != null, { folder -> if (folder) onChooseFolder() else model.useSameFolder() }, Modifier.fillMaxWidth(),
                )
            }
            SettingsRow(
                title = stringResource(R.string.delete_originals),
                icon = GfgIcons.Delete,
                divider = true,
                toggled = state.deleteOriginals,
                onClick = { model.setDeleteOriginals(!state.deleteOriginals) },
                trailing = { GfgSwitch(state.deleteOriginals, null) },
            )
            SettingsRow(
                title = stringResource(R.string.file_access),
                subtitle = fileAccess,
                icon = GfgIcons.Folder,
                divider = true,
                onClick = onFileAccess,
            )
        }

        SettingsSection(stringResource(R.string.tab_vaults)) {
            val place = rememberVaultPlace(model::say)
            SettingsRow(
                title = stringResource(R.string.vault_location),
                subtitle = if (place.inApp) stringResource(R.string.vault_in_app) else place.label,
                icon = GfgIcons.Folder,
                onClick = place.change,
            )
            SettingsRow(
                title = stringResource(R.string.remove_originals),
                subtitle = stringResource(R.string.remove_originals_hint),
                icon = GfgIcons.Delete,
                divider = true,
                toggled = state.removeOriginals,
                onClick = { model.setRemoveOriginals(!state.removeOriginals) },
                trailing = { GfgSwitch(state.removeOriginals, null) },
            )
        }

        OpenWithSection()

        SettingsSection(stringResource(R.string.privacy)) {
            SettingsRow(
                title = stringResource(R.string.secure_windows),
                icon = GfgIcons.Shield,
                toggled = state.secureWindows,
                onClick = { model.setSecureWindows(!state.secureWindows) },
                trailing = { GfgSwitch(state.secureWindows, null) },
            )
        }

        if (BuildConfig.DEBUG) {
            SettingsSection(stringResource(R.string.testing)) {
                SettingsRow(
                    title = stringResource(R.string.force_simple_effects),
                    toggled = state.forceSimpleEffects,
                    onClick = { model.setForceSimpleEffects(!state.forceSimpleEffects) },
                    trailing = { GfgSwitch(state.forceSimpleEffects, null) },
                )
            }
        }

        TintedCard(Modifier.fillMaxWidth().padding(vertical = 6.dp)) {
            SettingsRow(stringResource(R.string.about), icon = GfgIcons.Info, onClick = { about = true },
                subtitle = if (state.update is UpdateState.Available) stringResource(R.string.update_available) else null)
        }
    }
}

@Composable
private fun OptionBlock(title: String, content: @Composable () -> Unit) {
    Column(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 10.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text(title, style = MaterialTheme.typography.bodyLarge)
        content()
    }
}
