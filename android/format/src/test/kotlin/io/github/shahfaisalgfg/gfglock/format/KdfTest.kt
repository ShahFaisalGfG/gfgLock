package io.github.shahfaisalgfg.gfglock.format

import io.github.shahfaisalgfg.gfglock.format.Vectors.hex
import io.github.shahfaisalgfg.gfglock.format.Vectors.list
import kotlin.test.Test
import kotlin.test.assertContentEquals
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith

class KdfTest {
    private val vectors = Vectors.json("kdf.json")

    @Test
    fun `passwords are NFC-normalized UTF-8`() {
        for (case in list(vectors, "password_bytes")) {
            assertContentEquals(hex(case["nfc_utf8"]), passwordBytes(case["password"] as String), case["password"].toString())
        }
    }

    @Test
    fun `a lone surrogate is refused`() {
        assertFailsWith<IllegalArgumentException> { passwordBytes("a\ud800b") }
    }

    @Test
    fun `argon2id matches the desktop, the default cost included`() {
        for (case in list(vectors, "argon2id")) {
            val key = BouncyCastleArgon2.derive(passwordBytes(case["password"] as String), hex(case["salt"]), Vectors.kdf(case["kdf"]))
            assertContentEquals(hex(case["key"]), key, case["kdf"].toString())
        }
    }

    @Test
    fun `hkdf matches the desktop`() {
        for (case in list(vectors, "hkdf")) {
            val salt = case["salt"]?.let { hex(it) }
            assertContentEquals(hex(case["key"]), hkdfSha256(hex(case["ikm"]), salt, hex(case["info"])))
        }
    }

    @Test
    fun `v1 pbkdf2 matches the desktop`() {
        for (case in list(vectors, "pbkdf2")) {
            assertEquals(V1.ITERATIONS, Vectors.int(case["iterations"]))
            assertContentEquals(hex(case["key"]), V1.deriveKey(case["password"] as String, hex(case["salt"])))
        }
    }

    @Test
    fun `cost limits match the desktop`() {
        for (case in list(vectors, "kdf_limits")) {
            val error = try {
                Vectors.kdf(case["kdf"]).check()
                ""
            } catch (e: FormatException) {
                e.message
            }
            assertEquals(case["error"], error, case["kdf"].toString())
        }
    }
}
