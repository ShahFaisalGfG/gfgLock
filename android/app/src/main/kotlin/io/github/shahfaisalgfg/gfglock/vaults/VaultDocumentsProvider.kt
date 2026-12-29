// VaultDocumentsProvider.kt - an unlocked vault as a place in the Files app and every app's file
// picker (when its Show in the Files app is on), the phone's counterpart of the desktop's vault drive,
// and the way its files open in other apps.
//
// A file opened through it is a proxy file descriptor: each read decrypts only the 64 KiB chunks it
// touches, in memory, and each write encrypts them, so nothing decrypted is written to storage.
// Locking a vault takes its place away. Document ids are "<vault id>:<path in the vault>".

package io.github.shahfaisalgfg.gfglock.vaults

import android.database.Cursor
import android.database.MatrixCursor
import android.os.Binder
import android.os.CancellationSignal
import android.os.Handler
import android.os.HandlerThread
import android.os.ParcelFileDescriptor
import android.os.Process
import android.os.ProxyFileDescriptorCallback
import android.os.storage.StorageManager
import android.provider.DocumentsContract
import android.provider.DocumentsContract.Document
import android.provider.DocumentsContract.Root
import android.provider.DocumentsProvider
import android.system.ErrnoException
import android.system.OsConstants
import android.webkit.MimeTypeMap
import io.github.shahfaisalgfg.gfglock.GfgLockApp
import io.github.shahfaisalgfg.gfglock.R
import io.github.shahfaisalgfg.gfglock.format.GfgLockException
import io.github.shahfaisalgfg.gfglock.format.vault.Blob
import io.github.shahfaisalgfg.gfglock.format.vault.Entry
import io.github.shahfaisalgfg.gfglock.format.vault.VaultPaths
import java.io.FileNotFoundException
import java.io.IOException
import java.util.concurrent.ConcurrentHashMap
import java.util.Locale

class VaultDocumentsProvider : DocumentsProvider() {
    private val handler: Handler by lazy { Handler(HandlerThread("vault-files").apply { start() }.looper) }

    // Files open for writing, by blob id: their size is the one to report until the release
    // callback (which the system runs some time after the writer closes) has recorded it.
    private val writing = ConcurrentHashMap<String, BlobCallback>()

    // Providers start before the Application, so the store is looked up on each call.
    private val store: VaultStore get() = (context!!.applicationContext as GfgLockApp).vaults

    override fun onCreate(): Boolean = true

    /**
     * Refuse an app that was given one file and wants to do more than its vault allows: rename, delete, or make
     * files ([whole]), or save the file while the vault doesn't let apps change files. gfgLock itself may do
     * anything, and so may the apps of a vault that shows in the Files app.
     */
    private fun checkMayChange(documentId: String, whole: Boolean) {
        if (Binder.getCallingUid() == Process.myUid()) return
        val info = store.info(documentId.substringBefore(':'))
        if (info?.inFilesApp == true || (!whole && info?.appChanges == true)) return
        throw SecurityException("this vault's files are read-only in other apps")
    }

    override fun queryRoots(projection: Array<out String>?): Cursor {
        val cursor = MatrixCursor(projection ?: ROOT_COLUMNS)
        for ((id, open) in store.openVaults()) {
            if (!shows(id)) continue
            cursor.newRow().apply {
                add(Root.COLUMN_ROOT_ID, id)
                add(Root.COLUMN_DOCUMENT_ID, "$id:")
                add(Root.COLUMN_TITLE, open.vault.name)
                add(Root.COLUMN_SUMMARY, context!!.getString(R.string.vault_root_summary))
                add(Root.COLUMN_FLAGS, Root.FLAG_SUPPORTS_CREATE or Root.FLAG_SUPPORTS_IS_CHILD or Root.FLAG_LOCAL_ONLY)
                add(Root.COLUMN_ICON, R.drawable.ic_lock)
            }
        }
        cursor.setNotificationUri(context!!.contentResolver, DocumentsContract.buildRootsUri(AUTHORITY))
        return cursor
    }

    /** False for a vault kept out of the Files app; gfgLock can still hand one of its files to an app. */
    private fun shows(id: String): Boolean = store.info(id)?.inFilesApp == true

    override fun queryDocument(documentId: String, projection: Array<out String>?): Cursor {
        val (open, path) = resolve(documentId)
        val entry = open.vault.index.get(path) ?: throw FileNotFoundException(documentId)
        return MatrixCursor(projection ?: DOCUMENT_COLUMNS).also { addRow(it, documentId.substringBefore(':'), entry, open) }
    }

    override fun queryChildDocuments(parentDocumentId: String, projection: Array<out String>?, sortOrder: String?): Cursor {
        val (open, path) = resolve(parentDocumentId)
        val cursor = MatrixCursor(projection ?: DOCUMENT_COLUMNS)
        val id = parentDocumentId.substringBefore(':')
        open.vault.index.children(path).forEach { addRow(cursor, id, it, open) }
        cursor.setNotificationUri(context!!.contentResolver, DocumentsContract.buildChildDocumentsUri(AUTHORITY, parentDocumentId))
        return cursor
    }

    override fun getDocumentType(documentId: String): String {
        val (open, path) = resolve(documentId)
        val entry = open.vault.index.get(path) ?: throw FileNotFoundException(documentId)
        return mimeType(entry)
    }

    override fun isChildDocument(parentDocumentId: String, documentId: String): Boolean {
        if (parentDocumentId.substringBefore(':') != documentId.substringBefore(':')) return false
        if (!shows(documentId.substringBefore(':'))) return false // asked for an app let into a whole folder
        val parent = VaultPaths.key(parentDocumentId.substringAfter(':'))
        val child = VaultPaths.key(documentId.substringAfter(':'))
        return parent.isEmpty() || child.startsWith("$parent/")
    }

    override fun openDocument(documentId: String, mode: String, signal: CancellationSignal?): ParcelFileDescriptor {
        val (open, path) = resolve(documentId)
        val writable = 'w' in mode || 'a' in mode
        if (writable) checkMayChange(documentId, whole = false)
        // An app may open a file it has just saved before the system says that it was closed.
        open.vault.index.get(path)?.let { writing[it.fileId]?.settle() }
        val blob = try {
            open.vault.openFile(path, writable)
        } catch (error: GfgLockException) {
            throw FileNotFoundException(error.message)
        }
        if ('t' in mode || mode == "w") blob.truncate(0)
        val storage = context!!.getSystemService(StorageManager::class.java)
        val file = BlobCallback(open, path, blob, writable)
        if (writable) writing[blob.fileId.hex()] = file
        open.files.add(file)
        if (open.closing) file.close()
        return storage.openProxyFileDescriptor(ParcelFileDescriptor.parseMode(mode), file, handler)
    }

    override fun createDocument(parentDocumentId: String, mimeType: String, displayName: String): String {
        checkMayChange(parentDocumentId, whole = true)
        val (open, parent) = resolve(parentDocumentId)
        val id = parentDocumentId.substringBefore(':')
        try {
            val path = open.vault.index.uniquePath(if (parent.isEmpty()) displayName else "$parent/$displayName")
            if (mimeType == Document.MIME_TYPE_DIR) {
                open.vault.makeFolder(path)
            } else {
                open.vault.createFile(path).second.close()
            }
            notifyChildren(parentDocumentId)
            return "$id:$path"
        } catch (error: GfgLockException) {
            throw IllegalArgumentException(error.message, error)
        }
    }

    override fun renameDocument(documentId: String, displayName: String): String {
        checkMayChange(documentId, whole = true)
        val (open, path) = resolve(documentId)
        val parent = path.substringBeforeLast('/', "")
        try {
            val entry = open.vault.rename(path, if (parent.isEmpty()) displayName else "$parent/$displayName")
            val id = documentId.substringBefore(':')
            notifyChildren("$id:$parent")
            return "$id:${entry.path}"
        } catch (error: GfgLockException) {
            throw IllegalArgumentException(error.message, error)
        }
    }

    override fun deleteDocument(documentId: String) {
        checkMayChange(documentId, whole = true)
        val (open, path) = resolve(documentId)
        if (path.isEmpty()) throw IllegalArgumentException("a vault's top folder can't be deleted here")
        open.vault.remove(path)
        notifyChildren("${documentId.substringBefore(':')}:${path.substringBeforeLast('/', "")}")
    }

    private fun resolve(documentId: String): Pair<OpenVault, String> {
        val id = documentId.substringBefore(':', "")
        val open = store.opened(id) ?: throw FileNotFoundException("that vault is locked")
        return open to documentId.substringAfter(':')
    }

    private fun addRow(cursor: MatrixCursor, id: String, entry: Entry, open: OpenVault) {
        val flags = if (entry.isDir || entry.path.isEmpty()) {
            Document.FLAG_DIR_SUPPORTS_CREATE or Document.FLAG_SUPPORTS_DELETE or Document.FLAG_SUPPORTS_RENAME
        } else {
            Document.FLAG_SUPPORTS_WRITE or Document.FLAG_SUPPORTS_DELETE or Document.FLAG_SUPPORTS_RENAME
        }
        cursor.newRow().apply {
            add(Document.COLUMN_DOCUMENT_ID, "$id:${entry.path}")
            add(Document.COLUMN_DISPLAY_NAME, if (entry.path.isEmpty()) open.vault.name else entry.name)
            add(Document.COLUMN_MIME_TYPE, mimeType(entry))
            add(Document.COLUMN_SIZE, if (entry.isDir) null else writing[entry.fileId]?.size ?: entry.size)
            add(Document.COLUMN_LAST_MODIFIED, if (entry.mtimeNs > 0) entry.mtimeNs / 1_000_000 else null)
            add(Document.COLUMN_FLAGS, flags)
        }
    }

    private fun notifyChildren(parentDocumentId: String) {
        context!!.contentResolver.notifyChange(DocumentsContract.buildChildDocumentsUri(AUTHORITY, parentDocumentId), null)
    }

    /** Reads and writes one open file's blob, chunk by chunk, on the provider's handler thread. */
    private inner class BlobCallback(
        private val open: OpenVault,
        private val path: String,
        private val blob: Blob,
        private val writable: Boolean,
    ) : ProxyFileDescriptorCallback(), OpenFile {
        private var written = false
        private var closed = false

        val size: Long get() = blob.size

        /** Store what was written so far, for another reader of the file. */
        fun settle() {
            synchronized(this) { if (!closed) runCatching { blob.flush() } }
        }

        override fun onGetSize(): Long = blob.size

        override fun onRead(offset: Long, size: Int, data: ByteArray): Int = io("read") {
            open.touch()
            val bytes = blob.read(offset, size)
            bytes.copyInto(data)
            bytes.size
        }

        override fun onWrite(offset: Long, size: Int, data: ByteArray): Int = io("write") {
            if (!writable) throw ErrnoException("write", OsConstants.EBADF)
            open.touch()
            blob.write(offset, data, 0, size)
            written = true
            size
        }

        override fun onFsync() {
            io("fsync") { blob.flush() }
        }

        override fun onRelease() = close()

        /** The app closed the file, or the vault locked and closes it. */
        @Synchronized
        override fun close() {
            if (closed) return
            closed = true
            runCatching { blob.close() }
            val id = blob.fileId.hex()
            try {
                if (!written) return
                runCatching { store.fileWritten(open, id, blob.size, blob.version) }
                notifyChildren("${open.vault.vaultId}:${path.substringBeforeLast('/', "")}")
            } finally {
                writing.remove(id, this)
                open.files.remove(this)
            }
        }

        private inline fun <T> io(operation: String, block: () -> T): T = try {
            synchronized(this) {
                if (closed) throw ErrnoException(operation, OsConstants.EIO)
                block()
            }
        } catch (error: ErrnoException) {
            throw error
        } catch (error: GfgLockException) {
            throw ErrnoException(operation, OsConstants.EIO)
        } catch (error: IOException) {
            throw ErrnoException(operation, OsConstants.EIO)
        }
    }

    companion object {
        const val AUTHORITY = "io.github.shahfaisalgfg.gfglock.vaults"

        private fun ByteArray.hex(): String = joinToString("") { "%02x".format(it.toInt() and 0xff) }

        private val ROOT_COLUMNS = arrayOf(Root.COLUMN_ROOT_ID, Root.COLUMN_DOCUMENT_ID, Root.COLUMN_TITLE, Root.COLUMN_SUMMARY,
            Root.COLUMN_FLAGS, Root.COLUMN_ICON)
        private val DOCUMENT_COLUMNS = arrayOf(Document.COLUMN_DOCUMENT_ID, Document.COLUMN_DISPLAY_NAME, Document.COLUMN_MIME_TYPE,
            Document.COLUMN_SIZE, Document.COLUMN_LAST_MODIFIED, Document.COLUMN_FLAGS)

        fun mimeType(entry: Entry): String {
            if (entry.isDir || entry.path.isEmpty()) return Document.MIME_TYPE_DIR
            val ext = entry.name.substringAfterLast('.', "").lowercase(Locale.ROOT)
            return MimeTypeMap.getSingleton().getMimeTypeFromExtension(ext) ?: "application/octet-stream"
        }
    }
}
