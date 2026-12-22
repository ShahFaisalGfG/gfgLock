package io.github.shahfaisalgfg.gfglock.format.vault

import io.github.shahfaisalgfg.gfglock.format.GfgLockException
import io.github.shahfaisalgfg.gfglock.format.Vectors
import io.github.shahfaisalgfg.gfglock.format.Vectors.hex
import io.github.shahfaisalgfg.gfglock.format.Vectors.list
import io.github.shahfaisalgfg.gfglock.format.sha256
import io.github.shahfaisalgfg.gfglock.format.toHex
import java.io.File
import java.nio.file.Path
import kotlin.test.Test
import kotlin.test.assertContentEquals
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import org.junit.jupiter.api.io.TempDir

class BlobTest {
    private val vectors = Vectors.json("vault/blobs.json")
    private val master = hex(vectors["master"])
    private val private = hex(vectors["private"])

    @TempDir
    lateinit var temp: Path

    private fun copy(path: String, name: String = path.substringAfterLast('/')): File =
        temp.resolve(name).toFile().also { it.writeBytes(Vectors.bytes(path)) }

    private fun message(block: () -> Unit): String = try {
        block()
        ""
    } catch (error: GfgLockException) {
        error.message ?: ""
    }

    @Test
    fun `padding, sizes, and metadata match the desktop`() {
        for (case in list(vectors, "padme")) assertEquals(Vectors.long(case["padded"]), Blob.paddedLength(Vectors.long(case["length"])))
        for (case in list(vectors, "stored_size")) {
            assertEquals(Vectors.long(case["chunks"]), Blob.chunkCount(Vectors.long(case["size"])))
            assertEquals(Vectors.long(case["stored"]), Blob.storedSize(Vectors.long(case["size"])))
        }
        for (case in list(vectors, "meta")) {
            val meta = BlobMeta(case["path"] as String, Vectors.long(case["mtime_ns"]), Vectors.long(case["ctime_ns"]))
            val packed = meta.pack()
            assertContentEquals(hex(case["packed"]), packed)
            assertEquals(meta.path.length <= 4000, BlobMeta.unpack(packed) == meta)
        }
        val error = assertFailsWith<BlobException> { BlobMeta("x".repeat(5000), 0, 0).pack() }
        assertEquals(vectors["meta_too_long_error"], error.message)
    }

    @Test
    fun `desktop blobs open and read`() {
        for (case in list(vectors, "blobs")) {
            val file = copy(case["file"] as String)
            val sealed = case["sealed"] == true
            val (id, kind, meta) = Blob.readMeta(file, master, if (sealed) private else null)
            assertEquals(case["file_id"], id.toHex())
            assertEquals(if (sealed) Blob.KIND_SEALED else Blob.KIND_MASTER, kind)
            assertEquals(BlobMeta(case["path"] as String, Vectors.long(case["mtime_ns"]), Vectors.long(case["ctime_ns"])), meta)
            Blob.open(file, master, privateKey = if (sealed) private else null).use { blob ->
                val content = blob.read(0, blob.size.toInt())
                val data = case["data"] as? Map<*, *>
                if (data != null) {
                    assertContentEquals(Vectors.pattern(data["seed"] as String, Vectors.int(data["length"])), content)
                } else {
                    assertEquals(case["sha256"], sha256(content).toHex())
                    assertEquals(Vectors.long(case["size"]), blob.size)
                }
                assertEquals(Vectors.long(case["version"]), blob.version)
                assertEquals(Vectors.long(case["length"]), file.length())
                assertEquals(Blob.paddedLength(Blob.storedSize(blob.size)), file.length())
            }
        }
    }

    @Test
    fun `a sealed blob rewraps to the master key, as the desktop's does`() {
        val desktop = copy("vault/blobs/rewrapped")
        Blob.open(desktop, master).use { assertEquals(70000L, it.size) }
        val mine = copy("vault/blobs/sealed", "mine")
        assertEquals(message { Blob.open(mine, master) }, vectors["sealed_without_private_error"])
        Blob.rewrap(mine, master, private)
        Blob.open(mine, master).use { assertContentEquals(Vectors.pattern("blob sealed", 70000), it.read(0, 70000)) }
        assertEquals(Blob.KIND_MASTER, Blob.readMeta(mine, master).second)
    }

    @Test
    fun `changed blobs fail with the desktop's messages`() {
        for (case in list(vectors, "tampered")) {
            val file = temp.resolve(case["label"] as String).toFile()
            file.writeBytes(Vectors.applyChange(Vectors.bytes(case["base"] as String), case["change"] as Map<*, *>))
            val open = message { Blob.open(file, master).use { it.read(0, it.size.toInt()) } }
            assertEquals(case["open_error"], open, case["label"] as String)
            assertEquals(case["meta_error"], message { Blob.readMeta(file, master) }, case["label"] as String)
        }
        assertEquals(vectors["wrong_master_error"], message { Blob.open(copy("vault/blobs/small"), ByteArray(32)) })
    }

    @Test
    fun `blobs written here read back, grow, shrink, and count versions`() {
        val file = temp.resolve("data/ab/new").toFile()
        val data = Vectors.pattern("written", 200_000)
        Blob.create(file, master, BlobMeta("x/y.bin", 1, 2)).use {
            it.write(0, data, 0, 100_000)
            it.write(100_000, data, 100_000, 100_000)
            assertEquals(1L, it.version)
        }
        assertEquals(Blob.paddedLength(Blob.storedSize(200_000)), file.length())
        Blob.open(file, master, writable = true).use {
            assertContentEquals(data, it.read(0, 200_000))
            it.write(300_000, byteArrayOf(7)) // a gap fills with zeros
            assertEquals(2L, it.version)
            it.truncate(150_000)
        }
        Blob.open(file, master).use {
            assertEquals(150_000L, it.size)
            assertEquals(2L, it.version)
            assertContentEquals(data.copyOf(150_000), it.read(0, 150_000))
            assertContentEquals(ByteArray(0), it.read(150_000, 10))
        }
        Blob.open(file, master, writable = true).use {
            it.write(160_000, byteArrayOf(1))
            assertContentEquals(ByteArray(10_000), it.read(150_000, 10_000))
            assertEquals(3L, it.version)
        }
    }
}
