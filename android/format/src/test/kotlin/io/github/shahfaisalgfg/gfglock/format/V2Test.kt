package io.github.shahfaisalgfg.gfglock.format

import io.github.shahfaisalgfg.gfglock.format.Vectors.hex
import io.github.shahfaisalgfg.gfglock.format.Vectors.list
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import kotlin.test.Test
import kotlin.test.assertContentEquals
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertNull
import kotlin.test.assertTrue

class V2Test {
    private val vectors = Vectors.json("v2.json")

    private fun decrypt(raw: ByteArray, fileName: String, ring: KeyRing): Pair<Decrypted, ByteArray> {
        val out = ByteArrayOutputStream()
        val found = GfgFiles.decrypt(ByteArrayInputStream(raw), out, fileName, ring)
        return found to out.toByteArray()
    }

    @Test
    fun `desktop files decrypt, the default-cost file included`() {
        for (case in list(vectors, "files")) {
            val file = case["file"] as String
            val data = case["data"] as Map<*, *>
            val ring = KeyRing(case["password"] as String, BouncyCastleArgon2)
            val (found, plain) = decrypt(Vectors.bytes(file), file, ring)
            assertContentEquals(Vectors.pattern(data["seed"] as String, Vectors.int(data["length"])), plain, file)
            assertContentEquals((case["name"] as String).toByteArray(), found.rawName, file)
            assertEquals(Vectors.long(case["mtime_ns"]), found.mtimeNs, file)
            assertNull(found.legacy)
        }
    }

    @Test
    fun `sealing with the same header and key gives the desktop's bytes`() {
        for (case in list(vectors, "files")) {
            val raw = Vectors.bytes(case["file"] as String)
            val header = V2.parseHeader(raw)
            assertContentEquals(hex(case["header"]), header.pack())
            assertEquals(Vectors.int(case["chunk_log2"]), header.chunkLog2)
            assertEquals(Vectors.kdf(case["kdf"]), header.kdf)
            val metadata = V2.packMetadata(case["name"] as String, Vectors.long(case["mtime_ns"]))
            assertContentEquals(hex(case["metadata"]), metadata)
            val data = case["data"] as Map<*, *>
            val out = ByteArrayOutputStream()
            val plain = Vectors.pattern(data["seed"] as String, Vectors.int(data["length"]))
            V2.seal(ByteArrayInputStream(plain), out, header, hex(case["file_key"]), metadata, expectedSize = plain.size.toLong())
            assertContentEquals(raw, out.toByteArray(), case["file"] as String)
            assertEquals(raw.size.toLong(), V2.encryptedSize(plain.size.toLong(), case["name"] as String, header.chunkLog2))
        }
    }

    @Test
    fun `one run costs one argon2id`() {
        val argon2 = CountingArgon2()
        val ring = KeyRing("T3st!P@ss#2025_gfg", argon2)
        for (file in listOf("v2/photo.jpg.gfgcha", "v2/unicode.gfglock")) decrypt(Vectors.bytes(file), file, ring)
        assertEquals(1, argon2.count)
    }

    @Test
    fun `file keys come from the master key as on the desktop`() {
        for (case in list(vectors, "files")) {
            val header = V2.parseHeader(hex(case["header"]))
            val ring = KeyRing(case["password"] as String, BouncyCastleArgon2)
            assertContentEquals(hex(case["file_key"]), ring.fileKey(header))
        }
    }

    @Test
    fun `changed files fail with the desktop's message`() {
        for (case in list(vectors, "tampered")) {
            val raw = Vectors.applyChange(Vectors.bytes(case["base"] as String), case["change"] as Map<*, *>)
            val ring = KeyRing(case["password"] as String, BouncyCastleArgon2)
            val error = assertFailsWith<GfgLockException>(case["label"] as String) { decrypt(raw, "x.gfglock", ring) }
            assertEquals(case["error"], error.message, case["label"] as String)
        }
    }

    @Test
    fun `metadata packs as on the desktop`() {
        for (case in list(vectors, "metadata")) {
            val packed = V2.packMetadata(case["name"] as String, Vectors.long(case["mtime_ns"]))
            assertContentEquals(hex(case["packed"]), packed)
            val (name, mtime) = V2.unpackMetadata(packed)
            assertEquals(case["name"], name.toString(Charsets.UTF_8))
            assertEquals(Vectors.long(case["mtime_ns"]), mtime)
        }
        for (case in list(vectors, "metadata_errors")) {
            val error = assertFailsWith<FormatException> { V2.packMetadata(case["name"] as String, 0) }
            assertEquals(case["error"], error.message)
        }
        for (case in list(vectors, "sizes")) {
            assertEquals(Vectors.long(case["encrypted_size"]),
                V2.encryptedSize(Vectors.long(case["data_size"]), case["name"] as String, Vectors.int(case["chunk_log2"])))
        }
    }

    @Test
    fun `round trip through GfgFiles, both methods, on chunk edges`() {
        val ring = KeyRing("päss", BouncyCastleArgon2, KdfParams(64, 1, 1))
        for (algorithm in Algorithm.entries) {
            for (size in listOf(0, 1, (1 shl 20) - 20, (1 shl 20) - 19, (1 shl 20) - 18, 3 * (1 shl 20) + 5)) {
                val plain = Vectors.pattern("rt $size", size)
                val sealed = ByteArrayOutputStream()
                GfgFiles.encrypt(ByteArrayInputStream(plain), sealed, "n.bin", 42, ring, algorithm, plain.size.toLong())
                assertEquals(V2.encryptedSize(size.toLong(), "n.bin"), sealed.size().toLong())
                val (found, opened) = decrypt(sealed.toByteArray(), "n.bin" + algorithm.extension, ring)
                assertContentEquals(plain, opened)
                assertEquals(42L, found.mtimeNs)
            }
        }
    }

    @Test
    fun `a source that changes size fails`() {
        val ring = KeyRing("p", BouncyCastleArgon2, KdfParams(64, 1, 1))
        val error = assertFailsWith<CipherException> {
            GfgFiles.encrypt(ByteArrayInputStream(ByteArray(10)), ByteArrayOutputStream(), "n", 0, ring, expectedSize = 11)
        }
        assertEquals(SIZE_CHANGED, error.message)
    }

    @Test
    fun `Bouncy Castle's ChaCha20-Poly1305 matches the platform's`() {
        assertTrue(ChaChaPoly.PLATFORM_CHACHA, "the test JDK has ChaCha20-Poly1305")
        val key = Vectors.pattern("chacha key", 32)
        val nonce = Vectors.pattern("chacha nonce", 12)
        val plain = Vectors.pattern("chacha", 100_000)
        val platform = ChaChaPoly(key, usePlatform = true).seal(nonce, plain, byteArrayOf(1, 2))
        val bc = ChaChaPoly(key, usePlatform = false)
        assertContentEquals(platform, bc.seal(nonce, plain, byteArrayOf(1, 2)))
        assertContentEquals(plain, bc.open(nonce, platform, byteArrayOf(1, 2)))
        platform[5] = (platform[5].toInt() xor 1).toByte()
        assertFailsWith<AuthenticationException> { bc.open(nonce, platform, byteArrayOf(1, 2)) }
    }

    @Test
    fun `a file gfgLock didn't make is not encrypted`() {
        val ring = KeyRing("p", BouncyCastleArgon2, KdfParams(64, 1, 1))
        val error = assertFailsWith<GfgLockException> { decrypt("hello".toByteArray(), "hello.txt", ring) }
        assertEquals(GfgFiles.NOT_ENCRYPTED, error.message)
    }
}
