package io.github.shahfaisalgfg.gfglock.browse

import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertTrue

class PlayableTest {
    @Test
    fun `pictures, videos, and songs open in Media Downloader, but not encrypted or unplayable ones`() {
        for (name in listOf("a.jpg", "b.MKV", "c.opus")) assertTrue(Playable.inMediaDownloader(name), name)
        for (name in listOf("a.jpg.gfglock", "b.pdf", "c.svg", "d.wmv", "e.mid", "f")) assertFalse(Playable.inMediaDownloader(name), name)
    }

    @Test
    fun `the neighbours are the ones of its kind, in order, with the file among them`() {
        val all = listOf("1.jpg", "clip.mp4", "2.jpg", "notes.txt", "3.jpg", "4.jpg.gfglock")
        assertEquals(listOf("1.jpg", "2.jpg", "3.jpg"), Playable.around(all, "2.jpg") { it })
        assertEquals(listOf("gone.jpg"), Playable.around(all, "gone.jpg") { it })
    }

    @Test
    fun `a huge folder gives the files nearest`() {
        val all = List(1000) { "%04d.jpg".format(it) }
        val near = Playable.around(all, "0500.jpg") { it }
        assertEquals(Playable.MOST, near.size)
        assertTrue("0500.jpg" in near)
        assertEquals("0000.jpg", Playable.around(all, "0003.jpg") { it }.first())
        assertEquals("0999.jpg", Playable.around(all, "0999.jpg") { it }.last())
        assertEquals(Playable.MOST, Playable.around(all, "0999.jpg") { it }.size)
    }
}
