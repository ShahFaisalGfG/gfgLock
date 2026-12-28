// Listing.kt - what the file browser shows in a folder, kept apart from Android so it can be tested:
// the entries of a folder on the file system, sorting, the All / Encrypted / Not encrypted filter,
// the hidden-file rule, search, and the files a whole folder encrypts. The walk follows the
// desktop's core/scan.py: links are never followed or encrypted (the data would stay readable
// through the link), and files that are already encrypted or are a run's leftovers are left out. So
// is a vault's folder: its files encrypted once more would be a vault that no longer opens.

package io.github.shahfaisalgfg.gfglock.browse

import io.github.shahfaisalgfg.gfglock.format.FileNames
import io.github.shahfaisalgfg.gfglock.format.vault.Entry
import io.github.shahfaisalgfg.gfglock.format.vault.Vault
import io.github.shahfaisalgfg.gfglock.format.vault.VaultPaths
import java.io.File
import java.nio.file.Files
import java.util.Locale

/** How the browser orders a folder; folders always come first. */
enum class SortBy { NAME, DATE, SIZE }

/** The browser's filter chips. */
enum class Show { ALL, ENCRYPTED, NOT_ENCRYPTED }

/**
 * One entry of a folder. [id] is a file:// URI for a path, or a document URI inside a granted tree;
 * [folder] is its folder's address for tree documents (results placed next to it go there),
 * [childCount] how many entries a folder shows (-1 when that isn't known), and [covers] the files whose
 * picture stands for a folder in Pictures, Movies, and Music. [markedHidden] is Windows' hidden attribute,
 * which a vault keeps.
 */
data class Item(
    val id: String,
    val name: String,
    val isDir: Boolean,
    val size: Long,
    val modifiedMs: Long,
    val canDelete: Boolean = true,
    val folder: String? = null,
    val childCount: Int = -1,
    val covers: List<Item> = emptyList(),
    val markedHidden: Boolean = false,
) {
    val encrypted: Boolean get() = !isDir && FileNames.isEncryptedName(name)

    /** Hidden the way Android's file managers treat it (a name starting with a dot), or marked so by Windows. */
    val hidden: Boolean get() = markedHidden || name.startsWith(".")
}

object Listing {
    /** At most this many search results, so a search of the whole storage stays quick. */
    const val SEARCH_LIMIT = 500

    /** FILE_ATTRIBUTE_HIDDEN. */
    private const val WINDOWS_HIDDEN = 2L

    /** The entries of [dir] (links included, as entries), or null when it can't be read. */
    fun list(dir: File): List<Item>? = dir.listFiles()?.map { file ->
        item(file).let { if (it.isDir) it.copy(childCount = file.list()?.count { name -> !name.startsWith(".") } ?: -1) else it }
    }

    fun item(file: File): Item {
        val isDir = file.isDirectory && !isLink(file)
        return Item(file.toURI().toString(), file.name, isDir, if (isDir) -1 else file.length(), file.lastModified())
    }

    /** [items] as shown: hidden ones only when [showHidden], the [show] filter, [query], then sorted. */
    fun arrange(items: List<Item>, sort: SortBy, show: Show, showHidden: Boolean, query: String = ""): List<Item> {
        val needle = query.trim().lowercase(Locale.ROOT)
        val shown = items.filter { item ->
            (showHidden || !item.hidden) &&
                (needle.isEmpty() || needle in item.name.lowercase(Locale.ROOT)) &&
                when (show) {
                    Show.ALL -> true
                    Show.ENCRYPTED -> item.isDir || item.encrypted
                    Show.NOT_ENCRYPTED -> item.isDir || !item.encrypted
                }
        }
        val byName = compareBy<Item, String>(String.CASE_INSENSITIVE_ORDER) { it.name }.thenBy { it.name }
        val order = when (sort) {
            SortBy.NAME -> byName
            SortBy.DATE -> compareByDescending<Item> { it.modifiedMs }.then(byName)
            SortBy.SIZE -> compareByDescending<Item> { it.size }.then(byName)
        }
        return shown.sortedWith(compareBy<Item> { !it.isDir }.then(order))
    }

    /**
     * Entries under [dir] whose names contain [query]: only [dir]'s own, or every subfolder's too
     * when [subfolders]. Hidden folders are searched only when [showHidden]; links aren't followed.
     */
    fun search(dir: File, query: String, subfolders: Boolean, showHidden: Boolean, limit: Int = SEARCH_LIMIT): List<Item> {
        val needle = query.trim().lowercase(Locale.ROOT)
        if (needle.isEmpty()) return emptyList()
        val found = ArrayList<Item>()
        val queue = ArrayDeque(listOf(dir))
        while (queue.isNotEmpty() && found.size < limit) {
            val folder = queue.removeFirst()
            for (file in folder.listFiles().orEmpty().sortedBy { it.name }) {
                val hidden = file.name.startsWith(".")
                if (hidden && !showHidden) continue
                if (needle in file.name.lowercase(Locale.ROOT)) found.add(item(file))
                if (subfolders && file.isDirectory && !isLink(file)) queue.add(file)
                if (found.size >= limit) break
            }
        }
        return found
    }

    /**
     * The files encrypting [dir] as a whole takes: every regular file in it and its subfolders,
     * leaving out links, vaults, files already encrypted, a run's leftover temporary files, and hidden
     * entries unless [showHidden] (what the browser shows is what it encrypts). With [encrypted],
     * the encrypted files instead, for decrypting a folder.
     */
    fun walk(dir: File, showHidden: Boolean, encrypted: Boolean = false): List<File> {
        val files = ArrayList<File>()
        val queue = ArrayDeque(listOf(dir))
        while (queue.isNotEmpty()) {
            val folder = queue.removeFirst()
            if (Vault.isVault(folder)) continue
            for (file in folder.listFiles().orEmpty().sortedBy { it.name }) {
                if (isLink(file) || (!showHidden && file.name.startsWith("."))) continue
                when {
                    file.isDirectory -> queue.add(file)
                    file.isFile && takes(file.name, encrypted) -> files.add(file)
                }
            }
        }
        return files
    }

    /** Whether a folder walk takes a file named [name]: never a run's leftover, and encrypted ones only when [encrypted]. */
    fun takes(name: String, encrypted: Boolean): Boolean =
        !name.lowercase(Locale.ROOT).endsWith(FileNames.TEMP_SUFFIX) && FileNames.isEncryptedName(name) == encrypted

    /** True when [dir] is a vault, or has one in it. */
    fun holdsVault(dir: File): Boolean {
        val queue = ArrayDeque(listOf(dir))
        while (queue.isNotEmpty()) {
            val folder = queue.removeFirst()
            if (Vault.isVault(folder)) return true
            folder.listFiles().orEmpty().filterTo(queue) { it.isDirectory && !isLink(it) }
        }
        return false
    }

    /** The files of [kind] in [dir] itself, encrypted ones included: what an album shows. */
    fun ofKind(dir: File, kind: FileKind): List<Item>? = dir.listFiles()?.filter { it.isFile && FileKind.of(it.name) == kind }?.map(::item)

    /**
     * What a vault shows of [entries], everything in it: the folder [path]'s own, or with [deep] all that is
     * under it, and only the files of [kind] when there is one. The ids are what [idOf] says. What is in a
     * hidden folder under [path] is as hidden as the folder.
     */
    fun ofVault(entries: List<Entry>, path: String, deep: Boolean, kind: FileKind?, idOf: (Entry) -> String): List<Item> {
        val top = VaultPaths.key(path)
        val counts = entries.filterNot(::isHidden).groupingBy { VaultPaths.key(it.parent) }.eachCount()
        val under = if (top.isEmpty()) "" else "$top/"
        val hidden = if (!deep) emptyList() else entries.filter { it.isDir && isHidden(it) }.map { VaultPaths.key(it.path) + "/" }
            .filter { it.startsWith(under) && it != under }
        return entries.filter { entry ->
            val parent = VaultPaths.key(entry.parent)
            (parent == top || (deep && (top.isEmpty() || parent.startsWith("$top/")))) && (kind == null || (!entry.isDir && FileKind.of(entry.name) == kind))
        }.map { entry ->
            Item(idOf(entry), entry.name, entry.isDir, if (entry.isDir) -1 else entry.size, entry.mtimeNs / 1_000_000,
                childCount = if (entry.isDir) counts[VaultPaths.key(entry.path)] ?: 0 else -1, markedHidden = entry.attributes and WINDOWS_HIDDEN != 0L ||
                    (hidden.isNotEmpty() && VaultPaths.key(entry.path).let { key -> hidden.any(key::startsWith) }))
        }
    }

    private fun isHidden(entry: Entry): Boolean = entry.attributes and WINDOWS_HIDDEN != 0L || entry.name.startsWith(".")

    /** The files in [chosen], entries of a vault that has [entries]: a folder gives everything under it, and none comes twice. */
    fun filesOf(entries: List<Entry>, chosen: List<Entry>): List<Entry> {
        val paths = chosen.map { VaultPaths.key(it.path) }
        return entries.filter { entry -> !entry.isDir && VaultPaths.key(entry.path).let { key -> paths.any { key == it || key.startsWith("$it/") } } }
    }

    /** Delete [file], and a folder with everything in it, without following links; false if anything stayed. */
    fun deleteTree(file: File, deleted: (File) -> Unit = {}): Boolean {
        if (file.isDirectory && !isLink(file)) file.listFiles().orEmpty().forEach { deleteTree(it, deleted) }
        val gone = file.delete()
        if (gone) deleted(file)
        return gone
    }

    /** True inside Android/data or Android/obb, which Android keeps from every other app. */
    fun isAppPrivate(path: String): Boolean {
        val lower = path.replace('\\', '/').lowercase(Locale.ROOT) + "/"
        return "/android/data/" in lower || "/android/obb/" in lower
    }

    private fun isLink(file: File): Boolean = Files.isSymbolicLink(file.toPath())
}
