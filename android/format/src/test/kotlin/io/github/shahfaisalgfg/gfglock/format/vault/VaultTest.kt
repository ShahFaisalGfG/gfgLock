package io.github.shahfaisalgfg.gfglock.format.vault

import io.github.shahfaisalgfg.gfglock.format.BouncyCastleArgon2
import io.github.shahfaisalgfg.gfglock.format.GfgLockException
import io.github.shahfaisalgfg.gfglock.format.KdfParams
import io.github.shahfaisalgfg.gfglock.format.Vectors
import io.github.shahfaisalgfg.gfglock.format.Vectors.list
import io.github.shahfaisalgfg.gfglock.format.hexToBytes
import io.github.shahfaisalgfg.gfglock.format.sha256
import io.github.shahfaisalgfg.gfglock.format.toHex
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.File
import java.nio.file.Path
import kotlin.test.Test
import kotlin.test.assertContentEquals
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertFalse
import kotlin.test.assertTrue
import org.junit.jupiter.api.io.TempDir

class VaultTest {
    private val vectors = Vectors.json("vault/vaults.json")
    private val argon2 = BouncyCastleArgon2

    @TempDir
    lateinit var temp: Path

    private fun copy(case: Map<*, *>, name: String = (case["folder"] as String).substringAfterLast('/')): File =
        Vectors.copyFolder(case["folder"] as String, temp.resolve(name).toFile())

    private fun message(block: () -> Unit): String = try {
        block()
        ""
    } catch (error: GfgLockException) {
        error.message ?: ""
    }

    @Test
    fun `a waiting file with the id of a file in the vault never takes its place`() {
        val case = list(vectors, "vaults").first { (it["folder"] as String).endsWith("/hostile") }
        val folder = copy(case)
        val id = list(case["expected"] as Map<*, *>, "entries").first { it["path"] == "Downloads" }["file_id"] as String
        val lost = Blob.blobPath(folder, hexToBytes(id))
        assertTrue(lost.delete()) // also not when the one in the vault is gone
        for (time in 1..2) {
            Vault.open(folder).unlock(case["password"] as String, argon2).use { opened ->
                assertFalse(opened.absorbInbox().any { it.fileId == id })
                assertFalse(lost.exists())
            }
        }
    }

    @Test
    fun `desktop vaults unlock to the desktop's view of them`() {
        for (case in list(vectors, "vaults")) {
            val expected = case["expected"] as Map<*, *>
            val folder = copy(case)
            val locked = Vault.open(folder)
            assertEquals(expected["vault_id"], locked.vaultId)
            assertEquals(expected["fingerprint"], locked.fingerprint)
            assertEquals(Vectors.int(expected["pending_inbox"]), locked.pendingInbox())
            assertEquals(expected["takes_locked_files"], locked.takesLockedFiles)
            assertEquals(expected["header_text"], File(folder, VaultHeader.VAULT_FILE).readText())
            assertEquals(expected["header_text"], locked.header.toText())
            assertEquals(expected["mac_body"], locked.header.macBody().toString(Charsets.UTF_8))
            assertEquals(vectors["wrong_password_error"], message { locked.unlock("not it", argon2) })
            locked.unlock(case["password"] as String, argon2).use { opened ->
                assertEquals(expected["name"], opened.name)
                assertEquals(expected["absorbed"], opened.absorbInbox().map { it.path })
                assertEquals(Vectors.long(expected["generation"]), opened.index.generation)
                val entries = list(expected, "entries")
                assertEquals(entries.map { it["path"] }, opened.index.all().map { it.path })
                for ((entry, item) in opened.index.all().zip(entries)) {
                    assertEquals(Entry.fromJson(item.filterKeys { it != "sha256" }), entry)
                    if (!entry.isDir) {
                        val out = ByteArrayOutputStream()
                        opened.export(entry.path, out)
                        assertEquals(item["sha256"], sha256(out.toByteArray()).toHex(), entry.path)
                    }
                }
            }
            Vault.open(copy(case, "recovered-${expected["vault_id"]}")).recover(case["recovery_key"] as String).use {
                assertEquals(expected["recovered_name"], it.name)
            }
        }
    }

    @Test
    fun `changed headers are refused with the desktop's messages`() {
        val sealed = list(vectors, "vaults").first { (it["folder"] as String).endsWith("sealed") }
        for ((i, case) in list(vectors, "headers").withIndex()) {
            val folder = copy(sealed, "header-$i")
            File(folder, VaultHeader.HEADER_COPY).delete() // it would stand in for a damaged header
            File(folder, VaultHeader.VAULT_FILE).writeBytes(Vectors.bytes(case["file"] as String))
            assertEquals(case["load_error"], message { Vault.open(folder) }, case["file"] as String)
            if (case["load_error"] == "") {
                val header = VaultHeader.load(folder)
                assertEquals(case["mac_body"], header.macBody().toString(Charsets.UTF_8), case["file"] as String)
                assertEquals(case["unlock_error"], message { Vault(folder, header).unlock(sealed["password"] as String, argon2).close() },
                    case["file"] as String)
            }
        }
    }

    @Test
    fun `a vault that locks while a file is added keeps nothing of it, and takes nothing more`() {
        val folder = temp.resolve("locking").toFile()
        val opened = Vault.create(folder, "Locking", "pw", argon2, KdfParams(64, 1, 1)).first
        opened.addFile(ByteArrayInputStream(byteArrayOf(1)), "first.bin", 1, 1)
        val halfway = object : ByteArrayInputStream(ByteArray(1000)) {
            override fun read(target: ByteArray, offset: Int, length: Int): Int = super.read(target, offset, length).also { opened.close() }
        }
        assertEquals("the vault is locked", message { opened.addFile(halfway, "second.bin", 1, 1) })
        val header = File(folder, "vault.gfgv").readBytes()
        for (use in listOf<() -> Unit>(
            { opened.addFile(ByteArrayInputStream(byteArrayOf(1)), "third.bin", 1, 1) }, { opened.createFile("new.txt") }, { opened.masterKey },
            { opened.setTakesLockedFiles(true) }, { opened.newRecoveryKey() }, { opened.changePassword("new", argon2, KdfParams(64, 1, 1)) },
            { opened.repair() }, { opened.remove("first.bin") }, { opened.rename("first.bin", "x.bin") }, { opened.openFile("first.bin") },
        )) assertEquals("the vault is locked", message(use))
        assertContentEquals(header, File(folder, "vault.gfgv").readBytes())
        assertEquals(1, File(folder, "data").walkTopDown().count { it.isFile })
        Vault.open(folder).unlock("pw", argon2).use { again ->
            assertEquals(listOf("first.bin"), again.index.files().map { it.path })
            again.openFile("first.bin").close()
        }
    }

    @Test
    fun `a vault made here works end to end`() {
        val fast = KdfParams(64, 1, 1)
        val folder = temp.resolve("mine").toFile()
        val (opened, recovery) = Vault.create(folder, " My vault ", "pw", argon2, fast, takesLockedFiles = true)
        assertEquals("My vault", opened.name)
        val data = Vectors.pattern("mine", 100_000)
        opened.addFile(ByteArrayInputStream(data), "Docs/a.bin", 5, 6)
        opened.addFile(ByteArrayInputStream(data), "docs/A.BIN", 5, 6)
        opened.makeFolder("Empty")
        opened.rename("Docs", "Papers")
        assertEquals(listOf("Empty", "Papers"), opened.index.children("").map { it.name })
        // Python sorts by casefold: "a (2).bin" before "a.bin" (a space sorts before a dot).
        assertEquals(listOf("A (2).BIN", "a.bin"), opened.index.children("papers").map { it.name })
        val fingerprint = opened.fingerprint
        val master = opened.masterKey.copyOf()
        opened.close()
        Vault.open(folder).unlockWithMasterKey(master).use { assertEquals("My vault", it.name) }
        assertEquals("the vault's header was changed outside gfgLock", message { Vault.open(folder).unlockWithMasterKey(ByteArray(32)) })

        val locked = Vault.open(folder)
        // Whether it is the owner's password or key, without unlocking.
        locked.checkMasterKey(master)
        assertEquals("the vault's header was changed outside gfgLock", message { locked.checkMasterKey(ByteArray(32)) })
        assertEquals("the vault's key is damaged", message { locked.checkMasterKey(ByteArray(5)) })
        assertTrue(locked.checkPassword("pw", argon2) && !locked.checkPassword("not it", argon2))
        locked.addLocked(ByteArrayInputStream(byteArrayOf(1, 2, 3)), "x.txt", 7, 8, pinned = fingerprint)
        assertEquals(1, locked.pendingInbox())
        assertEquals("this vault's key changed since it was linked; unlock it in gfgLock to check it",
            message { locked.addLocked(ByteArrayInputStream(byteArrayOf()), "y", 0, 0, pinned = "0".repeat(32)) })
        locked.unlock("pw", argon2).use { again ->
            assertEquals(listOf("Downloads/x.txt"), again.absorbInbox().map { it.path })
            val out = ByteArrayOutputStream()
            again.export("Papers/a.bin", out)
            assertContentEquals(data, out.toByteArray())
            assertEquals(Pair(3, 0), again.repair())
            assertEquals(1, again.remove("Downloads"))
            again.changePassword("new", argon2, fast)
            again.setTakesLockedFiles(false)
        }
        assertEquals("wrong password", message { Vault.open(folder).unlock("pw", argon2) })
        Vault.open(folder).recover(recovery).use { assertTrue(it.index.get("Papers/A (2).BIN") != null) }
        assertEquals("this vault is sealed: it takes files only while it is unlocked in gfgLock",
            message { Vault.open(folder).addLocked(ByteArrayInputStream(byteArrayOf()), "y", 0, 0) })
        assertFailsWith<VaultException> { Vault.create(folder, "x", "pw", argon2, fast) }
    }
}
