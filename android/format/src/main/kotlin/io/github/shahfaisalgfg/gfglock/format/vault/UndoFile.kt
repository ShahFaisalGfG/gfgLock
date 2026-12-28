// UndoFile.kt - the old parts of a vault file while an app saves over it (gfglock/core/vault/undo.py).
//
// A blob is changed in place, so a save cut off halfway (the phone turned off, the app was killed)
// would leave a file that is neither the old one nor the new. Before a chunk of the last finished save
// is overwritten, its stored bytes go into undo/<id> beside the vault's data and onto the storage. A
// finished save empties the file; one that isn't empty when the vault is unlocked is put back
// (Blob.recover).
//
// Layout (integers big-endian): magic "GFGVUNDO" (8) | file id (16) | the blob's state record (44),
// then for each chunk: index u64 | length u32 | the chunk as it was stored. Everything in it was
// encrypted already. A record cut short fails to decrypt; its chunk was still untouched.

package io.github.shahfaisalgfg.gfglock.format.vault

import io.github.shahfaisalgfg.gfglock.format.readUpTo
import java.io.DataInputStream
import java.io.File
import java.io.IOException
import java.nio.ByteBuffer
import java.nio.channels.FileChannel
import java.nio.file.OpenOption
import java.nio.file.StandardOpenOption
import java.util.concurrent.ConcurrentHashMap

/** Opens the vault's files; the tests put one here that stops halfway, as a power cut does. */
internal var openChannel: (File, Array<out OpenOption>) -> FileChannel = { path, options -> FileChannel.open(path.toPath(), *options) }

internal fun openChannel(path: File, vararg options: OpenOption): FileChannel = openChannel.invoke(path, options)

/** The undo file of one open blob; it is made with the first chunk saved. */
internal class UndoFile(private val path: File) {
    private var file: FileChannel? = null

    /** The chunks saved since the last finished save. */
    val saved = HashSet<Long>()

    /** Put these chunks' stored bytes on the storage; [state] is the blob's state record to go back to. */
    fun save(fileId: ByteArray, state: ByteArray, chunks: List<Pair<Long, ByteArray>>) {
        val out = file ?: run {
            path.parentFile?.mkdirs()
            live.add(path.absolutePath)
            openChannel(path, StandardOpenOption.CREATE, StandardOpenOption.TRUNCATE_EXISTING, StandardOpenOption.WRITE).also { file = it }
        }
        val end = out.size()
        var at = end
        fun write(data: ByteBuffer) {
            while (data.hasRemaining()) at += out.write(data, at)
        }
        try {
            if (saved.isEmpty()) write(ByteBuffer.wrap(MAGIC + fileId + state))
            for ((index, data) in chunks) {
                write(ByteBuffer.allocate(12 + data.size).putLong(index).putInt(data.size).put(data).also { it.flip() })
            }
            out.force(true)
        } catch (error: IOException) {
            out.truncate(end) // the storage is full: take back the part that fit
            throw error
        }
        chunks.forEach { saved.add(it.first) }
    }

    /** The blob's save is finished: there is nothing to go back to. */
    fun clear() {
        if (saved.isEmpty()) return
        file?.run {
            truncate(0)
            force(true)
        }
        saved.clear()
    }

    /** Let go of the file, and delete it when it is empty. */
    fun close() {
        val open = file ?: return
        file = null
        open.close()
        if (saved.isEmpty()) path.delete()
        live.remove(path.absolutePath)
    }

    companion object {
        const val FOLDER = "undo"
        val MAGIC = "GFGVUNDO".toByteArray(Charsets.US_ASCII)
        private const val MAX_CHUNK = 1 shl 20

        // The undo files in use: an app may still be saving a file it opened before the vault was locked.
        private val live: MutableSet<String> = ConcurrentHashMap.newKeySet()

        fun inUse(path: File): Boolean = path.absolutePath in live

        /** For the tests, where a cut-off app runs on in the same process. */
        fun forgetAll() = live.clear()

        /** The next whole record of an undo file, or null at its end. */
        fun next(input: DataInputStream): Pair<Long, ByteArray>? {
            val head = ByteArray(12)
            if (readUpTo(input, head, 0, head.size) < head.size) return null
            val fields = ByteBuffer.wrap(head)
            val index = fields.long
            val length = fields.int
            if (length !in 1..MAX_CHUNK) return null
            val data = ByteArray(length)
            return if (readUpTo(input, data, 0, length) == length) index to data else null
        }
    }
}
