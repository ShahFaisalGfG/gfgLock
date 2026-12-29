package io.github.shahfaisalgfg.gfglock.format.vault

import io.github.shahfaisalgfg.gfglock.format.BouncyCastleArgon2
import io.github.shahfaisalgfg.gfglock.format.KdfParams
import io.github.shahfaisalgfg.gfglock.format.Vectors
import io.github.shahfaisalgfg.gfglock.format.hexToBytes
import java.io.ByteArrayInputStream
import java.io.File
import java.io.IOException
import java.nio.ByteBuffer
import java.nio.MappedByteBuffer
import java.nio.channels.FileChannel
import java.nio.channels.FileLock
import java.nio.channels.ReadableByteChannel
import java.nio.channels.WritableByteChannel
import java.nio.file.Path
import kotlin.random.Random
import kotlin.test.AfterTest
import kotlin.test.Test
import kotlin.test.assertContentEquals
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertFalse
import kotlin.test.assertTrue
import org.junit.jupiter.api.io.TempDir

/** Stands for the phone turning off in the middle of a write. */
private class PowerCut : Error()

/** A file that is passed through; [put] decides what a write does. */
private abstract class Passed(protected val to: FileChannel) : FileChannel() {
    abstract fun put(data: ByteArray, position: Long): Int

    protected fun store(data: ByteArray, length: Int, position: Long) {
        val part = ByteBuffer.wrap(data, 0, length)
        var at = position
        while (part.hasRemaining()) at += to.write(part, at)
    }

    override fun write(src: ByteBuffer, position: Long): Int {
        val data = ByteArray(src.remaining()).also { src.duplicate().get(it) }
        return put(data, position).also { src.position(src.position() + it) }
    }

    override fun write(src: ByteBuffer): Int = write(src, to.position()).also { to.position(to.position() + it) }
    override fun read(dst: ByteBuffer): Int = to.read(dst)
    override fun read(dst: ByteBuffer, position: Long): Int = to.read(dst, position)
    override fun position(): Long = to.position()
    override fun position(newPosition: Long): FileChannel = also { to.position(newPosition) }
    override fun size(): Long = to.size()
    override fun truncate(size: Long): FileChannel = also { to.truncate(size) }
    override fun force(metaData: Boolean) = Unit // nothing is lost between two writes here, and syncing is slow
    override fun implCloseChannel() = to.close()
    override fun read(dsts: Array<out ByteBuffer>, offset: Int, length: Int): Long = throw UnsupportedOperationException()
    override fun write(srcs: Array<out ByteBuffer>, offset: Int, length: Int): Long = throw UnsupportedOperationException()
    override fun transferTo(position: Long, count: Long, target: WritableByteChannel): Long = throw UnsupportedOperationException()
    override fun transferFrom(src: ReadableByteChannel, position: Long, count: Long): Long = throw UnsupportedOperationException()
    override fun map(mode: MapMode, position: Long, size: Long): MappedByteBuffer = throw UnsupportedOperationException()
    override fun lock(position: Long, size: Long, shared: Boolean): FileLock = throw UnsupportedOperationException()
    override fun tryLock(position: Long, size: Long, shared: Boolean): FileLock = throw UnsupportedOperationException()
}

class CrashTest {
    private val fast = KdfParams(64, 1, 1)
    private val whole = openChannel
    private val opened = ArrayList<FileChannel>()
    private var left = 0L

    @TempDir
    lateinit var temp: Path

    @AfterTest
    fun putBack() {
        openChannel = whole
    }

    /** Files take only [bytes] more, then the power goes with part of the write on the storage. */
    private fun cutAfter(bytes: Long) {
        left = bytes
        openChannel = { path, options ->
            object : Passed(whole(path, options)) {
                override fun put(data: ByteArray, position: Long): Int {
                    var part = minOf(data.size.toLong(), left).toInt()
                    if (part < data.size && data.size <= 512) part = 0 // a sector is written whole or not at all
                    store(data, part, position)
                    left -= part
                    if (part < data.size) throw PowerCut()
                    return part
                }
            }.also { opened.add(it) }
        }
    }

    /** The storage has only [bytes] left; what is already there can still be overwritten. */
    private fun fullAfter(bytes: Long) {
        left = bytes
        openChannel = { path, options ->
            object : Passed(whole(path, options)) {
                override fun put(data: ByteArray, position: Long): Int {
                    val room = maxOf(0L, to.size() - position)
                    val part = minOf(data.size.toLong(), room + left).toInt()
                    if (part == 0) throw IOException("No space left on device")
                    left -= maxOf(0L, part - room)
                    store(data, part, position)
                    return part
                }
            }
        }
    }

    /** The power is back: nothing of the app is left, only what is on the storage. */
    private fun restart() {
        opened.forEach { it.close() }
        opened.clear()
        openChannel = whole
        UndoFile.forgetAll()
    }

    private fun vault(name: String, takesLockedFiles: Boolean = false): File = temp.resolve(name).toFile().also {
        Vault.create(it, "Mine", "pw", BouncyCastleArgon2, fast, takesLockedFiles).first.close()
    }

    private fun unlock(folder: File): UnlockedVault = Vault.open(folder).unlock("pw", BouncyCastleArgon2)

    private fun UnlockedVault.add(path: String, data: ByteArray): Entry = addFile(ByteArrayInputStream(data), path, 1, 1)

    private fun UnlockedVault.content(path: String): ByteArray = openFile(path).use { it.read(0, it.size.toInt()) }

    private fun files(folder: File): Map<File, ByteArray> = folder.walkTopDown().filter { it.isFile }.associateWith { it.readBytes() }

    @Test
    fun `a save cut off anywhere leaves the old file or the new one`() {
        val old = Vectors.pattern("old", Blob.CHUNK_SIZE * 3 + 500)
        val changes = mapOf<String, (Blob) -> Unit>(
            "append" to { it.write(it.size, ByteArray(36_000) { 7 }) },
            "overwrite the middle" to { it.write(Blob.CHUNK_SIZE - 50L, ByteArray(90_000) { 8 }) },
            "shorten" to { it.truncate(Blob.CHUNK_SIZE + 100L) },
            "save anew" to { it.truncate(0); it.write(0, ByteArray(80_000) { 9 }) },
        )
        for ((label, change) in changes) {
            val folder = vault(label)
            unlock(folder).use { it.add("note.txt", old) }
            val before = files(folder)

            fun save(limit: Long): Long {
                val vault = unlock(folder)
                cutAfter(limit)
                try {
                    vault.openFile("note.txt", writable = true).let { change(it); it.flush() }
                } catch (cut: PowerCut) {
                    // the files stay as they are
                }
                restart()
                vault.close()
                return limit - left
            }

            fun saved(): ByteArray = unlock(folder).use { vault ->
                vault.openFile("note.txt", writable = true).use { assertEquals(it.size, vault.index.get("note.txt")!!.size, label) }
                vault.content("note.txt")
            }

            val needed = save(1L shl 40)
            val new = saved()
            assertFalse(new.contentEquals(old))
            val random = Random(3)
            for (limit in listOf(0L, 44L, needed - 1) + List(30) { random.nextLong(needed) }) {
                files(folder).keys.filter { it !in before }.forEach { it.delete() }
                before.forEach { (file, data) -> file.writeBytes(data) }
                save(limit)
                val found = saved()
                assertTrue(found.contentEquals(old) || found.contentEquals(new), "$label, cut after $limit of $needed bytes")
            }
        }
    }

    @Test
    fun `full storage keeps the file as it was saved last`() {
        val old = Vectors.pattern("log", Blob.CHUNK_SIZE + 500)
        for (room in listOf(0L, 40L, 100L, 5000L, Blob.CHUNK_SIZE + 200L, Blob.CHUNK_SIZE * 2 + 5000L)) {
            val folder = vault("full-$room")
            unlock(folder).use { vault ->
                vault.add("log.txt", old)
                fullAfter(room)
                vault.openFile("log.txt", writable = true).use { blob ->
                    assertFailsWith<IOException> { blob.write(blob.size, ByteArray(Blob.CHUNK_SIZE * 40)) }
                    assertContentEquals(old, blob.read(0, blob.size.toInt()), "room for $room")
                }
                openChannel = whole
            }
            unlock(folder).use { assertContentEquals(old, it.content("log.txt"), "room for $room") }
            assertEquals(0, File(folder, "undo").list()!!.size)
        }
    }

    @Test
    fun `a file joining from the inbox is never lost, wherever it is cut off`() {
        val data = Vectors.pattern("clip", 200_000)
        for (limit in listOf<Long>(0, 1, 60, 118, 150, 300, 2000, 4287, 4288, 4289, 4400, 6000, 8575)) {
            val folder = vault("inbox-$limit", takesLockedFiles = true)
            Vault.open(folder).addLocked(ByteArrayInputStream(data), "clip.mp4", 1, 1)
            val first = unlock(folder)
            cutAfter(limit)
            try {
                first.absorbInbox()
            } catch (cut: PowerCut) {
                // the files stay as they are
            }
            restart()
            first.close()
            unlock(folder).use {
                it.absorbInbox()
                assertEquals(listOf("Downloads/clip.mp4"), it.index.files().map { entry -> entry.path }, "cut after $limit")
                assertContentEquals(data, it.content("Downloads/clip.mp4"), "cut after $limit")
            }
        }
    }

    @Test
    fun `a file cut off while it was added never joins and is cleaned up`() {
        val folder = vault("cut-off", takesLockedFiles = true)
        val inbox = File(folder, "inbox")
        val data = Vectors.pattern("film", 3_000_000)
        val seen = ArrayList<Any>()
        val whole = Vault.open(folder).addLocked(ByteArrayInputStream(data), "film.mkv", 1, 1, progress = { _, _ ->
            if (seen.isEmpty()) { // while it is written, as by Media Downloader into an open vault
                unlock(folder).use { seen.add(it.absorbInbox().size) }
                seen.add(Vault.open(folder).pendingInbox())
                seen.add(inbox.list()!!.size)
            }
        })
        assertEquals(listOf<Any>(0, 0, 1), seen)
        assertEquals(1, Vault.open(folder).pendingInbox())
        val part = File(whole.path + ".part") // as a kill leaves it
        assertTrue(whole.renameTo(part))
        unlock(folder).use {
            assertEquals(0, it.absorbInbox().size)
            assertTrue(part.exists()) // it may still be written
            assertTrue(part.setLastModified(System.currentTimeMillis() - 7_200_000))
            assertEquals(0, it.absorbInbox().size)
            assertEquals(0, it.index.files().size)
        }
        assertEquals(0, inbox.list()!!.size)
    }

    @Test
    fun `a file that was listed but not moved joins once`() {
        val folder = vault("listed", takesLockedFiles = true)
        val waiting = Vault.open(folder).addLocked(ByteArrayInputStream(byteArrayOf(1, 2, 3)), "song.mp3", 1, 1)
        unlock(folder).use { it.absorbInbox() }
        val blob = File(folder, "data").walkTopDown().single { it.isFile }
        assertTrue(blob.renameTo(waiting)) // as if the power went before the move
        unlock(folder).use {
            it.absorbInbox()
            assertEquals(listOf("Downloads/song.mp3"), it.index.files().map { entry -> entry.path })
            assertContentEquals(byteArrayOf(1, 2, 3), it.content("Downloads/song.mp3"))
        }
        assertEquals(0, Vault.open(folder).pendingInbox())
    }

    @Test
    fun `a lost or damaged header comes back from its copy, but never an old password`() {
        val folder = vault("header")
        val header = File(folder, VaultHeader.VAULT_FILE)
        val copy = File(folder, VaultHeader.HEADER_COPY)
        val good = header.readBytes()
        for (damage in listOf<() -> Unit>({ header.delete() }, { header.writeBytes(ByteArray(good.size)) })) {
            damage()
            assertTrue(Vault.isVault(folder))
            unlock(folder).close()
            assertContentEquals(good, header.readBytes())
        }
        unlock(folder).use { it.changePassword("new", BouncyCastleArgon2, fast) }
        copy.writeBytes(good) // the power went between the header and its copy
        Vault.open(folder).unlock("new", BouncyCastleArgon2).close()
        header.delete()
        assertFailsWith<VaultException> { unlock(folder) }
        Vault.open(folder).unlock("new", BouncyCastleArgon2).close()
    }

    @Test
    fun `a damaged list keeps the files added since the one before`() {
        val folder = vault("list")
        unlock(folder).use {
            it.add("gone.txt", ByteArray(10))
            it.add("old.txt", ByteArray(20))
        }
        unlock(folder).use {
            it.remove("gone.txt")
            it.add("Trips/new.txt", ByteArray(30))
        }
        File(folder, "index.gfgvi").let { it.writeBytes(ByteArray(it.length().toInt())) }
        unlock(folder).use { assertEquals(setOf("Trips/new.txt", "old.txt"), it.index.files().map { entry -> entry.path }.toSet()) }
    }

    @Test
    fun `a journal that stays behind after a save hides nothing written later`() {
        val folder = vault("journal")
        val journal = File(folder, "index.gfgvi.journal")
        val first = unlock(folder)
        first.makeFolder("Before")
        val stale = journal.readBytes()
        first.index.save()
        journal.writeBytes(stale) // as if it couldn't be deleted
        first.makeFolder("After")
        unlock(folder).use { again -> assertEquals(setOf("After", "Before"), again.index.all().map { it.path }.toSet()) }
        first.close()
    }

    @Test
    fun `Repair keeps a file whose details are damaged`() {
        val folder = vault("details")
        val data = Vectors.pattern("details", 3000)
        unlock(folder).use {
            val id = it.add("a.bin", data).fileId
            val blob = Blob.blobPath(folder, hexToBytes(id))
            blob.writeBytes(blob.readBytes().also { raw -> raw[1000] = (raw[1000].toInt() xor 1).toByte() })
            assertEquals(1 to 0, it.repair())
            assertContentEquals(data, it.content("Recovered/${id.take(8)}"))
        }
    }

    @Test
    fun `other files in the undo folder don't keep the vault shut`() {
        val folder = vault("stray")
        unlock(folder).use { it.add("a.txt", byteArrayOf(5)) }
        val undo = File(folder, "undo").also { it.mkdirs() }
        File(undo, ".nomedia").writeText("")
        File(undo, "0".repeat(32)).writeText("not an undo file")
        unlock(folder).use { assertContentEquals(byteArrayOf(5), it.content("a.txt")) }
        assertEquals(listOf(".nomedia"), undo.list()!!.toList())
    }
}
