// OpenTypeTest.kt - which files share a default app.

package io.github.shahfaisalgfg.gfglock.browse

import org.junit.Assert.assertEquals
import org.junit.Test

class OpenTypeTest {
    @Test
    fun mediaSharesOneAppPerKindAndOtherFilesOnePerEnding() {
        assertEquals(OpenType.VIDEOS, OpenType.of("trip.MKV"))
        assertEquals(OpenType.MUSIC, OpenType.of("song.opus"))
        assertEquals(OpenType.PICTURES, OpenType.of("cat.webp"))
        assertEquals(".pdf", OpenType.of("Bill.PDF"))
        assertEquals(".docx", OpenType.of("a.b.docx"))
        assertEquals(".", OpenType.of("README"))
    }

    @Test
    fun anExampleHasItsOwnType() {
        for (name in listOf("a.mp4", "a.mp3", "a.png", "a.pdf", "a")) assertEquals(name, OpenType.of(name), OpenType.of(OpenType.example(OpenType.of(name))))
    }
}
