// MainActivity.kt - the app's single activity: the Files, Vaults, and Settings tabs in the kit's large-title
// scaffold with its floating bar, the file browser, the system pickers, files shared from other apps,
// the dialog a batch runs in, and the window kept out of screenshots when the setting says so.

package io.github.shahfaisalgfg.gfglock

import android.Manifest
import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.annotation.RequiresApi
import androidx.biometric.BiometricManager
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material3.SnackbarHostState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.core.content.IntentCompat
import androidx.core.splashscreen.SplashScreen.Companion.installSplashScreen
import androidx.fragment.app.FragmentActivity
import androidx.lifecycle.compose.LifecycleResumeEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.gfgroyal.kit.FloatingNavBar
import com.gfgroyal.kit.GfgIcons
import com.gfgroyal.kit.GfgMotion
import com.gfgroyal.kit.GfgSnackbarHost
import com.gfgroyal.kit.LargeTitleScaffold
import com.gfgroyal.kit.NavItem
import com.gfgroyal.kit.titleScrolledAway
import io.github.shahfaisalgfg.gfglock.browse.CheckItem
import io.github.shahfaisalgfg.gfglock.browse.Checkup
import io.github.shahfaisalgfg.gfglock.browse.Storage
import io.github.shahfaisalgfg.gfglock.files.BatchHub
import io.github.shahfaisalgfg.gfglock.files.BatchState
import io.github.shahfaisalgfg.gfglock.files.FileSystemDocumentStore
import io.github.shahfaisalgfg.gfglock.files.Mode
import io.github.shahfaisalgfg.gfglock.ui.BatchChoices
import io.github.shahfaisalgfg.gfglock.ui.BatchDialog
import io.github.shahfaisalgfg.gfglock.ui.BrowserSheet
import io.github.shahfaisalgfg.gfglock.ui.BrowserSheets
import io.github.shahfaisalgfg.gfglock.ui.BrowserViewModel
import io.github.shahfaisalgfg.gfglock.ui.Destination
import io.github.shahfaisalgfg.gfglock.ui.FolderActions
import io.github.shahfaisalgfg.gfglock.ui.FolderScreen
import io.github.shahfaisalgfg.gfglock.ui.GfgLockTheme
import io.github.shahfaisalgfg.gfglock.ui.HomeScreen
import io.github.shahfaisalgfg.gfglock.ui.MainViewModel
import io.github.shahfaisalgfg.gfglock.ui.OpenWithSheet
import io.github.shahfaisalgfg.gfglock.ui.OriginalsQuestion
import io.github.shahfaisalgfg.gfglock.ui.PendingFiles
import io.github.shahfaisalgfg.gfglock.ui.SecurityHero
import io.github.shahfaisalgfg.gfglock.ui.SelectionBar
import io.github.shahfaisalgfg.gfglock.ui.SettingsScreen
import io.github.shahfaisalgfg.gfglock.ui.UnlockDialog
import io.github.shahfaisalgfg.gfglock.ui.VaultSelectionBar
import io.github.shahfaisalgfg.gfglock.ui.VaultsTab
import io.github.shahfaisalgfg.gfglock.ui.VaultsViewModel
import io.github.shahfaisalgfg.gfglock.ui.browserStart
import io.github.shahfaisalgfg.gfglock.ui.hexGrid
import io.github.shahfaisalgfg.gfglock.ui.hexGridColor
import io.github.shahfaisalgfg.gfglock.ui.openAccessSettings
import io.github.shahfaisalgfg.gfglock.ui.openItem
import io.github.shahfaisalgfg.gfglock.ui.secureWindow
import io.github.shahfaisalgfg.gfglock.ui.selectedText
import io.github.shahfaisalgfg.gfglock.ui.summary
import io.github.shahfaisalgfg.gfglock.vaults.VaultInfo
import kotlinx.coroutines.launch

private const val SPLASH_FADE_MS = 220L

/** What is at the bottom: the tabs, or what can be done with the files selected. */
private enum class Bar { TABS, FOLDER, VAULT }

// A FragmentActivity: the biometric prompt needs one.
class MainActivity : FragmentActivity() {
    private val model: MainViewModel by viewModels()
    private val vaultsModel: VaultsViewModel by viewModels()
    private val browserModel: BrowserViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        // The launch screen fades into the app's own background instead of cutting to it.
        installSplashScreen().setOnExitAnimationListener { splash ->
            splash.view.animate().alpha(0f).setDuration(SPLASH_FADE_MS).withEndAction(splash::remove)
        }
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        // Before the first frame, so not even the recent apps thumbnail shows the screen.
        secureWindow(window, Settings(this).secureWindows)
        if (savedInstanceState == null) receive(intent)
        setContent {
            val home by model.state.collectAsStateWithLifecycle()
            LaunchedEffect(home.secureWindows) { secureWindow(window, home.secureWindows) }
            GfgLockTheme(forceSimpleEffects = home.forceSimpleEffects) { App(model, vaultsModel, browserModel) }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        receive(intent)
    }

    /** Files shared from another app ("Send to gfgLock"). */
    private fun receive(intent: Intent?) {
        val uris = when (intent?.action) {
            Intent.ACTION_SEND -> listOfNotNull(IntentCompat.getParcelableExtra(intent, Intent.EXTRA_STREAM, Uri::class.java))
            Intent.ACTION_SEND_MULTIPLE -> IntentCompat.getParcelableArrayListExtra(intent, Intent.EXTRA_STREAM, Uri::class.java).orEmpty()
            else -> emptyList()
        }
        model.shared(uris)
    }
}

@Composable
private fun App(model: MainViewModel, vaultsModel: VaultsViewModel, browserModel: BrowserViewModel) {
    var tab by rememberSaveable { mutableIntStateOf(0) }
    val context = LocalContext.current
    val vaultsUi by vaultsModel.ui.collectAsStateWithLifecycle()
    val vaults by vaultsModel.vaults.collectAsStateWithLifecycle()
    val home by model.state.collectAsStateWithLifecycle()
    val browser by browserModel.ui.collectAsStateWithLifecycle()
    val batch by BatchHub.state.collectAsStateWithLifecycle()
    val snackbar = remember { SnackbarHostState() }
    val encryptPicker = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { model.picked(Mode.ENCRYPT, it) }
    val decryptPicker = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { model.picked(Mode.DECRYPT, it) }
    val folderPicker = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { model.folderChosen(it) }
    val addFolderPicker = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { browserModel.addFolder(it) }
    val legacyAccess = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { browserModel.refresh() }
    val notifications = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { }
    val filesList = rememberLazyListState()
    val folderList = rememberLazyListState()
    val vaultList = rememberLazyListState()
    val vaultBrowser = rememberLazyListState()
    val settingsScroll = rememberScrollState()
    val scope = rememberCoroutineScope()
    var unlockFor by remember { mutableStateOf<VaultInfo?>(null) }
    var said by remember { mutableStateOf<String?>(null) }

    // The notifications show a running batch and any unlocked vault with its Lock button.
    LaunchedEffect(Unit) {
        if (Build.VERSION.SDK_INT >= 33) notifications.launch(Manifest.permission.POST_NOTIFICATIONS)
    }
    // Back from the system's All files access page (or any other app): read the access again.
    LifecycleResumeEffect(Unit) {
        browserModel.refresh()
        vaultsModel.refresh()
        (context.applicationContext as GfgLockApp).session.resume()
        onPauseOrDispose { }
    }
    // A batch that worked closes its dialog and says so; one that didn't says why in the dialog.
    LaunchedEffect(batch) {
        val finished = (batch as? BatchState.Finished)?.takeIf { it.wentWell } ?: return@LaunchedEffect
        said = finished.summary(context.resources)
        BatchHub.dismiss()
    }
    // Files added to a vault can be gone from the folder shown.
    LaunchedEffect(vaultsUi.busy) { if (vaultsUi.busy == null) browserModel.reload() }
    LaunchedEffect(said) {
        said?.let {
            snackbar.showSnackbar(it)
            said = null
        }
    }
    listOf(vaultsUi.message to vaultsModel::messageShown, home.message to model::messageShown, browser.message to browserModel::messageShown)
        .forEach { (message, shown) ->
            LaunchedEffect(message) {
                message?.let {
                    snackbar.showSnackbar(it)
                    shown()
                }
            }
        }

    /** All files access: the system page on Android 11 and newer, the permissions before. */
    val allowAccess = {
        if (Build.VERSION.SDK_INT >= 30) {
            openAccessSettings(context)
        } else {
            legacyAccess.launch(Storage.LEGACY_PERMISSIONS)
        }
    }
    val folderActions = FolderActions(offer = model::offer, addToVault = { browserModel.show(BrowserSheet.AddToVault(it)) },
        open = { openItem(context, browserModel, it) })

    val tabs = listOf(
        NavItem(stringResource(R.string.tab_files), GfgIcons.File),
        NavItem(stringResource(R.string.tab_vaults), GfgIcons.Lock),
        NavItem(stringResource(R.string.tab_settings), GfgIcons.Settings),
    )
    val browsing = vaultsUi.browsing
    val folderOpen = tab == 0 && browser.browsing
    val filesCollapsed = filesList.titleScrolledAway()
    val folderCollapsed = folderList.titleScrolledAway()
    val vaultsCollapsed = vaultList.titleScrolledAway()
    val browserCollapsed = vaultBrowser.titleScrolledAway()
    val settingsCollapsed = settingsScroll.titleScrolledAway()
    BackHandler(folderOpen) { browserModel.up() }
    LargeTitleScaffold(
        title = when {
            tab == 1 && browsing != null -> if (browsing.selecting) selectedText(browsing) else browsing.name
            folderOpen && browser.selecting -> selectedText(browser)
            folderOpen -> browser.trail.last().label
            else -> "" // the bar below names the tabs
        },
        collapsed = when {
            folderOpen -> folderCollapsed
            tab == 0 -> filesCollapsed
            tab == 2 -> settingsCollapsed
            browsing != null -> browserCollapsed
            else -> vaultsCollapsed
        },
        bottomBar = {
            // While files are selected, what can be done with them takes the tabs' place.
            AnimatedContent(
                targetState = if (folderOpen && browser.selecting) Bar.FOLDER else if (tab == 1 && browsing?.selecting == true) Bar.VAULT else Bar.TABS,
                transitionSpec = { fadeIn(GfgMotion.fade()) togetherWith fadeOut(GfgMotion.fade()) },
                label = "bar",
            ) { bar ->
                when (bar) {
                    Bar.FOLDER -> SelectionBar(browserModel, browser, folderActions)
                    Bar.VAULT -> browsing?.let { VaultSelectionBar(vaultsModel, it) }
                    Bar.TABS -> FloatingNavBar(tabs, tab, onSelect = { chosen ->
                        // The tab already shown goes back to its start: out of an open folder or vault, or to the top.
                        if (chosen != tab) tab = chosen
                        else if (folderOpen) browserModel.close()
                        else if (tab == 1 && browsing != null) vaultsModel.close()
                        else scope.launch {
                            when (tab) {
                                0 -> filesList.animateScrollToItem(0)
                                1 -> vaultList.animateScrollToItem(0)
                                else -> settingsScroll.animateScrollTo(0)
                            }
                        }
                    })
                }
            }
        },
        snackbarHost = { GfgSnackbarHost(snackbar) },
    ) { padding ->
        // gfgLock's texture: a faint hex grid over the aurora, under everything else.
        Box(Modifier.fillMaxSize().hexGrid(hexGridColor())) {
            AnimatedContent(
                targetState = tab,
                transitionSpec = { fadeIn(GfgMotion.fade()) togetherWith fadeOut(GfgMotion.fade()) },
                label = "tab",
            ) { shown ->
                when (shown) {
                    0 -> if (browser.browsing) {
                        FolderScreen(browserModel, browser, folderActions, folderList, padding)
                    } else {
                        HomeScreen(
                            listState = filesList,
                            contentPadding = padding,
                            onEncrypt = { encryptPicker.launch(arrayOf("*/*")) },
                            onDecrypt = { decryptPicker.launch(arrayOf("*/*")) },
                            status = { modifier ->
                                SecurityHero(vaults, vaultsModel::openStatus, browser.encryptedSeen, home.algorithm, home.secureWindows,
                                    onLockAll = vaultsModel::lockAll, modifier = modifier)
                            },
                            browser = {
                                browserStart(browser, browserModel::open, browserModel::removeFolder, allowAccess,
                                    { addFolderPicker.launch(null) }, { browserModel.openRecent(it, model::offer) })
                            },
                        )
                    }
                    1 -> VaultsTab(vaultsModel, vaultList, vaultBrowser, padding)
                    else -> {
                        val biometric = BiometricManager.from(context)
                            .canAuthenticate(BiometricManager.Authenticators.BIOMETRIC_STRONG) == BiometricManager.BIOMETRIC_SUCCESS
                        val fixInVaults = stringResource(R.string.checkup_fix_in_vaults)
                        SettingsScreen(
                            model, home, settingsScroll, padding,
                            fileAccess = stringResource(when {
                                browser.access -> R.string.file_access_all
                                browser.locations.isNotEmpty() -> R.string.file_access_added
                                else -> R.string.file_access_off
                            }),
                            onFileAccess = allowAccess,
                            onChooseFolder = { folderPicker.launch(null) },
                            checks = Checkup.run(vaults, Settings(context).recoverySaved, biometric, home.secureWindows),
                            onFix = { item ->
                                if (item == CheckItem.SCREENSHOTS) {
                                    model.setSecureWindows(true)
                                } else {
                                    tab = 1
                                    vaultsModel.say(fixInVaults)
                                }
                            },
                        )
                    }
                }
            }
        }
    }

    BrowserSheets(browserModel, browser, folderActions, vaults) { vault, items ->
        browserModel.vaultFiles(items) { files -> if (!vaultsModel.addFilesTo(vault.id, files)) unlockFor = vault }
    }
    OpenWithSheet(vaultsModel::say)
    OriginalsQuestion(vaultsModel, vaultsUi.askToRemove)
    unlockFor?.let { vault ->
        UnlockDialog(vaultsModel, vault, onDone = { unlockFor = null }, onCancel = { vaultsModel.dropPendingAdd(); unlockFor = null })
    }
    val pending = home.pending
    val choices = pending?.let {
        val beside = it.sources.all { source -> FileSystemDocumentStore.fileOrNull(source.id) != null || source.folder != null }
        BatchChoices(
            home = when {
                beside -> Destination.SAME_FOLDER
                Storage.downloadFolder(context) != null -> Destination.DOWNLOAD
                else -> null
            },
            folderName = home.folderName,
            onPickFolder = { folderPicker.launch(null) },
            canDelete = it.sources.any { source -> source.canDelete },
            deleteByDefault = home.deleteOriginals,
        )
    }
    BatchDialog(
        pending, choices, batch,
        onStart = model::start,
        onCancel = model::cancelPending,
        onStop = BatchHub::requestStop,
        onRetry = { finished ->
            BatchHub.dismiss()
            model.offer(PendingFiles(finished.mode, finished.failed))
        },
        onClose = BatchHub::dismiss,
    )
}
