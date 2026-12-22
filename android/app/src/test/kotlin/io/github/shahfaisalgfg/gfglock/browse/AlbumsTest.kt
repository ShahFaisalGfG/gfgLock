package io.github.shahfaisalgfg.gfglock.browse

import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertTrue

class AlbumsTest {
    private val files = listOf(
        MediaFile("/storage/emulated/0/DCIM/Camera/old.jpg", 100),
        MediaFile("/storage/emulated/0/DCIM/Camera/new.jpg", 300),
        MediaFile("/storage/emulated/0/Pictures/Screenshots/shot.png", 200),
        MediaFile("/storage/emulated/0/root.jpg", 50),
        MediaFile("/storage/emulated/0/.thumbs/hidden.jpg", 400),
    )

    @Test
    fun `each folder shows its newest file and how many it holds`() {
        val albums = Albums.of(files, showHidden = false, names = mapOf("/storage/emulated/0" to "Phone")).associateBy { it.name }
        assertEquals(setOf("Camera", "Screenshots", "Phone"), albums.keys)
        val camera = albums.getValue("Camera")
        assertTrue(camera.isDir)
        assertEquals(2, camera.childCount)
        assertEquals(300, camera.modifiedMs)
        assertEquals(listOf("new.jpg", "old.jpg"), camera.covers.map { it.name })
        assertEquals(4, Albums.of(files, showHidden = true).size)
    }

    @Test
    fun `an encrypted file counts but is never the picture`() {
        val album = Albums.of(listOf(MediaFile("/s/P/a.jpg.gfglock", 900), MediaFile("/s/P/b.jpg", 100)), showHidden = false).single()
        assertEquals(2, album.childCount)
        assertEquals(listOf("b.jpg"), album.covers.map { it.name })
        assertEquals(emptyList(), Albums.of(listOf(MediaFile("/s/P/a.jpg.gfglock", 1)), showHidden = false).single().covers)
    }

    @Test
    fun `folders of one name say where they are, and covers stop at a few`() {
        val names = Albums.of(listOf(MediaFile("/s/Trip/Sent/a.jpg", 1), MediaFile("/s/Work/sent/b.jpg", 2)), showHidden = false).map { it.name }
        assertEquals(setOf("Trip/Sent", "Work/sent"), names.toSet())
        assertEquals(Albums.COVERS, Albums.covers(List(20) { MediaFile("/s/P/$it.jpg", it.toLong()) }).size)
    }

    @Test
    fun `an address says which kind a place shows`() {
        assertEquals(FileKind.VIDEO, Albums.kindOf(Albums.id(FileKind.VIDEO)))
        assertEquals(null, Albums.kindOf("file:/storage/emulated/0/"))
        assertEquals(null, Albums.kindOf("media:NOPE"))
    }
}
