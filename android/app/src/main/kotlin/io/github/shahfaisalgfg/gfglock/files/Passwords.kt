// Passwords.kt - what a password must be before a run starts, and how strong it looks: the
// desktop's rules (gfglock/core/passwords.py). The strength meter is advice only.

package io.github.shahfaisalgfg.gfglock.files

import io.github.shahfaisalgfg.gfglock.format.passwordBytes

object Passwords {
    const val MIN_LENGTH = 8
    val STRENGTH_NAMES = listOf("", "Very weak", "Weak", "Fair", "Good", "Strong")
    const val WEAK_HINT = "Try 12 or more characters"
    private val COMMON = listOf("password", "123456", "qwerty", "letmein", "iloveyou", "admin", "welcome", "abc123", "111111")
    private val KINDS = listOf(Regex("[a-z]"), Regex("[A-Z]"), Regex("[0-9]"), Regex("[^A-Za-z0-9]"))

    /** 0 empty, 1 very weak (under 8 characters), 2 weak, 3 fair, 4 good, 5 strong. */
    fun strength(password: String): Int {
        if (password.isEmpty()) return 0
        val length = password.codePointCount(0, password.length)
        if (length < MIN_LENGTH) return 1
        val lowered = password.lowercase()
        if (COMMON.any { it in lowered } || password.codePoints().distinct().count() == 1L) return 2
        val kinds = KINDS.count { it.containsMatchIn(password) }
        val score = (if (length >= 12) 2 else 1) + (if (length >= 16) 1 else 0) + maxOf(0, kinds - 1)
        return when {
            score <= 2 -> 2
            score <= 3 -> 3
            score <= 4 -> 4
            else -> 5
        }
    }

    /** What is still wrong before a run, or "" when the password is ready. */
    fun blocker(mode: Mode, password: String, confirm: String = "", confirmFinished: Boolean = true): String {
        if (password.isEmpty()) return "Enter a password"
        try {
            passwordBytes(password)
        } catch (error: IllegalArgumentException) {
            return "Unsupported characters"
        }
        if (mode != Mode.ENCRYPT) return ""
        if (mismatch(password, confirm, confirmFinished)) return "Passwords don't match"
        if (confirm != password) return "Confirm the password"
        return ""
    }

    /** True when the confirmation is complete enough to tell, and differs from the password. */
    fun mismatch(password: String, confirm: String, confirmFinished: Boolean = true): Boolean =
        confirm.isNotEmpty() && confirm != password && (confirmFinished || confirm.length >= password.length)
}
