// AppUpdates.kt - the update check, the app's only connection: it asks GitHub for the project's
// releases when the user taps Check for updates. Nothing is downloaded; a new version opens in the browser.
// A copy installed by Google Play makes no connection: Play updates it, so the button opens its page there.

package io.github.shahfaisalgfg.gfglock.updates

import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import io.github.shahfaisalgfg.gfglock.BuildConfig
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONException
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL

/** Where the update check stands. */
sealed interface UpdateState {
    data object Idle : UpdateState
    data object Checking : UpdateState
    data object UpToDate : UpdateState
    data object Failed : UpdateState
    data class Available(val version: String) : UpdateState
}

object AppUpdates {
    const val REPO_URL = "https://github.com/ShahFaisalGfG/gfgLock"
    private const val RELEASES = "https://api.github.com/repos/ShahFaisalGfG/gfgLock/releases?per_page=100"
    private const val TIMEOUT_MS = 15_000
    private const val MAX_BYTES = 8 * 1024 * 1024

    /** The app's page in the Play Store. */
    const val PLAY_PAGE = "https://play.google.com/store/apps/details?id=io.github.shahfaisalgfg.gfglock"
    private const val PLAY_STORE = "com.android.vending"

    /** Whether Google Play installed this copy; Play's rules then leave every update to it. */
    fun fromPlay(context: Context): Boolean = try {
        val packages = context.packageManager
        PLAY_STORE == if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            packages.getInstallSourceInfo(context.packageName).installingPackageName
        } else {
            @Suppress("DEPRECATION") packages.getInstallerPackageName(context.packageName)
        }
    } catch (_: PackageManager.NameNotFoundException) {
        false
    }

    /** The page of a released [version]. */
    fun releasePage(version: String) = "$REPO_URL/releases/tag/${Versions.TAG_PREFIX}$version"

    /** Ask GitHub whether a newer version is out. */
    suspend fun check(): UpdateState = withContext(Dispatchers.IO) {
        try {
            Versions.newer(releaseTags(fetch()), BuildConfig.VERSION_NAME)?.let(UpdateState::Available) ?: UpdateState.UpToDate
        } catch (error: IOException) {
            UpdateState.Failed
        } catch (error: JSONException) {
            UpdateState.Failed
        }
    }

    private fun releaseTags(json: String): List<String> {
        val releases = JSONArray(json)
        return (0 until releases.length()).map(releases::getJSONObject)
            .filterNot { it.optBoolean("draft") || it.optBoolean("prerelease") }.map { it.getString("tag_name") }
    }

    /** The request carries the app's name and version only: Android's own User-Agent would name the phone's model. */
    private fun fetch(): String {
        val connection = URL(RELEASES).openConnection() as HttpURLConnection
        try {
            connection.connectTimeout = TIMEOUT_MS
            connection.readTimeout = TIMEOUT_MS
            connection.setRequestProperty("User-Agent", "gfgLock/${BuildConfig.VERSION_NAME}")
            connection.setRequestProperty("Accept", "application/vnd.github+json")
            if (connection.responseCode != HttpURLConnection.HTTP_OK) throw IOException("GitHub answered ${connection.responseCode}")
            return connection.inputStream.use { input ->
                val data = ByteArrayOutputStream()
                val buffer = ByteArray(DEFAULT_BUFFER_SIZE)
                while (true) {
                    val read = input.read(buffer)
                    if (read < 0) break
                    data.write(buffer, 0, read)
                    if (data.size() > MAX_BYTES) throw IOException("The answer is too long")
                }
                data.toString("UTF-8")
            }
        } finally {
            connection.disconnect()
        }
    }
}
