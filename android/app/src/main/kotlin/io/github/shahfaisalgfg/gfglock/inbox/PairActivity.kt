// PairActivity.kt - an app (Media Downloader) asks to save files into a vault. The user picks a
// vault that takes files while locked, or makes one, and types its password here, in gfgLock: the
// app never sees it. The app gets back the vault's id, name, and key fingerprint.
//
// Started with startActivityForResult(Intent(InboxProvider.ACTION_PAIR)), so the system names the
// caller; its signing certificate is recorded with the pairing.

package io.github.shahfaisalgfg.gfglock.inbox

import android.app.Activity
import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.asPaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.gfgroyal.kit.AuroraBackground
import com.gfgroyal.kit.GlassSurface
import com.gfgroyal.kit.HeroCard
import com.gfgroyal.kit.MorphLoader
import com.gfgroyal.kit.PillButton
import com.gfgroyal.kit.PillKind
import com.gfgroyal.kit.ShapeTile
import com.gfgroyal.kit.largeTitle
import com.gfgroyal.kit.staggeredEntrance
import com.gfgroyal.kit.tileSecondary
import io.github.shahfaisalgfg.gfglock.GfgLockApp
import io.github.shahfaisalgfg.gfglock.R
import io.github.shahfaisalgfg.gfglock.Settings
import io.github.shahfaisalgfg.gfglock.files.sentence
import io.github.shahfaisalgfg.gfglock.format.GfgLockException
import io.github.shahfaisalgfg.gfglock.format.vault.Vault
import io.github.shahfaisalgfg.gfglock.ui.ButtonRow
import io.github.shahfaisalgfg.gfglock.ui.CreateVaultDialog
import io.github.shahfaisalgfg.gfglock.ui.GfgLockTheme
import io.github.shahfaisalgfg.gfglock.ui.LockBadge
import io.github.shahfaisalgfg.gfglock.ui.PasswordField
import io.github.shahfaisalgfg.gfglock.ui.RecoveryKeyDialog
import io.github.shahfaisalgfg.gfglock.ui.hexGrid
import io.github.shahfaisalgfg.gfglock.ui.hexGridColor
import io.github.shahfaisalgfg.gfglock.ui.icon
import io.github.shahfaisalgfg.gfglock.ui.quiet
import io.github.shahfaisalgfg.gfglock.ui.rememberVaultPlace
import io.github.shahfaisalgfg.gfglock.ui.secureWindow
import io.github.shahfaisalgfg.gfglock.vaults.RecoveryKey
import io.github.shahfaisalgfg.gfglock.vaults.VaultInfo
import java.io.IOException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

class PairActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        secureWindow(window, Settings(this).secureWindows) // the app-wide privacy setting
        val caller = callingActivity?.packageName
        val pairings = Pairings(this)
        val certificate = caller?.let { pairings.signingCertificates(it).firstOrNull() }
        if (caller == null || certificate == null || caller == packageName) {
            setResult(Activity.RESULT_CANCELED)
            finish()
            return
        }
        val label = runCatching { packageManager.getApplicationLabel(packageManager.getApplicationInfo(caller, 0)).toString() }
            .getOrDefault(caller)
        val simple = Settings(this).forceSimpleEffects
        setContent {
            GfgLockTheme(forceSimpleEffects = simple) {
                PairScreen(label, onPaired = { vault ->
                    val fingerprint = Vault.open(vault.folder).fingerprint
                    pairings.add(Pairing(caller, certificate, vault.id, fingerprint))
                    setResult(Activity.RESULT_OK, Intent()
                        .putExtra(InboxProvider.KEY_VAULT_ID, vault.id)
                        .putExtra(InboxProvider.KEY_NAME, vault.name)
                        .putExtra(InboxProvider.KEY_FINGERPRINT, fingerprint))
                    finish()
                }, onCancel = {
                    setResult(Activity.RESULT_CANCELED)
                    finish()
                })
            }
        }
    }
}

@Composable
private fun PairScreen(appLabel: String, onPaired: (VaultInfo) -> Unit, onCancel: () -> Unit) {
    val context = LocalContext.current
    val app = context.applicationContext as GfgLockApp
    val vaults by app.vaults.vaults.collectAsStateWithLifecycle()
    val choices = vaults.filter { it.takesLockedFiles && it.available }
    var chosen by remember { mutableStateOf<VaultInfo?>(null) }
    var password by remember { mutableStateOf("") }
    var problem by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var creating by remember { mutableStateOf(false) }
    var recovery by remember { mutableStateOf<Pair<VaultInfo, String>?>(null) }
    val scope = rememberCoroutineScope()
    val wrongPassword = stringResource(R.string.wrong_password)
    val needsTakes = stringResource(R.string.pair_needs_takes)
    val title = stringResource(R.string.pair_heading)
    val insets = WindowInsets.safeDrawing.asPaddingValues()
    val allow = {
        val vault = chosen
        if (vault != null && password.isNotEmpty() && !busy) {
            busy = true
            scope.launch {
                val failure = withContext(Dispatchers.IO) {
                    try {
                        if (Vault.open(vault.folder).checkPassword(password, app.argon2)) null else wrongPassword
                    } catch (error: GfgLockException) {
                        error.sentence()
                    }
                }
                busy = false
                if (failure == null) onPaired(vault) else problem = failure
            }
        }
    }
    AuroraBackground(Modifier.fillMaxSize()) {
        LazyColumn(
            Modifier.fillMaxSize().hexGrid(hexGridColor()).imePadding(),
            contentPadding = PaddingValues(start = 20.dp, end = 20.dp, top = insets.calculateTopPadding(), bottom = insets.calculateBottomPadding() + 24.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            largeTitle(title)
            item(key = "hero") {
                HeroCard(Modifier.fillMaxWidth().staggeredEntrance(0)) {
                    Text(stringResource(R.string.pair_title, appLabel), style = MaterialTheme.typography.headlineSmall)
                    Spacer(Modifier.height(6.dp))
                    Text(stringResource(R.string.pair_hint, appLabel), style = MaterialTheme.typography.bodyMedium)
                }
            }
            if (choices.isEmpty()) {
                item(key = "none") {
                    Text(stringResource(R.string.pair_no_vaults), style = MaterialTheme.typography.bodyMedium, color = quiet(),
                        modifier = Modifier.padding(horizontal = 4.dp))
                }
            }
            items(choices, key = { it.id }) { vault ->
                ShapeTile(selected = chosen?.id == vault.id, onClick = { chosen = vault; problem = "" }, modifier = Modifier.fillMaxWidth(),
                    contentPadding = PaddingValues(16.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        LockBadge(vault.open)
                        Spacer(Modifier.width(16.dp))
                        Column(Modifier.weight(1f)) {
                            Text(vault.name, style = MaterialTheme.typography.titleMedium)
                            Text(stringResource(if (vault.open) R.string.unlocked else R.string.locked), style = MaterialTheme.typography.bodySmall,
                                color = tileSecondary())
                        }
                    }
                }
            }
            item(key = "new") {
                PillButton(stringResource(R.string.pair_new_vault), { creating = true }, kind = PillKind.Tonal, icon = icon(R.drawable.ic_add))
            }
            chosen?.let { vault ->
                item(key = "password") {
                    GlassSurface(Modifier.fillMaxWidth(), blurBehind = false, shadow = 0.dp) {
                        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            PasswordField(password, { password = it; problem = "" }, stringResource(R.string.pair_password, vault.name), onDone = allow)
                            if (problem.isNotEmpty()) Text(problem, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
                            if (busy) MorphLoader(size = 36.dp, label = stringResource(R.string.checking_password))
                        }
                    }
                }
            }
            item(key = "buttons") {
                ButtonRow {
                    PillButton(stringResource(R.string.cancel), onCancel, kind = PillKind.Ghost)
                    PillButton(stringResource(R.string.pair_allow), allow, enabled = chosen != null && password.isNotEmpty() && !busy)
                }
            }
        }
    }
    if (creating) {
        CreateVaultDialog(rememberVaultPlace { problem = it }, takesDefault = true, onCancel = { creating = false }, onCreate = { name, newPassword, takes ->
            creating = false
            busy = true
            scope.launch {
                try {
                    val (id, key) = withContext(Dispatchers.IO) {
                        app.vaults.create(name, newPassword, takes, Settings(context).keySetting.params)
                    }
                    val info = app.vaults.info(id)!!
                    if (info.takesLockedFiles) recovery = info to key else problem = needsTakes
                } catch (error: GfgLockException) {
                    problem = error.sentence()
                } catch (error: IOException) {
                    problem = error.message ?: ""
                } finally {
                    busy = false
                }
            }
        })
    }
    recovery?.let { (vault, key) -> RecoveryKeyDialog(RecoveryKey(vault.id, vault.name, key), onDone = { recovery = null; onPaired(vault) }) }
}
