// InteropWriterTest.kt - files and vaults written by this module for the desktop to open:
// tests/test_android_interop.py reads build/interop/manifest.json and opens each one with the
// desktop's Python code.

package io.github.shahfaisalgfg.gfglock.format

import io.github.shahfaisalgfg.gfglock.format.vault.Vault
import java.io.ByteArrayInputStream
import java.io.File
import kotlin.test.Test

class InteropWriterTest {
    private val fast = KdfParams(64, 1, 1)

    @Test
    fun `write files and vaults for the desktop to open`() {
        val out = File(System.getProperty("gfglock.interopDir") ?: return)
        out.deleteRecursively()
        out.mkdirs()
        val files = ArrayList<Map<String, Any?>>()
        val ring = KeyRing("kotlin été 🔒", BouncyCastleArgon2, fast)
        for (algorithm in Algorithm.entries) {
            for ((label, size, chunkLog2) in listOf(Triple("empty", 0, 20), Triple("small", 1000, 20), Triple("edge", 65536 - 18, 16),
                Triple("chunks", 3 * 65536 + 7, 16))) {
                val name = "$label ü.bin"
                val data = Vectors.pattern("interop $algorithm $label", size)
                val (header, key) = ring.newHeader(algorithm, chunkLog2)
                val file = File(out, "files/$label-${algorithm.name.lowercase()}${algorithm.extension}")
                file.parentFile.mkdirs()
                file.outputStream().use { V2.seal(ByteArrayInputStream(data), it, header, key, V2.packMetadata(name, 1_234_567_890L)) }
                files.add(linkedMapOf("file" to file.relativeTo(out).invariantSeparatorsPath, "password" to ring.password,
                    "name" to name, "mtime_ns" to 1_234_567_890L, "sha256" to sha256(data).toHex(), "size" to size.toLong()))
            }
        }
        val defaultRing = KeyRing("default cost", BouncyCastleArgon2)
        val data = Vectors.pattern("interop default", 5000)
        val file = File(out, "files/default.txt.gfglock")
        file.outputStream().use { GfgFiles.encrypt(ByteArrayInputStream(data), it, "default.txt", 0, defaultRing) }
        files.add(linkedMapOf("file" to "files/default.txt.gfglock", "password" to "default cost", "name" to "default.txt",
            "mtime_ns" to 0L, "sha256" to sha256(data).toHex(), "size" to 5000L))

        val vaults = ArrayList<Map<String, Any?>>()
        // A sealed vault, locked with changes left in its journal.
        val sealedFolder = File(out, "vaults/sealed")
        val (sealed, sealedRecovery) = Vault.create(sealedFolder, "Kotlin été", "vault pw", BouncyCastleArgon2, fast)
        val content = mapOf("Photos/beach.jpg" to 70_000, "notes.txt" to 10, "Photos/empty.txt" to 0, "NOTES.TXT" to 20)
        for ((path, size) in content) sealed.addFile(ByteArrayInputStream(Vectors.pattern("vault $path", size)), path, 11, 22)
        sealed.index.save()
        sealed.rename("Photos", "Photos 2026")
        sealed.makeFolder("Empty")
        sealed.remove("notes.txt")
        val (entry, blob) = sealed.createFile("Photos 2026/new.bin")
        blob.use { it.write(0, Vectors.pattern("vault new", 300)) }
        sealed.setEntry(entry.copy(size = 300, version = blob.version))
        vaults.add(vaultManifest("vaults/sealed", "vault pw", sealedRecovery, 0, contents = mapOf(
            "Photos 2026/beach.jpg" to Vectors.pattern("vault Photos/beach.jpg", 70_000),
            "Photos 2026/empty.txt" to ByteArray(0),
            "NOTES (2).TXT" to Vectors.pattern("vault NOTES.TXT", 20),
            "Photos 2026/new.bin" to Vectors.pattern("vault new", 300),
        )))
        // The journal stays as a crash would leave it: no close().

        // A vault that takes files while locked, with Kotlin-sealed files in its inbox.
        val inboxFolder = File(out, "vaults/inbox")
        val (inbox, inboxRecovery) = Vault.create(inboxFolder, "Inbox", "inbox pw", BouncyCastleArgon2, fast, takesLockedFiles = true)
        inbox.addFile(ByteArrayInputStream(Vectors.pattern("vault kept", 100)), "Downloads/clip.mp4", 1, 2)
        inbox.close()
        val locked = Vault.open(inboxFolder)
        locked.addLocked(ByteArrayInputStream(Vectors.pattern("vault clip", 90_000)), "clip.mp4", 3, 4, pinned = locked.fingerprint)
        locked.addLocked(ByteArrayInputStream(Vectors.pattern("vault song", 5)), "song.m4a", 5, 6, into = "Music/Live")
        vaults.add(vaultManifest("vaults/inbox", "inbox pw", inboxRecovery, 2, locked.fingerprint, mapOf(
            "Downloads/clip.mp4" to Vectors.pattern("vault kept", 100),
            "Downloads/clip (2).mp4" to Vectors.pattern("vault clip", 90_000),
            "Music/Live/song.m4a" to Vectors.pattern("vault song", 5),
        )))

        // A vault whose password and recovery key were changed here.
        val rekeyedFolder = File(out, "vaults/rekeyed")
        val (rekeyed, _) = Vault.create(rekeyedFolder, "Rekeyed", "old pw", BouncyCastleArgon2, fast)
        rekeyed.addFile(ByteArrayInputStream(Vectors.pattern("vault rekeyed", 3)), "a.txt", 1, 1)
        rekeyed.changePassword("new pw", BouncyCastleArgon2, fast)
        val rekeyedRecovery = rekeyed.newRecoveryKey()
        rekeyed.close()
        vaults.add(vaultManifest("vaults/rekeyed", "new pw", rekeyedRecovery, 0, contents = mapOf("a.txt" to Vectors.pattern("vault rekeyed", 3))))

        // A vault whose last save was cut off halfway: the desktop puts the old file back.
        val cutFolder = File(out, "vaults/cutoff")
        val (cut, cutRecovery) = Vault.create(cutFolder, "Cut off", "cut pw", BouncyCastleArgon2, fast)
        cut.addFile(ByteArrayInputStream(Vectors.pattern("vault report", 150_000)), "report.bin", 1, 1)
        cut.close()
        val again = Vault.open(cutFolder).unlock("cut pw", BouncyCastleArgon2)
        again.openFile("report.bin", writable = true).write(60_000, Vectors.pattern("half of a save", 100_000)) // no close()
        vaults.add(vaultManifest("vaults/cutoff", "cut pw", cutRecovery, 0,
            contents = mapOf("report.bin" to Vectors.pattern("vault report", 150_000))))

        File(out, "manifest.json").writeText(PyJson.dumpsIndented(linkedMapOf("files" to files, "vaults" to vaults)))
    }

    private fun vaultManifest(
        folder: String,
        password: String,
        recovery: String,
        pendingInbox: Int,
        fingerprint: String = "",
        contents: Map<String, ByteArray>,
    ): Map<String, Any?> = linkedMapOf(
        "folder" to folder, "password" to password, "recovery_key" to recovery, "pending_inbox" to pendingInbox.toLong(),
        "fingerprint" to fingerprint,
        "files" to contents.map { (path, data) -> linkedMapOf("path" to path, "sha256" to sha256(data).toHex()) },
    )
}
