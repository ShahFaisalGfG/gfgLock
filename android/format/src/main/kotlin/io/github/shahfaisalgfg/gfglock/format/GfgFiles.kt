// GfgFiles.kt - one file encrypted or decrypted from start to end, the way the desktop's file_ops
// does it: v2 for new files; v2 or v1 when decrypting, told apart by the v2 magic (a v1 file
// starts with a random salt) and, for v1, by the extension.

package io.github.shahfaisalgfg.gfglock.format

import java.io.ByteArrayInputStream
import java.io.InputStream
import java.io.OutputStream
import java.io.SequenceInputStream

/** What decrypting a file found inside it. */
public class Decrypted(
    /** The stored name's raw bytes (untrusted; see [FileNames.safeOriginalName]). */
    public val rawName: ByteArray,
    /** The stored modification time (v2 only). */
    public val mtimeNs: Long?,
    /** The v1 method, or null for a v2 file. */
    public val legacy: V1Algorithm?,
)

/** Encrypting and decrypting whole files. */
public object GfgFiles {
    /** Thrown for a file gfgLock didn't make (no v2 magic and no v1 extension). */
    public const val NOT_ENCRYPTED: String = "the file isn't encrypted"

    /**
     * Encrypt [input] (the file [name], modified at [mtimeNs]) as a new v2 file in [output] with
     * this run's keys. Returns the number of data bytes read.
     */
    public fun encrypt(
        input: InputStream,
        output: OutputStream,
        name: String,
        mtimeNs: Long,
        ring: KeyRing,
        algorithm: Algorithm = Algorithm.GCM,
        expectedSize: Long = -1,
        cancel: CancelSignal? = null,
        progress: ((Long) -> Unit)? = null,
    ): Long {
        val metadata = V2.packMetadata(name, mtimeNs)
        val (header, key) = ring.newHeader(algorithm)
        return V2.seal(input, output, header, key, metadata, expectedSize, cancel, progress)
    }

    /**
     * Decrypt [input] into [output]. [fileName] is the encrypted file's own name, which tells a v1
     * file's method. Throws [FormatException], [CipherException], or [GfgLockException] with
     * [NOT_ENCRYPTED].
     */
    public fun decrypt(
        input: InputStream,
        output: OutputStream,
        fileName: String,
        ring: KeyRing,
        cancel: CancelSignal? = null,
        progress: ((Long) -> Unit)? = null,
    ): Decrypted {
        val prefix = ByteArray(V2.HEADER_SIZE)
        val read = readUpTo(input, prefix, 0, prefix.size)
        val head = prefix.copyOf(read)
        if (V2.hasMagic(head)) {
            val header = V2.parseHeader(head)
            val metadata = V2.open(input, output, header, head, ring.fileKey(header), cancel, progress)
            val (rawName, mtimeNs) = V2.unpackMetadata(metadata)
            return Decrypted(rawName, mtimeNs, null)
        }
        val algorithm = V1.algorithmFor(fileName) ?: throw GfgLockException(NOT_ENCRYPTED)
        val whole = SequenceInputStream(ByteArrayInputStream(head), input)
        return Decrypted(V1.decrypt(whole, output, algorithm, ring.password, cancel, progress), null, algorithm)
    }
}
