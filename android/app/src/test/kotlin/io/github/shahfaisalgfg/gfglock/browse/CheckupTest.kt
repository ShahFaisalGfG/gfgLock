package io.github.shahfaisalgfg.gfglock.browse

import io.github.shahfaisalgfg.gfglock.vaults.VaultInfo
import java.io.File
import kotlin.test.Test
import kotlin.test.assertEquals

class CheckupTest {
    private fun vault(id: String, autoLock: Int = 5, biometric: Boolean = false) =
        VaultInfo(id, File(id), "Vault $id", takesLockedFiles = false, open = false, pendingInbox = 0, autoLockMinutes = autoLock,
            lockOnScreenOff = true, closeFiles = false, biometric = biometric)

    @Test
    fun `each line names the vaults that need attention`() {
        val vaults = listOf(vault("a", biometric = true), vault("b", autoLock = 0))
        val checks = Checkup.run(vaults, recoverySaved = setOf("a"), biometricAvailable = true, secureWindows = false)
        assertEquals(listOf(CheckItem.RECOVERY_KEYS, CheckItem.AUTO_LOCK, CheckItem.BIOMETRIC, CheckItem.SCREENSHOTS), checks.map { it.item })
        assertEquals(listOf(false, false, false, false), checks.map { it.ok })
        assertEquals(listOf(listOf("Vault b"), listOf("Vault b"), listOf("Vault b"), emptyList()), checks.map { it.vaults })
    }

    @Test
    fun `everything in place is all ticks, and biometric shows only where it exists`() {
        val checks = Checkup.run(listOf(vault("a", biometric = true)), setOf("a"), biometricAvailable = false, secureWindows = true)
        assertEquals(listOf(CheckItem.RECOVERY_KEYS, CheckItem.AUTO_LOCK, CheckItem.SCREENSHOTS), checks.map { it.item })
        assertEquals(listOf(true, true, true), checks.map { it.ok })
        assertEquals(listOf(true, true, true, true), Checkup.run(emptyList(), emptySet(), true, true).map { it.ok })
    }

    @Test
    fun `the countdown runs from the last use, and never with auto-lock off`() {
        assertEquals(299_000, Checkup.lockIn(5, lastActivityMs = 1_000, nowMs = 2_000))
        assertEquals(0, Checkup.lockIn(1, lastActivityMs = 0, nowMs = 600_000))
        assertEquals(null, Checkup.lockIn(0, lastActivityMs = 0, nowMs = 1))
        assertEquals("4:59", Checkup.clock(299_000))
        assertEquals("5:00", Checkup.clock(299_001))
        assertEquals("0:00", Checkup.clock(0))
    }
}
