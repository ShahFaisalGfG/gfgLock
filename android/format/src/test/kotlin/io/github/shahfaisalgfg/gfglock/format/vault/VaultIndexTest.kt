package io.github.shahfaisalgfg.gfglock.format.vault

import io.github.shahfaisalgfg.gfglock.format.PyJson
import io.github.shahfaisalgfg.gfglock.format.Vectors
import io.github.shahfaisalgfg.gfglock.format.Vectors.hex
import io.github.shahfaisalgfg.gfglock.format.Vectors.list
import java.io.File
import java.nio.file.Path
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertNull
import org.junit.jupiter.api.io.TempDir

class VaultIndexTest {
    private val vectors = Vectors.json("vault/index.json")
    private val paths = Vectors.json("vault/paths.json")

    @TempDir
    lateinit var temp: Path

    private fun load(): Pair<VaultIndex, File> {
        val folder = Vectors.copyFolder("vault/index", temp.resolve("index").toFile())
        val index = VaultIndex(folder, hex(vectors["key"]), hex(vectors["vault_id"]))
        index.load()
        return index to folder
    }

    @Test
    fun `paths are cleaned and folded as on the desktop`() {
        for (case in list(paths, "clean_path")) {
            val path = case["path"] as String
            if (case["clean"] != null) {
                assertEquals(case["clean"], VaultPaths.clean(path), path)
            } else {
                val error = assertFailsWith<VaultPathException>(path) { VaultPaths.clean(path) }
                assertEquals(case["error"], error.message, path)
            }
        }
        for (case in list(paths, "casefold")) assertEquals(case["folded"], VaultPaths.key(case["text"] as String))
    }

    @Test
    fun `the index and journal load as on the desktop, a stale record and a torn tail skipped`() {
        val (index, folder) = load()
        assertEquals(Vectors.long(vectors["generation"]), index.generation)
        val expected = list(vectors, "entries")
        assertEquals(expected.size, index.all().size)
        for ((entry, case) in index.all().zip(expected)) assertEquals(Entry.fromJson(case), entry)
        assertEquals(Vectors.long(vectors["journal_good_length"]), File(folder, VaultIndex.JOURNAL_FILE).length())
        assertEquals(vectors["index_body"], PyJson.dumps(mapOf("entries" to index.all().map { it.toJson() }), PyJson.Style.COMPACT))
    }

    @Test
    fun `listing and free names match the desktop`() {
        val (index, _) = load()
        for ((path, names) in vectors["children"] as Map<*, *>) {
            assertEquals(names, index.children(path as String).map { it.name }, path)
        }
        for ((path, unique) in vectors["unique_path"] as Map<*, *>) assertEquals(unique, index.uniquePath(path as String), path)
    }

    @Test
    fun `changes journal, survive a reload, and fold into a new generation`() {
        val (index, folder) = load()
        val generation = index.generation
        index.put(Entry("New/x.txt", "file", "ab".repeat(16), 1, 2, 3))
        index.rename("Papers", "Archive/Papers")
        index.remove("New")
        index.close()
        assertEquals(generation + 1, index.generation)
        assertEquals(false, File(folder, VaultIndex.JOURNAL_FILE).exists())
        val reloaded = VaultIndex(folder, hex(vectors["key"]), hex(vectors["vault_id"])).also { it.load() }
        assertEquals(index.all(), reloaded.all())
        assertEquals(generation + 1, reloaded.generation)
        assertNull(reloaded.get("new/x.txt"))
        assertEquals("Archive/Papers/sub/b.bin", reloaded.get("archive/papers/SUB/B.BIN")?.path)
    }

    @Test
    fun `refused changes`() {
        val (index, _) = load()
        assertEquals("a folder can't go inside itself", assertFailsWith<VaultPathException> { index.rename("Papers", "Papers/sub/x") }.message)
        assertEquals("sub is already there", assertFailsWith<VaultPathException> { index.rename("Été", "Papers/SUB") }.message)
        assertEquals("a.txt is a file, not a folder", assertFailsWith<VaultPathException> {
            index.put(Entry("Papers/a.txt/inner", "file"))
        }.message)
        assertEquals("the vault's top folder can't be replaced", assertFailsWith<VaultPathException> { index.put(Entry("", "dir")) }.message)
        assertEquals("'a\\ud800' can't be used as a name", assertFailsWith<VaultPathException> { VaultPaths.clean("x/a\ud800") }.message)
        assertEquals("ok/🔒", VaultPaths.clean("ok/🔒"))
    }
}
