package com.gfgroyal.kit

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Which frame of a video becomes its picture: not the logo or black screen it opens with. */
class FilePicturesTest {
    private val black = IntArray(100)
    private val logo = IntArray(100) { if (it < 10) 80 else 240 }
    private val scene = IntArray(100) { it * 2 }

    private fun chosen(frames: Map<Long, IntArray>, length: Long = 100): Pair<IntArray?, List<Long>> {
        val asked = mutableListOf<Long>()
        return bestFrame(length, { at -> asked += at; frames[at] }, ::detail) to asked
    }

    @Test
    fun aFlatPictureHasLessToSeeThanAScene() {
        assertEquals(0.0, detail(black), 0.0)
        assertEquals(0.0, detail(IntArray(0)), 0.0)
        assertTrue(detail(logo) < 0.2 && detail(scene) > 0.5)
    }

    @Test
    fun aLogoAndABlackScreenArePassedOver() {
        assertEquals(scene to listOf(20L, 35L, 50L), chosen(mapOf(20L to logo, 35L to black, 50L to scene, 65L to scene)))
    }

    @Test
    fun theBestFrameIsShownWhenNoneHasMuchToSee() {
        assertEquals(logo to listOf(20L, 35L, 50L, 65L, 10L), chosen(mapOf(20L to black, 35L to logo)))
    }

    @Test
    fun aVideoOfUnknownLengthOrThatCantSeekShowsItsFirstFrame() {
        assertEquals(logo to listOf(0L), chosen(mapOf(0L to logo), length = 0))
        assertEquals(logo, chosen(mapOf(0L to logo)).first)
        assertNull(chosen(emptyMap()).first)
    }

    @Test
    fun aPictureIsReadNoSmallerThanAskedFor() {
        assertEquals(1, sampleSize(500, 400, 256))
        assertEquals(4, sampleSize(4000, 1100, 256))
    }
}
