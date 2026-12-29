// VaultsScreen.kt - the Vaults tab: the list of vaults as cards with an animated lock badge, unlocking
// one, browsing it, its settings sheet, and the recovery key.

package io.github.shahfaisalgfg.gfglock.ui

import android.app.Activity
import android.content.ClipData
import android.content.ClipDescription
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.PersistableBundle
import android.provider.DocumentsContract
import android.provider.OpenableColumns
import android.view.WindowManager
import androidx.activity.compose.BackHandler
import androidx.activity.compose.LocalActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.IntentSenderRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.biometric.BiometricManager
import androidx.biometric.BiometricPrompt
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.animateDpAsState
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.scaleIn
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.DialogWindowProvider
import androidx.core.content.ContextCompat
import androidx.core.net.toUri
import androidx.fragment.app.FragmentActivity
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.gfgroyal.kit.ChipRow
import com.gfgroyal.kit.DOT
import com.gfgroyal.kit.EmptyState
import com.gfgroyal.kit.GfgIcons
import com.gfgroyal.kit.GfgMotion
import com.gfgroyal.kit.GfgShapes
import com.gfgroyal.kit.GfgSwitch
import com.gfgroyal.kit.GfgTextField
import com.gfgroyal.kit.GfgTheme
import com.gfgroyal.kit.GlassDialog
import com.gfgroyal.kit.GlassSheet
import com.gfgroyal.kit.Illustration
import com.gfgroyal.kit.MorphLoader
import com.gfgroyal.kit.PillButton
import com.gfgroyal.kit.PillKind
import com.gfgroyal.kit.SettingsRow
import com.gfgroyal.kit.TintedCard
import com.gfgroyal.kit.staggeredEntrance
import io.github.shahfaisalgfg.gfglock.R
import io.github.shahfaisalgfg.gfglock.Settings
import io.github.shahfaisalgfg.gfglock.browse.FileKind
import io.github.shahfaisalgfg.gfglock.browse.Item
import io.github.shahfaisalgfg.gfglock.files.MediaOriginals
import io.github.shahfaisalgfg.gfglock.files.Mode
import io.github.shahfaisalgfg.gfglock.files.Passwords
import io.github.shahfaisalgfg.gfglock.format.Algorithm
import io.github.shahfaisalgfg.gfglock.format.vault.Entry
import io.github.shahfaisalgfg.gfglock.vaults.BiometricKeys
import io.github.shahfaisalgfg.gfglock.vaults.RecoveryKey
import io.github.shahfaisalgfg.gfglock.vaults.RecoveryKeyFile
import io.github.shahfaisalgfg.gfglock.vaults.VaultDocumentsProvider
import io.github.shahfaisalgfg.gfglock.vaults.VaultInfo
import io.github.shahfaisalgfg.gfglock.vaults.VaultStore
import java.io.IOException
import java.security.GeneralSecurityException
import java.time.LocalDate
import javax.crypto.Cipher
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** The Vaults tab: the vault being browsed, which [onClose] leaves, or the list. [listState] and [browserState] drive the collapsing title. */
@Composable
fun VaultsTab(model: VaultsViewModel, listState: LazyListState, browserState: LazyListState, contentPadding: PaddingValues, onClose: () -> Unit = model::close) {
    val ui by model.ui.collectAsStateWithLifecycle()
    val vaults by model.vaults.collectAsStateWithLifecycle()
    val browsing = ui.browsing
    val browsed = browsing?.let { b -> vaults.firstOrNull { it.id == b.id && it.open } }
    if (browsing != null && browsed != null) {
        VaultBrowser(model, browsing, browsed, ui.busy, browserState, contentPadding, onClose)
    } else {
        VaultList(model, vaults, ui.busy, listState, contentPadding)
    }
    ui.recoveryKey?.let { RecoveryKeyDialog(it, onDone = model::recoveryKeyShown) }
}

// ── The list ─────────────────────────────────────────────────────────

@Composable
private fun VaultList(model: VaultsViewModel, vaults: List<VaultInfo>, busy: String?, listState: LazyListState, contentPadding: PaddingValues) {
    var unlocking by remember { mutableStateOf<VaultInfo?>(null) }
    var missing by remember { mutableStateOf<VaultInfo?>(null) }
    var creating by rememberSaveable { mutableStateOf(false) }
    val place = rememberVaultPlace(model::say)
    // Vaults an uninstall would delete, whether they can be moved yet or need file access first.
    val inApp = vaults.filter { it.inApp }
    val importer = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { it?.let(model::import) }
    LazyColumn(state = listState, modifier = Modifier.fillMaxSize(), contentPadding = screenPadding(contentPadding),
        verticalArrangement = Arrangement.spacedBy(10.dp)) {
        item(key = "actions") {
            Row(Modifier.staggeredEntrance(0), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                PillButton(stringResource(R.string.new_vault), { creating = true }, Modifier.weight(1f), icon = icon(R.drawable.ic_add))
                PillButton(stringResource(R.string.import_vault_short), { importer.launch(null) }, Modifier.weight(1f), kind = PillKind.Tonal,
                    icon = GfgIcons.Folder)
            }
        }
        busy?.let { label -> item(key = "busy") { BusyBanner(label) } }
        if (inApp.isNotEmpty() && busy == null) item(key = "in-app") { InAppNotice(place, onMove = { model.move(inApp.map { it.id }) }) }
        if (vaults.isEmpty()) {
            item(key = "empty") {
                // Without file access vaults from an earlier install can't be seen, so "no vaults" alone would mislead.
                if (place.inApp) {
                    EmptyState(Illustration.Vault, title = stringResource(R.string.no_vaults_title), body = stringResource(R.string.no_vaults_access),
                        actionLabel = stringResource(R.string.allow_access), onAction = place.change)
                } else {
                    EmptyState(Illustration.Vault, title = stringResource(R.string.no_vaults_title), body = stringResource(R.string.no_vaults))
                }
            }
        }
        itemsIndexed(vaults, key = { _, vault -> vault.id }) { index, vault ->
            VaultCard(vault, model.locationOf(vault), onOpen = {
                when {
                    !vault.available -> missing = vault
                    vault.open -> model.browse(vault.id, "")
                    else -> unlocking = vault
                }
            }, onLock = { model.lock(vault.id) }, modifier = Modifier.animateItem().staggeredEntrance(index + 1))
        }
    }
    unlocking?.let { vault -> UnlockDialog(model, vault, onDone = { unlocking = null }) }
    // Closes by itself once the vault can be read again (the SD card is back, file access was allowed).
    missing?.let { vault -> vaults.firstOrNull { it.id == vault.id && !it.available } }?.let { vault ->
        MissingVaultDialog(vault, model.locationOf(vault), place, onRemove = { missing = null; model.forgetVault(vault.id) }, onDone = { missing = null })
    }
    if (creating) {
        CreateVaultDialog(place, onCreate = { name, password, takes -> creating = false; model.create(name, password, takes) },
            onCancel = { creating = false })
    }
}

/** Vaults kept inside the app go with it: says so, with the way out. */
@Composable
private fun InAppNotice(place: VaultPlace, onMove: () -> Unit) {
    TintedCard(Modifier.fillMaxWidth(), color = Status.attentionCard) {
        Row(Modifier.padding(start = 16.dp, end = 12.dp, top = 12.dp, bottom = 12.dp), verticalAlignment = Alignment.CenterVertically) {
            Icon(GfgIcons.Warning, contentDescription = null, tint = Status.attention)
            Spacer(Modifier.width(12.dp))
            Text(stringResource(R.string.vaults_in_app), style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f))
            Spacer(Modifier.width(8.dp))
            PillButton(stringResource(if (place.inApp) R.string.allow_access else R.string.move), if (place.inApp) place.change else onMove)
        }
    }
}

/** A vault on the list whose folder can't be read: how to get it back, or off the list. */
@Composable
private fun MissingVaultDialog(vault: VaultInfo, location: String, place: VaultPlace, onRemove: () -> Unit, onDone: () -> Unit) {
    GlassDialog(
        onDismiss = onDone,
        title = vault.name,
        text = {
            Text(stringResource(if (place.inApp) R.string.vault_needs_access else R.string.vault_missing, location), style = MaterialTheme.typography.bodyMedium)
        },
        buttons = {
            if (place.inApp) {
                PillButton(stringResource(R.string.cancel), onDone, kind = PillKind.Ghost)
                PillButton(stringResource(R.string.allow_access), { onDone(); place.change() })
            } else {
                PillButton(stringResource(R.string.remove_from_list), onRemove, kind = PillKind.Ghost)
                PillButton(stringResource(R.string.done), onDone)
            }
        },
    )
}

@Composable
private fun VaultCard(vault: VaultInfo, location: String, onOpen: () -> Unit, onLock: () -> Unit, modifier: Modifier) {
    val state = stringResource(if (!vault.available) R.string.unavailable else if (vault.open) R.string.unlocked else R.string.locked)
    TintedCard(modifier.fillMaxWidth(), onClick = onOpen,
        onClickLabel = stringResource(if (vault.open) R.string.open_vault else R.string.unlock_vault, vault.name)) {
        Row(Modifier.padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
            LockBadge(vault.open, Modifier.size(44.dp))
            Spacer(Modifier.width(14.dp))
            Column(Modifier.weight(1f)) {
                Text(vault.name, style = MaterialTheme.typography.titleMedium, maxLines = 1, overflow = TextOverflow.Ellipsis)
                val waiting = if (vault.pendingInbox > 0) DOT + pluralStringResource(R.plurals.waiting_files, vault.pendingInbox, vault.pendingInbox) else ""
                Text(state + waiting, style = MaterialTheme.typography.bodyMedium, color = quiet())
                Text(location, style = MaterialTheme.typography.bodySmall, color = if (vault.inApp) Status.attention else quiet(), maxLines = 1,
                    overflow = TextOverflow.Ellipsis)
            }
            if (vault.open) PillButton(stringResource(R.string.lock), onLock, kind = PillKind.Ghost)
        }
    }
}

/**
 * A vault's state at a glance: a rounded square with a closed lock while locked; unlocked, it springs
 * into a circle in the accent and the lock opens.
 */
@Composable
fun LockBadge(open: Boolean, modifier: Modifier = Modifier) {
    val corner by animateDpAsState(if (open) 28.dp else 16.dp, GfgMotion.bouncy(), label = "badge shape")
    val tilt by animateFloatAsState(if (open) -10f else 0f, GfgMotion.bouncy(), label = "badge tilt")
    // Teal while locked ("protected"), amber while open ("attention").
    val tint = if (open) Status.attention else Status.protected
    val fill by animateColorAsState(if (open) tint else tint.copy(alpha = 0.16f), GfgMotion.fade(), label = "badge fill")
    // The lock clicks: a haptic tick each time the vault locks or unlocks while this is shown.
    val haptics = LocalHapticFeedback.current
    var shown by remember { mutableStateOf(open) }
    LaunchedEffect(open) {
        if (open != shown) haptics.performHapticFeedback(HapticFeedbackType.Confirm)
        shown = open
    }
    Box(
        modifier.size(56.dp).graphicsLayer { rotationZ = tilt }.clip(RoundedCornerShape(corner)).background(fill),
        contentAlignment = Alignment.Center,
    ) {
        AnimatedContent(open, transitionSpec = { (fadeIn(GfgMotion.fade()) + scaleIn(initialScale = 0.6f)) togetherWith fadeOut(GfgMotion.fade()) },
            label = "badge icon") { unlocked ->
            Icon(if (unlocked) GfgIcons.LockOpen else GfgIcons.Lock, contentDescription = null,
                tint = if (unlocked) MaterialTheme.colorScheme.surface else tint, modifier = Modifier.graphicsLayer { rotationZ = -tilt })
        }
    }
}

/** [onDone] after an unlock is started; [onCancel] when the user backs out. */
@Composable
fun UnlockDialog(model: VaultsViewModel, vault: VaultInfo, onDone: () -> Unit, onCancel: () -> Unit = onDone) {
    val reset = stringResource(R.string.biometric_reset)
    val ui by model.ui.collectAsStateWithLifecycle()
    val vaults by model.vaults.collectAsStateWithLifecycle()
    val open = vaults.any { it.id == vault.id && it.open }
    var problem by remember { mutableStateOf("") }
    // It stays until the vault is open, so a wrong password can be corrected right away.
    LaunchedEffect(open) { if (open) onDone() }
    SecretDialog(vault, stringResource(R.string.unlock_vault, vault.name), stringResource(R.string.unlock), model.biometric, onCancel,
        onSecret = { secret, recovery -> problem = ""; model.unlock(vault.id, secret, recovery) { problem = it } },
        onBiometric = { cipher -> model.unlockWithBiometric(vault.id, cipher) },
        onBiometricReset = { model.setBiometric(vault.id, false); problem = reset },
        problem = problem, busy = ui.busy != null || open)
}

/**
 * Asks for [vault]'s password or, with [offerRecovery], its recovery key, or for the fingerprint or face that opens
 * it, where that is set up, which it asks for at once. [problem] says why the last answer wasn't taken.
 */
@Composable
fun SecretDialog(
    vault: VaultInfo,
    title: String,
    action: String,
    keys: BiometricKeys,
    onCancel: () -> Unit,
    onSecret: (secret: String, recovery: Boolean) -> Unit,
    onBiometric: (Cipher) -> Unit,
    onBiometricReset: () -> Unit,
    offerRecovery: Boolean = true,
    problem: String = "",
    busy: Boolean = false,
) {
    var secret by rememberSaveable { mutableStateOf("") }
    var recovery by rememberSaveable { mutableStateOf(false) }
    val activity = LocalActivity.current as FragmentActivity
    val canBiometric = vault.biometric && keys.usable(vault.id) &&
        BiometricManager.from(activity).canAuthenticate(BiometricManager.Authenticators.BIOMETRIC_STRONG) == BiometricManager.BIOMETRIC_SUCCESS
    val submit = { if (secret.isNotEmpty() && !busy) onSecret(secret, recovery) }
    val prompt = { promptBiometric(activity, keys, vault, title, onBiometric, onBiometricReset) }
    var asked by rememberSaveable { mutableStateOf(false) }
    LaunchedEffect(Unit) {
        if (canBiometric && !asked) prompt()
        asked = true
    }
    GlassDialog(
        onDismiss = onCancel,
        title = title,
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                if (recovery) {
                    GfgTextField(secret, { secret = it }, stringResource(R.string.recovery_key),
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Ascii))
                } else {
                    PasswordField(secret, { secret = it }, stringResource(R.string.password), onDone = submit)
                }
                if (busy) MorphLoader(size = 36.dp, label = stringResource(R.string.checking_password))
                else if (problem.isNotEmpty()) Text(problem, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
                if (offerRecovery || canBiometric) {
                    ButtonRow {
                        if (offerRecovery) {
                            PillButton(stringResource(if (recovery) R.string.use_password else R.string.use_recovery_key),
                                { recovery = !recovery; secret = "" }, kind = PillKind.Ghost)
                        }
                        if (canBiometric) {
                            PillButton(stringResource(R.string.use_biometric), prompt, enabled = !busy, kind = PillKind.Tonal, icon = GfgIcons.Fingerprint)
                        }
                    }
                }
            }
        },
        buttons = {
            PillButton(stringResource(R.string.cancel), onCancel, kind = PillKind.Ghost)
            PillButton(action, submit, enabled = secret.isNotEmpty() && !busy)
        },
    )
}

private fun promptBiometric(activity: FragmentActivity, keys: BiometricKeys, vault: VaultInfo, title: String, onAccepted: (Cipher) -> Unit, onReset: () -> Unit) {
    val cipher = try {
        keys.decryptCipher(vault.id)
    } catch (error: GeneralSecurityException) {
        // A new fingerprint or face was enrolled: the Keystore dropped the key, so the password is needed.
        onReset()
        return
    }
    val prompt = BiometricPrompt(activity, ContextCompat.getMainExecutor(activity), object : BiometricPrompt.AuthenticationCallback() {
        override fun onAuthenticationSucceeded(result: BiometricPrompt.AuthenticationResult) {
            result.cryptoObject?.cipher?.let(onAccepted)
        }
    })
    prompt.authenticate(
        BiometricPrompt.PromptInfo.Builder()
            .setTitle(title)
            .setNegativeButtonText(activity.getString(R.string.use_password))
            .setAllowedAuthenticators(BiometricManager.Authenticators.BIOMETRIC_STRONG)
            .build(),
        BiometricPrompt.CryptoObject(cipher),
    )
}

/** Making a vault: its name, its password twice (with the strength meter), and whether it takes files while locked. */
@Composable
fun CreateVaultDialog(place: VaultPlace, onCreate: (String, String, Boolean) -> Unit, onCancel: () -> Unit, takesDefault: Boolean = false) {
    var name by rememberSaveable { mutableStateOf("") }
    var password by rememberSaveable { mutableStateOf("") }
    var confirm by rememberSaveable { mutableStateOf("") }
    var takes by rememberSaveable { mutableStateOf(takesDefault) }
    val problem = if (name.isBlank()) stringResource(R.string.vault_needs_name) else Passwords.blocker(Mode.ENCRYPT, password, confirm, false)
    GlassDialog(
        onDismiss = onCancel,
        title = stringResource(R.string.new_vault),
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                VaultPlaceLine(place)
                GfgTextField(name, { name = it }, stringResource(R.string.vault_name))
                PasswordField(password, { password = it }, stringResource(R.string.password), last = false)
                StrengthMeter(password)
                PasswordField(confirm, { confirm = it }, stringResource(R.string.password_again), isError = Passwords.mismatch(password, confirm, false))
                SwitchLine(stringResource(R.string.takes_locked_files), stringResource(R.string.takes_locked_files_hint), takes) { takes = it }
                if (problem.isNotEmpty() && (name.isNotEmpty() || password.isNotEmpty())) {
                    Text(problem, style = MaterialTheme.typography.bodySmall, color = quiet())
                }
            }
        },
        buttons = {
            PillButton(stringResource(R.string.cancel), onCancel, kind = PillKind.Ghost)
            PillButton(stringResource(R.string.create), { onCreate(name, password, takes) }, enabled = problem.isEmpty())
        },
    )
}

/**
 * The recovery key, shown once; screenshots and the recent-apps preview are blocked meanwhile. Copy
 * puts it on the clipboard marked sensitive; Save writes the desktop's text file where the user
 * picks. "I saved it" is the only way out.
 */
@Composable
fun RecoveryKeyDialog(recovery: RecoveryKey, onDone: () -> Unit) {
    val context = LocalContext.current
    // Always secure, whatever the app-wide setting says.
    SecureWhileShown(LocalActivity.current?.window)
    var status by remember { mutableStateOf("") }
    val scope = rememberCoroutineScope()
    val copied = stringResource(R.string.recovery_key_copied)
    val saveFailed = stringResource(R.string.recovery_key_save_failed)
    val savedAs = stringResource(R.string.recovery_key_saved_as) // "Saved as %1$s", filled in once the name is known
    val saver = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("text/plain")) { uri ->
        if (uri == null) return@rememberLauncherForActivityResult
        scope.launch {
            status = withContext(Dispatchers.IO) {
                try {
                    val text = RecoveryKeyFile.text(recovery, LocalDate.now())
                    // The picker made a new, empty document; some providers refuse "wt" on it.
                    try {
                        (context.contentResolver.openOutputStream(uri, "w") ?: throw IOException("no stream")).use {
                            it.write(text.toByteArray(Charsets.UTF_8))
                        }
                    } catch (error: IOException) {
                        runCatching { DocumentsContract.deleteDocument(context.contentResolver, uri) } // leave no empty file
                        throw error
                    }
                    val name = context.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)
                        ?.use { if (it.moveToFirst()) it.getString(0) else null }
                    savedAs.format(name ?: RecoveryKeyFile.fileName(recovery.vaultName, LocalDate.now()))
                } catch (error: IOException) {
                    saveFailed
                } catch (error: SecurityException) {
                    saveFailed
                }
            }
        }
    }
    GlassDialog(
        onDismiss = {},
        title = stringResource(R.string.recovery_key_title, recovery.vaultName),
        text = {
            // The dialog is a window of its own: it blocks screenshots too.
            val dialogWindow = (LocalView.current.parent as? DialogWindowProvider)?.window
            DisposableEffect(dialogWindow) {
                dialogWindow?.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
                onDispose { }
            }
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                SecurePill()
                Text(stringResource(R.string.recovery_key_hint), style = MaterialTheme.typography.bodyMedium)
                // Not selectable: Copy is the one way onto the clipboard, and it marks the key sensitive.
                TintedCard(Modifier.fillMaxWidth(), color = MaterialTheme.colorScheme.primaryContainer) {
                    Text(recovery.key.chunked(20).joinToString("\n"), fontFamily = FontFamily.Monospace,
                        style = MaterialTheme.typography.titleMedium, color = MaterialTheme.colorScheme.onPrimaryContainer,
                        modifier = Modifier.padding(16.dp))
                }
                ButtonRow {
                    PillButton(stringResource(R.string.copy), {
                        copySensitive(context, recovery.key)
                        // Android 13 and later confirm a copy themselves.
                        status = if (Build.VERSION.SDK_INT < 33) copied else ""
                    }, kind = PillKind.Tonal, icon = GfgIcons.Copy)
                    PillButton(stringResource(R.string.save_file), { saver.launch(RecoveryKeyFile.fileName(recovery.vaultName, LocalDate.now())) },
                        kind = PillKind.Tonal, icon = GfgIcons.Download)
                }
                if (status.isNotEmpty()) Text(status, style = MaterialTheme.typography.bodySmall, color = quiet())
            }
        },
        buttons = {
            PillButton(stringResource(R.string.recovery_key_saved), {
                // The security checkup counts this vault's recovery key as saved from now on.
                Settings(context).let { it.recoverySaved = it.recoverySaved + recovery.vaultId }
                onDone()
            })
        },
    )
}

/** Put [text] on the clipboard marked sensitive, so the clipboard preview and keyboard suggestions hide it. */
private fun copySensitive(context: Context, text: String) {
    val clip = ClipData.newPlainText("gfgLock recovery key", text)
    clip.description.extras = PersistableBundle().apply {
        // ClipDescription.EXTRA_IS_SENSITIVE from Android 13; the same key is honoured on older versions.
        putBoolean(if (Build.VERSION.SDK_INT >= 33) ClipDescription.EXTRA_IS_SENSITIVE else "android.content.extra.IS_SENSITIVE", true)
    }
    context.getSystemService(ClipboardManager::class.java).setPrimaryClip(clip)
}

// ── One vault ────────────────────────────────────────────────────────

@Composable
private fun VaultBrowser(
    model: VaultsViewModel,
    browsing: Browsing,
    vault: VaultInfo,
    busy: String?,
    listState: LazyListState,
    contentPadding: PaddingValues,
    onClose: () -> Unit,
) {
    val context = LocalContext.current
    var settings by rememberSaveable { mutableStateOf(false) }
    var newFolder by rememberSaveable { mutableStateOf(false) }
    var renaming by remember { mutableStateOf<Entry?>(null) }
    var deleting by remember { mutableStateOf<List<Entry>>(emptyList()) }
    val adder = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { model.addFiles(it) }
    val noApp = stringResource(R.string.no_app_opens)
    val pictures = remember(browsing.id) { model.pictures(browsing.id) }
    val open = { item: Item, ask: Boolean ->
        val files = browsing.shown.filter { !it.isDir }.associateWith { OpenFile(it.id.toUri(), it.name, vault.appChanges) }
        val file = files.getValue(item)
        val all = files.values.toList()
        if (!(if (ask) Opener.openWith(context, file, all) else Opener.open(context, file, all))) model.say(noApp)
    }
    val tap = { item: Item, entry: Entry ->
        when {
            browsing.selecting -> model.toggle(item)
            entry.isDir -> model.browse(browsing.id, entry.path)
            else -> open(item, false)
        }
    }
    val more: @Composable (Item, Entry) -> Unit = { item, entry ->
        EntryMenu(entry, onOpenWith = { open(item, true) }, onExport = { model.export(listOf(entry)) }, onRename = { renaming = entry },
            onSelect = if (browsing.selecting) null else ({ model.toggle(item) }), onDelete = { deleting = listOf(entry) })
    }
    BackHandler { if (!model.up()) onClose() }
    LaunchedEffect(browsing.path, browsing.kind) { listState.scrollToItem(0) }
    LazyColumn(state = listState, modifier = Modifier.fillMaxSize(), contentPadding = screenPadding(contentPadding, titled = true),
        verticalArrangement = Arrangement.spacedBy(10.dp)) {
        item(key = "head") {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                IconButton(onClick = { if (!model.up()) onClose() }) {
                    Icon(icon(R.drawable.ic_arrow_back), contentDescription = stringResource(R.string.back))
                }
                Spacer(Modifier.width(4.dp))
                Text(browsing.name, style = MaterialTheme.typography.titleLarge, maxLines = 1, overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.weight(1f).semantics { heading() })
                IconButton({ settings = true }) { Icon(GfgIcons.Settings, stringResource(R.string.vault_settings)) }
                IconButton({ model.lock(browsing.id) }) { Icon(GfgIcons.Lock, stringResource(R.string.lock), tint = Status.attention) }
            }
        }
        if (browsing.path.isNotEmpty()) {
            item(key = "trail") {
                val folders = browsing.path.split('/')
                Breadcrumbs(listOf(browsing.name) + folders) { model.browse(browsing.id, folders.take(it).joinToString("/")) }
            }
        }
        item(key = "actions") {
            PillButton(stringResource(R.string.add_files), { adder.launch(arrayOf("*/*")) }, Modifier.fillMaxWidth(), icon = icon(R.drawable.ic_add))
        }
        item(key = "tools") {
            if (browsing.selecting) {
                SelectionHeader(model, browsing) {
                    // One file or folder: its menu (the grid's tiles have no room for a button of their own).
                    val id = browsing.selected.singleOrNull()
                    browsing.shown.firstOrNull { it.id == id }?.let { item -> browsing.entries[id]?.let { more(item, it) } }
                }
            } else {
                Toolbar(model, browsing, onNewFolder = if (browsing.kind == null) ({ newFolder = true }) else null)
            }
        }
        if (browsing.searchOpen) item(key = "search") { SearchBox(model, browsing, stringResource(R.string.search_vault)) }
        item(key = "kinds") {
            ChipRow(listOf(null to stringResource(R.string.show_all), FileKind.VIDEO to stringResource(R.string.videos), FileKind.AUDIO to stringResource(R.string.music),
                FileKind.IMAGE to stringResource(R.string.pictures)), browsing.kind, model::setKind)
        }
        busy?.let { label -> item(key = "busy") { BusyBanner(label) } }
        when {
            browsing.loading -> Unit
            browsing.shown.isEmpty() -> item(key = "empty") {
                when {
                    browsing.query.isNotBlank() -> EmptyState(Illustration.Files, stringResource(R.string.nothing_found), stringResource(R.string.nothing_found_body))
                    browsing.path.isEmpty() && browsing.kind == null -> EmptyState(Illustration.Files, stringResource(R.string.empty_folder_title),
                        stringResource(R.string.empty_folder), actionLabel = stringResource(R.string.add_files), onAction = { adder.launch(arrayOf("*/*")) })
                    else -> EmptyState(Illustration.Files, stringResource(R.string.folder_empty_title), stringResource(R.string.folder_empty_body))
                }
            }
            browsing.grid -> {
                // Videos, songs, and pictures as wide cards, like Media Downloader's Library; a folder as the phone's folders.
                val columns = if (browsing.kind != null) MEDIA_COLUMNS else GRID_COLUMNS
                items(browsing.shown.chunked(columns), key = { row -> "row-" + row.first().id }) { row ->
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        row.forEach { item ->
                            val entry = browsing.entries.getValue(item.id)
                            val picked = item.id in browsing.selected
                            if (browsing.kind != null) {
                                MediaCard(item, picked, Modifier.weight(1f), pictures, onClick = { tap(item, entry) }, onLongClick = { model.toggle(item) }) { more(item, entry) }
                            } else {
                                ItemTile(item, picked, Modifier.weight(1f), pictures, onClick = { tap(item, entry) }, onLongClick = { model.toggle(item) })
                            }
                        }
                        repeat(columns - row.size) { Spacer(Modifier.weight(1f)) }
                    }
                }
            }
            else -> items(browsing.shown, key = { it.id }) { item ->
                val entry = browsing.entries.getValue(item.id)
                FileRow(item, onClick = { tap(item, entry) }, onClickLabel = stringResource(R.string.open_folder, entry.name), onLongClick = { model.toggle(item) },
                    picked = item.id in browsing.selected, pictures = pictures) { more(item, entry) }
            }
        }
    }
    if (newFolder) NameDialog(stringResource(R.string.new_folder), "", onDone = { name -> newFolder = false; name?.let(model::newFolder) })
    renaming?.let { entry -> NameDialog(stringResource(R.string.rename), entry.name, onDone = { name -> renaming = null; name?.let { model.rename(entry, it) } }) }
    if (deleting.isNotEmpty()) DeleteEntriesDialog(deleting, onDone = { deleting = emptyList() }) { model.delete(deleting) }
    if (settings) VaultSettingsSheet(model, vault, onDone = { settings = false })
}

private const val MEDIA_COLUMNS = 2

/** Has Android ask whether the originals this app may only read can be deleted, all at once. */
@Composable
fun OriginalsQuestion(model: VaultsViewModel, entries: List<Uri>) {
    val context = LocalContext.current
    val ask = rememberLauncherForActivityResult(ActivityResultContracts.StartIntentSenderForResult()) { model.originalsAsked(it.resultCode == Activity.RESULT_OK) }
    LaunchedEffect(entries) {
        if (entries.isNotEmpty()) MediaOriginals.question(context.contentResolver, entries)?.let { ask.launch(IntentSenderRequest.Builder(it).build()) }
    }
}

/** The three dots of a file or folder in a vault, and their menu; [onSelect] is null while files are being selected. */
@Composable
private fun EntryMenu(entry: Entry, onOpenWith: () -> Unit, onExport: () -> Unit, onRename: () -> Unit, onSelect: (() -> Unit)?, onDelete: () -> Unit) {
    var menu by remember { mutableStateOf(false) }
    Box {
        MoreButton(entry.name) { menu = true }
        DropdownMenu(menu, onDismissRequest = { menu = false }, shape = GfgShapes.field, containerColor = GfgTheme.colors.glassSolid) {
            val option = @Composable { label: Int, run: () -> Unit -> DropdownMenuItem(text = { Text(stringResource(label)) }, onClick = { menu = false; run() }) }
            if (!entry.isDir && FileKind.of(entry.name) != FileKind.APP) option(R.string.open_with, onOpenWith)
            option(R.string.export, onExport)
            option(R.string.rename, onRename)
            onSelect?.let { option(R.string.select, it) }
            DropdownMenuItem(text = { Text(stringResource(R.string.delete), color = MaterialTheme.colorScheme.error) }, onClick = { menu = false; onDelete() })
        }
    }
}

/** The bar for files selected in a vault. */
@Composable
fun VaultSelectionBar(model: VaultsViewModel, browsing: Browsing) {
    var deleting by remember { mutableStateOf<List<Entry>>(emptyList()) }
    ActionBar {
        BarAction(GfgIcons.Download, R.string.export) { model.export(browsing.selectedEntries) }
        BarAction(GfgIcons.SelectAll, R.string.show_all, onClick = model::selectAll)
        BarAction(GfgIcons.Delete, R.string.delete, danger = true) { deleting = browsing.selectedEntries }
    }
    if (deleting.isNotEmpty()) DeleteEntriesDialog(deleting, onDone = { deleting = emptyList() }) { model.delete(deleting) }
}

@Composable
private fun DeleteEntriesDialog(entries: List<Entry>, onDone: () -> Unit, onDelete: () -> Unit) {
    GlassDialog(
        onDismiss = onDone,
        title = entries.singleOrNull()?.let { stringResource(R.string.delete_item, it.name) } ?: pluralStringResource(R.plurals.delete_items_title, entries.size, entries.size),
        text = { Text(stringResource(R.string.delete_item_hint), style = MaterialTheme.typography.bodyMedium) },
        buttons = {
            PillButton(stringResource(R.string.cancel), onDone, kind = PillKind.Ghost)
            PillButton(stringResource(R.string.delete), { onDelete(); onDone() }, kind = PillKind.Danger)
        },
    )
}

@Composable
fun NameDialog(title: String, initial: String, onDone: (String?) -> Unit) {
    var name by rememberSaveable { mutableStateOf(initial) }
    GlassDialog(
        onDismiss = { onDone(null) },
        title = title,
        text = { GfgTextField(name, { name = it }, stringResource(R.string.name)) },
        buttons = {
            PillButton(stringResource(R.string.cancel), { onDone(null) }, kind = PillKind.Ghost)
            PillButton(stringResource(R.string.ok), { onDone(name.trim()) }, enabled = name.isNotBlank())
        },
    )
}

@Composable
private fun VaultSettingsSheet(model: VaultsViewModel, vault: VaultInfo, onDone: () -> Unit) {
    var changing by rememberSaveable { mutableStateOf(false) }
    var deleting by rememberSaveable { mutableStateOf(false) }
    val exporter = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { tree ->
        tree?.let { model.exportVault(vault.id, it) }
    }
    val canBiometric = BiometricManager.from(LocalContext.current)
        .canAuthenticate(BiometricManager.Authenticators.BIOMETRIC_STRONG) == BiometricManager.BIOMETRIC_SUCCESS
    val place = rememberVaultPlace(model::say)
    val never = stringResource(R.string.never)
    val minutes = VaultStore.AUTO_LOCK_CHOICES.map { it to if (it == 0) never else stringResource(R.string.minutes, it) }
    GlassSheet(onDismiss = onDone) {
        Column(Modifier.verticalScroll(rememberScrollState()).padding(horizontal = 20.dp, vertical = 8.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                LockBadge(open = true)
                Spacer(Modifier.width(16.dp))
                Column(Modifier.weight(1f)) {
                    Text(vault.name, style = MaterialTheme.typography.headlineSmall, modifier = Modifier.semantics { heading() })
                    // The vault's id, as the desktop shows it: in monospace, like every key and fingerprint.
                    Text(vault.id, style = MaterialTheme.typography.bodySmall, fontFamily = FontFamily.Monospace, color = quiet(),
                        maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
            }
            // Vault files are always AES-256-GCM, with the key from Argon2id.
            CipherChip(Algorithm.GCM)
            SheetGroup(stringResource(R.string.locking)) {
                Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Text(stringResource(R.string.auto_lock), style = MaterialTheme.typography.bodyLarge)
                    ChipRow(minutes, vault.autoLockMinutes, { model.setAutoLock(vault.id, it) })
                }
                SheetDivider()
                SettingsRow(stringResource(R.string.lock_on_screen_off), onClick = { model.setLockOnScreenOff(vault.id, !vault.lockOnScreenOff) },
                    trailing = { GfgSwitch(vault.lockOnScreenOff, null) })
                SheetDivider()
                SettingsRow(stringResource(R.string.close_files), subtitle = stringResource(R.string.close_files_hint),
                    onClick = { model.setCloseFiles(vault.id, !vault.closeFiles) }, trailing = { GfgSwitch(vault.closeFiles, null) })
                if (canBiometric) {
                    SheetDivider()
                    SettingsRow(stringResource(R.string.biometric_unlock),
                        icon = GfgIcons.Fingerprint, onClick = { model.setBiometric(vault.id, !vault.biometric) },
                        trailing = { GfgSwitch(vault.biometric, null) })
                }
            }
            SheetGroup(stringResource(R.string.other_apps)) {
                SettingsRow(stringResource(R.string.in_files_app), subtitle = stringResource(R.string.in_files_app_hint),
                    onClick = { model.setInFilesApp(vault.id, !vault.inFilesApp) }, trailing = { GfgSwitch(vault.inFilesApp, null) })
                SheetDivider()
                SettingsRow(stringResource(R.string.app_changes), subtitle = stringResource(R.string.app_changes_hint),
                    onClick = { model.setAppChanges(vault.id, !vault.appChanges) }, trailing = { GfgSwitch(vault.appChanges, null) })
                SheetDivider()
                SettingsRow(stringResource(R.string.takes_locked_files), subtitle = stringResource(R.string.takes_locked_files_hint),
                    onClick = { model.setTakesLockedFiles(vault.id, !vault.takesLockedFiles) },
                    trailing = { GfgSwitch(vault.takesLockedFiles, null) })
            }
            SheetGroup(stringResource(R.string.keys_and_files)) {
                SettingsRow(
                    stringResource(R.string.location),
                    subtitle = model.locationOf(vault),
                    onClick = if (vault.inApp && place.inApp) place.change else null,
                    trailing = {
                        // To the vault location: out of the app, or after it was changed in Settings.
                        when {
                            vault.inApp && place.inApp -> Text(stringResource(R.string.allow_access), style = MaterialTheme.typography.labelLarge,
                                color = MaterialTheme.colorScheme.primary)
                            model.canMove(vault) -> PillButton(stringResource(R.string.move), { onDone(); model.move(listOf(vault.id)) }, kind = PillKind.Tonal)
                        }
                    },
                )
                SheetDivider()
                SettingsRow(stringResource(R.string.change_password), onClick = { changing = true })
                SheetDivider()
                SettingsRow(stringResource(R.string.new_recovery_key), onClick = { onDone(); model.newRecoveryKey(vault.id) })
                SheetDivider()
                SettingsRow(stringResource(R.string.repair), onClick = { onDone(); model.repair(vault.id) })
                SheetDivider()
                SettingsRow(stringResource(R.string.export_vault), icon = GfgIcons.Download, onClick = { exporter.launch(null) })
            }
            PillButton(stringResource(R.string.delete_vault), { deleting = true }, Modifier.fillMaxWidth(), kind = PillKind.Danger)
            Spacer(Modifier.height(8.dp))
        }
    }
    if (changing) {
        PasswordChangeDialog(onDone = { password -> changing = false; password?.let { model.changePassword(vault.id, it) } })
    }
    if (deleting) {
        GlassDialog(
            onDismiss = { deleting = false },
            title = stringResource(R.string.delete_vault_title, vault.name),
            text = { Text(stringResource(R.string.delete_vault_hint), style = MaterialTheme.typography.bodyMedium) },
            buttons = {
                PillButton(stringResource(R.string.cancel), { deleting = false }, kind = PillKind.Ghost)
                PillButton(stringResource(R.string.delete_vault), { deleting = false; onDone(); model.deleteVault(vault.id) }, kind = PillKind.Danger)
            },
        )
    }
}

@Composable
private fun SheetGroup(title: String, content: @Composable () -> Unit) {
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Text(title, style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary, modifier = Modifier.padding(start = 16.dp))
        TintedCard(Modifier.fillMaxWidth()) { content() }
    }
}

@Composable
private fun SheetDivider() = HorizontalDivider(Modifier.padding(horizontal = 16.dp), color = GfgTheme.colors.hairline)

@Composable
private fun PasswordChangeDialog(onDone: (String?) -> Unit) {
    var password by rememberSaveable { mutableStateOf("") }
    var confirm by rememberSaveable { mutableStateOf("") }
    val problem = Passwords.blocker(Mode.ENCRYPT, password, confirm, false)
    GlassDialog(
        onDismiss = { onDone(null) },
        title = stringResource(R.string.change_password),
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                PasswordField(password, { password = it }, stringResource(R.string.new_password), last = false)
                StrengthMeter(password)
                PasswordField(confirm, { confirm = it }, stringResource(R.string.password_again), isError = Passwords.mismatch(password, confirm, false))
                if (password.isNotEmpty() && problem.isNotEmpty()) Text(problem, style = MaterialTheme.typography.bodySmall, color = quiet())
            }
        },
        buttons = {
            PillButton(stringResource(R.string.cancel), { onDone(null) }, kind = PillKind.Ghost)
            PillButton(stringResource(R.string.change), { onDone(password) }, enabled = problem.isEmpty())
        },
    )
}

/** A switch with its title and hint, the whole line tappable, for dialogs. */
@Composable
private fun SwitchLine(title: String, hint: String?, checked: Boolean, onChange: (Boolean) -> Unit) {
    Row(Modifier.fillMaxWidth().clip(GfgShapes.field).clickable { onChange(!checked) }.padding(vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.bodyLarge)
            hint?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = quiet()) }
        }
        Spacer(Modifier.width(8.dp))
        GfgSwitch(checked, null)
    }
}
