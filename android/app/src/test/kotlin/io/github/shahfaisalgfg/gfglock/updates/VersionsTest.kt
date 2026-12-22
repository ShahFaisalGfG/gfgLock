package io.github.shahfaisalgfg.gfglock.updates

import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertNull

class VersionsTest {
    @Test
    fun theNewestAndroidReleaseWins() {
        assertEquals("1.10.0", Versions.newer(listOf("android-v1.2.0", "android-v1.10.0", "android-v1.9.9"), "1.2.0"))
    }

    @Test
    fun theDesktopReleasesAreNotForThePhone() {
        assertNull(Versions.newer(listOf("v3.2.2", "v3.2.1"), "0.1.0"))
    }

    @Test
    fun theSameOrAnOlderVersionIsNoUpdate() {
        assertNull(Versions.newer(listOf("android-v1.0.0", "android-v0.9.0"), "1.0.0"))
        assertNull(Versions.newer(emptyList(), "1.0.0"))
    }

    @Test
    fun oddTagsAreSkipped() {
        assertEquals("1.0.1", Versions.newer(listOf("android-v2", "android-v2.0.0-beta", "android-v../../x", "android-v999999.0.0", "android-v1.0.1"), "1.0.0"))
    }
}
