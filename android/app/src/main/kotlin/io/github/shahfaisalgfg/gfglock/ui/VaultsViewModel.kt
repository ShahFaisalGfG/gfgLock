// VaultsViewModel.kt - the Vaults tab: the list, unlocking, browsing one vault, and the work done
// on it (each step off the main thread, one at a time).

package io.github.shahfaisalgfg.gfglock.ui

import android.app.Application
import android.net.Uri
import android.provider.DocumentsContract
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import io.github.shahfaisalgfg.gfglock.GfgLockApp
import io.github.shahfaisalgfg.gfglock.Settings
import io.github.shahfaisalgfg.gfglock.browse.PictureCache
import io.github.shahfaisalgfg.gfglock.browse.Storage
import io.github.shahfaisalgfg.gfglock.files.SafDocumentStore
import io.github.shahfaisalgfg.gfglock.files.SafFolder
import io.github.shahfaisalgfg.gfglock.format.FileNames
import io.github.shahfaisalgfg.gfglock.format.GfgLockException
import io.github.shahfaisalgfg.gfglock.format.vault.Entry
import io.github.shahfaisalgfg.gfglock.vaults.BiometricKeys
import io.github.shahfaisalgfg.gfglock.vaults.RecoveryKey
import io.github.shahfaisalgfg.gfglock.vaults.VaultDocumentsProvider
import io.github.shahfaisalgfg.gfglock.vaults.VaultInfo
import io.github.shahfaisalgfg.gfglock.vaults.VaultLocation
import io.github.shahfaisalgfg.gfglock.vaults.VaultStore
import java.io.IOException
import javax.crypto.Cipher
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** The vault being browsed: its id, the folder shown, and that folder's entries. */
data class Browsing(val id: String, val name: String, val path: String, val entries: List<Entry>)

data class VaultsUi(
    val busy: String? = null,
    val browsing: Browsing? = null,
    val recoveryKey: RecoveryKey? = null, // shown once
    val message: String? = null,
)

class VaultsViewModel(application: Application) : AndroidViewModel(application) {
    private val app = application as GfgLockApp
    val store: VaultStore = app.vaults
    val biometric = BiometricKeys(application)
    private val settings = Settings(application)
    private val mutable = MutableStateFlow(VaultsUi())
    val ui: StateFlow<VaultsUi> = mutable.asStateFlow()
    val vaults: StateFlow<List<VaultInfo>> = store.vaults

    /** Run one step off the main thread, showing [label] meanwhile and its failure as a message. */
    private fun work(label: String, step: suspend () -> Unit) {
        if (mutable.value.busy != null) return
        mutable.update { it.copy(busy = label) }
        viewModelScope.launch {
            try {
                withContext(Dispatchers.IO) { step() }
            } catch (error: GfgLockException) {
                say(error.message ?: "That didn't work")
            } catch (error: IOException) {
                say("Couldn't read or save: ${error.message}")
            } catch (error: OutOfMemoryError) {
                say("Not enough memory to open this vault")
            } catch (error: SecurityException) {
                say("No access to this folder")
            } finally {
                mutable.update { it.copy(busy = null) }
                if (mutable.value.browsing?.let { store.opened(it.id) } == null) mutable.update { it.copy(browsing = null) }
                reload()
            }
        }
    }

    fun say(message: String) = mutable.update { it.copy(message = message) }

    fun messageShown() = mutable.update { it.copy(message = null) }

    private suspend fun reload() {
        val current = mutable.value.browsing ?: return
        val open = store.opened(current.id) ?: return
        val entries = withContext(Dispatchers.IO) { open.vault.index.children(current.path) }
        mutable.update { it.copy(browsing = current.copy(entries = entries)) }
    }

    // ── The list ─────────────────────────────────────────────────────

    fun create(name: String, password: String, takesLockedFiles: Boolean) = work("Making the vault") {
        val (id, recovery) = store.create(name, password, takesLockedFiles, settings.keySetting.params)
        val info = store.info(id)!!
        mutable.update { it.copy(recoveryKey = RecoveryKey(id, info.name, recovery)) }
        browse(id, "")
    }

    fun recoveryKeyShown() = mutable.update { it.copy(recoveryKey = null) }

    fun unlock(id: String, secret: String, recovery: Boolean) = work("Unlocking") {
        store.unlock(id, secret, recovery)?.let(::say)
        val info = store.info(id)
        if (info?.biometric == true) store.opened(id)?.let { biometric.store(id, it.vault.masterKey) }
        browse(id, "")
        addPending(id)
    }

    /** After the biometric prompt accepted [cipher]. */
    fun unlockWithBiometric(id: String, cipher: Cipher) = work("Unlocking") {
        store.unlockWithKey(id, biometric.unwrap(id, cipher))?.let(::say)
        browse(id, "")
        addPending(id)
    }

    /** Lock every open vault (the status hero's Lock now). */
    fun lockAll() {
        store.lockAll()
        mutable.update { it.copy(browsing = null) }
    }

    /** The open vaults for the status hero, read without counting as activity. */
    fun openStatus(): List<OpenVaultStatus> = store.openVaults().mapNotNull { (id, open) ->
        store.info(id)?.let { OpenVaultStatus(it.name, it.autoLockMinutes, open.lastActivity) }
    }

    fun lock(id: String) {
        store.lock(id)
        mutable.update { if (it.browsing?.id == id) it.copy(browsing = null) else it }
    }

    /** Back in the app: lock what is due, and look for vaults again (file access may have changed, or a folder been copied in). */
    fun refresh() {
        viewModelScope.launch {
            withContext(Dispatchers.IO) {
                store.lockIdle()
                store.search()
            }
        }
    }

    /** Add the vault in a picked folder: where it is when gfgLock can use that folder, else a copy of it. */
    fun import(tree: Uri) = work("Adding the vault") {
        val folder = if (Storage.hasAccess(app)) VaultLocation.folderOf(app, tree) else null
        if (folder != null) store.addInPlace(folder) else store.adopt { target -> TreeCopy(app.contentResolver).copyIn(tree, target) }
        say("Vault added")
    }

    /** Move [ids] to the vault location, where an uninstall leaves them. */
    fun move(ids: List<String>) = work(if (ids.size == 1) "Moving the vault" else "Moving vaults") {
        mutable.update { it.copy(browsing = null) }
        ids.forEach(store::move)
        say("Moved to ${VaultLocation.label(app, VaultLocation.current(app))}")
    }

    /** True when a vault isn't in the vault location, so it can be moved there. */
    fun canMove(vault: VaultInfo): Boolean = vault.folder.parentFile != VaultLocation.current(app)

    /** Where a vault is kept, for its card and its settings. */
    fun locationOf(vault: VaultInfo): String = VaultLocation.label(app, vault.folder.parentFile ?: vault.folder)

    // ── One vault ────────────────────────────────────────────────────

    fun browse(id: String, path: String) {
        val open = store.opened(id) ?: return
        mutable.update { it.copy(browsing = Browsing(id, open.vault.name, path, open.vault.index.children(path))) }
    }

    fun close() = mutable.update { it.copy(browsing = null) }

    /** Up one folder; false at the vault's top. */
    fun up(): Boolean {
        val current = mutable.value.browsing ?: return false
        if (current.path.isEmpty()) return false
        browse(current.id, current.path.substringBeforeLast('/', ""))
        return true
    }

    /** Add picked files to the folder being browsed. */
    fun addFiles(uris: List<Uri>) {
        val current = mutable.value.browsing ?: return
        work(addingLabel(uris)) { addNow(current.id, current.path, uris) }
    }

    /**
     * Add files from the file browser to the top of vault [id]. Returns false when the vault is
     * locked: the files then wait, and are added once that vault is unlocked.
     */
    fun addFilesTo(id: String, uris: List<Uri>): Boolean {
        if (store.opened(id) == null) {
            pendingAdd = id to uris
            return false
        }
        pendingAdd = null
        work(addingLabel(uris)) {
            addNow(id, "", uris)
            say("Added ${uris.size} file${if (uris.size == 1) "" else "s"} to ${store.info(id)?.name ?: "the vault"}")
        }
        return true
    }

    /** Files waiting for their vault to be unlocked: the vault's id and the files. */
    private var pendingAdd: Pair<String, List<Uri>>? = null

    /** Forget files waiting for an unlock (the user backed out). */
    fun dropPendingAdd() {
        pendingAdd = null
    }

    private fun addingLabel(uris: List<Uri>) = "Adding ${uris.size} file${if (uris.size == 1) "" else "s"}"

    private fun addNow(id: String, path: String, uris: List<Uri>) {
        val resolver = getApplication<Application>().contentResolver
        val open = store.opened(id) ?: return
        for (uri in uris) {
            val source = SafDocumentStore.describe(resolver, uri)
            val time = (source.lastModifiedMs.takeIf { it > 0 } ?: System.currentTimeMillis()) * 1_000_000
            val dest = if (path.isEmpty()) source.name else "$path/${source.name}"
            resolver.openInputStream(uri)?.use { open.vault.addFile(it, dest, time, time, size = source.size) }
                ?: throw IOException("${source.name} can't be opened")
            open.touch()
        }
    }

    /** Add the files waiting for vault [id], now that it is unlocked. */
    private fun addPending(id: String) {
        val (vault, uris) = pendingAdd?.takeIf { it.first == id } ?: return
        pendingAdd = null
        addNow(vault, "", uris)
        say("Added ${uris.size} file${if (uris.size == 1) "" else "s"} to ${store.info(vault)?.name ?: "the vault"}")
    }

    fun newFolder(name: String) {
        val current = mutable.value.browsing ?: return
        work("Making the folder") {
            store.opened(current.id)?.vault?.makeFolder(if (current.path.isEmpty()) name else "${current.path}/$name")
        }
    }

    fun rename(entry: Entry, name: String) {
        val current = mutable.value.browsing ?: return
        work("Renaming") {
            val parent = entry.parent
            store.opened(current.id)?.vault?.rename(entry.path, if (parent.isEmpty()) name else "$parent/$name")
        }
    }

    fun delete(entry: Entry) {
        val current = mutable.value.browsing ?: return
        work("Deleting") { store.opened(current.id)?.vault?.remove(entry.path) }
    }

    /** Decrypt a copy of a file into the Files tab's output folder. */
    fun export(entry: Entry) {
        val current = mutable.value.browsing ?: return
        val tree = settings.outputTree ?: return say("Choose a save folder in Settings first")
        val resolver = getApplication<Application>().contentResolver
        work("Exporting ${entry.name}") {
            val open = store.opened(current.id) ?: return@work
            val output = SafFolder(resolver, tree)
            val taken = output.namesInOutput()
            val document = output.createOutput(FileNames.uniqueName(entry.name) { it in taken })
            try {
                output.openOutput(document).use { open.vault.export(entry.path, it) }
            } catch (error: Exception) {
                runCatching { output.delete(document) }
                throw error
            }
            say("${entry.name} was saved as ${document.name}")
        }
    }

    /** The content:// address a file in vault [id] is read through (decrypted as it is read). */
    fun documentUri(id: String, entry: Entry): Uri = DocumentsContract.buildDocumentUri(VaultDocumentsProvider.AUTHORITY, "$id:${entry.path}")

    /** Where the pictures of vault [id]'s files are kept until it locks. */
    fun pictures(id: String): PictureCache = store.opened(id)?.pictures ?: PictureCache()

    // ── Vault settings ───────────────────────────────────────────────

    fun setAutoLock(id: String, minutes: Int) = store.setAutoLock(id, minutes)

    fun setLockOnScreenOff(id: String, on: Boolean) = store.setLockOnScreenOff(id, on)

    fun setCloseFiles(id: String, on: Boolean) = store.setCloseFiles(id, on)

    /** Turn biometric unlock on (the vault is unlocked, so its key is at hand) or off. */
    fun setBiometric(id: String, on: Boolean) {
        if (on) {
            val open = store.opened(id) ?: return say("Unlock the vault first")
            try {
                biometric.store(id, open.vault.masterKey)
            } catch (error: java.security.GeneralSecurityException) {
                return say("Biometric unlock isn't available: ${error.message}")
            }
        } else {
            biometric.forget(id)
        }
        store.setBiometric(id, on)
    }

    fun setTakesLockedFiles(id: String, on: Boolean) = work("Updating the vault") {
        store.opened(id)?.vault?.setTakesLockedFiles(on)
        store.refresh()
    }

    fun changePassword(id: String, password: String) = work("Changing the password") {
        val open = store.opened(id) ?: return@work
        open.vault.changePassword(password, store.argon2, settings.keySetting.params)
        if (store.info(id)?.biometric == true) biometric.store(id, open.vault.masterKey)
        say("Password changed")
    }

    fun newRecoveryKey(id: String) = work("Making a new recovery key") {
        val open = store.opened(id) ?: return@work
        mutable.update { it.copy(recoveryKey = RecoveryKey(id, open.vault.name, open.vault.newRecoveryKey())) }
    }

    fun repair(id: String) = work("Repairing") {
        val (found, bad) = store.opened(id)?.vault?.repair() ?: return@work
        say(if (bad == 0) "Found $found files" else "Found $found files; $bad couldn't be read")
    }

    fun exportVault(id: String, tree: Uri) = work("Copying the vault out") {
        val info = store.info(id) ?: return@work
        store.opened(id)?.vault?.index?.save()
        TreeCopy(app.contentResolver).copyOut(info.folder, tree)
        say("${info.name} exported")
    }

    /** Take a vault that can't be found off the list; its files aren't touched. */
    fun forgetVault(id: String) = work("Removing") { store.forget(id) }

    fun deleteVault(id: String) = work("Deleting the vault") {
        biometric.forget(id)
        store.delete(id)
        mutable.update { it.copy(browsing = null) }
    }
}
