// Opener.kt - opening a file in the app the user chose for its type in gfgLock (Media Downloader's viewer
// and players among the choices for pictures, videos, and songs); and web pages in the browser.

package io.github.shahfaisalgfg.gfglock.ui

import android.content.ActivityNotFoundException
import android.content.ClipData
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.drawable.Drawable
import android.net.Uri
import androidx.core.net.toUri
import io.github.shahfaisalgfg.gfglock.Settings
import io.github.shahfaisalgfg.gfglock.browse.FileKind
import io.github.shahfaisalgfg.gfglock.browse.OpenType
import io.github.shahfaisalgfg.gfglock.browse.Playable
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/** A file as another app can read it and, when [writable], change it. */
class OpenFile(val uri: Uri, val name: String, val writable: Boolean = false)

/** An app that opens files, known by its [key]: a package for Media Downloader's players, an activity for the rest. */
class OpenerApp(val key: String, val packageName: String, val label: String, val icon: Drawable)

/**
 * A question for [OpenWithSheet]: which app opens files of this [type]; [file] then opens in it, with [all] around it.
 * [once] when the user asked for another app this time, which leaves the one chosen for the type alone.
 */
class OpenRequest(
    val type: String,
    val file: OpenFile? = null,
    val all: List<OpenFile> = emptyList(),
    val keepReading: Boolean = false,
    val once: Boolean = false,
) {
    /** The name to look up apps for. */
    val name: String get() = file?.name ?: OpenType.example(type)
}

object Opener {
    private val question = MutableStateFlow<OpenRequest?>(null)

    /** The question waiting for the user, or null. */
    val asking: StateFlow<OpenRequest?> = question.asStateFlow()

    fun ask(request: OpenRequest?) {
        question.value = request
    }

    /** Media Downloader's contract (its OpenActivity): the file as data, its neighbours as clip data, their names in order. */
    private const val ACTION = "com.gfgroyal.mediadownloader.action.OPEN"
    private const val EXTRA_NAMES = "names"

    // The release build, then the one under development.
    private val PLAYERS = listOf("com.gfgroyal.mediadownloader", "com.gfgroyal.mediadownloader.debug")

    /**
     * Open [file], or ask which app should; false when no app can. [all] are the files around it, which
     * Media Downloader steps through. With [keepReading] a song plays on after gfgLock's screen has gone.
     */
    fun open(context: Context, file: OpenFile, all: List<OpenFile> = listOf(file), keepReading: Boolean = false): Boolean {
        val request = OpenRequest(OpenType.of(file.name), file, all, keepReading)
        val apps = apps(context, file.name)
        val chosen = Settings(context).openers[request.type]
        val app = apps.firstOrNull { it.key == chosen } ?: apps.singleOrNull()
        return when {
            app != null && openIn(context, app, request) -> true
            apps.isEmpty() -> start(context, view(file))
            else -> {
                ask(request)
                true
            }
        }
    }

    /** Ask which app opens [file] this time, whichever one its type has; false when no app can. */
    fun openWith(context: Context, file: OpenFile, all: List<OpenFile> = listOf(file), keepReading: Boolean = false): Boolean {
        if (apps(context, file.name).isEmpty()) return false
        ask(OpenRequest(OpenType.of(file.name), file, all, keepReading, once = true))
        return true
    }

    /** Open the file of [request] in [app]; false when it can't be started. */
    fun openIn(context: Context, app: OpenerApp, request: OpenRequest): Boolean {
        val file = request.file ?: return false
        if (app.key in PLAYERS) return play(context, app.key, file, request.all, request.keepReading)
        if (request.keepReading && request.type == OpenType.MUSIC) {
            context.grantUriPermission(app.packageName, file.uri, Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
        return start(context, view(file).setComponent(ComponentName.unflattenFromString(app.key)))
    }

    /** The apps that open a file called [name]: Media Downloader first, then in order of their names. */
    fun apps(context: Context, name: String): List<OpenerApp> {
        val packages = context.packageManager
        val players = PLAYERS.filter { Playable.inMediaDownloader(name) }.mapNotNull { player ->
            try {
                packages.getApplicationInfo(player, 0).let { OpenerApp(player, player, it.loadLabel(packages).toString(), it.loadIcon(packages)) }
            } catch (error: PackageManager.NameNotFoundException) {
                null
            }
        }
        val view = Intent(Intent.ACTION_VIEW).setDataAndType("content://${context.packageName}/file".toUri(), mimeOf(name))
        val others = packages.queryIntentActivities(view, PackageManager.MATCH_DEFAULT_ONLY).map { it.activityInfo }
            .filter { it.exported && it.packageName != context.packageName && it.packageName !in PLAYERS }
            .map { OpenerApp(ComponentName(it.packageName, it.name).flattenToShortString(), it.packageName, it.loadLabel(packages).toString(), it.loadIcon(packages)) }
        return players + others.sortedBy { it.label.lowercase() }
    }

    private fun view(file: OpenFile) =
        Intent(Intent.ACTION_VIEW).setDataAndType(file.uri, mimeOf(file.name)).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or
            if (file.writable) Intent.FLAG_GRANT_WRITE_URI_PERMISSION else 0)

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
        if (keepReading && FileKind.of(file.name) == FileKind.AUDIO) {
            queue.forEach { context.grantUriPermission(player, it.uri, Intent.FLAG_GRANT_READ_URI_PERMISSION) }
        }
        return start(context, intent)
    }

    private fun start(context: Context, intent: Intent): Boolean = try {
        context.startActivity(intent)
        true
    } catch (error: ActivityNotFoundException) {
        false
    } catch (error: SecurityException) { // an app that answers but may not be started
        false
    }
}
