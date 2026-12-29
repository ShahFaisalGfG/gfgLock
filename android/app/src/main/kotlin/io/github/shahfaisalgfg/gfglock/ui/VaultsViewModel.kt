// VaultsViewModel.kt - the Vaults tab: the list, unlocking, browsing one vault, and the work done
// on it (each step off the main thread, one at a time).

package io.github.shahfaisalgfg.gfglock.ui

import android.app.Application
import android.media.MediaScannerConnection
import android.net.Uri
import android.os.Build
import android.provider.DocumentsContract
import androidx.core.net.toUri
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import io.github.shahfaisalgfg.gfglock.GfgLockApp
import io.github.shahfaisalgfg.gfglock.Settings
import io.github.shahfaisalgfg.gfglock.browse.FileKind
import io.github.shahfaisalgfg.gfglock.browse.Item
import io.github.shahfaisalgfg.gfglock.browse.Listing
import io.github.shahfaisalgfg.gfglock.browse.PictureCache
import io.github.shahfaisalgfg.gfglock.browse.Show
import io.github.shahfaisalgfg.gfglock.browse.SortBy
import io.github.shahfaisalgfg.gfglock.browse.Storage
import io.github.shahfaisalgfg.gfglock.files.FileSystemDocumentStore
import io.github.shahfaisalgfg.gfglock.files.MediaOriginals
import io.github.shahfaisalgfg.gfglock.files.OutputFolder
import io.github.shahfaisalgfg.gfglock.files.SafDocumentStore
import io.github.shahfaisalgfg.gfglock.files.SafFolder
import io.github.shahfaisalgfg.gfglock.files.SourceChangedException
import io.github.shahfaisalgfg.gfglock.files.SourceFile
import io.github.shahfaisalgfg.gfglock.files.sentence
import io.github.shahfaisalgfg.gfglock.format.FileNames
import io.github.shahfaisalgfg.gfglock.format.GfgLockException
import io.github.shahfaisalgfg.gfglock.format.vault.Entry
import io.github.shahfaisalgfg.gfglock.vaults.BiometricKeys
import io.github.shahfaisalgfg.gfglock.vaults.OpenVault
import io.github.shahfaisalgfg.gfglock.vaults.RecoveryKey
import io.github.shahfaisalgfg.gfglock.vaults.VaultDocumentsProvider
import io.github.shahfaisalgfg.gfglock.vaults.VaultFolders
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

/**
 * The vault being browsed: its id, the folder [path] shown, and what is shown of it. [entries] are the vault's
 * own, by the ids of [shown]. With a [kind], every video, song, or picture under the folder shows as one list.
 */
data class Browsing(
    val id: String,
    val name: String,
    val path: String,
    val kind: FileKind? = null,
    val entries: Map<String, Entry> = emptyMap(),
    val loading: Boolean = true,
    override val shown: List<Item> = emptyList(),
    override val sort: SortBy = SortBy.NAME,
    override val grid: Boolean = false,
    override val showHidden: Boolean = false,
    override val searchOpen: Boolean = false,
    override val query: String = "",
    override val selected: Set<String> = emptySet(),
) : FolderLook {
    val selectedEntries: List<Entry> get() = shown.filter { it.id in selected }.mapNotNull { entries[it.id] }

    /** True when [other] lists the same files in the same order. */
    fun listsAs(other: Browsing): Boolean = id == other.id && path == other.path && kind == other.kind && sort == other.sort &&
        showHidden == other.showHidden && query == other.query
}

/** A file on its way into a vault, and the [folder] it goes to there, inside the one shown. */
data class ForVault(val uri: Uri, val folder: String = "")

data class VaultsUi(
    val busy: String? = null,
    val browsing: Browsing? = null,
    val recoveryKey: RecoveryKey? = null, // shown once
    val message: String? = null,
    val askToRemove: List<Uri> = emptyList(), // originals only Android can let the app delete
)

class VaultsViewModel(application: Application) : AndroidViewModel(application), FolderControls {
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
                say(error.sentence().ifEmpty { "That didn't work" })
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

    /** Read the folder shown again. */
    private fun reload() {
        val wanted = mutable.value.browsing ?: return
        val open = store.opened(wanted.id) ?: return
        viewModelScope.launch {
            val (shown, entries) = withContext(Dispatchers.Default) {
                val byId = HashMap<String, Entry>()
                // A search looks in the subfolders too: the whole tree is in memory.
                val items = Listing.ofVault(open.vault.index.all(), wanted.path, deep = wanted.kind != null || wanted.query.isNotBlank(), wanted.kind) { entry ->
                    documentUri(wanted.id, entry).toString().also { byId[it] = entry }
                }
                Listing.arrange(items, wanted.sort, Show.ALL, wanted.showHidden, wanted.query) to byId
            }
            change { now ->
                if (!now.listsAs(wanted)) return@change now
                now.copy(shown = shown, entries = entries, loading = false, selected = now.selected intersect shown.map(Item::id).toSet())
            }
        }
    }

    private fun change(edit: (Browsing) -> Browsing) = mutable.update { ui -> ui.copy(browsing = ui.browsing?.let(edit)) }

    // ── The list ─────────────────────────────────────────────────────

    fun create(name: String, password: String, takesLockedFiles: Boolean) = work("Making the vault") {
        val (id, recovery) = store.create(name, password, takesLockedFiles, settings.keySetting.params)
        val info = store.info(id)!!
        mutable.update { it.copy(recoveryKey = RecoveryKey(id, info.name, recovery)) }
        browse(id, "")
    }

    fun recoveryKeyShown() = mutable.update { it.copy(recoveryKey = null) }

    /** Unlock with the password or the recovery key; [onRefused] gets the reason when the vault stays locked. */
    fun unlock(id: String, secret: String, recovery: Boolean, onRefused: (String) -> Unit) = work("Unlocking") {
        try {
            store.unlock(id, secret, recovery)?.let(::say)
        } catch (error: GfgLockException) {
            withContext(Dispatchers.Main) { onRefused(error.sentence()) }
            return@work
        }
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
        mutable.update {
            it.copy(browsing = Browsing(id, open.vault.name, path, sort = settings.vaultSort, grid = settings.vaultGrid, showHidden = settings.showHidden))
        }
        reload()
    }

    fun close() = mutable.update { it.copy(browsing = null) }

    /** One step back: out of a selection, a search, or a kind, then up one folder; false at the vault's top. */
    fun up(): Boolean {
        val current = mutable.value.browsing ?: return false
        when {
            current.selecting -> clearSelection()
            current.searchOpen -> openSearch(false)
            current.kind != null -> setKind(null)
            current.path.isEmpty() -> return false
            else -> browse(current.id, current.path.substringBeforeLast('/', ""))
        }
        return true
    }

    // ── How it looks ─────────────────────────────────────────────────

    /** Show every file of [kind] in the folder and under it, or with null the folder itself. */
    fun setKind(kind: FileKind?) {
        change { it.copy(kind = kind, shown = emptyList(), loading = true, selected = emptySet()) }
        reload()
    }

    override fun openSearch(open: Boolean) {
        change { it.copy(searchOpen = open, query = "") }
        reload()
    }

    override fun setQuery(query: String) {
        change { it.copy(query = query) }
        reload()
    }

    override fun setSort(sort: SortBy) {
        settings.vaultSort = sort
        change { it.copy(sort = sort) }
        reload()
    }

    override fun setGrid(on: Boolean) {
        settings.vaultGrid = on
        change { it.copy(grid = on) }
    }

    override fun setShowHidden(on: Boolean) {
        settings.showHidden = on
        change { it.copy(showHidden = on) }
        reload()
    }

    override fun toggle(item: Item) = change { it.copy(selected = if (item.id in it.selected) it.selected - item.id else it.selected + item.id) }

    override fun selectAll() = change { it.copy(selected = it.shown.map(Item::id).toSet()) }

    override fun clearSelection() = change { it.copy(selected = emptySet()) }

    // ── Its files ────────────────────────────────────────────────────

    /** Add picked files to the folder being browsed. */
    fun addFiles(uris: List<Uri>) {
        val current = mutable.value.browsing ?: return
        if (uris.isNotEmpty()) work(addingLabel(uris.size)) { addNow(current.id, current.path, uris.map(::ForVault)) }
    }

    /**
     * Add files from the file browser to the top of vault [id]. Returns false when the vault is
     * locked: the files then wait, and are added once that vault is unlocked.
     */
    fun addFilesTo(id: String, files: List<ForVault>): Boolean {
        if (store.opened(id) == null) {
            pendingAdd = id to files
            return false
        }
        pendingAdd = null
        work(addingLabel(files.size)) { addNow(id, "", files) }
        return true
    }

    /** Files waiting for their vault to be unlocked: the vault's id and the files. */
    private var pendingAdd: Pair<String, List<ForVault>>? = null

    /** Forget files waiting for an unlock (the user backed out). */
    fun dropPendingAdd() {
        pendingAdd = null
    }

    private fun addingLabel(count: Int) = "Adding ${files(count)}"

    private fun files(count: Int) = "$count file${if (count == 1) "" else "s"}"

    /**
     * Encrypt [files] into the folder [path], and remove each original once its copy is on the disk, when Settings
     * says so. One that fails doesn't keep the others out.
     */
    private fun addNow(id: String, path: String, files: List<ForVault>) {
        val open = store.opened(id) ?: return say("The vault is locked")
        val remove = settings.removeOriginals
        val ask = ArrayList<Uri>()
        val problems = ArrayList<String>()
        var added = 0
        var left = 0
        store.working(open) {
            for (file in files) {
                if (open.locked) break
                val source = SafDocumentStore.describe(app.contentResolver, file.uri)
                try {
                    val entry = addOne(open, listOf(path, file.folder).filter(String::isNotEmpty).joinToString("/"), file.uri, source)
                    added++
                    if (remove) when (removeOriginal(open, source, entry)) {
                        Original.GONE -> Unit
                        Original.ASK -> ask += MediaOriginals.entryOf(file.uri)!!
                        Original.STAYS -> left++
                    }
                } catch (error: Exception) { // a folder's provider can throw anything
                    if (open.locked) break
                    problems += "${source.name}: ${error.message}"
                }
                open.touch()
            }
        }
        if (ask.isNotEmpty()) mutable.update { it.copy(askToRemove = ask) }
        val moved = if (remove && left == 0 && ask.isEmpty()) "Moved" else "Added"
        say(listOfNotNull(
            if (added > 0) "$moved ${files(added)} to ${open.vault.name}" else null,
            if (left > 0) "${if (left == 1) "1 original" else "$left originals"} couldn't be removed" else null,
            if (problems.size == 1) problems.single() else if (problems.isNotEmpty()) "${files(problems.size)} couldn't be added" else null,
            if (added + problems.size < files.size) "The vault was locked before the rest was added" else null,
        ).joinToString(". "))
    }

    /** Encrypt one file into [folder]; it fails for a file that is in a vault, which would then delete its own file. */
    private fun addOne(open: OpenVault, folder: String, uri: Uri, source: SourceFile): Entry {
        if (uri.authority == VaultDocumentsProvider.AUTHORITY ||
            (FileSystemDocumentStore.fileOrNull(uri.toString()) ?: VaultLocation.fileOf(app, uri))?.let(VaultFolders::holds) == true) {
            throw IOException("it's already in a vault")
        }
        val time = (source.lastModifiedMs.takeIf { it > 0 } ?: System.currentTimeMillis()) * 1_000_000
        val dest = if (folder.isEmpty()) source.name else "$folder/${source.name}"
        val input = app.contentResolver.openInputStream(uri) ?: throw IOException("it can't be opened")
        return input.use { open.vault.addFile(it, dest, time, time, stop = { open.locked }, size = source.size) }
    }

    /** Android was asked about [VaultsUi.askToRemove]. */
    fun originalsAsked(removed: Boolean) {
        mutable.update { it.copy(askToRemove = emptyList()) }
        if (removed) say("Originals removed")
    }

    /** What became of an original: deleted, still there until Android has asked, or there to stay. */
    private enum class Original { GONE, ASK, STAYS }

    /** Delete the original of [added], once the vault opens it, and only while it is still the file that was read. */
    private fun removeOriginal(open: OpenVault, source: SourceFile, added: Entry): Original {
        val uri = source.id.toUri()
        try {
            open.vault.openFile(added.path).close()
            val now = SafDocumentStore.describe(app.contentResolver, uri)
            if (source.size != added.size || now.size != source.size || now.lastModifiedMs != source.lastModifiedMs) return Original.STAYS
        } catch (error: Exception) { // locked meanwhile, or the file can't be seen any more
            return Original.STAYS
        }
        try {
            if (!source.canDelete) throw IOException("${source.name} can't be deleted")
            SafDocumentStore(app.contentResolver, null).deleteSource(source)
        } catch (error: SourceChangedException) {
            return Original.STAYS
        } catch (error: Exception) { // what a folder's provider throws is up to it
            val entry = MediaOriginals.entryOf(uri) ?: return Original.STAYS
            return when {
                MediaOriginals.delete(app.contentResolver, entry) -> Original.GONE
                Build.VERSION.SDK_INT >= 30 -> Original.ASK
                else -> Original.STAYS
            }
        }
        FileSystemDocumentStore.fileOrNull(source.id)?.let { MediaScannerConnection.scanFile(app, arrayOf(it.path), null, null) }
        return Original.GONE
    }

    /** Add the files waiting for vault [id], now that it is unlocked. */
    private fun addPending(id: String) {
        val (vault, files) = pendingAdd?.takeIf { it.first == id } ?: return
        pendingAdd = null
        addNow(vault, "", files)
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

    fun delete(entries: List<Entry>) {
        val current = mutable.value.browsing ?: return
        clearSelection()
        work("Deleting") { store.opened(current.id)?.let { open -> entries.forEach { open.vault.remove(it.path) } } }
    }

    /** Decrypt copies of files, and of everything in folders, into the Files tab's output folder, else Download/gfgLock. */
    fun export(entries: List<Entry>) {
        val current = mutable.value.browsing ?: return
        val output = exportFolder() ?: return say("Choose a save folder in Settings first")
        clearSelection()
        work(if (entries.size == 1) "Exporting ${entries.first().name}" else "Exporting files") {
            val open = store.opened(current.id) ?: return@work
            val files = Listing.filesOf(open.vault.index.all(), entries)
            val taken = output.namesInOutput().toHashSet()
            var last = ""
            store.working(open) {
                for (entry in files) {
                    val document = output.createOutput(FileNames.uniqueName(entry.name) { it in taken })
                    try {
                        output.openOutput(document).use { open.vault.export(entry.path, it, stop = { open.locked }) }
                    } catch (error: Exception) {
                        runCatching { output.delete(document) }
                        throw error
                    }
                    if (output is FileSystemDocumentStore.FileFolder) MediaScannerConnection.scanFile(app, arrayOf(document.id), null, null)
                    taken += document.name
                    last = document.name
                    open.touch()
                }
            }
            val place = if (output is FileSystemDocumentStore.FileFolder) " in Download/gfgLock" else ""
            say(when (files.size) {
                0 -> "No files"
                1 -> "Saved as $last$place"
                else -> "Saved ${files(files.size)}$place"
            })
        }
    }

    private fun exportFolder(): OutputFolder? {
        settings.outputTree?.let { return SafFolder(app.contentResolver, it) }
        val folder = Storage.downloadFolder(app)?.takeIf { it.isDirectory || it.mkdirs() } ?: return null
        return FileSystemDocumentStore.FileFolder(folder)
    }

    /** The content:// address a file in vault [id] is read through (decrypted as it is read). */
    fun documentUri(id: String, entry: Entry): Uri = DocumentsContract.buildDocumentUri(VaultDocumentsProvider.AUTHORITY, "$id:${entry.path}")

    /** Where the pictures of vault [id]'s files are kept until it locks. */
    fun pictures(id: String): PictureCache = store.opened(id)?.pictures ?: PictureCache()

    // ── Vault settings ───────────────────────────────────────────────

    fun setAutoLock(id: String, minutes: Int) = store.setAutoLock(id, minutes)

    fun setLockOnScreenOff(id: String, on: Boolean) = store.setLockOnScreenOff(id, on)

    fun setCloseFiles(id: String, on: Boolean) = store.setCloseFiles(id, on)

    fun setInFilesApp(id: String, on: Boolean) = store.setInFilesApp(id, on)

    fun setAppChanges(id: String, on: Boolean) = store.setAppChanges(id, on)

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
