package io.github.shahfaisalgfg.gfglock.vaults

import java.time.LocalDate
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertTrue

class RecoveryKeyFileTest {
    private val date = LocalDate.of(2026, 12, 10)
    private val key = "ABCD-EFGH-JKMN-PQRS-TVWX-YZ01-2345-6789-ABCD-EFGH-JKMN-PQRS-TV00-WXYZ"

    @Test
    fun `the file name is the desktop's, safe for any file system`() {
        assertEquals("gfgLock recovery key - Family Photos - 2026-12-10.txt", RecoveryKeyFile.fileName("Family Photos", date))
        assertEquals("gfgLock recovery key - abcd - 2026-12-10.txt", RecoveryKeyFile.fileName("  a<b>:c\"/\\|?*d\u0001 ", date))
        assertEquals("gfgLock recovery key - x - 2026-12-10.txt", RecoveryKeyFile.fileName(". x. ", date))
        assertEquals("gfgLock recovery key - vault - 2026-12-10.txt", RecoveryKeyFile.fileName("???", date))
        assertEquals("gfgLock recovery key - Été 🔒 - 2026-12-10.txt", RecoveryKeyFile.fileName("Été 🔒", date))
    }

    @Test
    fun `the text names the vault, its id, the date, and the key`() {
        val text = RecoveryKeyFile.text(RecoveryKey("0123456789abcdef0123456789abcdef", "Family Photos", key), date)
        val lines = text.lines()
        assertEquals(
            listOf("gfgLock recovery key", "", "Vault: Family Photos", "Vault id: 0123456789abcdef0123456789abcdef",
                "Saved: 2026-12-10", "", "Recovery key:", key, ""),
            lines.take(9),
        )
        assertTrue("Use the recovery key" in text)
        assertTrue(text.endsWith("\n"))
        assertTrue('\r' !in text)
    }
}
