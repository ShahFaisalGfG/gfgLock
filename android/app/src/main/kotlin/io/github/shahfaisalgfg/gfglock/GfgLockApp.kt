// GfgLockApp.kt - the application: the shared Argon2id, the vaults, and the notification channels.

package io.github.shahfaisalgfg.gfglock

import android.app.Application
import android.app.NotificationChannel
import android.app.NotificationManager
import io.github.shahfaisalgfg.gfglock.argon2.NativeArgon2
import io.github.shahfaisalgfg.gfglock.vaults.VaultSession
import io.github.shahfaisalgfg.gfglock.vaults.VaultStore

class GfgLockApp : Application() {
    /** Argon2id in native code, 4 threads (one per lane of the desktop's cost). */
    val argon2 = NativeArgon2(threads = 4)

    /**
     * The vaults on this phone and the unlocked ones, made when first asked for: when another app starts
     * gfgLock by calling a provider, that call can arrive before [onCreate] has run.
     */
    val vaults: VaultStore by lazy { VaultStore(this, argon2) }

    /** What follows the unlocked vaults: the idle lock and the notification. */
    val session: VaultSession by lazy { VaultSession(this, vaults) }

    override fun onCreate() {
        super.onCreate()
        val manager = getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(
            NotificationChannel(CHANNEL_PROGRESS, getString(R.string.channel_progress), NotificationManager.IMPORTANCE_LOW),
        )
        manager.createNotificationChannel(
            NotificationChannel(CHANNEL_DONE, getString(R.string.channel_done), NotificationManager.IMPORTANCE_DEFAULT),
        )
        manager.createNotificationChannel(
            NotificationChannel(CHANNEL_VAULTS, getString(R.string.channel_vaults), NotificationManager.IMPORTANCE_LOW),
        )
        session // follows the vaults from the start
    }

    companion object {
        const val CHANNEL_PROGRESS = "progress"
        const val CHANNEL_DONE = "done"
        const val CHANNEL_VAULTS = "vaults"
    }
}
