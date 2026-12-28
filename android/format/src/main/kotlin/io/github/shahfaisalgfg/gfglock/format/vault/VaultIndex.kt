// VaultIndex.kt - a vault's folders and files (gfglock/core/vault/index.py): one encrypted index
// file plus an append-only journal.
//
// The index (index.gfgvi) is u64 generation | sealed JSON {"entries": [...]} and maps each path to a
// folder or to a file's blob id, size, and times. Unlocking reads it once and keeps it in memory.
// Each change appends one sealed record (u32 length | sealed JSON) to index.gfgvi.journal; save()
// folds the journal into a new index (the old one stays as index.gfgvi.bak) and starts an empty
// journal. Index and journal carry the generation in their AAD, so records from before a save are
// skipped, and a journal cut short by a crash ends at its last whole record.
//
// Paths use "/" between folders and compare without case (Python's casefold), as Windows does.

package io.github.shahfaisalgfg.gfglock.format.vault

import io.github.shahfaisalgfg.gfglock.format.Casefold
import io.github.shahfaisalgfg.gfglock.format.GfgLockException
import io.github.shahfaisalgfg.gfglock.format.PyJson
import io.github.shahfaisalgfg.gfglock.format.PyJson.field
import java.io.File
import java.io.FileOutputStream
import java.io.RandomAccessFile
import java.nio.ByteBuffer
import java.nio.file.Files
import java.nio.file.StandardCopyOption
import java.util.Locale

/** A path that can't be used, or an index that can't be read; the message suits the user. */
public class VaultPathException(message: String) : GfgLockException(message)

/** A folder or a file in the vault. */
public data class Entry(
    val path: String,
    val kind: String, // "dir" or "file"
    val fileId: String = "", // the blob's id in hex, for files
    val size: Long = 0,
    val mtimeNs: Long = 0,
    val ctimeNs: Long = 0,
    val attributes: Long = 0, // Windows file attributes the vault keeps (read-only, hidden)
    val version: Long = 0, // the blob's version when it was last written; an older blob is refused
) {
    /** The last part of the path. */
    val name: String get() = path.substringAfterLast('/')

    /** The folder the entry is in ("" for the top folder). */
    val parent: String get() = if ('/' in path) path.substringBeforeLast('/') else ""

    /** True for a folder. */
    val isDir: Boolean get() = kind == "dir"

    internal fun toJson(): Map<String, Any?> = linkedMapOf(
        "path" to path, "kind" to kind, "file_id" to fileId, "size" to size, "mtime_ns" to mtimeNs,
        "ctime_ns" to ctimeNs, "attributes" to attributes, "version" to version,
    )

    internal companion object {
        private val FIELDS = setOf("path", "kind", "file_id", "size", "mtime_ns", "ctime_ns", "attributes", "version")

        /** Entry(**item) as Python builds it: path and kind needed, nothing it doesn't know. */
        fun fromJson(item: Any?): Entry {
            val map = item as? Map<*, *> ?: throw IllegalArgumentException("an entry isn't an object")
            if (!FIELDS.containsAll(map.keys)) throw IllegalArgumentException("an entry has unknown fields")
            fun long(name: String): Long = (map[name] ?: 0L).let { (it as Number).toLong() }
            return Entry(map.field("path") as String, map.field("kind") as String, (map["file_id"] ?: "") as String,
                long("size"), long("mtime_ns"), long("ctime_ns"), long("attributes"), long("version"))
        }
    }
}

/** Path rules shared by the index and the vault. */
public object VaultPaths {
    private const val BAD_CHARS = "<>:\"|?*\\"
    private val RESERVED: Set<String> = buildSet {
        addAll(listOf("CON", "PRN", "AUX", "NUL"))
        for (i in 1..9) {
            add("COM$i")
            add("LPT$i")
        }
    }

    /** The path in the vault's form ("Folder/name.ext"); [VaultPathException] for a name Windows can't use. */
    public fun clean(path: String): String {
        val parts = path.replace('\\', '/').split('/').filter { it != "" && it != "." }
        for (part in parts) {
            if (part == ".." || part.any { it in BAD_CHARS || it.code < 32 } || part.endsWith(".") || part.endsWith(" ") ||
                part.substringBefore('.').uppercase(Locale.ROOT) in RESERVED || part.codePointCount(0, part.length) > 255 ||
                hasLoneSurrogate(part) // UTF-8 has no form for one, so the desktop couldn't store it either
            ) {
                throw VaultPathException("${PyJson.repr(part)} can't be used as a name")
            }
        }
        return parts.joinToString("/")
    }

    private fun hasLoneSurrogate(text: String): Boolean {
        var i = 0
        while (i < text.length) {
            val c = text[i]
            if (Character.isHighSurrogate(c) && i + 1 < text.length && Character.isLowSurrogate(text[i + 1])) {
                i += 2
                continue
            }
            if (Character.isSurrogate(c)) return true
            i++
        }
        return false
    }

    /** The key two paths share when they name the same thing (Python's str.casefold). */
    public fun key(path: String): String = Casefold.fold(path)
}

/** The vault's folder tree in memory, with every change journaled. Thread-safe. */
public class VaultIndex(private val folder: File, private val key: ByteArray, private val vaultId: ByteArray) {
    private var entries = LinkedHashMap<String, Entry>()
    private var journal: FileOutputStream? = null
    private var sequence = 0L
    private var closed = false

    /** How many times the index was saved; it only rises, so a lower one means an older copy. */
    public var generation: Long = 0
        private set

    /** True when changes wait in the journal. */
    public var changedSinceSave: Boolean = false
        private set

    /** True when the index was damaged, so what changed since the one before it is missing. */
    internal var fromBackup: Boolean = false
        private set

    // ── Loading and saving ────────────────────────────────────────────

    /** Read the index (or its backup when the index is missing or damaged) and replay the journal. */
    @Synchronized
    public fun load() {
        closeJournal()
        closed = false
        var loaded = false
        for (name in listOf(INDEX_FILE, BACKUP_FILE)) {
            val file = File(folder, name)
            if (!file.isFile) continue
            try {
                readIndex(file.readBytes())
                fromBackup = name == BACKUP_FILE && File(folder, INDEX_FILE).exists()
                loaded = true
                break
            } catch (error: Exception) {
                continue
            }
        }
        if (!loaded) {
            if (File(folder, INDEX_FILE).exists() || File(folder, BACKUP_FILE).exists()) {
                throw VaultPathException("the vault's list of files is damaged; use Repair to rebuild it")
            }
            entries = LinkedHashMap()
            generation = 0
        }
        replayJournal()
    }

    private fun readIndex(raw: ByteArray) {
        if (raw.size < 8) throw VaultKeyException("the vault's list of files is damaged")
        val head = raw.copyOf(8)
        val plain = VaultKeys.openSealed(key, raw.copyOfRange(8, raw.size), INDEX_AAD + vaultId + head,
            "the vault's list of files is damaged")
        val data = PyJson.loads(plain.toString(Charsets.UTF_8)) as Map<*, *>
        val loaded = LinkedHashMap<String, Entry>()
        for (item in data.field("entries") as List<*>) {
            val entry = Entry.fromJson(item)
            loaded[VaultPaths.key(entry.path)] = entry
        }
        entries = loaded
        generation = ByteBuffer.wrap(head).long
    }

    private fun replayJournal() {
        val file = File(folder, JOURNAL_FILE)
        sequence = 0
        if (!file.isFile) return
        val raw = file.readBytes()
        var offset = 0
        var goodEnd = 0
        while (offset + 4 <= raw.size) {
            val length = ByteBuffer.wrap(raw, offset, 4).int.toLong() and 0xffffffffL
            if (length > MAX_RECORD || offset + 4 + length > raw.size) break
            val body = raw.copyOfRange(offset + 4, offset + 4 + length.toInt())
            val plain = try {
                VaultKeys.openSealed(key, body, recordAad(sequence), "")
            } catch (error: VaultKeyException) {
                break // a record from before the last save, or one a crash cut short
            }
            apply(PyJson.loads(plain.toString(Charsets.UTF_8)) as Map<*, *>)
            sequence++
            offset += 4 + length.toInt()
            goodEnd = offset
        }
        if (goodEnd != raw.size) {
            RandomAccessFile(file, "rw").use { it.setLength(goodEnd.toLong()) } // new records follow good ones
        }
        changedSinceSave = sequence > 0
    }

    private fun recordAad(sequence: Long): ByteArray =
        JOURNAL_AAD + vaultId + ByteBuffer.allocate(16).putLong(generation).putLong(sequence).array()

    /** Write the whole index and start an empty journal. */
    @Synchronized
    public fun save() {
        checkOpen()
        val next = generation + 1
        val head = ByteBuffer.allocate(8).putLong(next).array()
        val body = PyJson.dumps(mapOf("entries" to entries.values.map { it.toJson() }), PyJson.Style.COMPACT)
            .toByteArray(Charsets.UTF_8)
        val sealed = head + VaultKeys.seal(key, body, INDEX_AAD + vaultId + head)
        val temp = File(folder, "$INDEX_FILE.tmp")
        FileOutputStream(temp).use {
            it.write(sealed)
            it.flush()
            it.fd.sync()
        }
        val current = File(folder, INDEX_FILE)
        if (current.exists()) {
            Files.move(current.toPath(), File(folder, BACKUP_FILE).toPath(), StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE)
        }
        Files.move(temp.toPath(), current.toPath(), StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE)
        generation = next
        sequence = 0
        changedSinceSave = false
        closeJournal()
        File(folder, JOURNAL_FILE).delete() // one that stays is started over by the next record
    }

    /**
     * Save when anything changed, and close the journal. Nothing can change after this until [load]: the
     * next unlock has the files to itself.
     */
    @Synchronized
    public fun close() {
        try {
            if (changedSinceSave && !closed) save()
        } finally {
            closed = true
            closeJournal()
        }
    }

    private fun checkOpen() {
        if (closed) throw VaultPathException("the vault is locked")
    }

    private fun closeJournal() {
        journal?.close()
        journal = null
    }

    private fun record(op: Map<String, Any?>) {
        checkOpen()
        // The first record since a save starts the journal over: older ones before it would end the replay.
        val out = journal ?: FileOutputStream(File(folder, JOURNAL_FILE), sequence > 0).also { journal = it }
        val body = VaultKeys.seal(key, PyJson.dumps(op).toByteArray(Charsets.UTF_8), recordAad(sequence))
        out.write(ByteBuffer.allocate(4).putInt(body.size).array() + body)
        out.flush()
        out.fd.sync()
        sequence++
        changedSinceSave = true
    }

    // ── Reading ───────────────────────────────────────────────────────

    /** The entry at this path; the root ("") is a folder. */
    @Synchronized
    public fun get(path: String): Entry? {
        val clean = VaultPaths.clean(path)
        if (clean.isEmpty()) return Entry("", "dir")
        return entries[VaultPaths.key(clean)]
    }

    /** The folders and files directly inside a folder, folders first, then by name. */
    @Synchronized
    public fun children(path: String): List<Entry> {
        val parent = VaultPaths.key(VaultPaths.clean(path))
        return entries.values.filter { VaultPaths.key(it.parent) == parent }
            .sortedWith(compareBy<Entry> { !it.isDir }.thenComparator { a, b -> PyJson.compareCodePoints(Casefold.fold(a.name), Casefold.fold(b.name)) })
    }

    /** Every file in the vault. */
    @Synchronized
    public fun files(): List<Entry> = entries.values.filter { !it.isDir }

    /** Every entry, in the index's order. */
    @Synchronized
    public fun all(): List<Entry> = entries.values.toList()

    /** (file count, total content size). */
    @Synchronized
    public fun totals(): Pair<Int, Long> = files().let { files -> files.size to files.sumOf { it.size } }

    /** [path], or "name (2).ext" and so on when something already has that name. */
    @Synchronized
    public fun uniquePath(path: String): String {
        val clean = VaultPaths.clean(path)
        if (get(clean) == null) return clean
        val parent = clean.substringBeforeLast('/', "")
        val name = clean.substringAfterLast('/')
        val hasDot = '.' in name.trimStart('.')
        val stem = if (hasDot) name.substringBeforeLast('.') else name
        val ext = if (hasDot) name.substringAfterLast('.') else ""
        val dot = if (hasDot) "." else ""
        for (number in 2 until 10_000) {
            val candidate = "$stem ($number)$dot$ext"
            val full = if (parent.isNotEmpty()) "$parent/$candidate" else candidate
            if (get(full) == null) return full
        }
        throw VaultPathException("too many files share that name")
    }

    // ── Changing ──────────────────────────────────────────────────────

    /** Add or replace an entry, adding any missing parent folders. */
    @Synchronized
    public fun put(entry: Entry): Entry {
        val clean = entry.copy(path = VaultPaths.clean(entry.path))
        if (clean.path.isEmpty()) throw VaultPathException("the vault's top folder can't be replaced")
        val parent = clean.parent
        if (parent.isNotEmpty()) {
            val existing = get(parent)
            if (existing == null) {
                put(Entry(parent, "dir", mtimeNs = clean.mtimeNs, ctimeNs = clean.ctimeNs))
            } else if (!existing.isDir) {
                throw VaultPathException("${existing.name} is a file, not a folder")
            }
        }
        record(linkedMapOf("op" to "put", "entry" to clean.toJson()))
        entries[VaultPaths.key(clean.path)] = clean
        return clean
    }

    /** Remove an entry (and everything in it, for a folder); returns what was removed. */
    @Synchronized
    public fun remove(path: String): List<Entry> {
        val clean = VaultPaths.clean(path)
        val gone = matching(clean).map { entries.getValue(it) }
        if (gone.isNotEmpty()) {
            record(linkedMapOf("op" to "remove", "path" to clean))
            gone.forEach { entries.remove(VaultPaths.key(it.path)) }
        }
        return gone
    }

    /** Move or rename an entry (a folder moves with everything in it). */
    @Synchronized
    public fun rename(old: String, new: String): Entry {
        val from = VaultPaths.clean(old)
        val to = VaultPaths.clean(new)
        val entry = get(from)
        if (entry == null || from.isEmpty()) throw VaultPathException("that item isn't in the vault any more")
        val target = get(to)
        if (target != null && VaultPaths.key(from) != VaultPaths.key(to)) throw VaultPathException("${target.name} is already there")
        if (VaultPaths.key(to).startsWith(VaultPaths.key(from) + "/")) throw VaultPathException("a folder can't go inside itself")
        val parent = to.substringBeforeLast('/', "")
        if (parent.isNotEmpty() && get(parent) == null) put(Entry(parent, "dir", mtimeNs = entry.mtimeNs, ctimeNs = entry.ctimeNs))
        record(linkedMapOf("op" to "rename", "old" to from, "new" to to))
        move(from, to)
        return entries.getValue(VaultPaths.key(to))
    }

    /** Start over with these entries (Repair), then save. */
    @Synchronized
    public fun replaceAll(newEntries: List<Entry>) {
        checkOpen()
        entries = LinkedHashMap<String, Entry>().also { map -> newEntries.forEach { map[VaultPaths.key(it.path)] = it } }
        save()
    }

    private fun matching(path: String): List<String> {
        val key = VaultPaths.key(path)
        val prefix = "$key/"
        return entries.keys.filter { it == key || it.startsWith(prefix) }
    }

    private fun move(old: String, new: String) {
        val moved = matching(old).map { entries.getValue(it) }
        moved.forEach { entries.remove(VaultPaths.key(it.path)) }
        for (entry in moved) {
            val path = new + entry.path.substring(minOf(old.length, entry.path.length)) // Python's slice
            entries[VaultPaths.key(path)] = entry.copy(path = path)
        }
    }

    // Replay one journal record.
    private fun apply(op: Map<*, *>) {
        when (op["op"]) {
            "put" -> Entry.fromJson(op["entry"]).let { entries[VaultPaths.key(it.path)] = it }
            "remove" -> matching(op["path"] as String).forEach { entries.remove(it) }
            "rename" -> move(op["old"] as String, op["new"] as String)
        }
    }

    public companion object {
        public const val INDEX_FILE: String = "index.gfgvi"
        public const val BACKUP_FILE: String = "index.gfgvi.bak"
        public const val JOURNAL_FILE: String = "index.gfgvi.journal"
        private val INDEX_AAD = "gfgLock vault index".toByteArray()
        private val JOURNAL_AAD = "gfgLock vault journal".toByteArray()
        private const val MAX_RECORD = 1L shl 20
    }
}
