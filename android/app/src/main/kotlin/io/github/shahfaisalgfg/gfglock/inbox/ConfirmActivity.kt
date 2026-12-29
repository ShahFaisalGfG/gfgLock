// ConfirmActivity.kt - an app paired with a vault asks whether whoever is using the phone may open that vault,
// before it shows what it keeps for it (Media Downloader's downloads on their way in). The password is typed
// here, or the vault's fingerprint or face is asked for, and the app gets only yes or no. The vault stays locked.
//
// Started with startActivityForResult(Intent(InboxProvider.ACTION_CONFIRM)) and InboxProvider.KEY_VAULT_ID, so the
// system names the caller. RESULT_OK is a yes; a refusal's reason is in InboxProvider.KEY_MESSAGE.

package io.github.shahfaisalgfg.gfglock.inbox

import android.app.Activity
import android.content.Intent
import android.os.Bundle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.fragment.app.FragmentActivity
import com.gfgroyal.kit.AuroraBackground
import io.github.shahfaisalgfg.gfglock.GfgLockApp
import io.github.shahfaisalgfg.gfglock.R
import io.github.shahfaisalgfg.gfglock.Settings
import io.github.shahfaisalgfg.gfglock.files.sentence
import io.github.shahfaisalgfg.gfglock.format.GfgLockException
import io.github.shahfaisalgfg.gfglock.format.vault.Vault
import io.github.shahfaisalgfg.gfglock.ui.GfgLockTheme
import io.github.shahfaisalgfg.gfglock.ui.SecretDialog
import io.github.shahfaisalgfg.gfglock.ui.hexGrid
import io.github.shahfaisalgfg.gfglock.ui.hexGridColor
import io.github.shahfaisalgfg.gfglock.ui.secureWindow
import io.github.shahfaisalgfg.gfglock.vaults.BiometricKeys
import io.github.shahfaisalgfg.gfglock.vaults.VaultInfo
import java.security.GeneralSecurityException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

// A FragmentActivity: the biometric prompt needs one.
class ConfirmActivity : FragmentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        val settings = Settings(this)
        secureWindow(window, settings.secureWindows)
        val app = applicationContext as GfgLockApp
        val id = intent.getStringExtra(InboxProvider.KEY_VAULT_ID)
        val pairing = callingActivity?.packageName?.let { Pairings(this).forCaller(it) }.orEmpty().firstOrNull { it.vaultId == id }
        val vault = pairing?.let { app.vaults.info(it.vaultId) }
        when {
            pairing == null -> return refuse(getString(R.string.confirm_not_paired))
            vault == null || !vault.available -> return refuse(getString(R.string.confirm_missing))
        }
        setContent {
            GfgLockTheme(forceSimpleEffects = settings.forceSimpleEffects) {
                AuroraBackground(Modifier.fillMaxSize()) {
                    Box(Modifier.fillMaxSize().hexGrid(hexGridColor()))
                    ConfirmDialog(app, vault!!, pairing!!.fingerprint, onConfirmed = {
                        setResult(Activity.RESULT_OK)
                        finish()
                    }, onCancel = {
                        setResult(Activity.RESULT_CANCELED)
                        finish()
                    })
                }
            }
        }
    }

    private fun refuse(message: String) {
        setResult(Activity.RESULT_CANCELED, Intent().putExtra(InboxProvider.KEY_MESSAGE, message))
        finish()
    }
}

@Composable
private fun ConfirmDialog(app: GfgLockApp, vault: VaultInfo, fingerprint: String, onConfirmed: () -> Unit, onCancel: () -> Unit) {
    val keys = remember { BiometricKeys(app) }
    var problem by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    // The prompt offers this until a new enrolment drops its key.
    var known by remember { mutableStateOf(vault) }
    val scope = rememberCoroutineScope()
    val wrongPassword = stringResource(R.string.wrong_password)
    val changed = stringResource(R.string.confirm_key_changed)
    val reset = stringResource(R.string.biometric_reset)

    /** Runs [check] on the locked vault, which says what is wrong, or nothing when it is the user's. */
    fun confirm(check: (Vault) -> String?) {
        if (busy) return
        busy = true
        scope.launch {
            val failure = withContext(Dispatchers.IO) {
                try {
                    val locked = Vault.open(vault.folder)
                    // Another vault put in this one's place has its own password.
                    if (locked.fingerprint != fingerprint) changed else check(locked)
                } catch (error: GfgLockException) {
                    error.sentence().ifEmpty { wrongPassword }
                } catch (error: GeneralSecurityException) {
                    reset
                }
            }
            busy = false
            if (failure == null) onConfirmed() else problem = failure
        }
    }
    SecretDialog(known, vault.name, stringResource(R.string.show_downloads), keys, onCancel,
        onSecret = { secret, _ -> confirm { if (it.checkPassword(secret, app.argon2)) null else wrongPassword } },
        onBiometric = { cipher ->
            confirm {
                val master = keys.unwrap(vault.id, cipher)
                try {
                    it.checkMasterKey(master)
                } finally {
                    master.fill(0)
                }
                null
            }
        },
        onBiometricReset = {
            keys.forget(vault.id)
            app.vaults.setBiometric(vault.id, false)
            known = known.copy(biometric = false)
            problem = reset
        },
        offerRecovery = false, problem = problem, busy = busy)
}
