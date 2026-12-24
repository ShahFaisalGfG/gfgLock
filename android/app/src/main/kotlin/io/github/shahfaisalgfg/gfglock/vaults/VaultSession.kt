// VaultSession.kt - what happens while any vault is unlocked: the idle check, locking when the
// screen goes off, the notification with Lock, and telling the Files app that its vaults changed.

package io.github.shahfaisalgfg.gfglock.vaults

import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.provider.DocumentsContract
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat
import io.github.shahfaisalgfg.gfglock.GfgLockApp
import io.github.shahfaisalgfg.gfglock.MainActivity
import io.github.shahfaisalgfg.gfglock.R
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch

class VaultSession(private val context: Context, private val store: VaultStore) {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
    private var ticker: Job? = null
    private var screenReceiver: BroadcastReceiver? = null

    init {
        store.onOpenChanged = ::openChanged
        // A notification left by a process that died says vaults are open when none are.
        context.getSystemService(NotificationManager::class.java).cancel(NOTIFICATION_ID)
    }

    @Synchronized
    private fun openChanged() {
        val open = store.openVaults()
        context.contentResolver.notifyChange(DocumentsContract.buildRootsUri(VaultDocumentsProvider.AUTHORITY), null)
        if (open.isEmpty()) {
            ticker?.cancel()
            ticker = null
            screenReceiver?.let { context.unregisterReceiver(it) }
            screenReceiver = null
            context.getSystemService(NotificationManager::class.java).cancel(NOTIFICATION_ID)
            return
        }
        if (ticker == null) {
            ticker = scope.launch {
                while (isActive) {
                    delay(TICK_MS)
                    store.lockIdle()
                }
            }
        }
        if (screenReceiver == null) {
            screenReceiver = object : BroadcastReceiver() {
                override fun onReceive(context: Context, intent: Intent) {
                    scope.launch { store.screenOff() }
                }
            }.also {
                ContextCompat.registerReceiver(context, it, IntentFilter(Intent.ACTION_SCREEN_OFF), ContextCompat.RECEIVER_NOT_EXPORTED)
            }
        }
        showNotification(open.values.map { it.vault.name })
    }

    private fun showNotification(names: List<String>) {
        val lock = PendingIntent.getBroadcast(context, 0, Intent(context, LockReceiver::class.java), PendingIntent.FLAG_IMMUTABLE)
        val openApp = PendingIntent.getActivity(context, 0,
            Intent(context, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP), PendingIntent.FLAG_IMMUTABLE)
        val notification = NotificationCompat.Builder(context, GfgLockApp.CHANNEL_VAULTS)
            .setSmallIcon(R.drawable.ic_lock_open)
            .setContentTitle(context.resources.getQuantityString(R.plurals.vaults_unlocked, names.size, names.size))
            .setContentText(names.joinToString(", "))
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setVisibility(NotificationCompat.VISIBILITY_PRIVATE)
            .setContentIntent(openApp)
            .addAction(0, context.getString(R.string.lock_all), lock)
            .build()
        runCatching { context.getSystemService(NotificationManager::class.java).notify(NOTIFICATION_ID, notification) }
    }

    /** The notification's Lock button. */
    class LockReceiver : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) {
            (context.applicationContext as GfgLockApp).vaults.lockAll()
        }
    }

    private companion object {
        const val NOTIFICATION_ID = 10
        const val TICK_MS = 5_000L
    }
}
