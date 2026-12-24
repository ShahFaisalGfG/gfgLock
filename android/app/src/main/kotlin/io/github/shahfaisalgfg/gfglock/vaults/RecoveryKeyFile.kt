// RecoveryKeyFile.kt - a vault's recovery key as a text file, laid out as the desktop saves it
// (gfglock/controllers/vaults_ctrl.py, _RECOVERY_TEXT and _safe_name), with the advice worded for
// a phone.

package io.github.shahfaisalgfg.gfglock.vaults

import java.time.LocalDate

/** A recovery key to show, copy, or save: the vault it opens and its text. */
data class RecoveryKey(val vaultId: String, val vaultName: String, val key: String)

object RecoveryKeyFile {
    /** "gfgLock recovery key - <vault name> - <YYYY-MM-DD>.txt", with characters no file name may hold left out. */
    fun fileName(vaultName: String, date: LocalDate): String =
        "gfgLock recovery key - ${safeName(vaultName).ifEmpty { "vault" }} - $date.txt"

    /** The file's text: the vault, its id, the date, the key, and what to do with it. */
    fun text(recovery: RecoveryKey, date: LocalDate): String = """
        |gfgLock recovery key
        |
        |Vault: ${recovery.vaultName}
        |Vault id: ${recovery.vaultId}
        |Saved: $date
        |
        |Recovery key:
        |${recovery.key}
        |
        |If you forget this vault's password, open gfgLock, tap the vault, choose Use the recovery key,
        |and type the key above. You then choose a new password. gfgLock for Windows takes the same key.
        |
        |Anyone who has this key can open the vault. Keep a copy off this phone: print it, or keep it in
        |a password manager, and delete this file once it is safe elsewhere.
        |""".trimMargin()

    /** The name without characters Windows refuses in file names, control characters, or end dots and spaces (_safe_name). */
    fun safeName(name: String): String =
        name.trim().filter { it !in "<>:\"/\\|?*" && it.code >= 32 }.trim(' ', '.')
}
