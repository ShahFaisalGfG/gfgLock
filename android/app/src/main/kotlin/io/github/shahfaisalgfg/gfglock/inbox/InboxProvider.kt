// InboxProvider.kt - how a paired app (Media Downloader) adds files to a vault without its password.
//
// Everything goes through ContentResolver.call(AUTHORITY, method, null, extras):
//   "vaults"  -> "vaults": ArrayList<Bundle> of the caller's paired vaults
//                (vault_id, name, fingerprint, pending)
//   "add"     extras: vault_id, name (a plain file name), file (a ParcelFileDescriptor to read),
//                     optional into (folder in the vault, default "Downloads"), mtime_ms
//             -> ok, message, path (where it will appear)
//   "unpair"  extras: vault_id -> ok
// The file is sealed to the vault's public key into its inbox (a kind 1 blob, as the desktop's
// `gfglock vault add` does) and joins the vault at its next unlock, or at once when it is unlocked.
// The caller is checked on every call: its package and signing certificate must match a pairing,
// and the vault's key must still have the fingerprint seen when the user paired it.

package io.github.shahfaisalgfg.gfglock.inbox

import android.content.ContentProvider
import android.content.ContentValues
import android.database.Cursor
import android.net.Uri
import android.os.Bundle
import android.os.ParcelFileDescriptor
import android.provider.DocumentsContract
import android.util.Log
import androidx.core.os.BundleCompat
import io.github.shahfaisalgfg.gfglock.GfgLockApp
import io.github.shahfaisalgfg.gfglock.format.FileNames
import io.github.shahfaisalgfg.gfglock.format.GfgLockException
import io.github.shahfaisalgfg.gfglock.format.vault.Vault
import io.github.shahfaisalgfg.gfglock.vaults.VaultDocumentsProvider
import java.io.IOException

class InboxProvider : ContentProvider() {
    override fun onCreate(): Boolean = true

    /** Every call gets an answer: an exception can't always cross to the calling app, which would then see an empty reply. */
    override fun call(method: String, arg: String?, extras: Bundle?): Bundle = try {
        answer(method, extras)
    } catch (error: RuntimeException) {
        Log.e("gfgLock", "the inbox couldn't answer \"$method\"", error)
        failure("something went wrong in gfgLock. Try again")
    }

    private fun answer(method: String, extras: Bundle?): Bundle {
        val caller = callingPackage ?: return failure("the calling app isn't known")
        val app = context!!.applicationContext as GfgLockApp
        val pairings = Pairings(app).forCaller(caller)
        return when (method) {
            METHOD_VAULTS -> Bundle().apply {
                putParcelableArrayList(KEY_VAULTS, ArrayList(pairings.mapNotNull { pairing ->
                    val info = app.vaults.info(pairing.vaultId) ?: return@mapNotNull null
                    Bundle().apply {
                        putString(KEY_VAULT_ID, info.id)
                        putString(KEY_NAME, info.name)
                        putString(KEY_FINGERPRINT, pairing.fingerprint)
                        putInt(KEY_PENDING, info.pendingInbox)
                    }
                }))
                putBoolean(KEY_OK, true)
            }
            METHOD_ADD -> add(app, pairings, extras ?: Bundle())
            METHOD_UNPAIR -> {
                Pairings(app).remove(caller, extras?.getString(KEY_VAULT_ID) ?: "")
                Bundle().apply { putBoolean(KEY_OK, true) }
            }
            else -> failure("gfgLock doesn't know \"$method\"")
        }
    }

    private fun add(app: GfgLockApp, pairings: List<Pairing>, extras: Bundle): Bundle {
        val file = BundleCompat.getParcelable(extras, KEY_FILE, ParcelFileDescriptor::class.java) ?: return failure("no file was given")
        ParcelFileDescriptor.AutoCloseInputStream(file).use { input ->
            val vaultId = extras.getString(KEY_VAULT_ID) ?: return failure("no vault was given")
            val pairing = pairings.firstOrNull { it.vaultId == vaultId }
                ?: return failure("this app isn't paired with that vault any more. Pair it again")
            val name = extras.getString(KEY_NAME) ?: ""
            if (FileNames.safeOriginalName(name.toByteArray()) != name) return failure("\"$name\" can't be used as a file name")
            val info = app.vaults.info(vaultId) ?: return failure("that vault isn't on this phone any more")
            val into = extras.getString(KEY_INTO) ?: Vault.DEFAULT_INBOX_FOLDER
            val mtimeNs = extras.getLong(KEY_MTIME_MS, System.currentTimeMillis()) * 1_000_000
            return try {
                Vault.open(info.folder).addLocked(input, name, mtimeNs, mtimeNs, into, pinned = pairing.fingerprint)
                app.vaults.opened(vaultId)?.let { open ->
                    open.vault.absorbInbox()
                    context!!.contentResolver.notifyChange(DocumentsContract.buildRootsUri(VaultDocumentsProvider.AUTHORITY), null)
                }
                app.vaults.refresh()
                Bundle().apply {
                    putBoolean(KEY_OK, true)
                    putString(KEY_MESSAGE, "")
                    putString(KEY_PATH, if (into.isEmpty()) name else "$into/$name")
                }
            } catch (error: GfgLockException) {
                failure(error.message ?: "the file couldn't be added")
            } catch (error: IOException) {
                failure("the file couldn't be read or saved: ${error.message}")
            }
        }
    }

    /** A refusal: [message] reaches the user in the calling app, as a sentence. */
    private fun failure(message: String) = Bundle().apply {
        putBoolean(KEY_OK, false)
        putString(KEY_MESSAGE, (if (message.startsWith("gfgLock")) message else message.replaceFirstChar(Char::uppercase)).trimEnd('.') + ".")
    }

    // Only call() is offered.
    override fun query(uri: Uri, projection: Array<out String>?, selection: String?, args: Array<out String>?, sort: String?): Cursor? = null

    override fun getType(uri: Uri): String? = null

    override fun insert(uri: Uri, values: ContentValues?): Uri? = null

    override fun delete(uri: Uri, selection: String?, args: Array<out String>?): Int = 0

    override fun update(uri: Uri, values: ContentValues?, selection: String?, args: Array<out String>?): Int = 0

    companion object {
        const val AUTHORITY = "io.github.shahfaisalgfg.gfglock.inbox"
        const val ACTION_PAIR = "io.github.shahfaisalgfg.gfglock.action.PAIR_INBOX"
        const val ACTION_CONFIRM = "io.github.shahfaisalgfg.gfglock.action.CONFIRM_VAULT"
        const val METHOD_VAULTS = "vaults"
        const val METHOD_ADD = "add"
        const val METHOD_UNPAIR = "unpair"
        const val KEY_OK = "ok"
        const val KEY_MESSAGE = "message"
        const val KEY_VAULTS = "vaults"
        const val KEY_VAULT_ID = "vault_id"
        const val KEY_NAME = "name"
        const val KEY_FINGERPRINT = "fingerprint"
        const val KEY_PENDING = "pending"
        const val KEY_FILE = "file"
        const val KEY_INTO = "into"
        const val KEY_MTIME_MS = "mtime_ms"
        const val KEY_PATH = "path"
    }
}
