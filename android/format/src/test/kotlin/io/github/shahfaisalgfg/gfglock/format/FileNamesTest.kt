package io.github.shahfaisalgfg.gfglock.format

import io.github.shahfaisalgfg.gfglock.format.Vectors.hex
import io.github.shahfaisalgfg.gfglock.format.Vectors.list
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertTrue

class FileNamesTest {
    private val vectors = Vectors.json("names.json")

    @Test
    fun `stored names are judged as on the desktop`() {
        for (case in list(vectors, "safe_original_name")) {
            assertEquals(case["safe"], FileNames.safeOriginalName(hex(case["raw"])), case["raw"] as String)
        }
    }

    @Test
    fun `a name the phone can't have is restored cleaned`() {
        for (case in list(vectors, "restored_name")) {
            val name = FileNames.restoredName(hex(case["raw"]))
            assertEquals(case["name"], name, case["raw"] as String)
            assertEquals(name, FileNames.safeOriginalName(name.encodeToByteArray()))
        }
    }

    @Test
    fun `names split like os_path_splitext`() {
        for (case in list(vectors, "splitext")) {
            assertEquals(case["stem"] to case["ext"], FileNames.splitExtension(case["name"] as String), case["name"] as String)
        }
    }

    @Test
    fun `free names and own names`() {
        val taken = setOf("a.txt", "a (2).txt", ".env")
        assertEquals("a (3).txt", FileNames.uniqueName("a.txt") { it in taken })
        assertEquals(".env (2)", FileNames.uniqueName(".env") { it in taken })
        assertEquals("b.txt", FileNames.uniqueName("b.txt") { it in taken })
        assertTrue(FileNames.isOwnName("Notes.TXT.gfglck", "notes.txt"))
        assertFalse(FileNames.isOwnName("x.gfglck", "notes.txt"))
        assertEquals("report.docx.gfgcha", FileNames.encryptedName("report.docx", Algorithm.CHACHA))
        assertTrue(FileNames.isEncryptedName("A.GfgLock"))
    }
}
