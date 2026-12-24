// Vault.kt - a vault folder (gfglock/core/vault/vault.py): its header, unlocking it, and the file
// operations every front end shares.
//
// A vault is an ordinary folder:
//   vault.gfgv            the header (JSON): id, Argon2id settings and salt, the master key wrapped
//                         by the password and by the recovery key, the vault's name sealed with a
//                         key from the master key, for a vault that takes files while locked its
//                         X25519 public key and the private key wrapped by the master key, and an
//                         HMAC over all of it (Python's canonical JSON of the fields)
//   index.gfgvi(.journal) the folder tree (VaultIndex)
//   data/ab/<id>          one blob per file (Blob)
//   inbox/<id>            files added while the vault was locked, sealed to its public key
//
// The header's MAC uses a key derived from the master key, so a header changed on disk (a lowered
// Argon2id cost, a public key added or swapped) is caught as soon as the vault is unlocked.

package io.github.shahfaisalgfg.gfglock.format.vault

import io.github.shahfaisalgfg.gfglock.format.Argon2id
import io.github.shahfaisalgfg.gfglock.format.CancelSignal
import io.github.shahfaisalgfg.gfglock.format.FormatException
import io.github.shahfaisalgfg.gfglock.format.GfgLockException
import io.github.shahfaisalgfg.gfglock.format.KdfParams
import io.github.shahfaisalgfg.gfglock.format.PyJson
import io.github.shahfaisalgfg.gfglock.format.hexToBytes
import io.github.shahfaisalgfg.gfglock.format.hmacSha256
import io.github.shahfaisalgfg.gfglock.format.randomBytes
import io.github.shahfaisalgfg.gfglock.format.readUpTo
import io.github.shahfaisalgfg.gfglock.format.toHex
import java.io.File
import java.io.FileOutputStream
import java.io.InputStream
import java.io.OutputStream
import java.nio.ByteBuffer
import java.nio.charset.CodingErrorAction
import java.nio.file.Files
import java.nio.file.StandardCopyOption
import java.security.MessageDigest
import java.time.OffsetDateTime
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import java.time.temporal.ChronoUnit
import java.util.Base64

/** Anything a vault operation reports to the user, in plain words. */
public class VaultException(message: String, cause: Throwable? = null) : GfgLockException(message, cause)

/** Progress of a copy: (bytes done, bytes in all, or -1 when unknown). */
public typealias VaultProgress = (Long, Long) -> Unit

/** The contents of vault.gfgv. */
public class VaultHeader(
    public val vaultId: ByteArray,
    public val nameSlot: ByteArray,
    public val created: String,
    public val kdf: KdfParams,
    public val salt: ByteArray,
    public val passwordSlot: ByteArray,
    public val recoverySlot: ByteArray,
    public val publicKey: ByteArray = ByteArray(0), // empty for a sealed vault
    public val privateSlot: ByteArray = ByteArray(0),
    public val mac: ByteArray = ByteArray(0),
) {
    /** True when files can be added while the vault is locked (it has a public key). */
    public val takesLockedFiles: Boolean get() = publicKey.isNotEmpty()

    internal fun copy(
        kdf: KdfParams = this.kdf,
        salt: ByteArray = this.salt,
        passwordSlot: ByteArray = this.passwordSlot,
        recoverySlot: ByteArray = this.recoverySlot,
        publicKey: ByteArray = this.publicKey,
        privateSlot: ByteArray = this.privateSlot,
        mac: ByteArray = this.mac,
    ): VaultHeader = VaultHeader(vaultId, nameSlot, created, kdf, salt, passwordSlot, recoverySlot, publicKey, privateSlot, mac)

    private fun fields(): LinkedHashMap<String, Any?> = linkedMapOf(
        "format" to FORMAT, "version" to FORMAT_VERSION.toLong(), "id" to vaultId.toHex(), "name_slot" to b64(nameSlot),
        "created" to created,
        "kdf" to linkedMapOf("memory_kib" to kdf.memoryKib.toLong(), "iterations" to kdf.iterations.toLong(), "lanes" to kdf.lanes.toLong()),
        "salt" to b64(salt), "password_slot" to b64(passwordSlot),
        "recovery_slot" to b64(recoverySlot), "public_key" to b64(publicKey),
        "private_slot" to b64(privateSlot),
    )

    /** The exact bytes the MAC covers: json.dumps(fields, sort_keys=True, separators=(",", ":")). */
    internal fun macBody(): ByteArray = PyJson.dumps(fields(), PyJson.Style.COMPACT, sortKeys = true).toByteArray(Charsets.UTF_8)

    internal fun computeMac(master: ByteArray): ByteArray =
        hmacSha256(VaultKeys.subkey(master, "gfgLock vault header mac".toByteArray()), macBody())

    internal fun signed(master: ByteArray): VaultHeader = copy(mac = computeMac(master))

    internal fun verify(master: ByteArray) {
        if (!MessageDigest.isEqual(mac, computeMac(master))) throw VaultException("the vault's header was changed outside gfgLock")
    }

    /** vault.gfgv's text, as json.dump(..., indent=2) writes it. */
    internal fun toText(): String = PyJson.dumpsIndented(fields().also { it["mac"] = b64(mac) })

    /** Write vault.gfgv atomically. */
    internal fun save(folder: File) {
        val temp = File(folder, "$VAULT_FILE.tmp")
        FileOutputStream(temp).use {
            it.write(toText().toByteArray(Charsets.UTF_8))
            it.flush()
            it.fd.sync()
        }
        Files.move(temp.toPath(), File(folder, VAULT_FILE).toPath(), StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE)
    }

    public companion object {
        public const val VAULT_FILE: String = "vault.gfgv"
        public const val FORMAT: String = "gfgLock vault"
        public const val FORMAT_VERSION: Int = 2
        public const val ID_SIZE: Int = 16
        private const val DAMAGED = "the vault's header is damaged"

        private fun b64(data: ByteArray): String = Base64.getEncoder().encodeToString(data)

        // base64.b64decode(text, validate=True): the standard alphabet with its padding.
        private fun unb64(value: Any?): ByteArray {
            if (value !is String || value.length % 4 != 0) throw VaultException(DAMAGED)
            try {
                return Base64.getDecoder().decode(value)
            } catch (error: IllegalArgumentException) {
                throw VaultException(DAMAGED, error)
            }
        }

        /** The header in [folder]; [VaultException] when it isn't a vault or can't be read. */
        public fun load(folder: File): VaultHeader {
            val file = File(folder, VAULT_FILE)
            if (!file.exists()) throw VaultException("this folder isn't a vault")
            val data = try {
                val text = Charsets.UTF_8.newDecoder().onMalformedInput(CodingErrorAction.REPORT)
                    .decode(ByteBuffer.wrap(file.readBytes())).toString()
                PyJson.loads(text)
            } catch (error: Exception) {
                throw VaultException("the vault's header can't be read", error)
            }
            if (data !is Map<*, *> || data["format"] != FORMAT) throw VaultException("this folder isn't a vault")
            val version = data["version"]
            if (version is Long && version < FORMAT_VERSION) {
                throw VaultException("this vault was made by an early test version of gfgLock and can't be opened by this one")
            }
            if (version != FORMAT_VERSION.toLong()) throw VaultException("this vault needs a newer gfgLock")
            val header = try {
                val kdfMap = data["kdf"] as Map<*, *>
                val kdf = KdfParams(intField(kdfMap["memory_kib"]), intField(kdfMap["iterations"]), intField(kdfMap["lanes"]))
                kdf.check()
                val id = data["id"] as String
                VaultHeader(hexToBytes(id.filterNot { it.isWhitespace() }), unb64(data["name_slot"]), data["created"] as String, kdf,
                    unb64(data["salt"]), unb64(data["password_slot"]), unb64(data["recovery_slot"]),
                    unb64(data["public_key"]), unb64(data["private_slot"]), unb64(data["mac"]))
            } catch (error: VaultException) {
                throw error
            } catch (error: FormatException) {
                throw VaultException(DAMAGED, error)
            } catch (error: RuntimeException) {
                throw VaultException(DAMAGED, error)
            }
            if (header.vaultId.size != ID_SIZE || header.publicKey.size !in setOf(0, VaultKeys.PUBLIC_KEY_SIZE) ||
                header.publicKey.isNotEmpty() != header.privateSlot.isNotEmpty()
            ) {
                throw VaultException(DAMAGED)
            }
            return header
        }

        private fun intField(value: Any?): Int {
            val number = (value as? Long) ?: throw VaultException(DAMAGED)
            if (number !in Int.MIN_VALUE..Int.MAX_VALUE) throw VaultException(DAMAGED)
            return number.toInt()
        }
    }
}

/** A vault as it is while locked: its header, unlocking, and adding files to its inbox. */
public class Vault(public val folder: File, public val header: VaultHeader) {
    /** The vault's id in hex. */
    public val vaultId: String get() = header.vaultId.toHex()

    /** True when files can be added while it is locked. */
    public val takesLockedFiles: Boolean get() = header.takesLockedFiles

    /** The public key's fingerprint, which apps adding files pin ("" for a sealed vault). */
    public val fingerprint: String get() = if (header.publicKey.isNotEmpty()) VaultKeys.fingerprint(header.publicKey) else ""

    /** The vault unlocked with its password; [VaultException] "wrong password" when it isn't. */
    public fun unlock(password: String, argon2: Argon2id): UnlockedVault {
        val master = masterFor(password, argon2) ?: throw VaultException("wrong password")
        return unlocked(master)
    }

    /**
     * True when the password opens this vault. Only the key is unwrapped: no file or list of files
     * is read or written, so it is safe while the vault is open elsewhere.
     */
    public fun checkPassword(password: String, argon2: Argon2id): Boolean {
        val master = masterFor(password, argon2) ?: return false
        header.verify(master)
        return true
    }

    private fun masterFor(password: String, argon2: Argon2id): ByteArray? {
        val kek = VaultKeys.passwordKek(password, header.kdf, header.salt, argon2)
        return try {
            VaultKeys.openSealed(kek, header.passwordSlot, PASSWORD_AAD + header.vaultId, "")
        } catch (error: VaultKeyException) {
            null
        }
    }

    /** The vault unlocked with its recovery key; set a new password with [UnlockedVault.changePassword] next. */
    public fun recover(recoveryText: String): UnlockedVault {
        val recovery = try {
            VaultKeys.parseRecoveryKey(recoveryText)
        } catch (error: VaultKeyException) {
            throw VaultException(error.message ?: "", error)
        }
        val master = try {
            VaultKeys.openSealed(VaultKeys.recoveryKek(recovery, header.vaultId), header.recoverySlot, RECOVERY_AAD + header.vaultId, "")
        } catch (error: VaultKeyException) {
            throw VaultException("that recovery key belongs to another vault", error)
        }
        return unlocked(master)
    }

    /**
     * The vault unlocked with its master key, kept by the app since a password unlock (a biometric
     * unlock). The header's MAC is checked as with the password; a key from another vault fails it.
     */
    public fun unlockWithMasterKey(master: ByteArray): UnlockedVault {
        if (master.size != VaultKeys.KEY_SIZE) throw VaultException("the vault's key is damaged")
        return unlocked(master.copyOf())
    }

    private fun unlocked(master: ByteArray): UnlockedVault {
        header.verify(master)
        return UnlockedVault(folder, header, master)
    }

    /**
     * Seal a file into the inbox without the password; it joins [into] at the next unlock. [pinned]
     * is the public-key fingerprint the caller saw while the vault was unlocked: a different key
     * means the header was replaced, and nothing is written. Returns the inbox file.
     */
    public fun addLocked(
        source: InputStream,
        name: String,
        mtimeNs: Long,
        ctimeNs: Long,
        into: String = DEFAULT_INBOX_FOLDER,
        pinned: String = "",
        progress: VaultProgress? = null,
        stop: CancelSignal? = null,
        size: Long = -1,
    ): File {
        if (!header.takesLockedFiles) throw VaultException("this vault is sealed: it takes files only while it is unlocked in gfgLock")
        if (pinned.isNotEmpty() && pinned != fingerprint) {
            throw VaultException("this vault's key changed since it was linked; unlock it in gfgLock to check it")
        }
        val folderPath = VaultPaths.clean(into)
        val path = if (folderPath.isNotEmpty()) "$folderPath/$name" else name
        val target = File(File(folder, "inbox"), randomBytes(VaultHeader.ID_SIZE).toHex())
        val blob = Blob.createSealed(target, header.publicKey, BlobMeta(VaultPaths.clean(path), mtimeNs, ctimeNs))
        copyInto(source, blob, target, size, progress, stop)
        return target
    }

    /** How many files wait in the inbox for the next unlock (none for a sealed vault, which never takes them). */
    public fun pendingInbox(): Int {
        val inbox = File(folder, "inbox")
        if (!takesLockedFiles || !inbox.isDirectory) return 0
        return inbox.listFiles()?.count { it.isFile } ?: 0
    }

    public companion object {
        public const val DEFAULT_INBOX_FOLDER: String = "Downloads"
        internal val PASSWORD_AAD = "gfgLock vault password slot".toByteArray()
        internal val RECOVERY_AAD = "gfgLock vault recovery slot".toByteArray()
        internal val PRIVATE_AAD = "gfgLock vault private key".toByteArray()
        internal val NAME_AAD = "gfgLock vault name".toByteArray()
        internal val NAME_KEY = "gfgLock vault name key".toByteArray()
        internal const val COPY_STEP = Blob.CHUNK_SIZE * 16

        /** True when the folder holds a vault header. */
        public fun isVault(folder: File): Boolean = File(folder, VaultHeader.VAULT_FILE).isFile

        /** The locked vault in [folder]. */
        public fun open(folder: File): Vault = Vault(folder, VaultHeader.load(folder))

        /**
         * Make a new vault in an empty (or new) folder; returns it unlocked, and its recovery key's
         * text. A sealed vault (the default) takes files only while unlocked; [takesLockedFiles]
         * gives it a public key so files can be added while it is locked.
         */
        public fun create(
            folder: File,
            name: String,
            password: String,
            argon2: Argon2id,
            kdf: KdfParams = KdfParams.DEFAULT,
            takesLockedFiles: Boolean = false,
        ): Pair<UnlockedVault, String> {
            val trimmed = name.trim()
            if (trimmed.isEmpty()) throw VaultException("give the vault a name")
            if (password.isEmpty()) throw VaultException("choose a password")
            if (folder.exists() && !folder.list().isNullOrEmpty()) throw VaultException("choose an empty folder for the vault")
            folder.mkdirs()
            val vaultId = randomBytes(VaultHeader.ID_SIZE)
            val master = VaultKeys.newKey()
            val salt = randomBytes(16)
            val recovery = VaultKeys.newRecoveryKey()
            val (public, privateSlot) = if (takesLockedFiles) keyPair(master, vaultId) else ByteArray(0) to ByteArray(0)
            val header = VaultHeader(
                vaultId, sealName(master, vaultId, trimmed), nowIso(), kdf, salt,
                VaultKeys.seal(VaultKeys.passwordKek(password, kdf, salt, argon2), master, PASSWORD_AAD + vaultId),
                VaultKeys.seal(VaultKeys.recoveryKek(recovery, vaultId), master, RECOVERY_AAD + vaultId),
                public, privateSlot,
            ).signed(master)
            File(folder, "data").mkdirs()
            header.save(folder)
            val unlocked = UnlockedVault(folder, header, master)
            unlocked.index.save()
            return unlocked to VaultKeys.formatRecoveryKey(recovery)
        }

        // datetime.now(timezone.utc).isoformat(timespec="seconds"): 2026-12-09T10:00:00+00:00
        private fun nowIso(): String = OffsetDateTime.now(ZoneOffset.UTC).truncatedTo(ChronoUnit.SECONDS)
            .format(DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm:ssxxx"))

        internal fun sealName(master: ByteArray, vaultId: ByteArray, name: String): ByteArray =
            VaultKeys.seal(VaultKeys.subkey(master, NAME_KEY), name.toByteArray(Charsets.UTF_8), NAME_AAD + vaultId)

        // A new public key and its private key wrapped by the master key (the header's two fields).
        internal fun keyPair(master: ByteArray, vaultId: ByteArray): Pair<ByteArray, ByteArray> {
            val (private, public) = VaultKeys.newKeyPair()
            return public to VaultKeys.seal(master, private, PRIVATE_AAD + vaultId)
        }

        // Stream bytes into a new blob; a stopped or failed copy leaves no blob behind. With
        // size >= 0, progress reports against it.
        internal fun copyInto(source: InputStream, blob: Blob, target: File, size: Long, progress: VaultProgress?, stop: CancelSignal?) {
            var done = 0L
            try {
                blob.use {
                    val buffer = ByteArray(COPY_STEP)
                    while (true) {
                        val n = readUpTo(source, buffer, 0, buffer.size)
                        if (n == 0) break
                        if (stop != null && stop.isCancelled()) throw VaultException("stopped")
                        it.write(done, buffer, 0, n)
                        done += n
                        progress?.invoke(done, size)
                    }
                    it.flush()
                }
            } catch (error: Throwable) {
                target.delete()
                throw error
            }
        }
    }
}

/** An unlocked vault: its master key, its folder tree, and the operations on its files. */
public class UnlockedVault internal constructor(
    public val folder: File,
    header: VaultHeader,
    private val master: ByteArray,
) : AutoCloseable {
    /** The header as last saved. */
    public var header: VaultHeader = header
        private set
    private var privateKey: ByteArray? = openPrivate()

    /** The vault's name. */
    public val name: String = VaultKeys.openSealed(VaultKeys.subkey(master, Vault.NAME_KEY), header.nameSlot,
        Vault.NAME_AAD + header.vaultId, "the vault's header is damaged").toString(Charsets.UTF_8)

    /** The folder tree. */
    public val index: VaultIndex = VaultIndex(folder, VaultKeys.subkey(master, "gfgLock vault index key".toByteArray()), header.vaultId)

    init {
        index.load()
    }

    private fun openPrivate(): ByteArray? {
        if (header.privateSlot.isEmpty()) return null
        return VaultKeys.openSealed(master, header.privateSlot, Vault.PRIVATE_AAD + header.vaultId, "the vault's header is damaged")
    }

    /** The vault's id in hex. */
    public val vaultId: String get() = header.vaultId.toHex()

    /** True when files can be added while it is locked. */
    public val takesLockedFiles: Boolean get() = header.takesLockedFiles

    /** The public key's fingerprint ("" for a sealed vault). */
    public val fingerprint: String get() = if (header.publicKey.isNotEmpty()) VaultKeys.fingerprint(header.publicKey) else ""

    /** The master key, for code that reads and writes blobs itself (the Files provider). */
    public val masterKey: ByteArray get() = master

    /**
     * Let files be added while the vault is locked (a new public key), or seal it (the key is
     * dropped, so files sealed to it are refused). Files waiting in the inbox join first.
     */
    public fun setTakesLockedFiles(on: Boolean) {
        if (on == takesLockedFiles) return
        val (public, privateSlot) = if (on) {
            Vault.keyPair(master, header.vaultId)
        } else {
            absorbInbox()
            ByteArray(0) to ByteArray(0)
        }
        saveHeader(header.copy(publicKey = public, privateSlot = privateSlot))
        privateKey = openPrivate()
    }

    // ── Files ─────────────────────────────────────────────────────────

    /** Encrypt a stream into the vault at [dest] (a free name is picked when it is taken). */
    public fun addFile(
        source: InputStream,
        dest: String,
        mtimeNs: Long,
        ctimeNs: Long,
        progress: VaultProgress? = null,
        stop: CancelSignal? = null,
        size: Long = -1,
    ): Entry {
        val path = index.uniquePath(dest)
        val fileId = randomBytes(Blob.ID_SIZE)
        val target = Blob.blobPath(folder, fileId)
        val blob = Blob.create(target, master, BlobMeta(path, mtimeNs, ctimeNs), fileId)
        Vault.copyInto(source, blob, target, size, progress, stop)
        return index.put(Entry(path, "file", fileId.toHex(), blob.size, mtimeNs, ctimeNs, version = blob.version))
    }

    /** A new, empty file at [path] (which must be free), open for writing. */
    public fun createFile(path: String, attributes: Long = 0): Pair<Entry, Blob> {
        if (index.get(path) != null) throw VaultException("something with that name is already there")
        val now = System.currentTimeMillis() * 1_000_000
        val fileId = randomBytes(Blob.ID_SIZE)
        val blob = Blob.create(Blob.blobPath(folder, fileId), master, BlobMeta(VaultPaths.clean(path), now, now), fileId)
        val entry = try {
            index.put(Entry(path, "file", fileId.toHex(), 0, now, now, attributes, version = blob.version))
        } catch (error: Throwable) {
            blob.close()
            Blob.blobPath(folder, fileId).delete()
            throw error
        }
        return entry to blob
    }

    /** Store an entry's changed size, times, or attributes. */
    public fun setEntry(entry: Entry): Entry = index.put(entry)

    /** Make a folder (and its parents); an existing folder is returned as it is. */
    public fun makeFolder(path: String): Entry {
        val existing = index.get(path)
        if (existing != null) {
            if (!existing.isDir) throw VaultException("${existing.name} is a file, not a folder")
            return existing
        }
        val now = System.currentTimeMillis() * 1_000_000
        return index.put(Entry(path, "dir", mtimeNs = now, ctimeNs = now))
    }

    /** Open a file's blob; one older than the index records (an earlier copy put back) is refused. */
    public fun openFile(path: String, writable: Boolean = false): Blob {
        val entry = index.get(path)
        if (entry == null || entry.isDir) throw VaultException("that file isn't in the vault any more")
        val blob = Blob.open(Blob.blobPath(folder, hexToBytes(entry.fileId)), master, writable)
        if (blob.version < entry.version) {
            blob.close()
            throw BlobException("${entry.name} was replaced by an older copy of itself outside gfgLock")
        }
        return blob
    }

    /** Decrypt a vault file into [output]. A damaged file, or an older copy put in its place, is a [VaultException]. */
    public fun export(path: String, output: OutputStream, progress: VaultProgress? = null, stop: CancelSignal? = null) {
        try {
            openFile(path).use { blob ->
                var done = 0L
                while (done < blob.size) {
                    if (stop != null && stop.isCancelled()) throw VaultException("stopped")
                    val data = blob.read(done, Vault.COPY_STEP)
                    output.write(data)
                    done += data.size
                    progress?.invoke(done, blob.size)
                }
            }
        } catch (error: BlobException) {
            throw VaultException(error.message ?: "", error)
        }
    }

    /** Delete a file or folder from the vault for good; returns how many files went. */
    public fun remove(path: String): Int {
        val removed = index.remove(path)
        for (entry in removed) if (!entry.isDir) Blob.blobPath(folder, hexToBytes(entry.fileId)).delete()
        return removed.count { !it.isDir }
    }

    /** Move or rename a file or folder; each moved file's blob learns its new path (for Repair). */
    public fun rename(old: String, new: String): Entry {
        val entry = index.rename(old, new)
        val moved = if (!entry.isDir) listOf(entry) else {
            val prefix = VaultPaths.key(entry.path) + "/"
            index.files().filter { VaultPaths.key(it.path).startsWith(prefix) }
        }
        moved.forEach(::storeMeta)
        return entry
    }

    private fun storeMeta(entry: Entry) {
        Blob.open(Blob.blobPath(folder, hexToBytes(entry.fileId)), master, writable = true).use {
            it.setMeta(BlobMeta(entry.path, entry.mtimeNs, entry.ctimeNs))
        }
    }

    // ── Inbox, repair ─────────────────────────────────────────────────

    /**
     * Move files added while the vault was locked into its folders; returns them. A sealed vault
     * has no private key, so anything in its inbox stays there unopened (see [foreignInbox]).
     */
    public fun absorbInbox(): List<Entry> {
        val inbox = File(folder, "inbox")
        val private = privateKey
        if (!inbox.isDirectory || private == null) return emptyList()
        val added = ArrayList<Entry>()
        for (sealed in inbox.listFiles().orEmpty().sortedBy { it.name.lowercase() }) {
            if (!sealed.isFile) continue
            val fileId: ByteArray
            val meta: BlobMeta
            val size: Long
            val version: Long
            try {
                val read = Blob.readMeta(sealed, master, private)
                fileId = read.first
                meta = read.third
                Blob.rewrap(sealed, master, private)
                Blob.open(sealed, master).use {
                    size = it.size
                    version = it.version
                }
            } catch (error: GfgLockException) {
                continue // one that was cut short or isn't for this vault stays for Repair to report
            } catch (error: java.io.IOException) {
                continue
            }
            val dest = index.uniquePath(meta.path)
            val target = Blob.blobPath(folder, fileId)
            target.parentFile?.mkdirs()
            Files.move(sealed.toPath(), target.toPath(), StandardCopyOption.REPLACE_EXISTING)
            val entry = index.put(Entry(dest, "file", fileId.toHex(), size, meta.mtimeNs, meta.ctimeNs, version = version))
            if (dest != meta.path) storeMeta(entry)
            added.add(entry)
        }
        return added
    }

    /** How many files wait in the inbox of a sealed vault: put there outside gfgLock, never added. */
    public fun foreignInbox(): Int {
        val inbox = File(folder, "inbox")
        if (privateKey != null || !inbox.isDirectory) return 0
        return inbox.listFiles()?.count { it.isFile } ?: 0
    }

    /** Rebuild the folder tree from the blobs; returns (files found, files that couldn't be read). */
    public fun repair(): Pair<Int, Int> {
        val entries = ArrayList<Entry>()
        var bad = 0
        val data = File(folder, "data")
        val paths = HashSet<String>()
        val blobs = data.listFiles().orEmpty().filter { it.isDirectory }
            .flatMap { sub -> sub.listFiles().orEmpty().toList() }
            .sortedBy { "${it.parentFile.name}/${it.name}".lowercase() }
        for (blobFile in blobs) {
            val fileId: ByteArray
            val meta: BlobMeta
            val size: Long
            val version: Long
            try {
                val read = Blob.readMeta(blobFile, master, privateKey)
                fileId = read.first
                meta = read.third
                Blob.open(blobFile, master).use {
                    size = it.size
                    version = it.version
                }
            } catch (error: GfgLockException) {
                bad++
                continue
            } catch (error: java.io.IOException) {
                bad++
                continue
            }
            var path = meta.path
            var number = 2
            while (VaultPaths.key(path) in paths) {
                val dot = meta.path.lastIndexOf('.')
                path = if (dot >= 0) "${meta.path.substring(0, dot)} ($number).${meta.path.substring(dot + 1)}" else "${meta.path} ($number)"
                number++
            }
            paths.add(VaultPaths.key(path))
            entries.add(Entry(path, "file", fileId.toHex(), size, meta.mtimeNs, meta.ctimeNs, version = version))
        }
        val folders = HashSet<String>()
        for (entry in entries) {
            var parent = entry.path
            while ('/' in parent) {
                parent = parent.substringBeforeLast('/')
                folders.add(parent)
            }
        }
        val files = entries.size
        folders.sortedWith(PyJson::compareCodePoints).forEach { entries.add(Entry(it, "dir")) }
        index.replaceAll(entries)
        return files to bad
    }

    // ── Keys ──────────────────────────────────────────────────────────

    /** Wrap the master key with a new password (the default Argon2id costs unless [kdf] is given). */
    public fun changePassword(newPassword: String, argon2: Argon2id, kdf: KdfParams = KdfParams.DEFAULT) {
        if (newPassword.isEmpty()) throw VaultException("choose a password")
        val salt = randomBytes(16)
        val slot = VaultKeys.seal(VaultKeys.passwordKek(newPassword, kdf, salt, argon2), master, Vault.PASSWORD_AAD + header.vaultId)
        saveHeader(header.copy(kdf = kdf, salt = salt, passwordSlot = slot))
    }

    /** Replace the recovery key; the old one stops working. Returns the new key's text. */
    public fun newRecoveryKey(): String {
        val recovery = VaultKeys.newRecoveryKey()
        val slot = VaultKeys.seal(VaultKeys.recoveryKek(recovery, header.vaultId), master, Vault.RECOVERY_AAD + header.vaultId)
        saveHeader(header.copy(recoverySlot = slot))
        return VaultKeys.formatRecoveryKey(recovery)
    }

    private fun saveHeader(newHeader: VaultHeader) {
        val signed = newHeader.signed(master)
        signed.save(folder)
        header = signed
    }

    /** Save the folder tree and forget the keys. */
    override fun close() {
        index.close()
        master.fill(0)
        privateKey?.fill(0)
    }
}
