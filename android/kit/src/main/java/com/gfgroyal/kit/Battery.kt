package com.gfgroyal.kit

import android.annotation.SuppressLint
import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.PowerManager
import android.provider.Settings

/** Whether the owner lets this app run without Android's battery saving, which can stop it once it leaves the screen. */
fun runsFreely(context: Context): Boolean =
    context.getSystemService(PowerManager::class.java).isIgnoringBatteryOptimizations(context.packageName)

/**
 * Change that: Android asks the owner to allow it, or shows its list when it is already [allowed], as only
 * the owner may put an app back. The app's manifest names REQUEST_IGNORE_BATTERY_OPTIMIZATIONS.
 */
@SuppressLint("BatteryLife") // both apps work for long in the background: downloads, and files read from an open vault
fun openBatterySettings(context: Context, allowed: Boolean) {
    val app = Uri.parse("package:${context.packageName}")
    val first = if (allowed) Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS)
    else Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, app)
    // Some phones leave a page out; the app's own page in Android's settings is always there.
    for (intent in listOf(first, Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, app))) {
        try {
            return context.startActivity(intent)
        } catch (error: ActivityNotFoundException) {
            continue
        } catch (error: SecurityException) {
            continue
        }
    }
}
