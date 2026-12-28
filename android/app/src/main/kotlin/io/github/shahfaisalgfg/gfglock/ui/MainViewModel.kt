// MainViewModel.kt - the home screen's state: the options, the files waiting for a password, and
// starting a batch.

package io.github.shahfaisalgfg.gfglock.ui

import android.app.Application
import android.content.Intent
import android.net.Uri
import android.provider.DocumentsContract
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import io.github.shahfaisalgfg.gfglock.KeySetting
import io.github.shahfaisalgfg.gfglock.Settings
import io.github.shahfaisalgfg.gfglock.browse.Storage
import io.github.shahfaisalgfg.gfglock.files.BatchHub
import io.github.shahfaisalgfg.gfglock.files.BatchRequest
import io.github.shahfaisalgfg.gfglock.files.CryptoService
import io.github.shahfaisalgfg.gfglock.files.Mode
import io.github.shahfaisalgfg.gfglock.files.SharedFiles
import io.github.shahfaisalgfg.gfglock.files.SourceFile
import io.github.shahfaisalgfg.gfglock.format.Algorithm
import io.github.shahfaisalgfg.gfglock.format.FileNames
import io.github.shahfaisalgfg.gfglock.updates.AppUpdates
import io.github.shahfaisalgfg.gfglock.updates.UpdateState
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** Files that wait for a password. */
data class PendingFiles(val mode: Mode, val sources: List<SourceFile>)

/** Where a batch's results go: next to the originals, to Download/gfgLock, or to a folder the user chose. */
enum class Destination { SAME_FOLDER, DOWNLOAD, FOLDER }

data class HomeState(
    val folderName: String? = null,
    val algorithm: Algorithm = Algorithm.GCM,
    val keySetting: KeySetting = KeySetting.STANDARD,
    val deleteOriginals: Boolean = true,
    val removeOriginals: Boolean = true,
    val forceSimpleEffects: Boolean = false,
    val secureWindows: Boolean = true,
    val pending: PendingFiles? = null,
    val message: String? = null,
    val update: UpdateState = UpdateState.Idle,
)

class MainViewModel(application: Application) : AndroidViewModel(application) {
    private val settings = Settings(application)
    private val mutableState = MutableStateFlow(HomeState())
    val state: StateFlow<HomeState> = mutableState.asStateFlow()

    init {
        mutableState.update {
            it.copy(folderName = settings.outputTree?.let(::folderName), algorithm = settings.algorithm,
                keySetting = settings.keySetting, deleteOriginals = settings.deleteOriginals, removeOriginals = settings.removeOriginals,
                forceSimpleEffects = settings.forceSimpleEffects, secureWindows = settings.secureWindows)
        }
    }

    /** Files from the picker, for [mode]. */
    fun picked(mode: Mode, uris: List<Uri>) {
        if (uris.isNotEmpty()) describe(uris) { sources -> PendingFiles(mode, sources) }
    }

    /** Files from the share sheet: decrypted when every one is a gfgLock file, else encrypted. */
    fun shared(uris: List<Uri>) {
        if (uris.isEmpty()) return
        describe(uris) { sources ->
            PendingFiles(if (sources.all { FileNames.isEncryptedName(it.name) }) Mode.DECRYPT else Mode.ENCRYPT, sources)
        }
    }

    private fun describe(uris: List<Uri>, pending: (List<SourceFile>) -> PendingFiles) {
        if (BatchHub.busy) {
            mutableState.update { it.copy(message = "Another batch is running") }
            return
        }
        viewModelScope.launch {
            val sources = withContext(Dispatchers.IO) { uris.distinct().map { SharedFiles.describe(getApplication(), it) } }
            mutableState.update { it.copy(pending = pending(sources)) }
        }
    }

    /** Files the browser gathered, waiting for the password. */
    fun offer(pending: PendingFiles) {
        if (BatchHub.busy) {
            mutableState.update { it.copy(message = "Another batch is running") }
            return
        }
        mutableState.update { it.copy(pending = pending) }
    }

    /** The output folder the user chose (null when they backed out). */
    fun folderChosen(tree: Uri?) {
        if (tree == null) return
        val resolver = getApplication<Application>().contentResolver
        resolver.takePersistableUriPermission(tree, Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION)
        releaseFolder(except = tree)
        settings.outputTree = tree
        mutableState.update { it.copy(folderName = folderName(tree)) }
    }

    /** Put results next to their originals again. */
    fun useSameFolder() {
        releaseFolder(except = null)
        settings.outputTree = null
        mutableState.update { it.copy(folderName = null) }
    }

    /** Give back the output folder's permission, unless it is [except] or a folder added to the browser. */
    private fun releaseFolder(except: Uri?) {
        val old = settings.outputTree?.takeIf { it != except && it !in settings.addedFolders } ?: return
        runCatching {
            getApplication<Application>().contentResolver
                .releasePersistableUriPermission(old, Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION)
        }
    }

    fun cancelPending() = mutableState.update { it.copy(pending = null) }

    /** Start the waiting files with this password; results go to [destination], and [deleteOriginals] deletes the originals. */
    fun start(password: String, destination: Destination, deleteOriginals: Boolean) {
        val pending = mutableState.value.pending ?: return
        val tree = if (destination == Destination.FOLDER) settings.outputTree ?: return else null
        val dir = if (destination == Destination.DOWNLOAD) Storage.downloadFolder(getApplication()) ?: return else null
        val options = settings.batchOptions().copy(deleteOriginals = deleteOriginals)
        if (BatchHub.submit(BatchRequest(pending.mode, pending.sources, password, options, tree, dir))) {
            CryptoService.start(getApplication())
            mutableState.update { it.copy(pending = null) }
        }
    }

    fun setAlgorithm(algorithm: Algorithm) {
        settings.algorithm = algorithm
        mutableState.update { it.copy(algorithm = algorithm) }
    }

    fun setKeySetting(setting: KeySetting) {
        settings.keySetting = setting
        mutableState.update { it.copy(keySetting = setting) }
    }

    fun setDeleteOriginals(on: Boolean) {
        settings.deleteOriginals = on
        mutableState.update { it.copy(deleteOriginals = on) }
    }

    fun setRemoveOriginals(on: Boolean) {
        settings.removeOriginals = on
        mutableState.update { it.copy(removeOriginals = on) }
    }

    fun setForceSimpleEffects(on: Boolean) {
        settings.forceSimpleEffects = on
        mutableState.update { it.copy(forceSimpleEffects = on) }
    }

    fun setSecureWindows(on: Boolean) {
        settings.secureWindows = on
        mutableState.update { it.copy(secureWindows = on) }
    }

    /** Ask GitHub for a newer version (Settings > About). */
    fun checkForUpdates() {
        if (mutableState.value.update == UpdateState.Checking) return
        mutableState.update { it.copy(update = UpdateState.Checking) }
        viewModelScope.launch {
            val found = AppUpdates.check()
            mutableState.update { it.copy(update = found) }
        }
    }

    fun say(message: String) = mutableState.update { it.copy(message = message) }

    fun messageShown() = mutableState.update { it.copy(message = null) }

    private fun folderName(tree: Uri): String {
        val folder = DocumentsContract.buildDocumentUriUsingTree(tree, DocumentsContract.getTreeDocumentId(tree))
        return runCatching {
            getApplication<Application>().contentResolver
                .query(folder, arrayOf(DocumentsContract.Document.COLUMN_DISPLAY_NAME), null, null, null)
                ?.use { if (it.moveToFirst()) it.getString(0) else null }
        }.getOrNull() ?: DocumentsContract.getTreeDocumentId(tree).substringAfterLast(':').ifEmpty { "Folder" }
    }
}
