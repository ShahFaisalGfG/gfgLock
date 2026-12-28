// FileBatch.kt - encrypting or decrypting a list of files, one at a time, the way the desktop's
// file_ops does each one:
//   * the result is written to a fresh temporary document (".<16 hex>.gfgpart") in the folder the
//     store names for that file (one chosen folder, or the one holding the original),
//   * its size is checked against what the format says it must be,
//   * only then is it renamed to its final name (a free one: "name (2).ext" when taken),
//   * and the original is deleted only when the user asked for that and the result is in place. An
//     original that changed meanwhile, or can't be deleted, is kept and the result removed again,
//     so a file never ends up in both forms.
// A temporary document is deleted on every failure, so a failed or stopped file leaves nothing.

package io.github.shahfaisalgfg.gfglock.files

import io.github.shahfaisalgfg.gfglock.format.Algorithm
import io.github.shahfaisalgfg.gfglock.format.Argon2id
import io.github.shahfaisalgfg.gfglock.format.CancelSignal
import io.github.shahfaisalgfg.gfglock.format.FileNames
import io.github.shahfaisalgfg.gfglock.format.GfgFiles
import io.github.shahfaisalgfg.gfglock.format.GfgLockException
import io.github.shahfaisalgfg.gfglock.format.KdfParams
import io.github.shahfaisalgfg.gfglock.format.KeyRing
import io.github.shahfaisalgfg.gfglock.format.StoppedException
import io.github.shahfaisalgfg.gfglock.format.V1Algorithm
import io.github.shahfaisalgfg.gfglock.format.V2
import java.io.FilterOutputStream
import java.io.IOException
import java.io.OutputStream
import java.security.SecureRandom

/** What a batch does to its files. */
enum class Mode { ENCRYPT, DECRYPT }

/** How a batch encrypts, and whether it deletes the originals. */
data class BatchOptions(
    val algorithm: Algorithm = Algorithm.GCM,
    val kdf: KdfParams = KdfParams.DEFAULT,
    val deleteOriginals: Boolean = false,
)

/** What happened to one file. */
enum class Outcome { DONE, SKIPPED, FAILED }

/**
 * One file's result: [output] is the name written and [outputId] its document id, [reason] why it
 * wasn't (or a note on a done file), and [sourceDeleted] whether the original is gone.
 */
data class FileResult(
    val name: String,
    val outcome: Outcome,
    val output: String? = null,
    val reason: Reason? = null,
    val detail: String = "",
    val outputId: String? = null,
    val sourceDeleted: Boolean = false,
)

/** Where a batch is: file [index] (from 0) of [total], [done] of its [size] bytes read (-1 when unknown). */
data class BatchProgress(val index: Int, val total: Int, val name: String, val done: Long, val size: Long)

/** Runs one batch; [argon2] derives the run's key once for all its files. */
class FileBatch(private val store: DocumentStore, private val argon2: Argon2id) {
    private val random = SecureRandom()

    /** Encrypt or decrypt every source in order; a stop request skips what is left. */
    fun run(
        mode: Mode,
        sources: List<SourceFile>,
        password: String,
        options: BatchOptions,
        cancel: CancelSignal,
        progress: (BatchProgress) -> Unit = {},
        nowMs: () -> Long = System::currentTimeMillis,
    ): List<FileResult> {
        val ring = KeyRing(password, argon2, options.kdf)
        val cleaned = HashSet<OutputFolder>()
        try {
            return sources.mapIndexed { index, source ->
                if (cancel.isCancelled()) return@mapIndexed FileResult(source.name, Outcome.SKIPPED, reason = Reason.STOPPED)
                val output = try {
                    store.outputFor(source)
                } catch (error: IOException) {
                    return@mapIndexed FileResult(source.name, Outcome.FAILED, reason = Reason.STORAGE, detail = error.message ?: "")
                }
                // A run the system stopped (the app closed mid-file) leaves its temporary file; each
                // folder is cleared of them before its first result.
                if (cleaned.add(output)) runCatching { output.removeLeftovers { LEFTOVER.matches(it) } }
                val report = { done: Long -> progress(BatchProgress(index, sources.size, source.name, done, source.size)) }
                report(0)
                when (mode) {
                    Mode.ENCRYPT -> encrypt(source, output, ring, options, cancel, report, nowMs)
                    Mode.DECRYPT -> decrypt(source, output, ring, options, cancel, report)
                }
            }
        } finally {
            ring.clear()
        }
    }

    private fun encrypt(
        source: SourceFile,
        output: OutputFolder,
        ring: KeyRing,
        options: BatchOptions,
        cancel: CancelSignal,
        report: (Long) -> Unit,
        nowMs: () -> Long,
    ): FileResult {
        if (FileNames.isEncryptedName(source.name)) return FileResult(source.name, Outcome.SKIPPED, reason = Reason.ALREADY_ENCRYPTED)
        if (FileNames.safeOriginalName(source.name.toByteArray(Charsets.UTF_8)) != source.name) {
            return FileResult(source.name, Outcome.FAILED, reason = Reason.NAME_NOT_RESTORABLE)
        }
        val target = FileNames.encryptedName(source.name, options.algorithm)
        if (target.length > FileNames.MAX_NAME_LENGTH) return FileResult(source.name, Outcome.FAILED, reason = Reason.NAME_TOO_LONG)
        val mtimeNs = (source.lastModifiedMs.takeIf { it > 0 } ?: nowMs()) * 1_000_000
        return writeThenRename(source, output) { stream ->
            val read = store.openInput(source).use { input ->
                GfgFiles.encrypt(input, stream, source.name, mtimeNs, ring, options.algorithm, source.size, cancel, report)
            }
            Written(target, V2.encryptedSize(read, source.name), deleteSource = options.deleteOriginals)
        }
    }

    private fun decrypt(
        source: SourceFile,
        output: OutputFolder,
        ring: KeyRing,
        options: BatchOptions,
        cancel: CancelSignal,
        report: (Long) -> Unit,
    ): FileResult =
        writeThenRename(source, output) { stream ->
            val counter = CountingStream(stream)
            val found = store.openInput(source).use { GfgFiles.decrypt(it, counter, source.name, ring, cancel, report) }
            // CFB has no other sign of a wrong password than a name that makes no sense.
            val name = if (found.legacy != V1Algorithm.CFB) FileNames.restoredName(found.rawName)
            else FileNames.safeOriginalName(found.rawName) ?: throw Refused(Reason.WRONG_PASSWORD)
            // CFB can't confirm the password, so its file is kept unless the restored name is its own.
            val keep = found.legacy == V1Algorithm.CFB && !FileNames.isOwnName(source.name, name)
            Written(name, counter.count, deleteSource = options.deleteOriginals && !keep,
                note = if (keep && options.deleteOriginals) Reason.CFB_KEPT else null)
        }

    /** What [writeThenRename]'s writer produced: the final name and the size the result must have. */
    private class Written(val name: String, val expectedSize: Long, val deleteSource: Boolean, val note: Reason? = null)

    /** A failure with a known reason, raised inside a writer. */
    private class Refused(val reason: Reason) : Exception(reason.name)

    private fun writeThenRename(source: SourceFile, output: OutputFolder, write: (OutputStream) -> Written): FileResult {
        var temp: OutputDocument? = null
        try {
            temp = output.createOutput(tempName())
            val written = output.openOutput(temp).use { write(it) }
            val size = output.size(temp)
            if (size >= 0 && size != written.expectedSize) throw IOException("the output is incomplete ($size of ${written.expectedSize} bytes)")
            val taken = output.namesInOutput()
            val final = output.rename(temp, FileNames.uniqueName(written.name) { it in taken })
            temp = null
            val deleting = written.deleteSource && source.canDelete
            if (deleting) removeSource(source, output, final)?.let { return it }
            return FileResult(source.name, Outcome.DONE, output = final.name, reason = written.note, outputId = final.id, sourceDeleted = deleting)
        } catch (error: Refused) {
            return FileResult(source.name, Outcome.FAILED, reason = error.reason)
        } catch (error: StoppedException) {
            return FileResult(source.name, Outcome.SKIPPED, reason = Reason.STOPPED)
        } catch (error: GfgLockException) {
            val reason = Reason.of(error.message) ?: Reason.UNKNOWN
            val outcome = if (reason == Reason.NOT_ENCRYPTED) Outcome.SKIPPED else Outcome.FAILED
            return FileResult(source.name, outcome, reason = reason, detail = error.message ?: "")
        } catch (error: OutOfMemoryError) { // Argon2id's memory, which a phone may not have
            return FileResult(source.name, Outcome.FAILED, reason = Reason.NO_MEMORY, detail = error.message ?: "")
        } catch (error: IOException) {
            return FileResult(source.name, Outcome.FAILED, reason = Reason.of(error.message) ?: Reason.STORAGE, detail = error.message ?: "")
        } catch (error: SecurityException) { // the permission to a shared file ran out
            return FileResult(source.name, Outcome.FAILED, reason = Reason.STORAGE, detail = error.message ?: "")
        } catch (error: IllegalArgumentException) {
            return FileResult(source.name, Outcome.FAILED, reason = Reason.UNKNOWN, detail = error.message ?: "")
        } finally {
            temp?.let { runCatching { output.delete(it) } }
        }
    }

    /** Delete the original now that [result] is in place; if that fails, remove [result] and say why. */
    private fun removeSource(source: SourceFile, output: OutputFolder, result: OutputDocument): FileResult? {
        val (reason, detail) = try {
            store.deleteSource(source)
            return null
        } catch (error: SourceChangedException) {
            Reason.CHANGED to (error.message ?: "")
        } catch (error: IOException) {
            Reason.NOT_REMOVED to (error.message ?: "")
        } catch (error: SecurityException) {
            Reason.NOT_REMOVED to (error.message ?: "")
        }
        runCatching { output.delete(result) }
        return FileResult(source.name, Outcome.FAILED, reason = reason, detail = detail)
    }

    private fun tempName(): String {
        val bytes = ByteArray(8).also(random::nextBytes)
        return "." + bytes.joinToString("") { "%02x".format(it.toInt() and 0xff) } + FileNames.TEMP_SUFFIX
    }

    private companion object {
        // The desktop's temporary names (file_ops._TEMP_NAME), which only an unfinished run leaves.
        val LEFTOVER = Regex("""\.[0-9a-f]{16}\.gfgpart""", RegexOption.IGNORE_CASE)
    }

    private class CountingStream(out: OutputStream) : FilterOutputStream(out) {
        var count = 0L

        override fun write(b: Int) {
            out.write(b)
            count++
        }

        override fun write(b: ByteArray, off: Int, len: Int) {
            out.write(b, off, len)
            count += len
        }
    }
}
