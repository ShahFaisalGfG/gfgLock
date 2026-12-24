// NativeArgon2Test.kt - on a device or emulator: the native Argon2id gives the desktop's keys, and
// how long the desktop's default cost (256 MiB, 3 passes, 4 lanes) takes there.
//
//   ./gradlew :argon2:connectedDebugAndroidTest
// The timings go to logcat under the tag gfgArgon2.

package io.github.shahfaisalgfg.gfglock.argon2

import android.os.SystemClock
import android.util.Log
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import io.github.shahfaisalgfg.gfglock.format.KdfParams
import io.github.shahfaisalgfg.gfglock.format.passwordBytes
import org.json.JSONObject
import org.junit.Assert.assertArrayEquals
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class NativeArgon2Test {
    private val vectors: JSONObject by lazy {
        val assets = InstrumentationRegistry.getInstrumentation().context.assets
        JSONObject(assets.open("vectors/kdf.json").bufferedReader().readText())
    }

    private fun hex(text: String): ByteArray = ByteArray(text.length / 2) { text.substring(2 * it, 2 * it + 2).toInt(16).toByte() }

    @Test
    fun keysMatchTheDesktop() {
        val cases = vectors.getJSONArray("argon2id")
        for (i in 0 until cases.length()) {
            val case = cases.getJSONObject(i)
            val kdf = case.getJSONObject("kdf")
            val params = KdfParams(kdf.getInt("memory_kib"), kdf.getInt("iterations"), kdf.getInt("lanes"))
            for (threads in listOf(1, 4)) {
                val key = NativeArgon2(threads).derive(passwordBytes(case.getString("password")), hex(case.getString("salt")), params)
                assertArrayEquals("$params with $threads threads", hex(case.getString("key")), key)
            }
        }
    }

    @Test
    fun timeTheDefaultCost() {
        val salt = ByteArray(16) { it.toByte() }
        for (threads in listOf(1, 4)) {
            val times = (1..3).map {
                val start = SystemClock.elapsedRealtime()
                NativeArgon2(threads).derive("timing".toByteArray(), salt, KdfParams.DEFAULT)
                SystemClock.elapsedRealtime() - start
            }
            Log.i("gfgArgon2", "Argon2id 256 MiB x3 x4 lanes, $threads threads: ${times.joinToString()} ms")
        }
    }
}
