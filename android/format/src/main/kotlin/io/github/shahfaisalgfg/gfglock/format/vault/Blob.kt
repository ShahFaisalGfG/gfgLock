// Blob.kt - one file inside a vault (gfglock/core/vault/blob.py): a fixed header, then its content
// in encrypted 64 KiB chunks.
//
// Layout (integers big-endian; HEADER_SIZE bytes before the first chunk):
//   0    magic "GFGVBLOB" (8) | version u8 (2) | key kind u8 | file id (16)
//   26   key section (92): kind 0 = nonce | file key sealed with the master key | tag | 32 zero bytes
//                          kind 1 = ephemeral X25519 public key | nonce | sealed file key | tag
//   118  zero (10)
//   128  state (44): nonce | AES-256-GCM of (content size u64 | version u64) | tag
//   172  zero (20)
//   192  metadata (4096): nonce | AES-256-GCM of (u16 length | JSON | zero padding) | tag
//   4288 chunks: nonce(12) | AES-256-GCM of up to CHUNK_SIZE bytes | tag(16)
//   then random bytes up to the padded length (Padme)
//
// Every chunk takes a fresh random nonce each time it is written; its AAD is the file id and its
// index. The version rises once each time the blob is opened and written, recorded at once, so
// after a crash the blob is never older than its index entry. A save that is cut off is undone at the
// next unlock: see UndoFile.

package io.github.shahfaisalgfg.gfglock.format.vault

import io.github.shahfaisalgfg.gfglock.format.AesGcm
import io.github.shahfaisalgfg.gfglock.format.AuthenticationException
import io.github.shahfaisalgfg.gfglock.format.GfgLockException
import io.github.shahfaisalgfg.gfglock.format.PyJson
import io.github.shahfaisalgfg.gfglock.format.PyJson.field
import io.github.shahfaisalgfg.gfglock.format.randomBytes
import io.github.shahfaisalgfg.gfglock.format.readUpTo
import io.github.shahfaisalgfg.gfglock.format.toHex
import java.io.Closeable
import java.io.DataInputStream
import java.io.File
import java.io.IOException
import java.math.BigInteger
import java.nio.ByteBuffer
import java.nio.channels.FileChannel
import java.nio.file.StandardOpenOption

/** A blob that is damaged, changed, or not a vault file; the message suits the user. */
public class BlobException(message: String, cause: Throwable? = null) : GfgLockException(message, cause)

/** What a blob says about itself: its path in the vault (with / between folders) and its times. */
public data class BlobMeta(val path: String, val mtimeNs: Long, val ctimeNs: Long) {
    /** The metadata JSON padded to its fixed size; a path too long to fit keeps only its name. */
    public fun pack(): ByteArray {
        for (path in listOf(path, path.substringAfterLast('/'))) {
            val fields = linkedMapOf<String, Any?>("path" to path, "mtime" to mtimeNs, "ctime" to ctimeNs)
            val body = PyJson.dumps(fields).toByteArray(Charsets.UTF_8)
            if (body.size + 2 <= Blob.META_PLAIN) {
                return ByteBuffer.allocate(Blob.META_PLAIN).putShort(body.size.toShort()).put(body).array()
            }
        }
        throw BlobException("the file name is too long for a vault")
    }

    public companion object {
        /** The metadata from its padded plaintext; [BlobException] when it doesn't parse. */
        public fun unpack(raw: ByteArray): BlobMeta {
            try {
                val length = ((raw[0].toInt() and 0xff) shl 8) or (raw[1].toInt() and 0xff)
                val text = String(raw, 2, minOf(length, raw.size - 2), Charsets.UTF_8)
                val data = PyJson.loads(text) as Map<*, *>
                return BlobMeta(data.field("path").toString(), time(data.field("mtime")), time(data.field("ctime")))
            } catch (error: RuntimeException) {
                throw BlobException("a vault file's details are damaged", error)
            } catch (error: StackOverflowError) { // lists inside lists, made to stop the reader
                throw BlobException("a vault file's details are damaged", error)
            }
        }

        // A time in nanoseconds held within 64 bits, as the desktop holds it.
        private fun time(value: Any?): Long = when (value) {
            is Long -> value
            is BigInteger -> if (value.signum() < 0) Long.MIN_VALUE else Long.MAX_VALUE // only for what Long can't hold
            is Double -> if (value.isFinite()) value.toLong() else throw IllegalArgumentException("a time isn't a number")
            else -> throw IllegalArgumentException("a time isn't a number")
        }
    }
}

/**
 * An open vault file: random-access reads and writes of its content, thread-safe. [create] makes a
 * new blob; [open] opens one with the master key (or, for a file added while the vault was locked,
 * with the vault's private key).
 */
public class Blob private constructor(
    private val channel: FileChannel,
    private val prefix: ByteArray,
    private val fileKey: ByteArray,
    private val writable: Boolean,
    private val undo: UndoFile?,
) : Closeable {
    /** The blob's 16-byte id. */
    public val fileId: ByteArray = prefix.copyOfRange(10, 26)
    private val aead = AesGcm(fileKey)
    private var contentSize: Long
    private var contentVersion: Long
    private var written = false // written since it was opened (the version rose)
    private var unsaved = false // changed since the last finished save
    private var savedSize: Long // what a cut-off save goes back to
    private var ahead = 0L

    init {
        val (size, version) = readState()
        contentSize = size
        savedSize = size
        contentVersion = version
        if (channel.size() < storedSize(contentSize)) throw BlobException("a vault file was cut short")
    }

    /** The content size in bytes. */
    public val size: Long @Synchronized get() = contentSize

    /** How many times the file was written (the vault's index keeps the same number). */
    public val version: Long @Synchronized get() = contentVersion

    /** Up to [length] bytes from [offset] (fewer at the end of the file). */
    @Synchronized
    public fun read(offset: Long, length: Int): ByteArray {
        val end = minOf(contentSize, offset + length)
        if (offset >= end) return ByteArray(0)
        val out = ByteArray((end - offset).toInt())
        var done = 0
        for (index in offset / CHUNK_SIZE..(end - 1) / CHUNK_SIZE) {
            val plain = readChunk(index)
            val start = index * CHUNK_SIZE
            val from = maxOf(0L, offset - start).toInt()
            val to = (end - start).coerceAtMost(plain.size.toLong()).toInt()
            plain.copyInto(out, done, from, to)
            done += to - from
        }
        return out
    }

    /** Write [data] at [offset], growing the file (with zeros before it) when it ends past the end. */
    @Synchronized
    public fun write(offset: Long, data: ByteArray, from: Int = 0, length: Int = data.size - from) {
        if (length == 0) return
        beginWrite()
        val end = offset + length
        val newSize = maxOf(contentSize, end)
        var first = offset / CHUNK_SIZE
        if (offset > contentSize) first = contentSize / CHUNK_SIZE // the gap from the old end fills with zeros
        val last = (end - 1) / CHUNK_SIZE
        val oldChunks = chunkCount(contentSize)
        keepOld(first, last)
        // The last chunk so far grows: should the storage fill up, it goes back to the size on record.
        val growing = if (newSize > contentSize && first < oldChunks && contentSize % CHUNK_SIZE != 0L) oldChunks - 1 else -1
        val before = if (growing >= 0) storedChunk(growing, contentSize) else null
        try {
            for (index in first..last) {
                val start = index * CHUNK_SIZE
                val chunkEnd = minOf(newSize, start + CHUNK_SIZE)
                val plain = ByteArray((chunkEnd - start).toInt())
                if (index < oldChunks) readChunk(index).let { it.copyInto(plain, 0, 0, minOf(it.size, plain.size)) }
                val lo = maxOf(offset, start)
                val hi = minOf(end, chunkEnd)
                if (lo < hi) data.copyInto(plain, (lo - start).toInt(), from + (lo - offset).toInt(), from + (hi - offset).toInt())
                writeChunk(index, plain)
            }
        } catch (error: IOException) {
            if (before != null) writeAt(HEADER_SIZE + growing * STORED_CHUNK, before)
            throw error
        }
        contentSize = newSize
    }

    /** Set the content size: shorter cuts the end off, longer adds zeros. */
    @Synchronized
    public fun truncate(size: Long) {
        beginWrite()
        if (size > contentSize) {
            val step = CHUNK_SIZE * 16
            while (contentSize < size) write(contentSize, ByteArray(minOf(step.toLong(), size - contentSize).toInt()))
            return
        }
        if (size < contentSize && size % CHUNK_SIZE != 0L) {
            val last = size / CHUNK_SIZE
            keepOld(last, last)
            writeChunk(last, readChunk(last).copyOf((size - last * CHUNK_SIZE).toInt()))
        }
        contentSize = size
    }

    /** Rewrite the path and times stored in the blob. */
    @Synchronized
    public fun setMeta(meta: BlobMeta) {
        checkWritable()
        writeAt(META_OFFSET.toLong(), VaultKeys.seal(fileKey, meta.pack(), prefix + META_LABEL))
    }

    /** Pad the blob to its new length, record its size, and push it all to the disk. */
    @Synchronized
    public fun flush() {
        if (writable) {
            finishSave()
            channel.force(true)
        }
    }

    /** Pad and record the size as [flush] does, and close the file. */
    @Synchronized
    override fun close() {
        if (channel.isOpen) {
            try {
                if (writable) finishSave()
            } finally {
                channel.close()
                undo?.close()
            }
        }
    }

    private fun checkWritable() {
        if (!writable) throw BlobException("this vault file was opened for reading")
    }

    // The first write since opening raises the version, recorded at once so that after a crash the
    // blob is never older than the index entry written later.
    private fun beginWrite() {
        checkWritable()
        unsaved = true
        if (!written) {
            written = true
            contentVersion++
            writeState()
            channel.force(true)
        }
    }

    // Before these chunks are overwritten, put the ones of the last finished save in the undo file. An
    // app overwriting a file from front to back has more and more of them saved ahead.
    private fun keepOld(first: Long, last: Long) {
        val saved = (undo ?: return).saved
        ahead = if (first - 1 in saved) minOf(MOST_AHEAD, ahead * 2 + 1) else 0
        val chunks = chunkCount(savedSize)
        if ((first until minOf(last + 1, chunks)).all { it in saved }) return
        val wanted = (first until minOf(last + 1 + ahead, chunks)).filter { it !in saved }
        undo.save(fileId, sealState(fileKey, prefix, savedSize, contentVersion), wanted.map { it to storedChunk(it, savedSize) })
    }

    // Make what was written since the last save the file: its content onto the storage, then its size,
    // and only then drop the old parts. The length on disk becomes the padded length for the size.
    private fun finishSave() {
        if (!unsaved) return
        val target = paddedLength(storedSize(contentSize))
        val length = channel.size()
        pad(length, target)
        if (savedSize > 0) channel.force(true)
        if (contentSize != savedSize) {
            writeState()
            channel.force(true)
        }
        undo?.clear()
        if (length > target) channel.truncate(target)
        savedSize = contentSize
        unsaved = false
    }

    // Random bytes past the chunks up to the padded length. Full storage leaves them out: the file
    // itself is complete, and only its size shows more exactly.
    private fun pad(from: Long, target: Long) {
        var length = from
        try {
            while (length < target) {
                val step = minOf(FILL_STEP.toLong(), target - length).toInt()
                writeAt(length, randomBytes(step))
                length += step
            }
        } catch (error: IOException) {
            if (error.message?.contains("No space left") != true) throw error
        }
    }

    private fun readState(): Pair<Long, Long> {
        return openState(fileKey, prefix, readAt(STATE_OFFSET.toLong(), STATE_SIZE))
            ?: throw BlobException("a vault file is damaged or was changed outside gfgLock")
    }

    private fun writeState() {
        writeAt(STATE_OFFSET.toLong(), sealState(fileKey, prefix, contentSize, contentVersion))
    }

    private fun readChunk(index: Long): ByteArray {
        val stored = storedChunk(index, contentSize)
        try {
            return aead.open(stored.copyOf(VaultKeys.NONCE_SIZE), stored, chunkAad(fileId, index),
                VaultKeys.NONCE_SIZE, stored.size - VaultKeys.NONCE_SIZE)
        } catch (error: AuthenticationException) {
            throw BlobException("a vault file is damaged or was changed outside gfgLock", error)
        }
    }

    // A chunk as it is on the storage, in a file of this size.
    private fun storedChunk(index: Long, size: Long): ByteArray {
        val length = storedLength(index, size)
        val stored = readAt(HEADER_SIZE + index * STORED_CHUNK, length)
        if (stored.size != length) throw BlobException("a vault file was cut short")
        return stored
    }

    private fun writeChunk(index: Long, plain: ByteArray) {
        val nonce = randomBytes(VaultKeys.NONCE_SIZE)
        writeAt(HEADER_SIZE + index * STORED_CHUNK, nonce + aead.seal(nonce, plain, chunkAad(fileId, index)))
    }

    private fun readAt(position: Long, length: Int): ByteArray = readFully(channel, position, length)

    private fun writeAt(position: Long, data: ByteArray) {
        val buffer = ByteBuffer.wrap(data)
        var at = position
        while (buffer.hasRemaining()) at += channel.write(buffer, at)
    }

    public companion object {
        internal val MAGIC = "GFGVBLOB".toByteArray(Charsets.US_ASCII)
        public const val VERSION: Int = 2
        public const val KIND_MASTER: Int = 0
        public const val KIND_SEALED: Int = 1
        public const val ID_SIZE: Int = 16
        public const val CHUNK_SIZE: Int = 64 * 1024
        public const val CHUNK_OVERHEAD: Int = VaultKeys.NONCE_SIZE + VaultKeys.TAG_SIZE
        public const val STORED_CHUNK: Int = CHUNK_SIZE + CHUNK_OVERHEAD
        public const val KEY_SECTION: Int = 92
        public const val STATE_OFFSET: Int = 128
        public const val META_OFFSET: Int = 192
        public const val META_SIZE: Int = 4096
        public const val HEADER_SIZE: Int = META_OFFSET + META_SIZE

        /** The smallest padded length: blobs of files up to about 12 KB all look the same size. */
        public const val MIN_PADDED: Long = 16 * 1024
        internal const val META_PLAIN = META_SIZE - CHUNK_OVERHEAD
        private const val PREFIX_SIZE = 8 + 1 + 1 + 16
        private const val STATE_SIZE = VaultKeys.NONCE_SIZE + 16 + VaultKeys.TAG_SIZE
        private const val FILL_STEP = 1024 * 1024
        private const val MOST_AHEAD = 128L
        private val SEALED_LABEL = "gfgLock vault inbox file key".toByteArray()
        private val META_LABEL = "meta".toByteArray()
        private val STATE_LABEL = "state".toByteArray()
        private const val DAMAGED_KEY = "a vault file's key is damaged, or it belongs to another vault"

        /** How many chunks hold [size] bytes (an empty file has none). */
        public fun chunkCount(size: Long): Long = (size + CHUNK_SIZE - 1) / CHUNK_SIZE

        /** The length of the header and the chunks that hold [size] bytes of content. */
        public fun storedSize(size: Long): Long = HEADER_SIZE + size + chunkCount(size) * CHUNK_OVERHEAD

        /**
         * [length] rounded up so it shows only about how big a file is (Padme: at most 12% more, and
         * fewer distinct lengths the bigger the file), and never less than [MIN_PADDED].
         */
        public fun paddedLength(length: Long): Long {
            val value = maxOf(length, MIN_PADDED)
            val exponent = 63 - java.lang.Long.numberOfLeadingZeros(value)
            val exponentBits = 32 - Integer.numberOfLeadingZeros(exponent)
            val mask = (1L shl (exponent - exponentBits)) - 1
            return (value + mask) and mask.inv()
        }

        /** Where a blob with this id lives under the vault's data folder (two-level fan-out). */
        public fun blobPath(folder: File, fileId: ByteArray): File {
            val name = fileId.toHex()
            return File(File(File(folder, "data"), name.substring(0, 2)), name)
        }

        /** Where the undo file of a blob with this id lives while an app saves into it. */
        internal fun undoPath(folder: File, fileId: ByteArray): File = File(File(folder, UndoFile.FOLDER), fileId.toHex())

        // How many bytes a chunk takes on the storage, in a file of this size.
        private fun storedLength(index: Long, size: Long): Int = (minOf(CHUNK_SIZE.toLong(), size - index * CHUNK_SIZE) + CHUNK_OVERHEAD).toInt()

        internal fun chunkAad(fileId: ByteArray, index: Long): ByteArray =
            ByteBuffer.allocate(24).put(fileId).putLong(index).array()

        private fun prefix(kind: Int, fileId: ByteArray): ByteArray =
            ByteBuffer.allocate(PREFIX_SIZE).put(MAGIC).put(VERSION.toByte()).put(kind.toByte()).put(fileId).array()

        private fun sealState(fileKey: ByteArray, prefix: ByteArray, size: Long, version: Long): ByteArray =
            VaultKeys.seal(fileKey, ByteBuffer.allocate(16).putLong(size).putLong(version).array(), prefix + STATE_LABEL)

        /** A new, empty blob at [path] whose key is wrapped with the master key. */
        public fun create(path: File, master: ByteArray, meta: BlobMeta, fileId: ByteArray = randomBytes(ID_SIZE), undo: File? = null): Blob {
            val fileKey = VaultKeys.newKey()
            val prefix = prefix(KIND_MASTER, fileId)
            val keySection = VaultKeys.seal(master, fileKey, prefix).copyOf(KEY_SECTION)
            return writeNew(path, prefix, keySection, fileKey, meta, undo)
        }

        /** A new, empty blob that only the vault's private key opens (for a locked vault). */
        public fun createSealed(path: File, publicKey: ByteArray, meta: BlobMeta): Blob {
            val fileId = randomBytes(ID_SIZE)
            val fileKey = VaultKeys.newKey()
            val prefix = prefix(KIND_SEALED, fileId)
            val (ephemeral, wrapKey) = VaultKeys.sealTo(publicKey, SEALED_LABEL)
            val keySection = ephemeral + VaultKeys.seal(wrapKey, fileKey, prefix)
            return writeNew(path, prefix, keySection, fileKey, meta)
        }

        private fun writeNew(path: File, prefix: ByteArray, keySection: ByteArray, fileKey: ByteArray, meta: BlobMeta, undo: File? = null): Blob {
            check(keySection.size == KEY_SECTION) { "key section size" }
            path.parentFile?.mkdirs()
            val channel = openChannel(path, StandardOpenOption.CREATE_NEW, StandardOpenOption.READ, StandardOpenOption.WRITE)
            try {
                val head = ByteBuffer.allocate(HEADER_SIZE)
                head.put(prefix).put(keySection).position(STATE_OFFSET)
                head.put(sealState(fileKey, prefix, 0, 1)).position(META_OFFSET)
                head.put(VaultKeys.seal(fileKey, meta.pack(), prefix + META_LABEL))
                head.flip()
                while (head.hasRemaining()) channel.write(head)
                val blob = Blob(channel, prefix, fileKey, true, undo?.let(::UndoFile))
                blob.written = true // version 1 is this first write
                blob.unsaved = true
                return blob
            } catch (error: Throwable) {
                channel.close()
                path.delete()
                throw error
            }
        }

        /** Open a blob; a sealed one needs the vault's private key as well. */
        public fun open(path: File, master: ByteArray, writable: Boolean = false, privateKey: ByteArray? = null, undo: File? = null): Blob {
            val channel = if (writable) {
                openChannel(path, StandardOpenOption.READ, StandardOpenOption.WRITE)
            } else {
                openChannel(path, StandardOpenOption.READ)
            }
            try {
                val (prefix, keySection) = readPrefix(channel)
                val fileKey = unwrapKey(prefix[9].toInt() and 0xff, prefix, keySection, master, privateKey)
                return Blob(channel, prefix, fileKey, writable, if (writable) undo?.let(::UndoFile) else null)
            } catch (error: Throwable) {
                channel.close()
                throw error
            }
        }

        /** (file id, key kind, metadata) without opening the content. */
        public fun readMeta(path: File, master: ByteArray, privateKey: ByteArray? = null): Triple<ByteArray, Int, BlobMeta> {
            val prefix: ByteArray
            val fileKey: ByteArray
            val sealed: ByteArray
            openChannel(path, StandardOpenOption.READ).use { channel ->
                val (p, keySection) = readPrefix(channel)
                prefix = p
                fileKey = unwrapKey(prefix[9].toInt() and 0xff, prefix, keySection, master, privateKey)
                sealed = readFully(channel, META_OFFSET.toLong(), META_SIZE)
            }
            val meta = try {
                VaultKeys.openSealed(fileKey, sealed, prefix + META_LABEL, "")
            } catch (error: VaultKeyException) {
                throw BlobException("a vault file's details are damaged", error)
            }
            return Triple(prefix.copyOfRange(10, 26), prefix[9].toInt() and 0xff, BlobMeta.unpack(meta))
        }

        /** A blob's (file id, kind) as its start says, before anything about it is checked. */
        internal fun readId(path: File): Pair<ByteArray, Int> = openChannel(path, StandardOpenOption.READ).use { channel ->
            val prefix = readPrefix(channel).first
            prefix.copyOfRange(PREFIX_SIZE - ID_SIZE, PREFIX_SIZE) to (prefix[9].toInt() and 0xff)
        }

        /**
         * Turn a sealed blob (added while locked) into one opened by the master key, in place. The new
         * header is first written whole after the end of the blob, where it looks like padding, and only
         * then over the old one; one that was cut off in between is finished here.
         */
        public fun rewrap(path: File, master: ByteArray, privateKey: ByteArray) {
            openChannel(path, StandardOpenOption.READ, StandardOpenOption.WRITE).use { channel ->
                var length = channel.size()
                var header = spareHeader(channel, length, master)
                if (header != null) {
                    length -= HEADER_SIZE
                } else {
                    val (prefix, keySection) = readPrefix(channel)
                    if (prefix[9].toInt() and 0xff == KIND_MASTER) return
                    header = masterHeader(channel, prefix, keySection, master, privateKey)
                    writeFully(channel, length, header)
                    channel.force(true)
                }
                writeFully(channel, 0, header)
                channel.force(true)
                channel.truncate(length)
                channel.force(true)
            }
        }

        // A sealed blob's whole header as it reads once the master key opens it.
        private fun masterHeader(channel: FileChannel, prefix: ByteArray, keySection: ByteArray, master: ByteArray, privateKey: ByteArray): ByteArray {
            val fileKey = unwrapKey(prefix[9].toInt() and 0xff, prefix, keySection, master, privateKey)
            val state = VaultKeys.openSealed(fileKey, readFully(channel, STATE_OFFSET.toLong(), STATE_SIZE), prefix + STATE_LABEL, "")
            val meta = VaultKeys.openSealed(fileKey, readFully(channel, META_OFFSET.toLong(), META_SIZE), prefix + META_LABEL, "")
            val newPrefix = prefix.copyOf().also { it[9] = KIND_MASTER.toByte() }
            val head = ByteBuffer.allocate(HEADER_SIZE)
            head.put(newPrefix).put(VaultKeys.seal(master, fileKey, newPrefix)).position(STATE_OFFSET)
            head.put(VaultKeys.seal(fileKey, state, newPrefix + STATE_LABEL)).position(META_OFFSET)
            return head.put(VaultKeys.seal(fileKey, meta, newPrefix + META_LABEL)).array()
        }

        // The whole new header an interrupted rewrap left at the end of the blob.
        private fun spareHeader(channel: FileChannel, length: Long, master: ByteArray): ByteArray? {
            if (length < 2L * HEADER_SIZE) return null
            val header = readFully(channel, length - HEADER_SIZE, HEADER_SIZE)
            val prefix = prefix(KIND_MASTER, readFully(channel, 0, PREFIX_SIZE).copyOfRange(10, 26))
            if (!header.copyOf(PREFIX_SIZE).contentEquals(prefix)) return null
            return try {
                val fileKey = unwrapKey(KIND_MASTER, prefix, header.copyOfRange(PREFIX_SIZE, STATE_OFFSET), master, null)
                VaultKeys.openSealed(fileKey, header.copyOfRange(STATE_OFFSET, STATE_OFFSET + STATE_SIZE), prefix + STATE_LABEL, "")
                VaultKeys.openSealed(fileKey, header.copyOfRange(META_OFFSET, HEADER_SIZE), prefix + META_LABEL, "")
                header
            } catch (error: VaultKeyException) {
                null // cut short itself, so the header at the start is still the old, whole one
            }
        }

        /**
         * Undo a save that was cut off, and delete its undo file. Returns the file's size and version, or
         * null when there was nothing to undo.
         */
        internal fun recover(path: File, undo: File, master: ByteArray): Pair<Long, Long>? {
            val done = DataInputStream(undo.inputStream().buffered()).use { input ->
                val head = ByteArray(UndoFile.MAGIC.size + ID_SIZE + STATE_SIZE)
                val whole = readUpTo(input, head, 0, head.size) == head.size && head.copyOf(UndoFile.MAGIC.size).contentEquals(UndoFile.MAGIC)
                if (whole && path.isFile) putBack(path, master, head.copyOfRange(8, 24), head.copyOfRange(24, head.size), input) else null
            }
            undo.delete()
            return done
        }

        private fun putBack(path: File, master: ByteArray, fileId: ByteArray, state: ByteArray, chunks: DataInputStream): Pair<Long, Long>? =
            openChannel(path, StandardOpenOption.READ, StandardOpenOption.WRITE).use { channel ->
                val (prefix, keySection) = readPrefix(channel)
                val fileKey = unwrapKey(prefix[9].toInt() and 0xff, prefix, keySection, master, null)
                // Cut short itself, before anything was overwritten?
                val (size, version) = openState(fileKey, prefix, state) ?: return null
                val now = openState(fileKey, prefix, readFully(channel, STATE_OFFSET.toLong(), STATE_SIZE))
                if (!prefix.copyOfRange(10, 26).contentEquals(fileId) || now != null && now.second > version) return null
                val aead = AesGcm(fileKey)
                while (true) {
                    val (index, stored) = UndoFile.next(chunks) ?: break
                    if (index !in 0 until chunkCount(size) || stored.size != storedLength(index, size)) break
                    try {
                        aead.open(stored.copyOf(VaultKeys.NONCE_SIZE), stored, chunkAad(fileId, index), VaultKeys.NONCE_SIZE, stored.size - VaultKeys.NONCE_SIZE)
                    } catch (error: AuthenticationException) {
                        break // cut short: this chunk and the ones after it weren't overwritten
                    }
                    writeFully(channel, HEADER_SIZE + index * STORED_CHUNK, stored)
                }
                writeFully(channel, STATE_OFFSET.toLong(), state)
                channel.force(true)
                size to version
            }

        // A state record's size and version; null when it doesn't open.
        private fun openState(fileKey: ByteArray, prefix: ByteArray, sealed: ByteArray): Pair<Long, Long>? = try {
            ByteBuffer.wrap(VaultKeys.openSealed(fileKey, sealed, prefix + STATE_LABEL, "")).let { it.long to it.long }
        } catch (error: VaultKeyException) {
            null
        }

        private fun readPrefix(channel: FileChannel): Pair<ByteArray, ByteArray> {
            val head = readFully(channel, 0, PREFIX_SIZE + KEY_SECTION)
            if (head.size < PREFIX_SIZE + KEY_SECTION || !head.copyOf(MAGIC.size).contentEquals(MAGIC)) {
                throw BlobException("this isn't a vault file")
            }
            if ((head[MAGIC.size].toInt() and 0xff) != VERSION) throw BlobException("this vault file needs a newer gfgLock")
            return head.copyOf(PREFIX_SIZE) to head.copyOfRange(PREFIX_SIZE, head.size)
        }

        private fun unwrapKey(kind: Int, prefix: ByteArray, keySection: ByteArray, master: ByteArray, privateKey: ByteArray?): ByteArray {
            if (kind == KIND_MASTER) return VaultKeys.openSealed(master, keySection.copyOf(VaultKeys.WRAPPED_SIZE), prefix, DAMAGED_KEY)
            if (kind == KIND_SEALED && privateKey != null) {
                val ephemeral = keySection.copyOf(VaultKeys.PUBLIC_KEY_SIZE)
                val wrapKey = VaultKeys.unsealKey(privateKey, ephemeral, SEALED_LABEL)
                return VaultKeys.openSealed(wrapKey, keySection.copyOfRange(VaultKeys.PUBLIC_KEY_SIZE, keySection.size), prefix, DAMAGED_KEY)
            }
            throw BlobException(DAMAGED_KEY)
        }

        internal fun readFully(channel: FileChannel, position: Long, length: Int): ByteArray {
            val buffer = ByteBuffer.allocate(length)
            var at = position
            while (buffer.hasRemaining()) {
                val n = channel.read(buffer, at)
                if (n < 0) break
                at += n
            }
            return if (buffer.position() == length) buffer.array() else buffer.array().copyOf(buffer.position())
        }

        private fun writeFully(channel: FileChannel, position: Long, data: ByteArray) {
            val buffer = ByteBuffer.wrap(data)
            var at = position
            while (buffer.hasRemaining()) at += channel.write(buffer, at)
        }
    }
}
