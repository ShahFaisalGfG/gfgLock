package io.github.shahfaisalgfg.gfglock.format.vault

import io.github.shahfaisalgfg.gfglock.format.Vectors
import io.github.shahfaisalgfg.gfglock.format.Vectors.hex
import io.github.shahfaisalgfg.gfglock.format.Vectors.list
import kotlin.test.Test
import kotlin.test.assertContentEquals
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith

class VaultKeysTest {
    private val vectors = Vectors.json("vault/keys.json")

    @Test
    fun `recovery keys format as on the desktop`() {
        for (case in list(vectors, "recovery_format")) {
            assertEquals(case["text"], VaultKeys.formatRecoveryKey(hex(case["key"])))
            assertContentEquals(hex(case["key"]), VaultKeys.parseRecoveryKey(case["text"] as String))
        }
    }

    @Test
    fun `recovery keys parse, and mistakes are named, as on the desktop`() {
        for (case in list(vectors, "recovery_parse")) {
            val text = case["text"] as String
            if (case["key"] != null) {
                assertContentEquals(hex(case["key"]), VaultKeys.parseRecoveryKey(text), text)
            } else {
                val error = assertFailsWith<VaultKeyException>(text) { VaultKeys.parseRecoveryKey(text) }
                assertEquals(case["error"], error.message, text)
            }
        }
    }

    @Test
    fun `sub-keys, sealed keys, and X25519 match the desktop`() {
        for (case in list(vectors, "subkeys")) {
            assertContentEquals(hex(case["key"]), VaultKeys.subkey(hex(case["master"]), hex(case["label"]), case["salt"]?.let { hex(it) }))
        }
        for (case in list(vectors, "sealed")) {
            assertContentEquals(hex(case["plaintext"]), VaultKeys.openSealed(hex(case["key"]), hex(case["sealed"]), hex(case["aad"]), "x"))
            val error = assertFailsWith<VaultKeyException> { VaultKeys.openSealed(hex(case["key"]), hex(case["sealed"]), hex(case["aad"]) + 1, "bad") }
            assertEquals("bad", error.message)
        }
        for (case in list(vectors, "x25519")) {
            assertContentEquals(hex(case["public"]), VaultKeys.publicKeyOf(hex(case["private"])))
            assertContentEquals(hex(case["shared_key"]), VaultKeys.unsealKey(hex(case["private"]), hex(case["ephemeral_public"]), hex(case["label"])))
            assertEquals(case["fingerprint"], VaultKeys.fingerprint(hex(case["public"])))
            val (ephemeral, shared) = VaultKeys.sealTo(hex(case["public"]), hex(case["label"]))
            assertContentEquals(shared, VaultKeys.unsealKey(hex(case["private"]), ephemeral, hex(case["label"])))
        }
    }

    @Test
    fun `a low-order public key is refused`() {
        assertFailsWith<VaultKeyException> { VaultKeys.sealTo(ByteArray(32), "x".toByteArray()) }
    }
}
