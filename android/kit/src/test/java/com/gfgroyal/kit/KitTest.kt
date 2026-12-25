package com.gfgroyal.kit

import androidx.compose.ui.graphics.Color
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** The kit's promises: readable text for both brands in both themes, and the right fallbacks. */
class KitTest {
    private val brands = mapOf("Rose" to Brand.Rose, "Blue" to Brand.Blue)
    private val white = Color(0xFFFFFFFF)
    private val black = Color(0xFF000000)

    private fun assertReadable(what: String, text: Color, background: Color) {
        val ratio = contrast(text, background)
        assertTrue("$what: contrast ${"%.2f".format(ratio)} is under 4.5", ratio >= 4.5)
    }

    @Test
    fun textOnSurfacesIsReadable() {
        for ((name, brand) in brands) for (dark in listOf(false, true)) {
            val s = colorSchemeFor(brand, dark)
            val theme = "$name ${if (dark) "dark" else "light"}"
            val surfaces = mapOf(
                "surface" to s.surface, "background" to s.background, "lowest" to s.surfaceContainerLowest,
                "low" to s.surfaceContainerLow, "container" to s.surfaceContainer, "high" to s.surfaceContainerHigh,
                "highest" to s.surfaceContainerHighest,
            )
            for ((where, surface) in surfaces) {
                assertReadable("$theme onSurface on $where", s.onSurface, surface)
                assertReadable("$theme onSurfaceVariant on $where", s.onSurfaceVariant, surface)
                assertReadable("$theme primary on $where", s.primary, surface)
            }
            assertReadable("$theme onPrimary", s.onPrimary, s.primary)
            assertReadable("$theme onPrimaryContainer", s.onPrimaryContainer, s.primaryContainer)
            assertReadable("$theme onSecondaryContainer", s.onSecondaryContainer, s.secondaryContainer)
            assertReadable("$theme onTertiaryContainer", s.onTertiaryContainer, s.tertiaryContainer)
            assertReadable("$theme onError", s.onError, s.error)
            assertReadable("$theme inverseOnSurface", s.inverseOnSurface, s.inverseSurface)
        }
    }

    @Test
    fun barsLeaveOnTheWayDownAndComeBackOnTheWayUp() {
        val bars = HidingBars(hideAfter = 60f, showAfter = 30f)
        repeat(3) { bars.scrolled(20f) }
        assertFalse("a small move keeps them", bars.hidden)
        bars.scrolled(1f)
        assertTrue(bars.hidden)
        bars.scrolled(-20f)
        bars.scrolled(5f) // a finger that trembles starts the way up again
        bars.scrolled(-20f)
        assertTrue(bars.hidden)
        bars.scrolled(-11f)
        assertFalse(bars.hidden)
        bars.scrolled(100f)
        bars.pinned = true
        assertFalse("a screen reader keeps them", bars.hidden)
        bars.scrolled(100f)
        assertFalse(bars.hidden)
    }

    /** Glass shows blurred content through its tint: text must hold whether that content is white or black. */
    @Test
    fun textOnGlassIsReadableOverAnyContent() {
        for ((name, brand) in brands) for (dark in listOf(false, true)) {
            val s = colorSchemeFor(brand, dark)
            val c = gfgColorsFor(brand, s, dark)
            val theme = "$name ${if (dark) "dark" else "light"}"
            for ((behind, content) in mapOf("white" to white, "black" to black, "the aurora" to c.auroraA, "the second hue" to c.auroraB)) {
                val glass = over(c.glass, content)
                assertReadable("$theme onSurface on glass over $behind", s.onSurface, glass)
                assertReadable("$theme onSurfaceVariant on glass over $behind", s.onSurfaceVariant, glass)
            }
            assertReadable("$theme onSurface on solid glass", s.onSurface, c.glassSolid)
            assertReadable("$theme onSurfaceVariant on solid glass", s.onSurfaceVariant, c.glassSolid)
            assertReadable("$theme primaryContainer text in the nav bar", s.onPrimaryContainer, s.primaryContainer)
        }
    }

    /** The hero card's gradient keeps white text readable from one end to the other. */
    @Test
    fun textOnTheHeroCardIsReadable() {
        for ((name, brand) in brands) {
            val c = gfgColorsFor(brand, colorSchemeFor(brand, false), false)
            for (step in 0..10) {
                assertReadable("$name hero at ${step * 10}%", c.onHero, mix(c.heroStart, c.heroEnd, step / 10f))
            }
            // The hero's white button carries the brand colour as its text.
            assertReadable("$name hero button", c.heroStart, white)
        }
    }

    @Test
    fun effectsFallBackBelowAndroid12OnLowRamWithAnimationsOffAndWhenForced() {
        assertEquals(Effects(blur = true, motion = true), chooseEffects(35, lowRam = false, animationsOn = true, forceSimple = false))
        assertEquals(Effects(blur = true, motion = true), chooseEffects(31, lowRam = false, animationsOn = true, forceSimple = false))
        assertEquals(Effects(blur = false, motion = true), chooseEffects(30, lowRam = false, animationsOn = true, forceSimple = false))
        assertEquals(Effects(blur = false, motion = true), chooseEffects(26, lowRam = false, animationsOn = true, forceSimple = false))
        assertEquals(Effects(blur = false, motion = true), chooseEffects(35, lowRam = true, animationsOn = true, forceSimple = false))
        assertEquals(Effects(blur = false, motion = false), chooseEffects(35, lowRam = false, animationsOn = false, forceSimple = false))
        assertEquals(Effects(blur = false, motion = false), chooseEffects(35, lowRam = false, animationsOn = true, forceSimple = true))
    }

    @Test
    fun contrastMatchesWcag() {
        assertEquals(21.0, contrast(white, black), 0.01)
        assertEquals(1.0, contrast(white, white), 0.001)
        assertEquals(4.48, contrast(Color(0xFF777777), white), 0.02)
    }
}
