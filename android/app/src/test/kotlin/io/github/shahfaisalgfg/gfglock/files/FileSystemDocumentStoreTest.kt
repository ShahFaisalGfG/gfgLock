package io.github.shahfaisalgfg.gfglock.files

import io.github.shahfaisalgfg.gfglock.format.BouncyCastleArgon2
import io.github.shahfaisalgfg.gfglock.format.CancelSignal
import io.github.shahfaisalgfg.gfglock.format.FileNames
import io.github.shahfaisalgfg.gfglock.format.KdfParams
import java.io.File
import java.nio.file.FileAlreadyExistsException
import java.nio.file.Files
import kotlin.test.AfterTest
import kotlin.test.Test
import kotlin.test.assertContentEquals
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertFalse
import kotlin.test.assertTrue

class FileSystemDocumentStoreTest {
    private val root: File = Files.createTempDirectory("gfglock-fs").toFile()
    private val fast = BatchOptions(kdf = KdfParams(64, 1, 1))
    private val never = CancelSignal { false }

    @AfterTest
    fun cleanUp() {
        root.deleteRecursively()
    }

    private fun file(path: String, data: ByteArray): File = File(root, path).apply {
        parentFile.mkdirs()
        writeBytes(data)
    }

    private fun bytes(n: Int, seed: Int = 7) = ByteArray(n) { (it * 31 + seed).toByte() }

    @Test
    fun `outputs are created exclusively and renamed without replacing a file`() {
        val folder = FileSystemDocumentStore.FileFolder(root)
        val temp = folder.createOutput(".0123456789abcdef.gfgpart")
        folder.openOutput(temp).use { it.write(bytes(10)) }
        assertEquals(10, folder.size(temp))
        assertFailsWith<java.io.IOException> { folder.createOutput(".0123456789abcdef.gfgpart") }
        file("taken.txt", bytes(3))
        assertFailsWith<FileAlreadyExistsException> { folder.rename(temp, "taken.txt") }
        assertContentEquals(bytes(3), File(root, "taken.txt").readBytes())
        val final = folder.rename(temp, "free.txt")
        assertEquals("free.txt", final.name)
        assertContentEquals(bytes(10), File(root, "free.txt").readBytes())
        assertEquals(setOf("taken.txt", "free.txt"), folder.namesInOutput())
    }

    @Test
    fun `a source is deleted only while it is the file that was read`() {
        val a = file("a.txt", bytes(10))
        val source = FileSystemDocumentStore.sourceOf(a)
        a.writeBytes(bytes(11))
        assertFailsWith<SourceChangedException> { FileSystemDocumentStore().deleteSource(source) }
        assertTrue(a.exists())
        a.writeBytes(bytes(10))
        a.setLastModified(source.lastModifiedMs + 5_000)
        assertFailsWith<SourceChangedException> { FileSystemDocumentStore().deleteSource(source) }
        a.setLastModified(source.lastModifiedMs)
        FileSystemDocumentStore().deleteSource(source)
        assertFalse(a.exists())
        assertFailsWith<SourceChangedException> { FileSystemDocumentStore().deleteSource(source) } // gone meanwhile
    }

    @Test
    fun `one batch writes each result next to its original, across folders, and back`() {
        val a = file("Pictures/beach.jpg", bytes(4000))
        val b = file("Documents/Work/plan.pdf", bytes(2500, seed = 3))
        File(root, "Documents/Work/.0123456789abcdef.gfgpart").writeBytes(bytes(5)) // a stopped run's leftover
        val batch = FileBatch(FileSystemDocumentStore(), BouncyCastleArgon2)
        val sources = listOf(a, b).map(FileSystemDocumentStore::sourceOf)
        val sealed = batch.run(Mode.ENCRYPT, sources, "pw", fast.copy(deleteOriginals = true), never)
        assertTrue(sealed.all { it.outcome == Outcome.DONE && it.sourceDeleted }, sealed.toString())
        assertEquals(listOf("beach.jpg.gfglock"), File(root, "Pictures").list()!!.toList())
        assertEquals(listOf("plan.pdf.gfglock"), File(root, "Documents/Work").list()!!.toList())
        assertEquals(File(root, "Pictures/beach.jpg.gfglock").path, sealed[0].outputId)

        val encrypted = sealed.map { FileSystemDocumentStore.sourceOf(File(it.outputId!!)) }
        val back = batch.run(Mode.DECRYPT, encrypted, "pw", fast, never)
        assertEquals(listOf("beach.jpg", "plan.pdf"), back.map { it.output })
        assertContentEquals(bytes(4000), a.readBytes())
        assertContentEquals(bytes(2500, seed = 3), b.readBytes())
        assertTrue(File(root, "Pictures/beach.jpg.gfglock").exists(), "originals are kept unless asked")
    }

    @Test
    fun `results can go into one folder instead`() {
        val out = File(root, "out").apply { mkdirs() }
        val a = file("x/one.txt", bytes(20))
        val b = file("y/one.txt", bytes(30))
        val results = FileBatch(FileSystemDocumentStore(out), BouncyCastleArgon2)
            .run(Mode.ENCRYPT, listOf(a, b).map(FileSystemDocumentStore::sourceOf), "pw", fast, never)
        assertEquals(listOf("one.txt.gfglock", "one.txt (2).gfglock"), results.map { it.output })
        assertEquals(setOf("one.txt.gfglock", "one.txt (2).gfglock"), out.list()!!.toSet())
        assertTrue(out.list()!!.none { it.endsWith(FileNames.TEMP_SUFFIX) })
    }

    @Test
    fun `only file ids are paths`() {
        val a = file("a b.txt", bytes(1))
        val source = FileSystemDocumentStore.sourceOf(a)
        assertEquals(a.absoluteFile, FileSystemDocumentStore.fileOrNull(source.id)?.absoluteFile)
        assertEquals(null, FileSystemDocumentStore.fileOrNull("content://com.android.externalstorage.documents/document/primary%3Aa.txt"))
    }
}
