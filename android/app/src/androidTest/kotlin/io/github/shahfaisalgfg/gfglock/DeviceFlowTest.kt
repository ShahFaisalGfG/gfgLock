// DeviceFlowTest.kt - the app's flows on a device, without the screens:
//   * a vault made by gfgLock for Windows unlocks here (native Argon2id) and reads through the
//     Files-app provider,
//   * a batch encrypts and decrypts through the Storage Access Framework, into a vault's folder,
//   * a paired app adds a file to a locked vault through the inbox provider,
//   * and files plus a vault are written for the desktop to open: adb pull them from
//     /sdcard/Android/data/io.github.shahfaisalgfg.gfglock/files/interop and run
//     tests/test_android_interop.py with GFGLOCK_INTEROP_DIR pointing there.
//
//   ./gradlew :app:connectedDebugAndroidTest

package io.github.shahfaisalgfg.gfglock

import android.net.Uri
import android.os.Bundle
import android.os.ParcelFileDescriptor
import android.provider.DocumentsContract
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import io.github.shahfaisalgfg.gfglock.files.FileBatch
import io.github.shahfaisalgfg.gfglock.files.Mode
import io.github.shahfaisalgfg.gfglock.files.Outcome
import io.github.shahfaisalgfg.gfglock.files.SafDocumentStore
import io.github.shahfaisalgfg.gfglock.files.SourceFile
import io.github.shahfaisalgfg.gfglock.files.BatchOptions
import io.github.shahfaisalgfg.gfglock.format.Algorithm
import io.github.shahfaisalgfg.gfglock.format.CancelSignal
import io.github.shahfaisalgfg.gfglock.format.GfgFiles
import io.github.shahfaisalgfg.gfglock.format.KdfParams
import io.github.shahfaisalgfg.gfglock.format.KeyRing
import io.github.shahfaisalgfg.gfglock.format.vault.Vault
import io.github.shahfaisalgfg.gfglock.inbox.InboxProvider
import io.github.shahfaisalgfg.gfglock.inbox.Pairing
import io.github.shahfaisalgfg.gfglock.inbox.Pairings
import io.github.shahfaisalgfg.gfglock.vaults.VaultDocumentsProvider
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.File
import java.security.MessageDigest
import org.json.JSONArray
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class DeviceFlowTest {
    private val context = InstrumentationRegistry.getInstrumentation().targetContext
    private val assets = InstrumentationRegistry.getInstrumentation().context.assets
    private val app = context.applicationContext as GfgLockApp
    private val store = app.vaults
    private val resolver = context.contentResolver
    private val light = KdfParams(64 * 1024, 3, 4)
    private val made = ArrayList<String>()

    @After
    fun cleanUp() = made.forEach(store::delete)

    private fun sha(data: ByteArray) = MessageDigest.getInstance("SHA-256").digest(data).joinToString("") { "%02x".format(it) }

    private fun pattern(seed: String, length: Int): ByteArray {
        val out = ByteArray(length)
        var i = 0
        var done = 0
        while (done < length) {
            val block = MessageDigest.getInstance("SHA-256").digest(seed.toByteArray() + byteArrayOf((i ushr 24).toByte(), (i ushr 16).toByte(), (i ushr 8).toByte(), i.toByte()))
            val take = minOf(32, length - done)
            block.copyInto(out, done, 0, take)
            done += take
            i++
        }
        return out
    }

    private fun copyAssetFolder(path: String, target: File) {
        val names = assets.list(path).orEmpty()
        if (names.isEmpty()) {
            target.parentFile?.mkdirs()
            assets.open(path).use { input -> target.outputStream().use { input.copyTo(it) } }
            return
        }
        target.mkdirs()
        names.forEach { copyAssetFolder("$path/$it", File(target, it)) }
    }

    private fun document(id: String, path: String): Uri = DocumentsContract.buildDocumentUri(VaultDocumentsProvider.AUTHORITY, "$id:$path")

    private fun tree(id: String): Uri = DocumentsContract.buildTreeDocumentUri(VaultDocumentsProvider.AUTHORITY, "$id:")

    @Test
    fun aDesktopVaultUnlocksAndReadsThroughTheFilesProvider() {
        val vectors = JSONObject(assets.open("vectors/vault/vaults.json").bufferedReader().readText())
        val case = vectors.getJSONArray("vaults").getJSONObject(0)
        val id = store.adopt { copyAssetFolder(case.getString("folder").let { "vectors/$it" }, it) }
        made.add(id)
        store.setInFilesApp(id, true)
        store.unlock(id, case.getString("password"))
        val entries = case.getJSONObject("expected").getJSONArray("entries")
        for (i in 0 until entries.length()) {
            val entry = entries.getJSONObject(i)
            if (entry.getString("kind") != "file") continue
            val data = resolver.openInputStream(document(id, entry.getString("path")))!!.use { it.readBytes() }
            assertEquals(entry.getString("path"), entry.getString("sha256"), sha(data))
        }
        val roots = resolver.query(DocumentsContract.buildRootsUri(VaultDocumentsProvider.AUTHORITY), null, null, null, null)!!
        roots.use { assertTrue(it.count >= 1) }
        store.lock(id)
        assertFalse(store.info(id)!!.open)
    }

    /**
     * Files and vaults a Windows and a Linux PC made, pushed into files/packs/<name>/ of the app's external folder:
     * `files/<kind>/` and `vault/`, with the SHA-256 of every original in `sums.json`. Without them the test skips.
     */
    @Test
    fun filesAndVaultsFromTheDesktopsOpenHere() {
        val packs = File(context.getExternalFilesDir(null), "packs").listFiles().orEmpty().filter { File(it, "sums.json").isFile }
        assumeTrue("no packs were pushed", packs.isNotEmpty())
        for (pack in packs) {
            val sums = JSONObject(File(pack, "sums.json").readText())
            val ring = KeyRing(sums.optString("password", "correct horse 42"), app.argon2)
            for (kind in sums.keys().asSequence().filter { File(pack, "files/$it").isDirectory }) {
                val expected = sums.getJSONObject(kind)
                val opened = File(pack, "files/$kind").walkTopDown().filter { it.isFile }.map { sealed ->
                    val clear = ByteArrayOutputStream()
                    val name = String(sealed.inputStream().use { GfgFiles.decrypt(it, clear, sealed.name, ring) }.rawName)
                    val folder = sealed.parentFile!!.relativeTo(File(pack, "files/$kind")).invariantSeparatorsPath
                    (if (folder.isEmpty()) name else "$folder/$name") to sha(clear.toByteArray())
                }.toMap()
                assertEquals("${pack.name} $kind", expected.keys().asSequence().associateWith { expected.getString(it) }, opened)
            }
            val id = store.adopt { File(pack, "vault").copyRecursively(it, overwrite = true) }
            made.add(id)
            store.unlock(id, ring.password)
            val inside = sums.getJSONObject("vault")
            for (path in inside.keys()) {
                val data = resolver.openInputStream(document(id, "In/$path"))!!.use { it.readBytes() }
                assertEquals("${pack.name} vault $path", inside.getString(path), sha(data))
            }
            store.lock(id)
        }
    }

    @Test
    fun aBatchEncryptsAndDecryptsThroughTheStorageAccessFramework() {
        val (id, _) = store.create("Batch target", "pw", false, light)
        made.add(id)
        store.setInFilesApp(id, true) // a folder in it can be picked only then
        val data = pattern("device batch", 3 * 1024 * 1024 + 17)
        val source = File(context.cacheDir, "holiday.mp4").apply { writeBytes(data) }
        val batch = FileBatch(SafDocumentStore(resolver, tree(id)), app.argon2)
        val never = CancelSignal { false }
        val options = BatchOptions(Algorithm.CHACHA, light)
        val encrypted = batch.run(Mode.ENCRYPT, listOf(SourceFile(Uri.fromFile(source).toString(), source.name, source.length(), false)),
            "batch password", options, never).single()
        assertEquals(encrypted.toString(), Outcome.DONE, encrypted.outcome)
        assertEquals("holiday.mp4.gfgcha", encrypted.output)
        val names = store.opened(id)!!.vault.index.children("").map { it.name }
        assertEquals(listOf("holiday.mp4.gfgcha"), names) // no temporary file left
        val sealedUri = document(id, "holiday.mp4.gfgcha")
        val decrypted = batch.run(Mode.DECRYPT, listOf(SourceFile(sealedUri.toString(), "holiday.mp4.gfgcha", -1, false)),
            "batch password", options, never).single()
        assertEquals(decrypted.toString(), "holiday.mp4", decrypted.output)
        assertArrayEquals(data, resolver.openInputStream(document(id, "holiday.mp4"))!!.use { it.readBytes() })
        val wrong = batch.run(Mode.DECRYPT, listOf(SourceFile(sealedUri.toString(), "holiday.mp4.gfgcha", -1, false)),
            "not it", options, never).single()
        assertEquals(Outcome.FAILED, wrong.outcome)
        assertEquals(2, store.opened(id)!!.vault.index.children("").size)
    }

    @Test
    fun aPairedAppAddsToALockedVault() {
        val (id, _) = store.create("Downloads", "pw", true, light)
        made.add(id)
        store.lock(id)
        val pairings = Pairings(context)
        val certificate = pairings.signingCertificates(context.packageName).first()
        pairings.add(Pairing(context.packageName, certificate, id, Vault.open(store.info(id)!!.folder).fingerprint))
        try {
            val inbox = Uri.parse("content://${InboxProvider.AUTHORITY}")
            val file = File(context.cacheDir, "clip.mp4").apply { writeBytes(pattern("clip", 200_000)) }
            val reply = resolver.call(inbox, InboxProvider.METHOD_ADD, null, Bundle().apply {
                putString(InboxProvider.KEY_VAULT_ID, id)
                putString(InboxProvider.KEY_NAME, "clip.mp4")
                putParcelable(InboxProvider.KEY_FILE, ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_ONLY))
            })!!
            assertTrue(reply.getString(InboxProvider.KEY_MESSAGE), reply.getBoolean(InboxProvider.KEY_OK))
            assertEquals("Downloads/clip.mp4", reply.getString(InboxProvider.KEY_PATH))
            val refused = resolver.call(inbox, InboxProvider.METHOD_ADD, null, Bundle().apply {
                putString(InboxProvider.KEY_VAULT_ID, "0".repeat(32))
                putString(InboxProvider.KEY_NAME, "x.bin")
                putParcelable(InboxProvider.KEY_FILE, ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_ONLY))
            })!!
            assertFalse(refused.getBoolean(InboxProvider.KEY_OK))
            assertEquals(1, store.info(id)!!.pendingInbox)
            store.unlock(id, "pw")
            val added = resolver.openInputStream(document(id, "Downloads/clip.mp4"))!!.use { it.readBytes() }
            assertArrayEquals(pattern("clip", 200_000), added)
        } finally {
            pairings.remove(context.packageName, id)
        }
    }

    @Test
    fun anIdleVaultLocksUnlessAFileIsOpen() {
        val (id, _) = store.create("Idle", "pw", false, light)
        made.add(id)
        store.setAutoLock(id, 1)
        val doc = DocumentsContract.createDocument(resolver, document(id, ""), "text/plain", "open.txt")!!
        val fd = resolver.openFileDescriptor(doc, "r")!!
        store.lockIdle(System.currentTimeMillis() + 61_000)
        assertTrue("a vault with an open file waits", store.info(id)!!.open)
        fd.close()
        val deadline = System.currentTimeMillis() + 5_000
        while (store.opened(id)!!.files.isNotEmpty() && System.currentTimeMillis() < deadline) Thread.sleep(50)
        store.lockIdle(System.currentTimeMillis() + 61_000)
        assertFalse(store.info(id)!!.open)
        store.unlock(id, "pw")
        store.opened(id)!!.lastActivity -= 61_000
        assertNull("the timer is late, but the vault doesn't open", store.opened(id))
        assertFalse(store.info(id)!!.open)
        store.unlock(id, "pw")
        store.setAutoLock(id, 0)
        store.lockIdle(System.currentTimeMillis() + 10L * 24 * 60 * 60 * 1000)
        assertTrue("Never means never", store.info(id)!!.open)
    }

    @Test
    fun aFileOpenInAnotherAppEndsWithTheVaultOnlyWhenTheVaultSaysSo() {
        val (id, _) = store.create("Cut", "pw", false, light)
        made.add(id)
        val doc = DocumentsContract.createDocument(resolver, document(id, ""), "video/mp4", "film.mp4")!!
        val film = pattern("film", 1_000_000)
        resolver.openOutputStream(doc)!!.use { it.write(film) }
        fun readOn(closes: Boolean): Boolean {
            store.setCloseFiles(id, closes)
            return ParcelFileDescriptor.AutoCloseInputStream(resolver.openFileDescriptor(doc, "r")!!).use { input ->
                assertEquals(film[0].toInt() and 0xff, input.read())
                store.lock(id)
                input.channel.position(700_000) // past what the system has read ahead
                val left = runCatching { input.readBytes() }.getOrNull()
                left.contentEquals(film.copyOfRange(700_000, film.size))
            }.also { store.unlock(id, "pw") }
        }
        assertTrue("a player goes on by default", readOn(closes = false))
        assertFalse("nothing can be read once the vault closed it", readOn(closes = true))
        // A file can be read as soon as it was written, also before the system says that its writer closed it.
        val draft = DocumentsContract.createDocument(resolver, document(id, ""), "text/plain", "draft.txt")!!
        ParcelFileDescriptor.AutoCloseOutputStream(resolver.openFileDescriptor(draft, "w")!!).use { output ->
            output.write("so far".toByteArray())
            assertEquals("so far", resolver.openInputStream(draft)!!.use { it.readBytes().decodeToString() })
        }
        // What was written before the lock is in the vault.
        val note = DocumentsContract.createDocument(resolver, document(id, ""), "text/plain", "note.txt")!!
        ParcelFileDescriptor.AutoCloseOutputStream(resolver.openFileDescriptor(note, "w")!!).use { output ->
            output.write("kept".toByteArray())
            store.lock(id)
            assertTrue(runCatching { output.write("late".toByteArray()) }.isFailure)
        }
        store.unlock(id, "pw")
        assertEquals("kept", resolver.openInputStream(note)!!.use { it.readBytes().decodeToString() })
        // An open file doesn't hold such a vault open past its idle time.
        store.setAutoLock(id, 1)
        resolver.openFileDescriptor(doc, "r")!!.use {
            store.lockIdle(System.currentTimeMillis() + 61_000)
            assertFalse(store.info(id)!!.open)
        }
    }

    @Test
    fun writeFilesAndAVaultForTheDesktop() {
        val out = File(context.getExternalFilesDir(null), "interop").apply { deleteRecursively(); mkdirs() }
        val files = JSONArray()
        val ring = KeyRing("phone été", app.argon2) // the desktop's default cost, in native code
        for (algorithm in Algorithm.entries) {
            val data = pattern("phone $algorithm", 1_500_000)
            val file = File(out, "files/phone-${algorithm.name.lowercase()}${algorithm.extension}").apply { parentFile!!.mkdirs() }
            file.outputStream().use { GfgFiles.encrypt(ByteArrayInputStream(data), it, "phone ü.bin", 1_700_000_000_000_000_000, ring, algorithm) }
            files.put(JSONObject().put("file", "files/${file.name}").put("password", ring.password).put("name", "phone ü.bin")
                .put("mtime_ns", 1_700_000_000_000_000_000).put("sha256", sha(data)).put("size", data.size))
        }
        val (id, recovery) = store.create("Phone vault", "phone pw", true, light)
        made.add(id)
        val created = DocumentsContract.createDocument(resolver, document(id, ""), "text/plain", "notes.txt")!!
        resolver.openOutputStream(created, "wt")!!.use { it.write(pattern("phone notes", 70_000)) }
        DocumentsContract.createDocument(resolver, document(id, ""), DocumentsContract.Document.MIME_TYPE_DIR, "Photos")
        val photo = DocumentsContract.createDocument(resolver, document(id, "Photos"), "image/jpeg", "a.jpg")!!
        resolver.openOutputStream(photo, "wt")!!.use { it.write(pattern("phone photo", 5_000)) }
        Thread.sleep(1_000) // the provider records sizes when the system releases the descriptors
        val folder = store.info(id)!!.folder
        val fingerprint = Vault.open(folder).fingerprint
        store.lock(id)
        File(context.cacheDir, "song.m4a").apply { writeBytes(pattern("phone song", 1_000)) }.inputStream().use {
            Vault.open(folder).addLocked(it, "song.m4a", 1, 1, pinned = fingerprint)
        }
        folder.copyRecursively(File(out, "vaults/phone"))
        val vault = JSONObject().put("folder", "vaults/phone").put("password", "phone pw").put("recovery_key", recovery)
            .put("pending_inbox", 1).put("fingerprint", fingerprint)
            .put("files", JSONArray()
                .put(JSONObject().put("path", "notes.txt").put("sha256", sha(pattern("phone notes", 70_000))))
                .put(JSONObject().put("path", "Photos/a.jpg").put("sha256", sha(pattern("phone photo", 5_000))))
                .put(JSONObject().put("path", "Downloads/song.m4a").put("sha256", sha(pattern("phone song", 1_000)))))
        File(out, "manifest.json").writeText(JSONObject().put("files", files).put("vaults", JSONArray().put(vault)).toString(1))
    }
}
