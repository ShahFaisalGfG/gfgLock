// VaultStore.kt - the vaults on this phone and the ones unlocked now.
//
// A vault is an ordinary gfgLock vault folder the desktop opens as it is. Vaults are kept on the
// phone's shared storage (VaultLocation), so uninstalling gfgLock leaves them there and a new install
// finds them again; only without file access do they stay in the app's private storage. The list keeps
// what a locked vault can't say about itself (its name is sealed) in files/vaults.json. A vault whose
// storage can't be read (file access turned off, the SD card out) stays on the list as unavailable.
//
// An unlocked vault's keys exist only in this process: process death locks every vault. A vault
// also locks after its idle time (no browsing, no Files-app reads or writes), when the screen goes
// off (unless turned off in its settings), and from the notification shown while any is unlocked.

package io.github.shahfaisalgfg.gfglock.vaults

import android.content.Context
import android.content.Intent
import android.media.MediaScannerConnection
import android.os.Environment
import android.provider.DocumentsContract
import io.github.shahfaisalgfg.gfglock.browse.MediaIndex
import io.github.shahfaisalgfg.gfglock.browse.PictureCache
import io.github.shahfaisalgfg.gfglock.browse.Storage
import io.github.shahfaisalgfg.gfglock.format.Argon2id
import io.github.shahfaisalgfg.gfglock.format.KdfParams
import io.github.shahfaisalgfg.gfglock.format.vault.UnlockedVault
import io.github.shahfaisalgfg.gfglock.format.vault.Vault
import io.github.shahfaisalgfg.gfglock.format.vault.VaultException
import io.github.shahfaisalgfg.gfglock.format.vault.VaultHeader
import java.io.File
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicInteger
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import org.json.JSONArray
import org.json.JSONObject

/**
 * One vault on this phone, as the list shows it: [inApp] when it is in the app's private storage, which
 * an uninstall deletes, and not [available] when its folder can't be read now.
 */
data class VaultInfo(
    val id: String,
    val folder: File,
    val name: String,
    val takesLockedFiles: Boolean,
    val open: Boolean,
    val pendingInbox: Int,
    val autoLockMinutes: Int,
    val lockOnScreenOff: Boolean,
    val closeFiles: Boolean,
    val inFilesApp: Boolean = false,
    val appChanges: Boolean = false,
    val biometric: Boolean,
    val inApp: Boolean = false,
    val available: Boolean = true,
)

/** A file of an unlocked vault that another app has open. */
fun interface OpenFile {
    /** Save what was written and end it: the app can't read or write it any more. */
    fun close()
}

/** An unlocked vault, when it was last used, and the pictures made of its files. */
class OpenVault(val vault: UnlockedVault) {
    val pictures = PictureCache()

    /** Files open in other apps; an idle vault waits for them before it locks, unless it closes them. */
    val files: MutableSet<OpenFile> = ConcurrentHashMap.newKeySet()

    /** Set once the vault locks and closes its files: one that opens meanwhile is closed as well. */
    @Volatile
    var closing = false
        private set

    /** Set once the vault is locked: files still being added or saved out stop. */
    @Volatile
    var locked = false
        internal set

    /** How many runs add or save files now, and whether the vault locks once they are done. */
    internal val working = AtomicInteger()

    @Volatile
    internal var lockWhenDone = false

    fun closeFiles() {
        closing = true
        files.toList().forEach(OpenFile::close)
    }

    @Volatile
    var lastActivity: Long = System.currentTimeMillis()

    fun touch() {
        lastActivity = System.currentTimeMillis()
    }
}

class VaultStore(private val context: Context, val argon2: Argon2id) {
    private val root = VaultLocation.inApp(context).apply { mkdirs() }
    private val listFile = File(context.filesDir, "vaults.json")
    private val open = ConcurrentHashMap<String, OpenVault>()

    /** Held while a vault's list of files is opened, or closed for good: it has one writer at a time. */
    private val gate = Any()
    private val mutableVaults = MutableStateFlow<List<VaultInfo>>(emptyList())

    /** Every vault, refreshed after each change. */
    val vaults: StateFlow<List<VaultInfo>> = mutableVaults.asStateFlow()

    /** Called after a vault is unlocked or locked (the provider and the notification follow it). */
    var onOpenChanged: () -> Unit = {}

    init {
        refresh()
    }

    // ── The list ─────────────────────────────────────────────────────

    /** [folder] is a path, or a folder's name inside the app's private storage. */
    private data class Record(
        val id: String,
        var folder: String,
        var name: String,
        var autoLockMinutes: Int = DEFAULT_AUTO_LOCK,
        var lockOnScreenOff: Boolean = true,
        var closeFiles: Boolean = false,
        var biometric: Boolean = false,
        var generation: Long = 0,
        var inFilesApp: Boolean = false,
        var appChanges: Boolean = false,
    )

    @Synchronized
    private fun records(): MutableList<Record> {
        if (!listFile.isFile) return mutableListOf()
        return runCatching {
            val array = JSONObject(listFile.readText()).getJSONArray("vaults")
            MutableList(array.length()) { i ->
                val item = array.getJSONObject(i)
                Record(item.getString("vault_id"), item.getString("folder"), item.getString("name"),
                    item.optInt("auto_lock_minutes", DEFAULT_AUTO_LOCK), item.optBoolean("lock_on_screen_off", true),
                    item.optBoolean("close_files", false), item.optBoolean("biometric", false), item.optLong("generation", 0),
                    item.optBoolean("in_files_app", false), item.optBoolean("app_changes", false))
            }
        }.getOrDefault(mutableListOf())
    }

    @Synchronized
    private fun save(records: List<Record>) {
        val array = JSONArray()
        records.forEach {
            array.put(JSONObject().put("vault_id", it.id).put("folder", it.folder).put("name", it.name)
                .put("auto_lock_minutes", it.autoLockMinutes).put("lock_on_screen_off", it.lockOnScreenOff)
                .put("close_files", it.closeFiles).put("biometric", it.biometric).put("generation", it.generation)
                .put("in_files_app", it.inFilesApp).put("app_changes", it.appChanges))
        }
        val temp = File(listFile.path + ".tmp")
        temp.writeText(JSONObject().put("vaults", array).toString(1))
        if (!temp.renameTo(listFile)) throw VaultException("the list of vaults couldn't be saved")
    }

    @Synchronized
    private fun update(id: String, change: (Record) -> Unit) {
        val records = records()
        records.firstOrNull { it.id == id }?.let(change)
        save(records)
        refresh()
    }

    private fun folderOf(record: Record): File = File(record.folder).let { if (it.isAbsolute) it else File(root, record.folder) }

    private fun recordOf(folder: File): String = if (folder.parentFile == root) folder.name else folder.path

    /**
     * [refresh], looking for vaults on the whole phone as well: ones an earlier install left in a folder
     * of the user's, or copied from a PC. Not for the main thread.
     */
    fun search() {
        val found = if (Storage.hasAccess(context)) MediaIndex.foldersWith(context, VaultHeader.VAULT_FILE).filter(Vault::isVault) else emptyList()
        refresh(found)
        // The index learns of the others, so that a search after a reinstall finds them too.
        val others = vaults.value.filter { it.available && !it.inApp && it.folder !in found }.map { File(it.folder, VaultHeader.VAULT_FILE).path }
        if (others.isNotEmpty()) MediaScannerConnection.scanFile(context, others.toTypedArray(), null, null)
    }

    /** Re-read the list and the vault folders: ones it doesn't have are added (copied in, or from before a reinstall). */
    @Synchronized
    fun refresh(more: List<File> = emptyList()) {
        val access = Storage.hasAccess(context)
        val before = records()
        val records = before.map { it.copy() }.toMutableList()
        val locations = if (access) listOf(root, VaultLocation.default(), VaultLocation.current(context)) else listOf(root)
        for (folder in (locations.flatMap(VaultFolders::find) + more).distinct()) {
            if (records.any { folderOf(it) == folder }) continue
            val id = runCatching { Vault.open(folder).vaultId }.getOrNull() ?: continue
            val listed = records.firstOrNull { it.id == id }
            if (listed == null) {
                records.add(Record(id, recordOf(folder), folder.name))
            } else if (!Vault.isVault(folderOf(listed))) {
                listed.folder = recordOf(folder) // its folder was renamed or moved
            }
        }
        records.removeAll { isGone(folderOf(it), access) }
        if (records != before) save(records)
        mutableVaults.value = records.map { record ->
            val folder = folderOf(record)
            val vault = runCatching { Vault.open(folder) }.getOrNull()
            VaultInfo(record.id, folder, record.name, vault?.takesLockedFiles == true, open.containsKey(record.id), vault?.pendingInbox() ?: 0,
                record.autoLockMinutes, record.lockOnScreenOff, record.closeFiles, record.inFilesApp, record.appChanges, record.biometric,
                inApp = VaultLocation.isInApp(context, folder), available = vault != null)
        }
    }

    /** True for a vault that was deleted, not one whose storage can't be read now. */
    private fun isGone(folder: File, access: Boolean): Boolean = when {
        Vault.isVault(folder) -> false
        VaultLocation.isInApp(context, folder) -> true
        else -> access && Environment.getExternalStorageState(folder) == Environment.MEDIA_MOUNTED
    }

    fun info(id: String): VaultInfo? = vaults.value.firstOrNull { it.id == id }

    /** The unlocked vault with this id, marked as used now. One past its idle time locks instead, however late the timer is. */
    fun opened(id: String): OpenVault? {
        lockIdle()
        return open[id]?.also { it.touch() }
    }

    /** Every unlocked vault. */
    fun openVaults(): Map<String, OpenVault> = open.toMap()

    // ── Making, unlocking, locking ───────────────────────────────────

    /** Make a vault in the vault location; returns its id and its recovery key's text. */
    fun create(name: String, password: String, takesLockedFiles: Boolean, kdf: KdfParams): Pair<String, String> {
        val folder = newFolder()
        val (unlocked, recovery) = try {
            Vault.create(folder, name, password, argon2, kdf, takesLockedFiles)
        } catch (error: Throwable) {
            folder.deleteRecursively() // it was made for this vault
            throw error
        }
        list(Record(unlocked.vaultId, recordOf(folder), unlocked.name, generation = unlocked.index.generation))
        open[unlocked.vaultId] = OpenVault(unlocked)
        refresh()
        onOpenChanged()
        return unlocked.vaultId to recovery
    }

    /** Put a new vault on the list, in place of the entry a refresh may have made for it meanwhile. */
    @Synchronized
    private fun list(record: Record) = save(records().filter { it.id != record.id } + record)

    /** The folder the next vault goes into, in a location that can be written. */
    private fun newFolder(): File {
        val location = VaultLocation.current(context)
        if (!location.isDirectory && !location.mkdirs() || !location.canWrite()) {
            throw VaultException("Can't write to ${VaultLocation.label(context, location)}")
        }
        return synchronized(this) { VaultFolders.free(location) }
    }

    /**
     * Unlock with the password (or the recovery key text, with [recovery]); files added while it
     * was locked join it now. Returns a warning when its list of files is older than one seen
     * before (an earlier copy of the vault was put back), else null.
     */
    fun unlock(id: String, secret: String, recovery: Boolean = false): String? {
        val info = info(id) ?: throw VaultException("that vault isn't on this phone any more")
        val locked = Vault.open(info.folder)
        val unlocked = if (recovery) locked.recover(secret) else locked.unlock(secret, argon2)
        return opened(id, unlocked)
    }

    /** Unlock with a master key kept by the biometric unlock. */
    fun unlockWithKey(id: String, master: ByteArray): String? {
        val info = info(id) ?: throw VaultException("that vault isn't on this phone any more")
        return opened(id, Vault.open(info.folder).unlockWithMasterKey(master))
    }

    private fun opened(id: String, unlocked: UnlockedVault): String? = synchronized(gate) {
        unlocked.index.load() // a file closed late may have been saved since the unlock read it
        unlocked.absorbInbox()
        val seen = records().firstOrNull { it.id == id }?.generation ?: 0
        val warning = if (unlocked.index.generation < seen) {
            "This vault's list of files is older than the last one gfgLock saw: an earlier copy of the vault may have been put back."
        } else {
            null
        }
        update(id) {
            it.generation = maxOf(it.generation, unlocked.index.generation)
            it.name = unlocked.name // a vault copied in goes by its folder's name until its first unlock
        }
        open.put(id, OpenVault(unlocked))?.let {
            it.locked = true
            it.vault.close()
        }
        refresh()
        onOpenChanged()
        warning
    }

    /**
     * Lock one vault: save its list of files and forget its keys. Files being added or saved out stop. A file
     * another app has open can be read until that app closes it, unless the vault closes them.
     */
    fun lock(id: String) {
        val vault = synchronized(gate) {
            open.remove(id)?.also {
                it.locked = true
                runCatching { it.vault.close() }
            }
        } ?: return
        if (info(id)?.closeFiles == true) vault.closeFiles()
        update(id) { it.generation = maxOf(it.generation, vault.vault.index.generation) }
        onOpenChanged()
    }

    /**
     * Add or save files of [vault] in [work]. The screen going off, or time without use, locks the vault once that
     * is done; Lock now stops it.
     */
    fun <T> working(vault: OpenVault, work: () -> T): T {
        vault.working.incrementAndGet()
        try {
            return work()
        } finally {
            vault.touch()
            if (vault.working.decrementAndGet() == 0) lockIfDue(vault)
        }
    }

    private fun lockIfDue(vault: OpenVault) {
        val id = vault.vault.vaultId
        if (vault.lockWhenDone && vault.working.get() == 0 && open[id] === vault) lock(id)
    }

    /**
     * Another app closed a file of [vault] it wrote to: record its new [size] and [version]. The file is found by its
     * blob, as it may have been renamed since, and the vault may have been locked, and even unlocked again.
     */
    fun fileWritten(vault: OpenVault, fileId: String, size: Long, version: Long) = synchronized(gate) {
        val now = open[vault.vault.vaultId]
        val index = (now ?: vault).vault.index
        if (now == null) index.load()
        try {
            index.files().firstOrNull { it.fileId == fileId }?.let {
                index.put(it.copy(size = size, mtimeNs = System.currentTimeMillis() * 1_000_000, version = version))
            }
        } finally {
            if (now == null) index.close()
        }
    }

    fun lockAll() = open.keys.toList().forEach(::lock)

    /** Lock vaults idle past their time; called every few seconds while any is unlocked. */
    fun lockIdle(now: Long = System.currentTimeMillis()) = lockTimes().filterValues { it != null && it <= now }.keys.forEach(::lock)

    /** When each unlocked vault locks by itself if it isn't used again; null for one that won't (auto-lock is off, or a file is open or being added). */
    fun lockTimes(): Map<String, Long?> = open.mapValues { (id, vault) ->
        val info = info(id)
        val minutes = info?.autoLockMinutes ?: DEFAULT_AUTO_LOCK
        if (minutes > 0 && vault.working.get() == 0 && (vault.files.isEmpty() || info?.closeFiles == true)) vault.lastActivity + minutes * 60_000L else null
    }

    /** The screen went off: lock every vault that locks then, once files being added to it are in. */
    fun screenOff() = open.filterKeys { info(it)?.lockOnScreenOff != false }.values.forEach {
        it.lockWhenDone = true
        lockIfDue(it)
    }

    // ── Settings and housekeeping ────────────────────────────────────

    fun setAutoLock(id: String, minutes: Int) = update(id) { it.autoLockMinutes = minutes }

    fun setLockOnScreenOff(id: String, on: Boolean) = update(id) { it.lockOnScreenOff = on }

    fun setCloseFiles(id: String, on: Boolean) = update(id) { it.closeFiles = on }

    /** Whether the apps this vault's files are opened in may change them. */
    fun setAppChanges(id: String, on: Boolean) = update(id) { it.appChanges = on }

    /** Whether the vault shows in the Files app and in other apps' file pickers while it is unlocked. */
    fun setInFilesApp(id: String, on: Boolean) {
        update(id) { it.inFilesApp = on }
        if (!on) {
            // An app that was let into the whole vault through its file picker loses that.
            context.revokeUriPermission(DocumentsContract.buildTreeDocumentUri(VaultDocumentsProvider.AUTHORITY, "$id:"),
                Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION)
        }
        context.contentResolver.notifyChange(DocumentsContract.buildRootsUri(VaultDocumentsProvider.AUTHORITY), null)
    }

    fun setBiometric(id: String, on: Boolean) = update(id) { it.biometric = on }

    /** Delete a vault and every file in it, for good. */
    fun delete(id: String) {
        lock(id)
        val info = info(id) ?: return
        if (!info.available) throw VaultException("Can't read this vault")
        if (!VaultFolders.delete(info.folder)) throw VaultException("Some of the vault's files couldn't be deleted")
        forget(id)
    }

    /** Take a vault that can't be found off the list. Its files are never touched: if it turns up, it is listed again. */
    fun forget(id: String) {
        synchronized(this) { save(records().filter { it.id != id }) }
        refresh()
    }

    /** Move a vault to the vault location (locking it first); every file is checked before the original goes. */
    fun move(id: String) {
        val info = info(id) ?: return
        val location = VaultLocation.current(context)
        if (info.folder.parentFile == location) return
        lock(id)
        val moved = VaultFolders.move(info.folder, location)
        if (Vault.open(moved).vaultId != id) throw VaultException("the vault wasn't moved correctly")
        synchronized(this) {
            val records = records()
            records.firstOrNull { it.id == id }?.folder = recordOf(moved)
            save(records)
        }
        if (info.folder.exists()) VaultFolders.delete(info.folder)
        refresh()
    }

    /** Put the vaults in [folder] on the list where they are (an import that copies nothing); returns their ids. */
    fun addInPlace(folder: File): List<String> {
        val found = VaultFolders.find(folder).associateBy { Vault.open(it).vaultId }
        if (found.isEmpty()) throw VaultException("No vault in that folder")
        synchronized(this) {
            val records = records()
            val listed = records.filter { Vault.isVault(folderOf(it)) }.map { it.id }.toSet()
            val added = found.filterKeys { it !in listed }
            if (added.isEmpty()) throw VaultException("That vault is already here")
            records.removeAll { it.id in added }
            added.forEach { (id, vault) -> records.add(Record(id, recordOf(vault), vault.name)) }
            save(records)
            refresh()
            return added.keys.toList()
        }
    }

    /** Copy a vault folder in from elsewhere (an import); its files keep their bytes. */
    fun adopt(copy: (File) -> Unit): String {
        val folder = newFolder()
        try {
            copy(folder)
            val vault = Vault.open(folder)
            if (vaults.value.any { it.id == vault.vaultId }) throw VaultException("That vault is already here")
            list(Record(vault.vaultId, recordOf(folder), folder.name))
            refresh()
            return vault.vaultId
        } catch (error: Exception) {
            folder.deleteRecursively()
            throw error
        }
    }

    companion object {
        const val DEFAULT_AUTO_LOCK = 15
        val AUTO_LOCK_CHOICES = listOf(1, 5, 15, 30, 60, 0)
    }
}
