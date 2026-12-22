// Errors.kt - the failures :format reports. Each message is the desktop's own text for the same
// failure (gfglock/core), so the phone and the PC describe a damaged file in the same words.

package io.github.shahfaisalgfg.gfglock.format

/** Anything gfgLock's formats refuse; the message suits the user. */
public open class GfgLockException(message: String, cause: Throwable? = null) : Exception(message, cause)

/** A v2 header or metadata block that is malformed or outside the accepted limits (format_v2.FormatError). */
public class FormatException(message: String) : GfgLockException(message)

/** A file that fails to decrypt: a wrong password, damage, or a truncated file (the engines' messages). */
public class CipherException(message: String, cause: Throwable? = null) : GfgLockException(message, cause)

/** A run stopped by its [CancelSignal]. */
public class StoppedException : GfgLockException(ENGINE_STOPPED)

/** Lets a caller stop a long operation; the operation checks it between chunks. */
public fun interface CancelSignal {
    /** True once the operation should stop. */
    public fun isCancelled(): Boolean
}

/** The message both desktop engines give when a run is stopped. */
public const val ENGINE_STOPPED: String = "stopped"

internal const val AUTH_FAILED: String = "wrong password, or the file is damaged"
internal const val TRUNCATED: String = "the file is truncated or corrupted"
internal const val CORRUPTED: String = "the file is corrupted"
internal const val SIZE_CHANGED: String = "the source file changed size while it was being read"
internal const val V1_BAD_NAME: String = "wrong password or the file is corrupted"
internal const val TOO_SMALL: String = "the file is too small to be a valid encrypted file"

internal fun CancelSignal?.check() {
    if (this != null && isCancelled()) throw StoppedException()
}
