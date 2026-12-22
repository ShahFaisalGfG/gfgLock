package io.github.shahfaisalgfg.gfglock.format

import io.github.shahfaisalgfg.gfglock.format.Vectors.hex
import io.github.shahfaisalgfg.gfglock.format.Vectors.list
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import kotlin.test.Test
import kotlin.test.assertContentEquals
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith

class V1Test {
    private val vectors = Vectors.json("v1.json")

    private fun algorithm(case: Map<*, *>): V1Algorithm = V1Algorithm.valueOf((case["algorithm"] as String).uppercase())

    private fun open(raw: ByteArray, case: Map<*, *>): Pair<ByteArray, ByteArray> {
        val out = ByteArrayOutputStream()
        val name = V1.decrypt(ByteArrayInputStream(raw), out, algorithm(case), case["password"] as String)
        return name to out.toByteArray()
    }

    @Test
    fun `v1 files of every method decrypt`() {
        for (case in list(vectors, "files")) {
            val data = case["data"] as Map<*, *>
            val (name, plain) = open(Vectors.bytes(case["file"] as String), case)
            assertContentEquals(hex(case["name"]), name, case["file"] as String)
            assertContentEquals(Vectors.pattern(data["seed"] as String, Vectors.int(data["length"])), plain)
        }
    }

    @Test
    fun `files made by gfgLock 3_1 decrypt through GfgFiles`() {
        for (case in list(vectors, "desktop_3_1")) {
            val file = case["file"] as String
            val out = ByteArrayOutputStream()
            val ring = KeyRing(case["password"] as String, BouncyCastleArgon2)
            val found = GfgFiles.decrypt(ByteArrayInputStream(Vectors.bytes(file)), out, file.substringAfterLast('/'), ring)
            assertEquals(algorithm(case), found.legacy, file)
            assertContentEquals(hex(case["name"]), found.rawName, file)
            assertEquals(Vectors.long(case["size"]), out.size().toLong(), file)
            assertEquals(case["sha256"], sha256(out.toByteArray()).toHex(), file)
        }
    }

    @Test
    fun `damaged v1 files fail with the desktop's message`() {
        for (case in list(vectors, "tampered")) {
            val error = assertFailsWith<GfgLockException>(case["file"] as String) { open(Vectors.bytes(case["file"] as String), case) }
            assertEquals(case["error"], error.message, case["file"] as String)
        }
    }

    @Test
    fun `the method comes from the extension`() {
        assertEquals(V1Algorithm.GCM, V1.algorithmFor("a.GFGLOCK"))
        assertEquals(V1Algorithm.CHACHA, V1.algorithmFor("a.gfgcha"))
        assertEquals(V1Algorithm.CFB, V1.algorithmFor("a.txt.gfglck"))
        assertEquals(null, V1.algorithmFor("a.txt"))
    }
}
