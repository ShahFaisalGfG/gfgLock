// V2.kt - the v2 encrypted file (.gfglock / .gfgcha), byte for byte as gfglock/core/format_v2.py
// and py_cipher.py write it.
//
// Header (HEADER_SIZE bytes, written in the clear and used as the AAD of every chunk):
//   magic "GFGLOCK" | version u8 (2) | algorithm u8 | kdf u8 | memory_kib u32 | iterations u32 |
//   lanes u8 | chunk_log2 u8 | flags u8 (0) | kdf_salt(16) | file_salt(16) | nonce_prefix(7)
// Plaintext stream: name_len u16 | name (UTF-8) | mtime_ns i64 | file data
// The stream is sealed in chunks of 2**chunk_log2 plaintext bytes; chunk i is encrypted with the
// nonce  nonce_prefix | i as u32 | 1 for the final chunk else 0  and ends with a 16-byte tag.
// Integers are big-endian. The metadata always fits in the first chunk (chunks are >= 64 KiB).
//
// Keys: the run's master key is Argon2id(NFC(password), kdf_salt), derived once per run and shared
// by every file of that run; each file's key is HKDF-SHA256(master, file_salt, info).
//
// Streams here have no known length (a content:// stream may not say), so the last chunk is found
// by reading one chunk ahead. Opened plaintext reaches the output only after its chunk's tag checks,
// but a later chunk can still fail: callers write to a temporary file and keep it only on success.

package io.github.shahfaisalgfg.gfglock.format

import java.io.InputStream
import java.io.OutputStream
import java.nio.ByteBuffer

/** The two v2 methods and their header codes and file extensions. */
public enum class Algorithm(public val code: Int, public val extension: String) {
    GCM(1, ".gfglock"),
    CHACHA(2, ".gfgcha"),
}

/** One file's v2 header. [pack] gives the exact bytes written and authenticated. */
public class V2Header(
    public val algorithm: Algorithm,
    public val kdf: KdfParams,
    kdfSalt: ByteArray,
    fileSalt: ByteArray,
    noncePrefix: ByteArray,
    public val chunkLog2: Int = V2.DEFAULT_CHUNK_LOG2,
) {
    public val kdfSalt: ByteArray = kdfSalt.copyOf()
    public val fileSalt: ByteArray = fileSalt.copyOf()
    public val noncePrefix: ByteArray = noncePrefix.copyOf()

    init {
        require(kdfSalt.size == V2.SALT_SIZE && fileSalt.size == V2.SALT_SIZE) { "salts are 16 bytes" }
        require(noncePrefix.size == V2.NONCE_PREFIX_SIZE) { "nonce_prefix must be 7 bytes" }
    }

    /** Plaintext bytes per chunk. */
    public val chunkSize: Int get() = 1 shl chunkLog2

    /** The header bytes as stored at the start of the file. */
    public fun pack(): ByteArray = ByteBuffer.allocate(V2.HEADER_SIZE)
        .put(V2.MAGIC).put(V2.VERSION.toByte()).put(algorithm.code.toByte()).put(V2.KDF_ARGON2ID.toByte())
        .putInt(kdf.memoryKib).putInt(kdf.iterations).put(kdf.lanes.toByte())
        .put(chunkLog2.toByte()).put(0).put(kdfSalt).put(fileSalt).put(noncePrefix)
        .array()
}

/** The v2 layout: parsing, metadata, sizes, and sealing and opening the chunk stream. */
public object V2 {
    internal val MAGIC = "GFGLOCK".toByteArray(Charsets.US_ASCII)
    public const val VERSION: Int = 2
    public const val KDF_ARGON2ID: Int = 1
    public const val SALT_SIZE: Int = 16
    public const val NONCE_PREFIX_SIZE: Int = 7
    public const val MAX_NAME_BYTES: Int = 1024
    public const val METADATA_OVERHEAD: Int = 2 + 8
    public const val DEFAULT_CHUNK_LOG2: Int = 20
    public const val MIN_CHUNK_LOG2: Int = 16
    public const val MAX_CHUNK_LOG2: Int = 24
    public const val MAX_CHUNKS: Long = 1L shl 32
    public const val HEADER_SIZE: Int = 7 + 1 + 1 + 1 + 4 + 4 + 1 + 1 + 1 + 16 + 16 + 7
    private val FILE_KEY_INFO = "gfgLock v2 file key".toByteArray(Charsets.US_ASCII)

    /** True when the bytes start with the magic of v2 and every later version. */
    public fun hasMagic(prefix: ByteArray): Boolean =
        prefix.size >= MAGIC.size && MAGIC.indices.all { prefix[it] == MAGIC[it] }

    /** Parse and validate a v2 header; [FormatException] for anything outside the limits. */
    public fun parseHeader(raw: ByteArray): V2Header {
        if (raw.size < MAGIC.size + 1) throw FormatException(TOO_SMALL)
        if (hasMagic(raw) && (raw[MAGIC.size].toInt() and 0xff) > VERSION) {
            throw FormatException("the file was made by a newer gfgLock version")
        }
        if (raw.size < HEADER_SIZE) throw FormatException(TOO_SMALL)
        val buffer = ByteBuffer.wrap(raw, 0, HEADER_SIZE)
        val magic = ByteArray(MAGIC.size).also { buffer.get(it) }
        val version = buffer.get().toInt() and 0xff
        val algorithmId = buffer.get().toInt() and 0xff
        val kdfId = buffer.get().toInt() and 0xff
        val memoryKib = buffer.int.toLong() and 0xffffffffL
        val iterations = buffer.int.toLong() and 0xffffffffL
        val lanes = buffer.get().toInt() and 0xff
        val chunkLog2 = buffer.get().toInt() and 0xff
        val flags = buffer.get().toInt() and 0xff
        val kdfSalt = ByteArray(SALT_SIZE).also { buffer.get(it) }
        val fileSalt = ByteArray(SALT_SIZE).also { buffer.get(it) }
        val noncePrefix = ByteArray(NONCE_PREFIX_SIZE).also { buffer.get(it) }
        if (!magic.contentEquals(MAGIC) || version != VERSION) throw FormatException("not a gfgLock v2 file")
        val algorithm = Algorithm.entries.firstOrNull { it.code == algorithmId }
            ?: throw FormatException("the file uses an encryption method this version doesn't know")
        if (kdfId != KDF_ARGON2ID || flags != 0) throw FormatException("the file was made by a newer gfgLock version")
        if (chunkLog2 !in MIN_CHUNK_LOG2..MAX_CHUNK_LOG2) throw FormatException("unsupported chunk size")
        // Costs past Int range are past the limits too; clamp so check() reports them.
        val kdf = KdfParams(memoryKib.coerceAtMost(Int.MAX_VALUE.toLong()).toInt(),
            iterations.coerceAtMost(Int.MAX_VALUE.toLong()).toInt(), lanes)
        kdf.check()
        return V2Header(algorithm, kdf, kdfSalt, fileSalt, noncePrefix, chunkLog2)
    }

    /** The 12-byte nonce of chunk [index]. */
    public fun chunkNonce(noncePrefix: ByteArray, index: Long, last: Boolean): ByteArray =
        ByteBuffer.allocate(AEAD_NONCE_SIZE).put(noncePrefix).putInt(index.toInt()).put(if (last) 1 else 0).array()

    /** The metadata that starts the plaintext stream: the original name and modification time. */
    public fun packMetadata(name: String, mtimeNs: Long): ByteArray {
        val raw = try {
            strictUtf8(name)
        } catch (error: IllegalArgumentException) {
            throw FormatException("the file name is too long to store")
        }
        if (raw.isEmpty() || raw.size > MAX_NAME_BYTES) throw FormatException("the file name is too long to store")
        return ByteBuffer.allocate(METADATA_OVERHEAD + raw.size).putShort(raw.size.toShort()).put(raw).putLong(mtimeNs).array()
    }

    /** Length of the metadata block at the start of the first chunk's plaintext. */
    public fun metadataSize(firstChunk: ByteArray): Int {
        if (firstChunk.size < 2) throw FormatException(CORRUPTED)
        val nameLength = ((firstChunk[0].toInt() and 0xff) shl 8) or (firstChunk[1].toInt() and 0xff)
        if (nameLength !in 1..MAX_NAME_BYTES || firstChunk.size < METADATA_OVERHEAD + nameLength) {
            throw FormatException(CORRUPTED)
        }
        return METADATA_OVERHEAD + nameLength
    }

    /** Split a metadata block into (raw name bytes, mtime_ns). The name is untrusted. */
    public fun unpackMetadata(metadata: ByteArray): Pair<ByteArray, Long> {
        val size = metadataSize(metadata)
        val nameLength = size - METADATA_OVERHEAD
        val mtime = ByteBuffer.wrap(metadata, 2 + nameLength, 8).long
        return metadata.copyOfRange(2, 2 + nameLength) to mtime
    }

    /** Number of chunks a plaintext stream of this size is sealed in (always at least one). */
    public fun chunkCount(plaintextSize: Long, chunkLog2: Int = DEFAULT_CHUNK_LOG2): Long =
        maxOf(1L, (plaintextSize + (1L shl chunkLog2) - 1) shr chunkLog2)

    /** Exact size of the v2 file for [dataSize] bytes of data stored under [name]. */
    public fun encryptedSize(dataSize: Long, name: String, chunkLog2: Int = DEFAULT_CHUNK_LOG2): Long {
        val plaintext = METADATA_OVERHEAD + name.toByteArray(Charsets.UTF_8).size + dataSize
        val chunks = chunkCount(plaintext, chunkLog2)
        if (chunks > MAX_CHUNKS) throw FormatException("the file is too large")
        return HEADER_SIZE + plaintext + chunks * TAG_SIZE
    }

    /** The key of the file a header belongs to, from the run's Argon2id master key. */
    public fun fileKey(master: ByteArray, header: V2Header): ByteArray =
        hkdfSha256(master, header.fileSalt, FILE_KEY_INFO + byteArrayOf(header.algorithm.code.toByte()))

    internal fun aead(algorithm: Algorithm, key: ByteArray): Aead = when (algorithm) {
        Algorithm.GCM -> AesGcm(key)
        Algorithm.CHACHA -> ChaChaPoly(key)
    }

    /**
     * Write the header, then [metadata] and all of [input] sealed in chunks, to [output]. With
     * [expectedSize] >= 0, a source that gives a different number of bytes fails (it changed while
     * being read). Returns the number of data bytes read.
     */
    public fun seal(
        input: InputStream,
        output: OutputStream,
        header: V2Header,
        key: ByteArray,
        metadata: ByteArray,
        expectedSize: Long = -1,
        cancel: CancelSignal? = null,
        progress: ((Long) -> Unit)? = null,
    ): Long {
        if (metadataSize(metadata) != metadata.size) {
            throw IllegalArgumentException("metadata must be one v2 metadata block (name length, name, mtime)")
        }
        val aead = aead(header.algorithm, key)
        val aad = header.pack()
        val chunk = header.chunkSize
        output.write(aad)
        var current = ByteArray(chunk)
        metadata.copyInto(current)
        var currentLength = metadata.size + readUpTo(input, current, metadata.size, chunk - metadata.size)
        var total = (currentLength - metadata.size).toLong()
        var next = ByteArray(chunk)
        var index = 0L
        while (true) {
            cancel.check()
            val nextLength = if (currentLength < chunk) 0 else readUpTo(input, next, 0, chunk)
            total += nextLength
            if (expectedSize >= 0 && total > expectedSize) throw CipherException(SIZE_CHANGED)
            val last = nextLength == 0
            if (index >= MAX_CHUNKS) throw CipherException("the file is too large")
            output.write(aead.seal(chunkNonce(header.noncePrefix, index, last), current, aad, 0, currentLength))
            progress?.invoke(total)
            if (last) break
            val swap = current
            current = next
            next = swap
            currentLength = nextLength
            index++
        }
        if (expectedSize >= 0 && total != expectedSize) throw CipherException(SIZE_CHANGED)
        return total
    }

    /**
     * Open the chunk stream that follows the header in [input] (already read as [rawHeader]),
     * writing the file data to [output]; returns the metadata block.
     */
    public fun open(
        input: InputStream,
        output: OutputStream,
        header: V2Header,
        rawHeader: ByteArray,
        key: ByteArray,
        cancel: CancelSignal? = null,
        progress: ((Long) -> Unit)? = null,
    ): ByteArray {
        val aead = aead(header.algorithm, key)
        val stride = header.chunkSize + TAG_SIZE
        var current = ByteArray(stride)
        var next = ByteArray(stride)
        var currentLength = readUpTo(input, current, 0, stride)
        if (currentLength == 0) throw CipherException(TRUNCATED)
        var metadata = ByteArray(0)
        var index = 0L
        var done = rawHeader.size.toLong() + currentLength
        while (true) {
            cancel.check()
            val nextLength = if (currentLength < stride) 0 else readUpTo(input, next, 0, stride)
            val last = nextLength == 0
            if (last && currentLength <= TAG_SIZE) throw CipherException(TRUNCATED)
            if (index >= MAX_CHUNKS) throw CipherException(CORRUPTED)
            val plain = try {
                aead.open(chunkNonce(header.noncePrefix, index, last), current, rawHeader, 0, currentLength)
            } catch (error: AuthenticationException) {
                throw CipherException(AUTH_FAILED)
            }
            if (index == 0L) {
                val size = try {
                    metadataSize(plain)
                } catch (error: FormatException) {
                    throw CipherException(CORRUPTED)
                }
                metadata = plain.copyOf(size)
                output.write(plain, size, plain.size - size)
            } else {
                output.write(plain)
            }
            progress?.invoke(done)
            if (last) break
            done += nextLength
            val swap = current
            current = next
            next = swap
            currentLength = nextLength
            index++
        }
        return metadata
    }
}

/** Read until [length] bytes are in [buffer] at [offset] or the stream ends; returns the count. */
internal fun readUpTo(input: InputStream, buffer: ByteArray, offset: Int, length: Int): Int {
    var done = 0
    while (done < length) {
        val n = input.read(buffer, offset + done, length - done)
        if (n < 0) break
        done += n
    }
    return done
}

/**
 * One run's password and the keys derived from it, safe to share between threads.
 *
 * Encrypting derives one master key (with one KDF salt) for the whole run. Decrypting derives and
 * caches a master key per KDF salt and costs, so all files from one run cost a single Argon2id.
 */
public class KeyRing(
    public val password: String,
    private val argon2: Argon2id,
    private val kdf: KdfParams = KdfParams.DEFAULT,
) {
    private val secret = passwordBytes(password)
    private val runSalt = randomBytes(V2.SALT_SIZE)
    private val masters = HashMap<Pair<KdfParams, String>, ByteArray>()

    init {
        kdf.check() // files written with costs outside the reader's limits could never be opened
    }

    /** A header for one new file (this run's KDF salt, fresh file salt and nonce) and its key. */
    public fun newHeader(algorithm: Algorithm, chunkLog2: Int = V2.DEFAULT_CHUNK_LOG2): Pair<V2Header, ByteArray> {
        val header = V2Header(algorithm, kdf, runSalt, randomBytes(V2.SALT_SIZE), randomBytes(V2.NONCE_PREFIX_SIZE), chunkLog2)
        return header to fileKey(header)
    }

    /** The key of the file this header belongs to. */
    public fun fileKey(header: V2Header): ByteArray = V2.fileKey(master(header.kdf, header.kdfSalt), header)

    /** The Argon2id master key for these costs and salt, derived once and then reused. */
    @Synchronized
    private fun master(params: KdfParams, salt: ByteArray): ByteArray {
        val slot = params to salt.toHex()
        return masters.getOrPut(slot) { KdfGate.derive(argon2, secret, salt, params) }
    }

    /** Forget the derived keys (the run is over). */
    @Synchronized
    public fun clear() {
        masters.values.forEach { it.fill(0) }
        masters.clear()
        secret.fill(0)
    }
}
