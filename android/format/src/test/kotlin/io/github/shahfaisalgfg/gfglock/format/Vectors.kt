// Vectors.kt - reading the vectors scripts/make_test_vectors.py writes with the desktop's code.

package io.github.shahfaisalgfg.gfglock.format

import java.io.File
import java.nio.ByteBuffer
import java.nio.file.Files

/** The vectors in src/test/resources/vectors. */
object Vectors {
    /** A vector file's bytes. */
    fun bytes(path: String): ByteArray =
        Vectors::class.java.getResourceAsStream("/vectors/$path")?.use { it.readBytes() }
            ?: error("missing vector $path; run python scripts/make_test_vectors.py")

    /** A JSON vector file, parsed as Python parses it. */
    fun json(path: String): Map<*, *> = PyJson.loads(bytes(path).toString(Charsets.UTF_8)) as Map<*, *>

    /** A folder of vector files copied into [target] (a vault the test may change). */
    fun copyFolder(path: String, target: File): File {
        val source = File(Vectors::class.java.getResource("/vectors/$path")!!.toURI())
        source.walkTopDown().filter { it.isFile }.forEach {
            val out = File(target, it.relativeTo(source).path)
            out.parentFile.mkdirs()
            Files.copy(it.toPath(), out.toPath())
        }
        return target
    }

    /** File contents both sides can make: SHA-256(seed | u32 i) for i = 0, 1, ... cut to length. */
    fun pattern(seed: String, length: Int): ByteArray {
        val out = ByteArray(length)
        var done = 0
        var i = 0
        while (done < length) {
            val block = sha256(seed.toByteArray(Charsets.UTF_8), ByteBuffer.allocate(4).putInt(i).array())
            val take = minOf(block.size, length - done)
            block.copyInto(out, done, 0, take)
            done += take
            i++
        }
        return out
    }

    /** A file changed as the vector describes (the generator's apply_change). */
    fun applyChange(raw: ByteArray, change: Map<*, *>): ByteArray = when {
        "flip" in change -> raw.copyOf().also { val at = int(change["flip"]); it[at] = (it[at].toInt() xor 1).toByte() }
        "cut" in change -> raw.copyOf(int(change["cut"]))
        "set" in change -> raw.copyOf().also { hexToBytes(change["bytes"] as String).copyInto(it, int(change["set"])) }
        "swap" in change -> {
            val (a, b, length) = (change["swap"] as List<*>).map { int(it) }
            raw.copyOf().also {
                raw.copyInto(it, a, b, b + length)
                raw.copyInto(it, b, a, a + length)
            }
        }
        "append" in change -> raw + hexToBytes(change["append"] as String)
        else -> raw
    }

    fun int(value: Any?): Int = (value as Number).toInt()

    fun long(value: Any?): Long = (value as Number).toLong()

    fun hex(value: Any?): ByteArray = hexToBytes(value as String)

    fun kdf(value: Any?): KdfParams {
        val map = value as Map<*, *>
        return KdfParams(int(map["memory_kib"]), int(map["iterations"]), int(map["lanes"]))
    }

    @Suppress("UNCHECKED_CAST")
    fun list(map: Map<*, *>, key: String): List<Map<*, *>> = map[key] as List<Map<*, *>>
}

/** Bouncy Castle's Argon2id that counts its derivations. */
class CountingArgon2 : Argon2id {
    var count = 0

    override fun derive(secret: ByteArray, salt: ByteArray, params: KdfParams): ByteArray {
        count++
        return BouncyCastleArgon2.derive(secret, salt, params)
    }
}
