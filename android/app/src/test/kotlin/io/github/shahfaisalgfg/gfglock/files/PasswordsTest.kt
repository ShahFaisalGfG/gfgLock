package io.github.shahfaisalgfg.gfglock.files

import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertTrue

/** The desktop's password rules (gfglock/core/passwords.py). */
class PasswordsTest {
    @Test
    fun `strength follows the desktop`() {
        // tests/test_reasons.py::TestPasswords::test_strength_matches_the_meter
        val cases = listOf("" to 0, "short" to 1, "password123" to 2, "aaaaaaaaaaaa" to 2, "abcdefgh" to 2,
            "abcdefgh12" to 2, "Abcdefgh12" to 3, "Abcdefgh1234" to 4, "Abcdefgh12!x" to 5, "correct horse battery staple" to 4,
            "Correct horse battery staple 9" to 5)
        for ((password, strength) in cases) assertEquals(strength, Passwords.strength(password), password)
    }

    @Test
    fun `what blocks a run`() {
        assertEquals("Enter a password", Passwords.blocker(Mode.ENCRYPT, ""))
        assertEquals("Enter a password", Passwords.blocker(Mode.DECRYPT, ""))
        assertEquals("Unsupported characters", Passwords.blocker(Mode.DECRYPT, "a\ud800"))
        assertEquals("", Passwords.blocker(Mode.DECRYPT, "x"))
        assertEquals("Confirm the password", Passwords.blocker(Mode.ENCRYPT, "secret", "sec", confirmFinished = false))
        assertEquals("Passwords don't match", Passwords.blocker(Mode.ENCRYPT, "secret", "secreX", confirmFinished = false))
        assertEquals("", Passwords.blocker(Mode.ENCRYPT, "secret", "secret"))
        assertFalse(Passwords.mismatch("secret", "sec", confirmFinished = false))
        assertTrue(Passwords.mismatch("secret", "sec", confirmFinished = true))
    }
}
