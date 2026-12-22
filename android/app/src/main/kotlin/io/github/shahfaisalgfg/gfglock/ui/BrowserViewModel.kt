// BrowserViewModel.kt - the Files tab's file browser: where it may look, the folder shown, search,
// selection, and the work done on files (deleting, renaming, gathering a batch). Batches go through
// the same password dialog and BatchHub as picked files; the browser only gathers the sources.

package io.github.shahfaisalgfg.gfglock.ui

import android.app.Application
import android.content.Intent
import android.media.MediaScannerConnection
import android.net.Uri
import android.provider.DocumentsContract
import androidx.core.net.toUri
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import io.github.shahfaisalgfg.gfglock.RecentFile
import io.github.shahfaisalgfg.gfglock.Settings
import io.github.shahfaisalgfg.gfglock.browse.Albums
import io.github.shahfaisalgfg.gfglock.browse.FileKind
import io.github.shahfaisalgfg.gfglock.browse.Item
import io.github.shahfaisalgfg.gfglock.browse.Listing
import io.github.shahfaisalgfg.gfglock.browse.Location
import io.github.shahfaisalgfg.gfglock.browse.MediaIndex
import io.github.shahfaisalgfg.gfglock.browse.Show
import io.github.shahfaisalgfg.gfglock.browse.SortBy
import io.github.shahfaisalgfg.gfglock.browse.Storage
import io.github.shahfaisalgfg.gfglock.files.BatchHub
import io.github.shahfaisalgfg.gfglock.files.BatchState
import io.github.shahfaisalgfg.gfglock.files.FileSystemDocumentStore
import io.github.shahfaisalgfg.gfglock.files.Mode
import io.github.shahfaisalgfg.gfglock.files.SafDocumentStore
import io.github.shahfaisalgfg.gfglock.files.SourceFile
import io.github.shahfaisalgfg.gfglock.format.vault.Vault
import java.io.File
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.drop
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** One step of the path shown: a folder's label and address (file:// or a tree document). */
data class Crumb(val label: String, val id: String)

/** The sheet or dialog the browser shows over itself. */
sealed interface BrowserSheet {
    /** Why All files access is asked for, before the system page opens. */
    data object Explain : BrowserSheet

    data class Actions(val item: Item) : BrowserSheet

    data class Details(val item: Item) : BrowserSheet

    data class Rename(val item: Item) : BrowserSheet

    data object NewFolder : BrowserSheet

    /** Asking before [items] are deleted; [vault] when a vault is among them. */
    data class Delete(val items: List<Item>, val vault: Boolean = false) : BrowserSheet

    data class AddToVault(val items: List<Item>) : BrowserSheet
}

data class BrowserUi(
    val access: Boolean = false,
    val locations: List<Location> = emptyList(),
    val recent: List<RecentFile> = emptyList(),
    val encryptedSeen: Int = 0,
    val trail: List<Crumb> = emptyList(),
    val items: List<Item> = emptyList(),
    val shown: List<Item> = emptyList(),
    val unreadable: Boolean = false,
    val appPrivate: Boolean = false,
    val inVault: Boolean = false,
    val sort: SortBy = SortBy.NAME,
    val show: Show = Show.ALL,
    val grid: Boolean = false,
    val showHidden: Boolean = false,
    val searchOpen: Boolean = false,
    val query: String = "",
    val subfolders: Boolean = false,
    val results: List<Item>? = null,
    val selected: Set<String> = emptySet(),
    val sheet: BrowserSheet? = null,
    val busy: String? = null,
    val message: String? = null,
) {
    /** True while a folder is open (else the Files tab shows its start page). */
    val browsing: Boolean get() = trail.isNotEmpty()

    /** True when the open place is a folder added through the system picker. */
    val inTree: Boolean get() = trail.firstOrNull()?.id?.startsWith("content:") == true

    /** What Pictures, Movies, or Music shows while it is open; null in an ordinary folder. */
    val album: FileKind? get() = trail.firstOrNull()?.let { Albums.kindOf(it.id) }

    val selecting: Boolean get() = selected.isNotEmpty()

    /** The selected entries (from search results too). */
    val selectedItems: List<Item> get() = (results ?: items).filter { it.id in selected }
}

class BrowserViewModel(application: Application) : AndroidViewModel(application) {
    private val settings = Settings(application)
    private val resolver = application.contentResolver
    private val mutable = MutableStateFlow(BrowserUi(sort = settings.browserSort, grid = settings.browserGrid, showHidden = settings.showHidden))
    val ui: StateFlow<BrowserUi> = mutable.asStateFlow()
    private var searchJob: Job? = null

    init {
        refresh()
        // A finished batch adds and removes files: show the folder as it is now.
        viewModelScope.launch {
            BatchHub.state.map { it is BatchState.Running }.distinctUntilChanged().drop(1).collect { running -> if (!running) { reload(); refresh() } }
        }
    }

    /** Check access again (the user may have changed it in the system's settings) and the places it gives. */
    fun refresh() {
        viewModelScope.launch {
            val app = getApplication<Application>()
            val (access, places) = withContext(Dispatchers.IO) {
                val access = Storage.hasAccess(app)
                access to Storage.locations(app, access, settings.addedFolders)
            }
            val recent = withContext(Dispatchers.IO) {
                settings.pruneRecent { recent -> FileSystemDocumentStore.fileOrNull(recent.id)?.exists() ?: true }
                // Encrypted files deleted or decrypted since no longer count.
                val seen = settings.encryptedSeen
                val kept = seen.filter { FileSystemDocumentStore.fileOrNull(it)?.exists() ?: true }.toSet()
                if (kept.size != seen.size) settings.encryptedSeen = kept
                settings.recent
            }
            mutable.update { it.copy(access = access, locations = places, recent = recent, encryptedSeen = settings.encryptedSeen.size) }
        }
    }

    /** Show why All files access is needed, once; after that, go straight to the system page. */
    fun askAccess(open: () -> Unit) {
        if (settings.accessExplained) open() else mutable.update { it.copy(sheet = BrowserSheet.Explain) }
    }

    fun accessExplained() {
        settings.accessExplained = true
        mutable.update { it.copy(sheet = null) }
    }

    /** A folder granted through the system picker, for the browser to use without All files access. */
    fun addFolder(tree: Uri?) {
        tree ?: return
        resolver.takePersistableUriPermission(tree, Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION)
        settings.addedFolders = (settings.addedFolders + tree).distinct()
        refresh()
    }

    fun removeFolder(location: Location) {
        val tree = settings.addedFolders.firstOrNull { Storage.topDocument(it).toString() == location.id } ?: return
        runCatching { resolver.releasePersistableUriPermission(tree, Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION) }
        settings.addedFolders = settings.addedFolders - tree
        refresh()
    }

    // ── Moving around ────────────────────────────────────────────────

    fun open(location: Location) = go(listOf(Crumb(location.label, location.id)))

    fun openFolder(item: Item) = go(mutable.value.trail + Crumb(item.name, item.id))

    /** Back to the [index]th step of the path. */
    fun crumb(index: Int) = go(mutable.value.trail.take(index + 1))

    /** Up one folder, or out of the browser at a place's top; false when not browsing. */
    fun up(): Boolean {
        val trail = mutable.value.trail
        if (trail.isEmpty()) return false
        if (mutable.value.selecting) {
            clearSelection()
            return true
        }
        go(trail.dropLast(1))
        return true
    }

    fun close() = go(emptyList())

    private fun go(trail: List<Crumb>) {
        searchJob?.cancel()
        mutable.update {
            it.copy(trail = trail, items = emptyList(), shown = emptyList(), selected = emptySet(), searchOpen = false, query = "",
                results = null, unreadable = false, appPrivate = false, inVault = false)
        }
        reload()
    }

    /** Read the open folder again. */
    fun reload() {
        val crumb = mutable.value.trail.lastOrNull() ?: return
        viewModelScope.launch {
            val dir = FileSystemDocumentStore.fileOrNull(crumb.id)
            val album = mutable.value.album
            val inVault = dir != null && withContext(Dispatchers.IO) { Vault.isVault(dir) }
            val items = withContext(Dispatchers.IO) {
                when {
                    inVault -> emptyList() // a vault's own files: changing one would break it
                    dir != null -> if (album != null) Listing.ofKind(dir, album) else Listing.list(dir)
                    album != null -> MediaIndex.albums(getApplication(), album, mutable.value.showHidden, settings.encryptedSeen)
                    else -> Storage.children(resolver, crumb.id.toUri())
                }
            }
            if (mutable.value.trail.lastOrNull() != crumb) return@launch
            items?.let { countEncrypted(it) }
            mutable.update {
                arranged(it.copy(items = items.orEmpty(), unreadable = items == null, appPrivate = dir != null && Listing.isAppPrivate(dir.path), inVault = inVault,
                    selected = it.selected.filter { id -> items.orEmpty().any { item -> item.id == id } }.toSet()))
            }
        }
    }

    /** Count the encrypted files listed, for the status hero. */
    private fun countEncrypted(items: List<Item>) {
        val found = items.filter { it.encrypted }.map { it.id }
        if (found.isEmpty()) return
        val seen = settings.encryptedSeen
        if (!seen.containsAll(found)) settings.encryptedSeen = seen + found
        mutable.update { it.copy(encryptedSeen = settings.encryptedSeen.size) }
    }

    private fun arranged(state: BrowserUi): BrowserUi =
        state.copy(shown = Listing.arrange(state.results ?: state.items, state.sort, state.show, state.showHidden,
            if (state.results == null) state.query else ""))

    // ── How it looks ─────────────────────────────────────────────────

    fun setSort(sort: SortBy) {
        settings.browserSort = sort
        mutable.update { arranged(it.copy(sort = sort)) }
    }

    fun setShow(show: Show) = mutable.update { arranged(it.copy(show = show)) }

    fun setGrid(on: Boolean) {
        settings.browserGrid = on
        mutable.update { it.copy(grid = on) }
    }

    fun setShowHidden(on: Boolean) {
        settings.showHidden = on
        mutable.update { arranged(it.copy(showHidden = on)) }
        if (mutable.value.results != null) search()
        if (mutable.value.album != null) reload()
    }

    // ── Search ───────────────────────────────────────────────────────

    fun openSearch(open: Boolean) {
        searchJob?.cancel()
        mutable.update { arranged(it.copy(searchOpen = open, query = "", results = null)) }
    }

    fun setQuery(query: String) {
        mutable.update { arranged(it.copy(query = query)) }
        if (mutable.value.subfolders && mutable.value.album == null) search() else mutable.update { arranged(it.copy(results = null)) }
    }

    /** Search the subfolders too (paths only; an added folder is searched where it is open). */
    fun setSubfolders(on: Boolean) {
        mutable.update { it.copy(subfolders = on) }
        if (on) search() else mutable.update { arranged(it.copy(results = null)) }
    }

    private fun search() {
        searchJob?.cancel()
        val state = mutable.value
        val dir = state.trail.lastOrNull()?.id?.let(FileSystemDocumentStore::fileOrNull) ?: return
        if (state.query.isBlank()) {
            mutable.update { arranged(it.copy(results = null)) }
            return
        }
        searchJob = viewModelScope.launch {
            delay(250) // typing
            val found = withContext(Dispatchers.IO) { Listing.search(dir, state.query, subfolders = true, showHidden = state.showHidden) }
            mutable.update { arranged(it.copy(results = found)) }
        }
    }

    // ── Selection ────────────────────────────────────────────────────

    fun toggle(item: Item) = mutable.update {
        it.copy(selected = if (item.id in it.selected) it.selected - item.id else it.selected + item.id)
    }

    fun selectAll() = mutable.update { it.copy(selected = it.shown.map { item -> item.id }.toSet()) }

    fun clearSelection() = mutable.update { it.copy(selected = emptySet()) }

    // ── Sheets ───────────────────────────────────────────────────────

    fun show(sheet: BrowserSheet?) = mutable.update { it.copy(sheet = sheet) }

    fun say(message: String) = mutable.update { it.copy(message = message) }

    fun messageShown() = mutable.update { it.copy(message = null) }

    /** A tap: toggles while selecting, opens a folder, decrypts an encrypted file, and opens any other with [open]. */
    fun tap(item: Item, offer: (PendingFiles) -> Unit, open: (Item) -> Unit) {
        when {
            mutable.value.selecting -> toggle(item)
            item.isDir -> openFolder(item)
            item.encrypted -> gather(Mode.DECRYPT, listOf(item), offer)
            else -> open(item)
        }
    }

    /**
     * What an action on [items] works on. In Pictures, Movies, and Music a folder stands for the files
     * it shows, not for everything else that is in it.
     */
    private fun shownIn(items: List<Item>): List<Item> {
        val album = mutable.value.album ?: return items
        val showHidden = mutable.value.showHidden
        return items.flatMap { item ->
            val dir = if (item.isDir) FileSystemDocumentStore.fileOrNull(item.id) else null
            if (dir == null) listOf(item) else Listing.ofKind(dir, album).orEmpty().filter { showHidden || !it.hidden }
        }
    }

    /** Ask before deleting [items]. */
    fun askDelete(items: List<Item>) = work("Gathering files") {
        val all = shownIn(items)
        val vault = all.any { item -> item.isDir && FileSystemDocumentStore.fileOrNull(item.id)?.let(Listing::holdsVault) == true }
        if (all.isEmpty()) say("No files") else show(BrowserSheet.Delete(all, vault))
    }

    // ── Work ─────────────────────────────────────────────────────────

    /** Run one step off the main thread, showing [label] meanwhile. */
    private fun work(label: String, step: suspend () -> Unit) {
        if (mutable.value.busy != null) return
        mutable.update { it.copy(busy = label, sheet = null) }
        viewModelScope.launch {
            try {
                withContext(Dispatchers.IO) { step() }
            } catch (error: java.io.IOException) {
                say("Couldn't do that: ${error.message}")
            } catch (error: SecurityException) {
                say("No access to this folder")
            } finally {
                mutable.update { it.copy(busy = null) }
                reload()
            }
        }
    }

    /**
     * The files [items] give for a batch (a folder gives everything under it), handed to [offer]
     * for the password: files to encrypt are the unencrypted ones, files to decrypt the encrypted.
     */
    fun gather(mode: Mode, items: List<Item>, offer: (PendingFiles) -> Unit) {
        val showHidden = mutable.value.showHidden
        work("Gathering files") {
            val encrypted = mode == Mode.DECRYPT
            val sources = shownIn(items).flatMap { item ->
                val file = FileSystemDocumentStore.fileOrNull(item.id)
                when {
                    item.isDir && file != null -> Listing.walk(file, showHidden, encrypted).map(FileSystemDocumentStore::sourceOf)
                    item.isDir -> Storage.walkTree(resolver, item.id.toUri(), showHidden, encrypted).map(::sourceOf)
                    item.encrypted == encrypted -> listOf(sourceOf(item))
                    else -> emptyList()
                }
            }.distinctBy { it.id }
            withContext(Dispatchers.Main) {
                if (sources.isEmpty()) {
                    say(if (encrypted) "No encrypted files" else "No files to encrypt")
                } else {
                    offer(PendingFiles(mode, sources))
                    clearSelection()
                }
            }
        }
    }

    /** A recent file: decrypt it. */
    fun openRecent(recent: RecentFile, offer: (PendingFiles) -> Unit) {
        work("Gathering files") {
            val source = SafDocumentStore.describe(resolver, recent.id.toUri())
            withContext(Dispatchers.Main) { offer(PendingFiles(Mode.DECRYPT, listOf(source))) }
        }
    }

    private fun sourceOf(item: Item): SourceFile =
        FileSystemDocumentStore.fileOrNull(item.id)?.let(FileSystemDocumentStore::sourceOf)
            ?: SourceFile(item.id, item.name, item.size, item.canDelete, item.modifiedMs, item.folder)

    /** The files [items] give for a vault (a folder gives everything under it), as addresses. */
    fun vaultFiles(items: List<Item>, done: (List<Uri>) -> Unit) {
        val showHidden = mutable.value.showHidden
        work("Gathering files") {
            val uris = shownIn(items).flatMap { item ->
                val file = FileSystemDocumentStore.fileOrNull(item.id)
                when {
                    item.isDir && file != null -> (Listing.walk(file, showHidden) + Listing.walk(file, showHidden, encrypted = true)).map { Uri.fromFile(it) }
                    item.isDir -> (Storage.walkTree(resolver, item.id.toUri(), showHidden) +
                        Storage.walkTree(resolver, item.id.toUri(), showHidden, encrypted = true)).map { it.id.toUri() }
                    file != null -> listOf(Uri.fromFile(file))
                    else -> listOf(item.id.toUri())
                }
            }
            withContext(Dispatchers.Main) {
                clearSelection()
                if (uris.isEmpty()) say("No files") else done(uris)
            }
        }
    }

    /** Delete [items] for good (folders with everything in them); there is no recycle bin. */
    fun delete(items: List<Item>) = work("Deleting") {
        val gone = ArrayList<String>()
        var failed = 0
        for (item in items) {
            val file = FileSystemDocumentStore.fileOrNull(item.id)
            val ok = if (file != null) {
                Listing.deleteTree(file) { gone.add(it.path) }
            } else {
                runCatching { DocumentsContract.deleteDocument(resolver, item.id.toUri()) }.getOrDefault(false)
            }
            if (!ok) failed++
        }
        scan(gone)
        clearSelection()
        val deleted = items.size - failed
        say(if (failed == 0) "Deleted $deleted item${if (deleted == 1) "" else "s"}" else "$failed of ${items.size} couldn't be deleted")
    }

    /** Make a folder named [name] in the open folder. */
    fun newFolder(name: String) {
        val parent = mutable.value.trail.lastOrNull()?.id ?: return
        work("Creating folder") {
            val clean = cleanName(name) ?: return@work say("Invalid name")
            val dir = FileSystemDocumentStore.fileOrNull(parent)
            if (dir != null) {
                val target = File(dir, clean)
                if (target.exists()) return@work say("$clean already exists")
                if (!target.mkdir()) say("Couldn't create the folder")
            } else if (DocumentsContract.createDocument(resolver, parent.toUri(), DocumentsContract.Document.MIME_TYPE_DIR, clean) == null) {
                say("Couldn't create the folder")
            }
        }
    }

    /** [name] without surrounding spaces, or null when no file can have it. */
    private fun cleanName(name: String): String? =
        name.trim().takeUnless { it.isEmpty() || it == "." || it == ".." || '/' in it || '\u0000' in it }

    /** Give [item] the name [name] in its folder; a taken name is refused, never replaced. */
    fun rename(item: Item, name: String) = work("Renaming") {
        val clean = cleanName(name) ?: return@work say("Invalid name")
        val file = FileSystemDocumentStore.fileOrNull(item.id)
        if (file != null) {
            val target = File(file.parentFile, clean)
            if (target.exists()) return@work say("$clean already exists")
            if (!file.renameTo(target)) return@work say("${item.name} can't be renamed")
            scan(listOf(file.path, target.path))
        } else if (DocumentsContract.renameDocument(resolver, item.id.toUri(), clean) == null) {
            say("${item.name} can't be renamed")
        }
    }

    /** Tell the media index about paths that changed, so the gallery and music apps catch up. */
    private fun scan(paths: List<String>) {
        if (paths.isNotEmpty()) MediaScannerConnection.scanFile(getApplication(), paths.toTypedArray(), null, null)
    }

    /** The path of an item for its details: a file path, or the folder trail for a tree document. */
    fun pathOf(item: Item): String =
        FileSystemDocumentStore.fileOrNull(item.id)?.path ?: (mutable.value.trail.joinToString("/") { it.label } + "/" + item.name)

    /** A file path's File, for thumbnails and sharing (null for tree documents). */
    fun fileOf(item: Item): File? = FileSystemDocumentStore.fileOrNull(item.id)
}
