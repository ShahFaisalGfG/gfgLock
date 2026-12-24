// CryptoService.kt - runs a batch in the foreground, so it keeps going when the screen goes off or
// the user switches apps, with a notification that shows its progress and has a Stop button.

package io.github.shahfaisalgfg.gfglock.files

import android.app.Notification
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.media.MediaScannerConnection
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import android.os.SystemClock
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import androidx.core.content.ContextCompat
import io.github.shahfaisalgfg.gfglock.GfgLockApp
import io.github.shahfaisalgfg.gfglock.MainActivity
import io.github.shahfaisalgfg.gfglock.R
import io.github.shahfaisalgfg.gfglock.RecentFile
import io.github.shahfaisalgfg.gfglock.Settings
import java.io.File
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch

class CryptoService : Service() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var lastNotified = 0L

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) {
            BatchHub.requestStop()
            return START_NOT_STICKY
        }
        val request = BatchHub.take()
        if (request == null) {
            stopSelf(startId)
            return START_NOT_STICKY
        }
        val type = if (Build.VERSION.SDK_INT >= 29) ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC else 0
        ServiceCompat.startForeground(this, NOTIFICATION_ID, progressNotification(request.mode, null), type)
        scope.launch { awake { run(request, startId) } }
        return START_NOT_STICKY
    }

    /** Keep the phone's processor on while [work] runs, or it sleeps soon after the screen goes off. */
    private fun awake(work: () -> Unit) {
        val lock = getSystemService(PowerManager::class.java).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "gfgLock:batch")
        lock.acquire(MAX_AWAKE_MS)
        try {
            work()
        } finally {
            if (lock.isHeld) lock.release()
        }
    }

    /** Android 15 and later allow this kind of work six hours a day; past that it must stop. */
    override fun onTimeout(startId: Int, fgsType: Int) {
        BatchHub.requestStop()
        stopSelf()
    }

    private fun run(request: BatchRequest, startId: Int) {
        val store = SafDocumentStore(contentResolver, request.outputTree, request.outputDir)
        val batch = FileBatch(store, (application as GfgLockApp).argon2)
        val results = batch.run(request.mode, request.sources, request.password, request.options, { BatchHub.stopRequested }, { progress ->
            BatchHub.progress(request.mode, progress)
            val now = SystemClock.elapsedRealtime()
            if (now - lastNotified >= 500) {
                lastNotified = now
                notificationManager().notify(NOTIFICATION_ID, progressNotification(request.mode, progress))
            }
        })
        rememberResults(request, results)
        BatchHub.finish(request.mode, request.sources, results)
        ServiceCompat.stopForeground(this, ServiceCompat.STOP_FOREGROUND_REMOVE)
        notificationManager().notify(DONE_ID, doneNotification(request.mode, results))
        stopSelf(startId)
    }

    /**
     * Tell the media index about paths that appeared or went away (so the gallery stops showing a
     * photo once it is encrypted and its original deleted), and keep new encrypted files for the
     * Files tab's "Recently encrypted".
     */
    private fun rememberResults(request: BatchRequest, results: List<FileResult>) {
        val done = request.sources.zip(results).filter { (_, result) -> result.outcome == Outcome.DONE }
        val paths = done.flatMap { (source, result) ->
            listOfNotNull(
                result.outputId?.takeIf { it.startsWith("/") },
                FileSystemDocumentStore.fileOrNull(source.id)?.path?.takeIf { result.sourceDeleted },
            )
        }
        if (paths.isNotEmpty()) MediaScannerConnection.scanFile(this, paths.toTypedArray(), null, null)
        if (request.mode == Mode.ENCRYPT) {
            val settings = Settings(this)
            val recent = done.mapNotNull { (_, result) ->
                val id = result.outputId ?: return@mapNotNull null
                RecentFile(if (id.startsWith("/")) File(id).toURI().toString() else id, result.output ?: return@mapNotNull null)
            }
            settings.addRecent(recent)
            settings.encryptedSeen += recent.map { it.id }
        }
    }

    override fun onDestroy() {
        scope.cancel()
        super.onDestroy()
    }

    private fun notificationManager() = getSystemService(NotificationManager::class.java)

    private fun openApp(): PendingIntent = PendingIntent.getActivity(this, 0,
        Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP), PendingIntent.FLAG_IMMUTABLE)

    private fun progressNotification(mode: Mode, progress: BatchProgress?): Notification {
        val stop = PendingIntent.getService(this, 1, Intent(this, CryptoService::class.java).setAction(ACTION_STOP),
            PendingIntent.FLAG_IMMUTABLE)
        val builder = NotificationCompat.Builder(this, GfgLockApp.CHANNEL_PROGRESS)
            .setSmallIcon(R.drawable.ic_lock)
            .setContentTitle(getString(if (mode == Mode.ENCRYPT) R.string.encrypting else R.string.decrypting))
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setContentIntent(openApp())
            .addAction(0, getString(R.string.stop), stop)
        if (progress == null) return builder.setProgress(0, 0, true).build()
        val fraction = if (progress.size > 0) progress.done.toDouble() / progress.size else 0.0
        val overall = ((progress.index + fraction.coerceIn(0.0, 1.0)) / progress.total * 1000).toInt()
        return builder.setContentText(getString(R.string.file_of, progress.index + 1, progress.total, progress.name))
            .setProgress(1000, overall, false)
            .build()
    }

    private fun doneNotification(mode: Mode, results: List<FileResult>): Notification {
        val done = results.count { it.outcome == Outcome.DONE }
        val title = getString(if (mode == Mode.ENCRYPT) R.string.encrypted_count else R.string.decrypted_count, done, results.size)
        val problems = results.count { it.outcome == Outcome.FAILED }
        return NotificationCompat.Builder(this, GfgLockApp.CHANNEL_DONE)
            .setSmallIcon(R.drawable.ic_lock)
            .setContentTitle(title)
            .setContentText(if (problems > 0) resources.getQuantityString(R.plurals.failed_count, problems, problems) else null)
            .setAutoCancel(true)
            .setContentIntent(openApp())
            .build()
    }

    companion object {
        private const val ACTION_STOP = "io.github.shahfaisalgfg.gfglock.STOP"
        private const val NOTIFICATION_ID = 1
        private const val DONE_ID = 2
        private const val MAX_AWAKE_MS = 6L * 60 * 60 * 1000

        /** Start the batch [BatchHub.submit] took. */
        fun start(context: Context) {
            ContextCompat.startForegroundService(context, Intent(context, CryptoService::class.java))
        }
    }
}
