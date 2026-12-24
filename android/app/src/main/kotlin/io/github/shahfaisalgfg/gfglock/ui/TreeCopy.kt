// TreeCopy.kt - copying a whole vault folder between the app's storage and a folder the user picks
// (a document tree): import and export of vaults, which stay byte for byte what the desktop wrote.

package io.github.shahfaisalgfg.gfglock.ui

import android.content.ContentResolver
import android.net.Uri
import android.provider.DocumentsContract
import android.provider.DocumentsContract.Document
import io.github.shahfaisalgfg.gfglock.format.FileNames
import io.github.shahfaisalgfg.gfglock.format.vault.VaultException
import io.github.shahfaisalgfg.gfglock.format.vault.VaultHeader
import java.io.File
import java.io.IOException

class TreeCopy(private val resolver: ContentResolver) {
    private data class Child(val id: String, val name: String, val isDir: Boolean)

    /** Copy the picked folder (which must hold a vault) into [target]. */
    fun copyIn(tree: Uri, target: File) {
        val rootId = DocumentsContract.getTreeDocumentId(tree)
        if (children(tree, rootId).none { !it.isDir && it.name == VaultHeader.VAULT_FILE }) {
            throw VaultException("that folder isn't a vault: it has no ${VaultHeader.VAULT_FILE}")
        }
        copyFolderIn(tree, rootId, target)
    }

    private fun copyFolderIn(tree: Uri, documentId: String, target: File) {
        target.mkdirs()
        for (child in children(tree, documentId)) {
            // A provider's names are untrusted: none may leave the folder being copied into.
            if (child.name in setOf("", ".", "..") || '/' in child.name || '\\' in child.name || '\u0000' in child.name) {
                throw VaultException("that folder holds a file named \"${child.name}\", which can't be copied")
            }
            val out = File(target, child.name)
            if (child.isDir) {
                copyFolderIn(tree, child.id, out)
            } else {
                val uri = DocumentsContract.buildDocumentUriUsingTree(tree, child.id)
                (resolver.openInputStream(uri) ?: throw IOException("${child.name} can't be read")).use { input ->
                    out.outputStream().use { input.copyTo(it) }
                }
            }
        }
    }

    /** Copy [folder] into the picked folder, as a new subfolder of the same name (or a free one). */
    fun copyOut(folder: File, tree: Uri) {
        val rootId = DocumentsContract.getTreeDocumentId(tree)
        val taken = children(tree, rootId).map { it.name }.toSet()
        val parent = DocumentsContract.buildDocumentUriUsingTree(tree, rootId)
        val created = DocumentsContract.createDocument(resolver, parent, Document.MIME_TYPE_DIR, FileNames.uniqueName(folder.name) { it in taken })
            ?: throw IOException("a folder can't be made there")
        copyFolderOut(folder, created)
    }

    private fun copyFolderOut(folder: File, target: Uri) {
        for (file in folder.listFiles().orEmpty().sortedBy { it.name }) {
            if (file.isDirectory) {
                val sub = DocumentsContract.createDocument(resolver, target, Document.MIME_TYPE_DIR, file.name)
                    ?: throw IOException("the folder ${file.name} can't be made")
                copyFolderOut(file, sub)
            } else {
                val document = DocumentsContract.createDocument(resolver, target, "application/octet-stream", file.name)
                    ?: throw IOException("${file.name} can't be made")
                // A new document is empty, so "w" is enough; some providers refuse "wt".
                (resolver.openOutputStream(document, "w") ?: throw IOException("${file.name} can't be written")).use { out ->
                    file.inputStream().use { it.copyTo(out) }
                }
            }
        }
    }

    private fun children(tree: Uri, documentId: String): List<Child> {
        val uri = DocumentsContract.buildChildDocumentsUriUsingTree(tree, documentId)
        val columns = arrayOf(Document.COLUMN_DOCUMENT_ID, Document.COLUMN_DISPLAY_NAME, Document.COLUMN_MIME_TYPE)
        val list = ArrayList<Child>()
        resolver.query(uri, columns, null, null, null)?.use {
            while (it.moveToNext()) list.add(Child(it.getString(0), it.getString(1), it.getString(2) == Document.MIME_TYPE_DIR))
        } ?: throw IOException("the folder can't be read")
        return list
    }
}
