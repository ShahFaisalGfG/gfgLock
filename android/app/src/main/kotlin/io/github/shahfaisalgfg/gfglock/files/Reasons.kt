// Reasons.kt - why a file wasn't encrypted or decrypted, in plain words. The categories and the
// engine messages they come from are the desktop's (gfglock/core/reasons.py), worded for a phone.

package io.github.shahfaisalgfg.gfglock.files

import io.github.shahfaisalgfg.gfglock.format.ENGINE_STOPPED
import io.github.shahfaisalgfg.gfglock.format.GfgFiles
import io.github.shahfaisalgfg.gfglock.format.GfgLockException

/** A kind of outcome for one file, with its sentence. */
enum class Reason(val sentence: String) {
    WRONG_PASSWORD("Wrong password, or the file is damaged"),
    DAMAGED("The file is damaged, or it wasn't made by gfgLock"),
    NEWER_VERSION("Made by a newer gfgLock. Update the app"),
    CHANGED("The file changed while being read. Try again"),
    NOT_REMOVED("The original couldn't be deleted, so nothing was changed"),
    NAME_NOT_RESTORABLE("Unsupported file name. Rename it and try again"),
    NAME_TOO_LONG("The file name is too long"),
    TOO_LARGE("The file is too large"),
    NO_MEMORY("Not enough memory. Set key strength to Light in Settings"),
    STORAGE("The file couldn't be read or saved"),
    UNKNOWN("Something went wrong"),
    ALREADY_ENCRYPTED("Already encrypted"),
    NOT_ENCRYPTED("Not an encrypted gfgLock file"),
    STOPPED("Stopped"),
    CFB_KEPT("Encrypted file kept, as its old format can't confirm the password"),
    ;

    companion object {
        // The desktop's message fragments, checked in order.
        private val FRAGMENTS = listOf(
            "wrong password" to WRONG_PASSWORD,
            "authentication failed" to WRONG_PASSWORD,
            "newer gfglock" to NEWER_VERSION,
            "changed size while it was being read" to CHANGED,
            "too large" to TOO_LARGE,
            "truncated" to DAMAGED,
            "corrupted" to DAMAGED,
            "too small to be a valid" to DAMAGED,
            "not a gfglock" to DAMAGED,
            "unsupported" to DAMAGED,
            "doesn't know" to NEWER_VERSION,
            GfgFiles.NOT_ENCRYPTED to NOT_ENCRYPTED,
            ENGINE_STOPPED to STOPPED,
        )

        /** The reason an engine message gives, or null for one that isn't the engines'. */
        fun of(message: String?): Reason? {
            val text = message?.lowercase() ?: return null
            if (text == ENGINE_STOPPED) return STOPPED
            return FRAGMENTS.firstOrNull { (fragment, _) -> fragment in text }?.second
        }
    }
}

/** The message as a sentence of its own: the formats' messages start in lower case, to go after a file's name. */
fun GfgLockException.sentence(): String = message.orEmpty().replaceFirstChar(Char::uppercase)
