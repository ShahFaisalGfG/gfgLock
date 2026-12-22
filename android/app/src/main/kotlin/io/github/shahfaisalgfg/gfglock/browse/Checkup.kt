// Checkup.kt - the Files tab's security checkup and status, kept apart from Android so it can be
// tested: which protections are in place (recovery keys saved, auto-lock, biometric unlock,
// screenshots blocked) and when each open vault locks itself.

package io.github.shahfaisalgfg.gfglock.browse

import io.github.shahfaisalgfg.gfglock.vaults.VaultInfo

/** One checkup line. */
enum class CheckItem { RECOVERY_KEYS, AUTO_LOCK, BIOMETRIC, SCREENSHOTS }

/** A checkup line's state: [ok], or the vaults that need attention ([vaults], by name). */
data class Check(val item: CheckItem, val ok: Boolean, val vaults: List<String> = emptyList())

object Checkup {
    /**
     * The checkup for [vaults]. A vault's recovery key counts as saved once its "I saved it" was
     * pressed ([recoverySaved] holds those ids). The biometric line shows only when the phone can
     * do biometric unlock ([biometricAvailable]).
     */
    fun run(vaults: List<VaultInfo>, recoverySaved: Set<String>, biometricAvailable: Boolean, secureWindows: Boolean): List<Check> {
        fun check(item: CheckItem, needs: (VaultInfo) -> Boolean): Check {
            val names = vaults.filter(needs).map { it.name }
            return Check(item, names.isEmpty(), names)
        }
        return listOfNotNull(
            check(CheckItem.RECOVERY_KEYS) { it.id !in recoverySaved },
            check(CheckItem.AUTO_LOCK) { it.autoLockMinutes <= 0 },
            if (biometricAvailable) check(CheckItem.BIOMETRIC) { !it.biometric } else null,
            Check(CheckItem.SCREENSHOTS, secureWindows),
        )
    }

    /** Milliseconds until a vault idle since [lastActivityMs] locks itself, or null when it never does. */
    fun lockIn(autoLockMinutes: Int, lastActivityMs: Long, nowMs: Long): Long? =
        if (autoLockMinutes <= 0) null else (autoLockMinutes * 60_000L - (nowMs - lastActivityMs)).coerceAtLeast(0)

    /** "4:59" for a countdown in milliseconds (rounded up, so it reads 0:00 only when it locks). */
    fun clock(ms: Long): String {
        val seconds = (ms + 999) / 1000
        return "%d:%02d".format(seconds / 60, seconds % 60)
    }
}
