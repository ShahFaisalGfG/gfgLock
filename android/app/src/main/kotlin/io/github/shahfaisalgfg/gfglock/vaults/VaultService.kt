// VaultService.kt - keeps the app running while any vault is unlocked, with the notification that says so.
// Without it Android freezes the app soon after it leaves the screen, and a frozen app can't lock a vault
// when its time is up or the screen goes off. Its notification also goes when Android ends the app.

package io.github.shahfaisalgfg.gfglock.vaults

import android.app.Service
import android.content.Intent
import android.os.IBinder
import io.github.shahfaisalgfg.gfglock.GfgLockApp

class VaultService : Service() {
    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        (application as GfgLockApp).session.serviceStarted(this, startId)
        return START_NOT_STICKY // an app started again has no unlocked vault
    }

    /** Ended, by the app or by a phone saving battery. */
    override fun onDestroy() = (application as GfgLockApp).session.serviceEnded(this)
}
