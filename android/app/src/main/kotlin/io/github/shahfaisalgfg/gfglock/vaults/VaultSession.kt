// VaultSession.kt - what happens while any vault is unlocked: the idle check, locking when the
// screen goes off, the notification with Lock, and telling the Files app that its vaults changed.
// VaultService keeps the app running meanwhile; an alarm wakes a sleeping phone when a vault is due to lock.

package io.github.shahfaisalgfg.gfglock.vaults

import android.app.AlarmManager
import android.app.Notification
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.ServiceInfo
import android.os.Build
import android.provider.DocumentsContract
import android.util.Log
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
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
    private val notifications = context.getSystemService(NotificationManager::class.java)
    private val alarms = context.getSystemService(AlarmManager::class.java)
    private var alarmAt: Long? = null
    private var service: VaultService? = null
    private var serviceStart = 0 // the start the service last answered

    init {
        store.onOpenChanged = ::openChanged
        // A notification left by a process that died says vaults are open when none are.
        notifications.cancel(NOTIFICATION_ID)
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
            setAlarm(null)
            service?.let(::endService)
            notifications.cancel(NOTIFICATION_ID)
            return
        }
        if (ticker == null) {
            ticker = scope.launch {
                while (isActive) {
                    delay(TICK_MS)
                    check()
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
        setAlarm(nextLock())
        if (service != null) notifications.notify(NOTIFICATION_ID, notification()) else startService()
    }

    /** Lock what is due, then move the alarm along with the vaults' use. */
    fun check() {
        store.lockIdle()
        synchronized(this) { setAlarm(nextLock()) }
    }

    /** When the first unlocked vault locks by itself, or null when none will. */
    private fun nextLock(): Long? = store.lockTimes().values.filterNotNull().minOrNull()

    /** Wake the phone for the lock at [next]. An alarm up to a minute early only looks and sets the next one. */
    private fun setAlarm(next: Long?) {
        val set = alarmAt
        when {
            next == null -> if (set != null) alarms.cancel(checkIntent())
            set != null && set > System.currentTimeMillis() && next in set..set + 60_000 -> return
            else -> alarms.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, next, checkIntent())
        }
        alarmAt = next
    }

    private fun startService() {
        try {
            ContextCompat.startForegroundService(context, Intent(context, VaultService::class.java))
        } catch (error: IllegalStateException) {
            // Android 12 and later refuse this once the app has left the screen. The notification then ends by itself.
            Log.w("gfgLock", "the vault service couldn't start: ${error.message}")
            notifications.notify(NOTIFICATION_ID, notification(endsAt = nextLock()))
        }
    }

    /** [started] runs: show its notification, or end it when every vault was locked meanwhile. */
    @Synchronized
    fun serviceStarted(started: VaultService, startId: Int) {
        val type = if (Build.VERSION.SDK_INT >= 34) ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE else 0
        ServiceCompat.startForeground(started, NOTIFICATION_ID, notification(), type)
        service = started
        serviceStart = startId
        if (store.openVaults().isEmpty()) endService(started)
    }

    /** [ended] is gone. */
    @Synchronized
    fun serviceEnded(ended: VaultService) {
        if (service === ended) service = null
    }

    /** Back on the screen, where a service may start: with a vault open, bring back one the phone ended or refused. */
    @Synchronized
    fun resume() {
        if (service == null && store.openVaults().isNotEmpty()) startService()
    }

    private fun endService(running: VaultService) {
        ServiceCompat.stopForeground(running, ServiceCompat.STOP_FOREGROUND_REMOVE)
        running.stopSelf(serviceStart) // not when it was started again since
        service = null
    }

    private fun checkIntent(): PendingIntent =
        PendingIntent.getBroadcast(context, 0, Intent(context, CheckReceiver::class.java), PendingIntent.FLAG_IMMUTABLE)

    private fun notification(endsAt: Long? = null): Notification {
        val names = store.openVaults().values.map { it.vault.name }
        val lock = PendingIntent.getBroadcast(context, 0, Intent(context, LockReceiver::class.java), PendingIntent.FLAG_IMMUTABLE)
        val openApp = PendingIntent.getActivity(context, 0,
            Intent(context, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP), PendingIntent.FLAG_IMMUTABLE)
        return NotificationCompat.Builder(context, GfgLockApp.CHANNEL_VAULTS)
            .setSmallIcon(R.drawable.ic_lock_open)
            .setContentTitle(context.resources.getQuantityString(R.plurals.vaults_unlocked, names.size, names.size))
            .setContentText(names.joinToString(", "))
            .setOnlyAlertOnce(true)
            .setVisibility(NotificationCompat.VISIBILITY_PRIVATE)
            .setContentIntent(openApp)
            .addAction(0, context.getString(R.string.lock_all), lock)
            .setForegroundServiceBehavior(NotificationCompat.FOREGROUND_SERVICE_IMMEDIATE)
            .apply { endsAt?.let { setTimeoutAfter((it - System.currentTimeMillis()).coerceAtLeast(1)) } }
            .build()
    }

    /** Run [step] off the main thread while the system keeps the app awake for [receiver]. */
    private fun finish(receiver: BroadcastReceiver, step: () -> Unit) {
        val pending = receiver.goAsync()
        scope.launch {
            try {
                step()
            } finally {
                pending.finish()
            }
        }
    }

    /** The notification's Lock button. */
    class LockReceiver : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) {
            val app = context.applicationContext as GfgLockApp
            app.session.finish(this, app.vaults::lockAll)
        }
    }

    /** The alarm: a vault is due to lock. */
    class CheckReceiver : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) {
            val session = (context.applicationContext as GfgLockApp).session
            session.finish(this, session::check)
        }
    }

    private companion object {
        const val NOTIFICATION_ID = 10
        const val TICK_MS = 5_000L
    }
}
