// FileSystemDocumentStore.kt - the file browser's store: sources are plain paths (file:// ids) and
// results go next to each original, or into one folder. The rules are SafDocumentStore's and the
// desktop's file_ops: a fresh temporary file created exclusively, flushed to disk, renamed to a
// name nobody has (never replacing a file), and a source deleted only while it is still the file
// that was read (same size and modification time, not a link).

package io.github.shahfaisalgfg.gfglock.files

import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.io.InputStream
import java.io.OutputStream
import java.net.URI
import java.nio.file.Files
import java.nio.file.LinkOption

/** [outputDir] takes every result; null puts each one next to its original. */
class FileSystemDocumentStore(private val outputDir: File? = null) : DocumentStore {
    private val folders = HashMap<File, FileFolder>()

    override fun openInput(source: SourceFile): InputStream = fileOf(source).inputStream()

    override fun outputFor(source: SourceFile): OutputFolder {
        val dir = outputDir ?: fileOf(source).absoluteFile.parentFile ?: throw IOException("${source.name} has no folder")
        return synchronized(folders) { folders.getOrPut(dir) { FileFolder(dir) } }
    }

    override fun deleteSource(source: SourceFile) = deleteIfUnchanged(fileOf(source), source)

    /** A folder on the file system. */
    data class FileFolder(val dir: File) : OutputFolder {
        override fun namesInOutput(): Set<String> = dir.list()?.toHashSet() ?: throw IOException("the folder ${dir.name} can't be read")

        override fun createOutput(name: String): OutputDocument {
            val file = File(dir, name)
            if (!file.createNewFile()) throw IOException("$name can't be created in ${dir.name}")
            return OutputDocument(file.path, name)
        }

        // Flushed to the disk before it is closed, so a renamed result is never a half-written one.
        override fun openOutput(document: OutputDocument): OutputStream = object : FileOutputStream(File(document.id)) {
            override fun close() {
                try {
                    flush()
                    fd.sync()
                } finally {
                    super.close()
                }
            }
        }

        override fun size(document: OutputDocument): Long = File(document.id).length()

        // Files.move without REPLACE_EXISTING fails when the name is taken instead of replacing it.
        override fun rename(document: OutputDocument, name: String): OutputDocument {
            val target = File(dir, name)
            Files.move(File(document.id).toPath(), target.toPath())
            return OutputDocument(target.path, name)
        }

        override fun removeLeftovers(isLeftover: (String) -> Boolean): Int =
            dir.listFiles().orEmpty().count { it.isFile && isLeftover(it.name) && it.delete() }

        override fun delete(document: OutputDocument) {
            val file = File(document.id)
            if (file.exists() && !file.delete()) throw IOException("${document.name} can't be deleted")
        }
    }

    companion object {
        /** A file as a batch source, with what deleting it later is checked against. */
        fun sourceOf(file: File): SourceFile =
            SourceFile(file.toURI().toString(), file.name, file.length(), canDelete = true, lastModifiedMs = file.lastModified())

        /** The file a file:// source names, or null for another kind of id. */
        fun fileOrNull(id: String): File? = if (id.startsWith("file:")) runCatching { File(URI(id)) }.getOrNull() else null

        private fun fileOf(source: SourceFile): File = fileOrNull(source.id) ?: throw IOException("${source.name} isn't a file path")

        /** Delete [file] only while it is still what [source] describes; else [SourceChangedException]. */
        fun deleteIfUnchanged(file: File, source: SourceFile) {
            val path = file.toPath()
            val unchanged = Files.isRegularFile(path, LinkOption.NOFOLLOW_LINKS) &&
                (source.size < 0 || file.length() == source.size) &&
                (source.lastModifiedMs < 0 || file.lastModified() == source.lastModifiedMs)
            if (!unchanged) throw SourceChangedException(source.name)
            if (!file.delete()) throw IOException("the original can't be deleted")
        }
    }
}
