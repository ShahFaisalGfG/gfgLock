package io.github.shahfaisalgfg.gfglock.vaults

import io.github.shahfaisalgfg.gfglock.format.BouncyCastleArgon2
import io.github.shahfaisalgfg.gfglock.format.KdfParams
import io.github.shahfaisalgfg.gfglock.format.vault.Vault
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.File
import java.nio.file.Files
import kotlin.test.AfterTest
import kotlin.test.Test
import kotlin.test.assertContentEquals
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertTrue

class VaultFoldersTest {
    private val root: File = Files.createTempDirectory("gfglock-vaults").toFile()
    private val song = ByteArray(300_000) { (it * 31 + 7).toByte() }

    @AfterTest
    fun cleanUp() {
        root.deleteRecursively()
    }

    /** A vault with one song in it, locked again. */
    private fun vault(folder: File): String {
        val (unlocked, _) = Vault.create(folder, "Music", "pw", BouncyCastleArgon2, KdfParams(64, 1, 1))
        unlocked.use { it.addFile(ByteArrayInputStream(song), "song.mp3", 1, 1) }
        return Vault.open(folder).vaultId
    }

    private fun songIn(folder: File): ByteArray = ByteArrayOutputStream().also { out ->
        Vault.open(folder).unlock("pw", BouncyCastleArgon2).use { it.export("song.mp3", out) }
    }.toByteArray()

    @Test
    fun `vaults are found in a location, but not a copy that isn't finished`() {
        vault(VaultFolders.free(root))
        vault(VaultFolders.free(root))
        File(root, "Photos").mkdirs()
        File(root, "Vault 1").copyRecursively(File(root, ".gfglock-moving-Vault 1"))
        assertEquals(listOf("Vault 1", "Vault 2"), VaultFolders.find(root).map { it.name })
        assertEquals("Vault 3", VaultFolders.free(root).name)
        assertEquals(listOf(File(root, "Vault 1")), VaultFolders.find(File(root, "Vault 1")))
        assertEquals(emptyList(), VaultFolders.find(File(root, "gone")))
    }

    @Test
    fun `a vault's own files are told from the files around it`() {
        vault(File(root, "Vault 1"))
        val blob = File(root, "Vault 1/data").walkTopDown().first { it.isFile }
        assertTrue(VaultFolders.holds(blob) && VaultFolders.holds(File(root, "Vault 1/vault.gfgv")))
        assertFalse(VaultFolders.holds(File(root, "song.mp3")))
    }

    @Test
    fun `a moved vault is the same vault and still opens`() {
        val from = File(root, "app/Vault 1")
        val id = vault(from)
        vault(File(root, "Documents/Vault 1")) // the name is taken there
        val moved = VaultFolders.move(from, File(root, "Documents"))
        assertEquals("Vault 2", moved.name)
        assertEquals(id, Vault.open(moved).vaultId)
        assertContentEquals(song, songIn(moved))
        assertFalse(from.exists())
        assertEquals(setOf("Vault 1", "Vault 2"), File(root, "Documents").list()!!.toSet())
    }

    @Test
    fun `a vault moved to another storage is copied, and the original stays for the caller`() {
        val from = File(root, "app/Vault 1")
        val id = vault(from)
        val moved = VaultFolders.move(from, File(root, "sdcard"), rename = { _, _ -> false })
        assertEquals(listOf("Vault 1"), File(root, "sdcard").list()!!.toList()) // nothing unfinished left beside it
        assertEquals(id, Vault.open(moved).vaultId)
        assertContentEquals(song, songIn(moved))
        assertContentEquals(song, songIn(from))
    }

    @Test
    fun `deleting a vault leaves other files in its folder`() {
        val folder = File(root, "mine")
        vault(folder)
        File(folder, "holiday.txt").writeText("not the vault's")
        assertTrue(VaultFolders.delete(folder))
        assertEquals(listOf("holiday.txt"), folder.list()!!.toList())
        val alone = File(root, "Vault 1")
        vault(alone)
        File(alone, "previews").mkdir() // from a PC
        File(alone, "previews/0a1b").writeText("a small picture")
        assertTrue(VaultFolders.delete(alone))
        assertFalse(alone.exists())
    }

    @Test
    fun `a picked folder's address is its storage and path`() {
        assertEquals("primary" to "Documents/Vaults", VaultLocation.split("primary:Documents/Vaults"))
        assertEquals("1A2B-3C4D" to "", VaultLocation.split("1A2B-3C4D:"))
        assertEquals(null, VaultLocation.split("msd-12"))
    }
}
