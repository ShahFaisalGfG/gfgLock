// SafDocumentStore.kt - the DocumentStore of the app: sources are content:// URIs from the system
// picker, the share sheet, or a folder the user added to the file browser, and file:// paths from
// the browser. Results go into the output folder the user chose (a document tree the app keeps
// permission to), into a plain folder, or next to each original.

package io.github.shahfaisalgfg.gfglock.files

import android.content.ContentResolver
import android.database.Cursor
import android.net.Uri
import android.provider.DocumentsContract
import android.provider.OpenableColumns
import androidx.core.net.toUri
import java.io.File
import java.io.IOException
import java.io.InputStream
import java.io.OutputStream

/** [tree] or [dir] takes every result; without either, each one goes next to its original. */
class SafDocumentStore(private val resolver: ContentResolver, tree: Uri?, private val dir: File? = null) : DocumentStore {
    private val chosen: SafFolder? = tree?.let { SafFolder(resolver, it) }
    private val besides = FileSystemDocumentStore()
    private val folders = HashMap<String, SafFolder>()

    override fun openInput(source: SourceFile): InputStream =
        resolver.openInputStream(source.id.toUri()) ?: throw IOException("the file can't be opened")

    override fun outputFor(source: SourceFile): OutputFolder {
        chosen?.let { return it }
        dir?.let { folder ->
            if (!folder.isDirectory && !folder.mkdirs()) throw IOException("the folder ${folder.name} can't be made")
            return FileSystemDocumentStore.FileFolder(folder)
        }
        if (FileSystemDocumentStore.fileOrNull(source.id) != null) return besides.outputFor(source)
        val folder = source.folder ?: throw IOException("${source.name} has no folder to write next to")
        return synchronized(folders) { folders.getOrPut(folder) { SafFolder.of(resolver, folder.toUri()) } }
    }

    override fun deleteSource(source: SourceFile) {
        FileSystemDocumentStore.fileOrNull(source.id)?.let { return FileSystemDocumentStore.deleteIfUnchanged(it, source) }
        val uri = source.id.toUri()
        val now = describe(resolver, uri)
        if ((source.size >= 0 && now.size >= 0 && now.size != source.size) ||
            (source.lastModifiedMs > 0 && now.lastModifiedMs > 0 && now.lastModifiedMs != source.lastModifiedMs)) {
            throw SourceChangedException(source.name)
        }
        if (!DocumentsContract.deleteDocument(resolver, uri)) throw IOException("the original can't be deleted")
    }

    companion object {
        /** A picked or shared file as a batch source: its name, size, time, and whether it can be deleted. */
        fun describe(resolver: ContentResolver, uri: Uri): SourceFile {
            FileSystemDocumentStore.fileOrNull(uri.toString())?.let { return FileSystemDocumentStore.sourceOf(it) }
            var name = uri.lastPathSegment ?: "file"
            var size = -1L
            var modified = -1L
            var canDelete = false
            try {
                resolver.query(uri, null, null, null, null)?.use { cursor ->
                    if (cursor.moveToFirst()) {
                        cursor.string(OpenableColumns.DISPLAY_NAME)?.let { name = it }
                        cursor.long(OpenableColumns.SIZE)?.let { size = it }
                        cursor.long(DocumentsContract.Document.COLUMN_LAST_MODIFIED)?.let { modified = it }
                        // Only documents have flags; a shared stream without them is never deleted.
                        val flags = cursor.long(DocumentsContract.Document.COLUMN_FLAGS) ?: 0
                        canDelete = flags and DocumentsContract.Document.FLAG_SUPPORTS_DELETE.toLong() != 0L
                    }
                }
            } catch (error: SecurityException) {
                // The name and size stay unknown; opening the file reports the missing permission.
            }
            return SourceFile(uri.toString(), name, size, canDelete, modified)
        }

        private fun Cursor.string(column: String): String? =
            getColumnIndex(column).takeIf { it >= 0 && !isNull(it) }?.let(::getString)

        private fun Cursor.long(column: String): Long? =
            getColumnIndex(column).takeIf { it >= 0 && !isNull(it) }?.let(::getLong)
    }
}

/** A folder inside a document tree: the tree's top by default, or the folder [documentId]. */
data class SafFolder(
    private val resolver: ContentResolver,
    private val tree: Uri,
    private val documentId: String = DocumentsContract.getTreeDocumentId(tree),
) : OutputFolder {
    private val folder: Uri = DocumentsContract.buildDocumentUriUsingTree(tree, documentId)

    override fun namesInOutput(): Set<String> {
        val children = DocumentsContract.buildChildDocumentsUriUsingTree(tree, documentId)
        val names = HashSet<String>()
        resolver.query(children, arrayOf(DocumentsContract.Document.COLUMN_DISPLAY_NAME), null, null, null)?.use {
            while (it.moveToNext()) names.add(it.getString(0))
        } ?: throw IOException("the output folder can't be read")
        return names
    }

    override fun removeLeftovers(isLeftover: (String) -> Boolean): Int {
        val children = DocumentsContract.buildChildDocumentsUriUsingTree(tree, documentId)
        val columns = arrayOf(DocumentsContract.Document.COLUMN_DOCUMENT_ID, DocumentsContract.Document.COLUMN_DISPLAY_NAME)
        val leftovers = ArrayList<String>()
        resolver.query(children, columns, null, null, null)?.use {
            while (it.moveToNext()) if (isLeftover(it.getString(1))) leftovers.add(it.getString(0))
        }
        return leftovers.count { id ->
            runCatching { DocumentsContract.deleteDocument(resolver, DocumentsContract.buildDocumentUriUsingTree(tree, id)) }.getOrDefault(false)
        }
    }

    override fun createOutput(name: String): OutputDocument {
        val uri = DocumentsContract.createDocument(resolver, folder, "application/octet-stream", name)
            ?: throw IOException("a file can't be created in the output folder")
        return OutputDocument(uri.toString(), displayName(uri) ?: name)
    }

    // "w", not "wt": the document was just created, so it is empty, and some providers (the
    // Downloads one on some phones) refuse "wt".
    override fun openOutput(document: OutputDocument): OutputStream =
        resolver.openOutputStream(document.id.toUri(), "w") ?: throw IOException("the new file can't be written")

    override fun size(document: OutputDocument): Long =
        query(document.id.toUri(), DocumentsContract.Document.COLUMN_SIZE) { if (it.isNull(0)) -1 else it.getLong(0) } ?: -1

    override fun rename(document: OutputDocument, name: String): OutputDocument {
        val renamed = DocumentsContract.renameDocument(resolver, document.id.toUri(), name)
            ?: throw IOException("the new file can't be renamed")
        return OutputDocument(renamed.toString(), displayName(renamed) ?: name)
    }

    override fun delete(document: OutputDocument) {
        DocumentsContract.deleteDocument(resolver, document.id.toUri())
    }

    private fun displayName(uri: Uri): String? = query(uri, DocumentsContract.Document.COLUMN_DISPLAY_NAME) { it.getString(0) }

    private fun <T> query(uri: Uri, column: String, read: (Cursor) -> T): T? =
        resolver.query(uri, arrayOf(column), null, null, null)?.use { if (it.moveToFirst()) read(it) else null }

    companion object {
        /** The folder a tree document URI ("content://…/tree/<root>/document/<id>") names. */
        fun of(resolver: ContentResolver, document: Uri): SafFolder =
            SafFolder(resolver, DocumentsContract.buildTreeDocumentUri(document.authority, DocumentsContract.getTreeDocumentId(document)),
                DocumentsContract.getDocumentId(document))
    }
}
