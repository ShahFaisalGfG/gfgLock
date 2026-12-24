// DocumentStore.kt - where a batch reads its files and writes its results. Sources are read and
// deleted through the store; each source's result goes into the output folder the store names for
// it, so one batch can write into one chosen folder (the picker's flow) or next to every original
// (the file browser's). The app's stores are SafDocumentStore (content:// documents, and file://
// paths from the browser) and FileSystemDocumentStore; the tests use an in-memory one.

package io.github.shahfaisalgfg.gfglock.files

import java.io.IOException
import java.io.InputStream
import java.io.OutputStream

/**
 * A file to encrypt or decrypt. [size] and [lastModifiedMs] are -1 when the provider doesn't say.
 * [folder] is the address of the folder holding it, when the file browser knows it (a document
 * URI inside a granted tree); results placed next to their originals go there.
 */
data class SourceFile(
    val id: String,
    val name: String,
    val size: Long,
    val canDelete: Boolean,
    val lastModifiedMs: Long = -1,
    val folder: String? = null,
)

/** A document created in an output folder. */
data class OutputDocument(val id: String, val name: String)

/** A source that changed (or went away) after it was read, so it is kept and its result removed. */
class SourceChangedException(name: String) : IOException("$name changed while gfgLock was working on it")

/** One output folder; each operation may throw IOException with the provider's text. */
interface OutputFolder {
    /** The names already in the folder (to pick a free name). */
    fun namesInOutput(): Set<String>

    /** Create an empty document named [name], failing if the name is taken. */
    fun createOutput(name: String): OutputDocument

    /** Write a created document from the start. */
    fun openOutput(document: OutputDocument): OutputStream

    /** The size the provider reports for a created document, or -1. */
    fun size(document: OutputDocument): Long

    /** Give a created document its final name, never replacing a file; returns it as renamed. */
    fun rename(document: OutputDocument, name: String): OutputDocument

    /** Delete the documents whose names [isLeftover] matches; returns how many. */
    fun removeLeftovers(isLeftover: (String) -> Boolean): Int

    /** Delete a created document (a temporary one that didn't finish, or a result being undone). */
    fun delete(document: OutputDocument)
}

/** The operations a batch needs on its sources, and the output folder for each. */
interface DocumentStore {
    /** Read a source file from the start. */
    fun openInput(source: SourceFile): InputStream

    /** The folder [source]'s result goes into. */
    fun outputFor(source: SourceFile): OutputFolder

    /**
     * Delete a source file (after it was encrypted or decrypted, when the user asked for that).
     * Throws [SourceChangedException] when it is no longer the file that was read.
     */
    fun deleteSource(source: SourceFile)
}
