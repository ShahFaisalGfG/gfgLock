// Opener.kt - opening a file in another app: pictures, videos, and songs in Media Downloader's viewer
// and players when it is installed, everything else (and those, without it) in the phone's default app;
// and web pages in the browser.

package io.github.shahfaisalgfg.gfglock.ui

import android.content.ActivityNotFoundException
import android.content.ClipData
import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.core.net.toUri
import io.github.shahfaisalgfg.gfglock.browse.FileKind
import io.github.shahfaisalgfg.gfglock.browse.Playable

/** A file as another app can read it. */
class OpenFile(val uri: Uri, val name: String)

object Opener {
    /** Media Downloader's contract (its OpenActivity): the file as data, its neighbours as clip data, their names in order. */
    private const val ACTION = "com.gfgroyal.mediadownloader.action.OPEN"
    private const val EXTRA_NAMES = "names"

    // The release build, then the one under development.
    private val PLAYERS = listOf("com.gfgroyal.mediadownloader", "com.gfgroyal.mediadownloader.debug")

    /**
     * Open [file]; false when no app can. [all] are the files around it, which the viewer and players
     * step through. With [keepReading] a song plays on from them after gfgLock's screen has gone.
     */
    fun open(context: Context, file: OpenFile, all: List<OpenFile> = listOf(file), keepReading: Boolean = false): Boolean {
        if (Playable.inMediaDownloader(file.name) && PLAYERS.any { play(context, it, file, all, keepReading) }) return true
        val view = Intent(Intent.ACTION_VIEW).setDataAndType(file.uri, mimeOf(file.name)).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        return start(context, view)
    }

    /** Open a web page in the browser; false when there is none. */
    fun browse(context: Context, url: String): Boolean = start(context, Intent(Intent.ACTION_VIEW, url.toUri()))

    private fun play(context: Context, player: String, file: OpenFile, all: List<OpenFile>, keepReading: Boolean): Boolean {
        val queue = Playable.around(all, file, OpenFile::name)
        val clip = ClipData.newRawUri(null, queue.first().uri)
        queue.drop(1).forEach { clip.addItem(ClipData.Item(it.uri)) }
        val intent = Intent(ACTION).setPackage(player).setDataAndType(file.uri, mimeOf(file.name))
            .putStringArrayListExtra(EXTRA_NAMES, ArrayList(queue.map { it.name })).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        intent.clipData = clip
        // Permission that comes with the intent ends with the screen it opens; music plays on without one.
        if (keepReading && FileKind.of(file.name) == FileKind.AUDIO && installed(context, player)) {
            queue.forEach { context.grantUriPermission(player, it.uri, Intent.FLAG_GRANT_READ_URI_PERMISSION) }
        }
        return start(context, intent)
    }

    private fun installed(context: Context, name: String): Boolean = runCatching { context.packageManager.getPackageInfo(name, 0) }.isSuccess

    private fun start(context: Context, intent: Intent): Boolean = try {
        context.startActivity(intent)
        true
    } catch (error: ActivityNotFoundException) {
        false
    } catch (error: SecurityException) { // an app that answers but may not be started
        false
    }
}
