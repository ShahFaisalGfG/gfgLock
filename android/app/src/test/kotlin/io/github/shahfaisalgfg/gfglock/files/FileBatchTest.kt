package io.github.shahfaisalgfg.gfglock.files

import io.github.shahfaisalgfg.gfglock.format.Algorithm
import io.github.shahfaisalgfg.gfglock.format.BouncyCastleArgon2
import io.github.shahfaisalgfg.gfglock.format.CancelSignal
import io.github.shahfaisalgfg.gfglock.format.FileNames
import io.github.shahfaisalgfg.gfglock.format.KdfParams
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.io.InputStream
import java.io.OutputStream
import kotlin.test.Test
import kotlin.test.assertContentEquals
import kotlin.test.assertEquals
import kotlin.test.assertTrue

class FileBatchTest {
    /** Sources and an output folder in memory. */
    private class MemoryStore : DocumentStore, OutputFolder {
        val sources = LinkedHashMap<String, ByteArray>()
        val outputs = LinkedHashMap<String, ByteArray>()
        val deletedSources = ArrayList<String>()
        var sizeOffset = 0L
        var failRename = false
        var deleteFails: Exception? = null

        fun source(name: String, data: ByteArray, size: Long = data.size.toLong()): SourceFile {
            sources[name] = data
            return SourceFile(name, name, size, canDelete = true, lastModifiedMs = 1_700_000_000_000)
        }

        override fun openInput(source: SourceFile): InputStream = ByteArrayInputStream(sources.getValue(source.id))

        override fun outputFor(source: SourceFile): OutputFolder = this

        override fun namesInOutput(): Set<String> = outputs.keys.toSet()

        override fun createOutput(name: String): OutputDocument {
            check(name !in outputs)
            outputs[name] = ByteArray(0)
            return OutputDocument(name, name)
        }

        override fun openOutput(document: OutputDocument): OutputStream = object : ByteArrayOutputStream() {
            override fun close() {
                outputs[document.id] = toByteArray()
            }
        }

        override fun size(document: OutputDocument): Long = outputs.getValue(document.id).size + sizeOffset

        override fun rename(document: OutputDocument, name: String): OutputDocument {
            if (failRename) throw IOException("rename refused")
            check(name !in outputs)
            outputs[name] = outputs.remove(document.id)!!
            return OutputDocument(name, name)
        }

        override fun removeLeftovers(isLeftover: (String) -> Boolean): Int {
            val gone = outputs.keys.filter(isLeftover)
            gone.forEach { outputs.remove(it) }
            return gone.size
        }

        override fun delete(document: OutputDocument) {
            outputs.remove(document.id)
        }

        override fun deleteSource(source: SourceFile) {
            deleteFails?.let { throw it }
            sources.remove(source.id)
            deletedSources.add(source.name)
        }

        fun temps(): List<String> = outputs.keys.filter { it.endsWith(FileNames.TEMP_SUFFIX) }
    }

    private val fast = BatchOptions(kdf = KdfParams(64, 1, 1))
    private val never = CancelSignal { false }
    private val store = MemoryStore()
    private val batch = FileBatch(store, BouncyCastleArgon2)

    private fun bytes(n: Int) = ByteArray(n) { (it * 31 + 7).toByte() }

    @Test
    fun `files encrypt and decrypt back under their names`() {
        val a = store.source("report.docx", bytes(5000))
        val b = store.source("empty.txt", ByteArray(0))
        val results = batch.run(Mode.ENCRYPT, listOf(a, b), "pw", fast.copy(algorithm = Algorithm.CHACHA), never)
        assertEquals(listOf("report.docx.gfgcha", "empty.txt.gfgcha"), results.map { it.output })
        assertTrue(results.all { it.outcome == Outcome.DONE })
        assertEquals(emptyList(), store.temps())

        val encrypted = results.map { store.source(it.output!!, store.outputs.getValue(it.output!!)) }
        store.outputs.keys.removeAll { it.endsWith(".gfgcha") }
        val back = batch.run(Mode.DECRYPT, encrypted, "pw", fast, never)
        assertEquals(listOf("report.docx", "empty.txt"), back.map { it.output })
        assertContentEquals(bytes(5000), store.outputs["report.docx"])
        assertContentEquals(ByteArray(0), store.outputs["empty.txt"])
    }

    @Test
    fun `a taken name gets a number, and originals go only when asked`() {
        store.outputs["a.txt.gfglock"] = ByteArray(1)
        val a = store.source("a.txt", bytes(10))
        val result = batch.run(Mode.ENCRYPT, listOf(a), "pw", fast, never).single()
        assertEquals("a.txt (2).gfglock", result.output)
        assertEquals(emptyList(), store.deletedSources)
        val b = store.source("b.txt", bytes(10))
        batch.run(Mode.ENCRYPT, listOf(b), "pw", fast.copy(deleteOriginals = true), never)
        assertEquals(listOf("b.txt"), store.deletedSources)
    }

    @Test
    fun `wrong passwords, unencrypted files, and encrypted files are reported and leave nothing`() {
        val a = store.source("a.txt", bytes(100))
        val sealed = batch.run(Mode.ENCRYPT, listOf(a), "right", fast, never).single()
        val encrypted = store.source(sealed.output!!, store.outputs.remove(sealed.output!!)!!)
        val plain = store.source("notes.txt", bytes(30))
        val results = batch.run(Mode.DECRYPT, listOf(encrypted, plain), "wrong", fast, never)
        assertEquals(listOf(Outcome.FAILED, Outcome.SKIPPED), results.map { it.outcome })
        assertEquals(listOf(Reason.WRONG_PASSWORD, Reason.NOT_ENCRYPTED), results.map { it.reason })
        assertEquals(Reason.ALREADY_ENCRYPTED, batch.run(Mode.ENCRYPT, listOf(encrypted), "x", fast, never).single().reason)
        assertTrue(store.outputs.isEmpty(), store.outputs.keys.toString())
    }

    @Test
    fun `a stop skips the rest and leaves no temporary file`() {
        var stop = false
        val files = (1..3).map { store.source("f$it.bin", bytes(3 * 1024 * 1024)) }
        val results = batch.run(Mode.ENCRYPT, files, "pw", fast, { stop }, progress = { if (it.index == 1 && it.done > 0) stop = true })
        assertEquals(listOf(Outcome.DONE, Outcome.SKIPPED, Outcome.SKIPPED), results.map { it.outcome })
        assertEquals(listOf(null, Reason.STOPPED, Reason.STOPPED), results.map { it.reason })
        assertEquals(listOf("f1.bin.gfglock"), store.outputs.keys.toList())
    }

    @Test
    fun `a short output, a failed rename, or a source that changes size saves nothing`() {
        val a = store.source("a.txt", bytes(100))
        store.sizeOffset = -1
        assertEquals(Reason.STORAGE, batch.run(Mode.ENCRYPT, listOf(a), "pw", fast, never).single().reason)
        store.sizeOffset = 0
        store.failRename = true
        assertEquals(Reason.STORAGE, batch.run(Mode.ENCRYPT, listOf(a), "pw", fast, never).single().reason)
        store.failRename = false
        val b = store.source("b.txt", bytes(100), size = 99)
        assertEquals(Reason.CHANGED, batch.run(Mode.ENCRYPT, listOf(b), "pw", fast, never).single().reason)
        assertTrue(store.outputs.isEmpty())
    }

    @Test
    fun `an original that changed or can't be deleted is kept, and its result removed`() {
        store.deleteFails = SourceChangedException("a.txt")
        val a = store.source("a.txt", bytes(100))
        val changed = batch.run(Mode.ENCRYPT, listOf(a), "pw", fast.copy(deleteOriginals = true), never).single()
        assertEquals(Outcome.FAILED, changed.outcome)
        assertEquals(Reason.CHANGED, changed.reason)
        store.deleteFails = IOException("read-only")
        assertEquals(Reason.NOT_REMOVED, batch.run(Mode.ENCRYPT, listOf(a), "pw", fast.copy(deleteOriginals = true), never).single().reason)
        assertTrue(store.outputs.isEmpty(), store.outputs.keys.toString())
        assertEquals(emptyList(), store.deletedSources)
    }

    @Test
    fun `temporary files an unfinished run left are cleared, other names kept`() {
        store.outputs[".0123456789abcdef.gfgpart"] = ByteArray(5)
        store.outputs["notes.gfgpart"] = ByteArray(5)
        batch.run(Mode.ENCRYPT, listOf(store.source("a.txt", bytes(3))), "pw", fast, never)
        assertEquals(setOf("notes.gfgpart", "a.txt.gfglock"), store.outputs.keys)
    }

    @Test
    fun `names that can't be restored are refused before any work`() {
        val bad = store.source("evil‮txt.exe", bytes(1))
        assertEquals(Reason.NAME_NOT_RESTORABLE, batch.run(Mode.ENCRYPT, listOf(bad), "pw", fast, never).single().reason)
        val long = store.source("x".repeat(250), bytes(1))
        assertEquals(Reason.NAME_TOO_LONG, batch.run(Mode.ENCRYPT, listOf(long), "pw", fast, never).single().reason)
    }

    @Test
    fun `a gfgLock 3_1 CFB file is kept when its stored name isn't its own`() {
        val raw = javaClass.getResourceAsStream("/vectors/v1/desktop-3.1/20261021120500_e5f6a7b8.gfglck")!!.readBytes()
        val source = store.source("20261021120500_e5f6a7b8.gfglck", raw)
        val result = batch.run(Mode.DECRYPT, listOf(source), "T3st!P@ss#2025_gfg", fast.copy(deleteOriginals = true), never).single()
        assertEquals(Outcome.DONE, result.outcome)
        assertEquals("secret plan.txt", result.output)
        assertEquals(Reason.CFB_KEPT, result.reason)
        assertEquals(emptyList(), store.deletedSources)
    }
}
