// VaultActivity.kt - gfgLock's vaults inside another app's task: Media Downloader's Library opens a vault
// here, and Back returns to it. The other app learns nothing: the password is typed here, and the files
// are shown by gfgLock.
//
// Started with Intent("io.github.shahfaisalgfg.gfglock.action.OPEN_VAULT") and InboxProvider.KEY_VAULT_ID, or without an id
// for the list of vaults.

package io.github.shahfaisalgfg.gfglock

import android.os.Bundle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.material3.SnackbarHostState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.fragment.app.FragmentActivity
import androidx.lifecycle.compose.LifecycleResumeEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.gfgroyal.kit.GfgSnackbarHost
import com.gfgroyal.kit.LargeTitleScaffold
import com.gfgroyal.kit.titleScrolledAway
import io.github.shahfaisalgfg.gfglock.inbox.InboxProvider
import io.github.shahfaisalgfg.gfglock.ui.GfgLockTheme
import io.github.shahfaisalgfg.gfglock.ui.OpenWithSheet
import io.github.shahfaisalgfg.gfglock.ui.OriginalsQuestion
import io.github.shahfaisalgfg.gfglock.ui.UnlockDialog
import io.github.shahfaisalgfg.gfglock.ui.VaultSelectionBar
import io.github.shahfaisalgfg.gfglock.ui.VaultsTab
import io.github.shahfaisalgfg.gfglock.ui.VaultsViewModel
import io.github.shahfaisalgfg.gfglock.ui.hexGrid
import io.github.shahfaisalgfg.gfglock.ui.hexGridColor
import io.github.shahfaisalgfg.gfglock.ui.secureWindow
import io.github.shahfaisalgfg.gfglock.ui.selectedText

// A FragmentActivity: the biometric prompt needs one.
class VaultActivity : FragmentActivity() {
    private val model: VaultsViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        val settings = Settings(this)
        secureWindow(window, settings.secureWindows)
        val wanted = intent.getStringExtra(InboxProvider.KEY_VAULT_ID)
        val simple = settings.forceSimpleEffects
        setContent { GfgLockTheme(forceSimpleEffects = simple) { VaultPage(model, wanted, onClose = ::finish) } }
    }
}

/** The vault [wanted], asking for its password while it is locked, or the list when there is none like it. */
@Composable
private fun VaultPage(model: VaultsViewModel, wanted: String?, onClose: () -> Unit) {
    val context = LocalContext.current
    val ui by model.ui.collectAsStateWithLifecycle()
    val vaults by model.vaults.collectAsStateWithLifecycle()
    val vault = vaults.firstOrNull { it.id == wanted && it.available }
    var opened by rememberSaveable { mutableStateOf(false) }
    val snackbar = remember { SnackbarHostState() }
    val list = rememberLazyListState()
    val folder = rememberLazyListState()
    LifecycleResumeEffect(Unit) {
        model.refresh()
        (context.applicationContext as GfgLockApp).session.resume()
        onPauseOrDispose { }
    }
    LaunchedEffect(vault?.open) {
        when {
            vault == null -> Unit
            vault.open -> {
                opened = true
                if (ui.browsing == null) model.browse(vault.id, "")
            }
            opened -> onClose() // locked, here or by its timer
        }
    }
    LaunchedEffect(ui.message) {
        ui.message?.let {
            snackbar.showSnackbar(it)
            model.messageShown()
        }
    }
    val browsing = ui.browsing
    val listCollapsed = list.titleScrolledAway()
    val folderCollapsed = folder.titleScrolledAway()
    LargeTitleScaffold(
        title = browsing?.let { if (it.selecting) selectedText(it) else it.name }.orEmpty(),
        collapsed = if (browsing != null) folderCollapsed else listCollapsed,
        bottomBar = { if (browsing?.selecting == true) VaultSelectionBar(model, browsing) },
        snackbarHost = { GfgSnackbarHost(snackbar) },
    ) { padding ->
        Box(Modifier.fillMaxSize().hexGrid(hexGridColor())) {
            // Behind the password dialog of a wanted vault, the list would only get in the way.
            if (vault == null || browsing != null) VaultsTab(model, list, folder, padding, onClose = if (vault != null) onClose else model::close)
        }
    }
    if (vault != null && !vault.open && !opened && ui.busy == null) UnlockDialog(model, vault, onDone = {}, onCancel = onClose)
    OpenWithSheet(model::say)
    OriginalsQuestion(model, ui.askToRemove)
}
