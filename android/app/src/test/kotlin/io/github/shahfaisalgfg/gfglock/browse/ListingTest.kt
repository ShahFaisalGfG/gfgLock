package io.github.shahfaisalgfg.gfglock.browse

import io.github.shahfaisalgfg.gfglock.format.vault.Entry
import java.io.File
import java.nio.file.Files
import kotlin.test.AfterTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertTrue

class ListingTest {
    private val root: File = Files.createTempDirectory("gfglock-listing").toFile()

    @AfterTest
    fun cleanUp() {
        root.deleteRecursively()
    }

    private fun file(path: String, size: Int = 1, modified: Long = 1_700_000_000_000): File = File(root, path).apply {
        parentFile.mkdirs()
        writeBytes(ByteArray(size))
        setLastModified(modified)
    }

    private fun item(name: String, isDir: Boolean = false, size: Long = 0, modified: Long = 0) =
        Item("file:/x/$name", name, isDir, size, modified)

    @Test
    fun `folders come first, then the chosen order`() {
        val items = listOf(item("b.txt", size = 5, modified = 3), item("A.txt", size = 9, modified = 1), item("zips", isDir = true),
            item("c.txt", size = 1, modified = 2))
        assertEquals(listOf("zips", "A.txt", "b.txt", "c.txt"), Listing.arrange(items, SortBy.NAME, Show.ALL, false).map { it.name })
        assertEquals(listOf("zips", "b.txt", "c.txt", "A.txt"), Listing.arrange(items, SortBy.DATE, Show.ALL, false).map { it.name })
        assertEquals(listOf("zips", "A.txt", "b.txt", "c.txt"), Listing.arrange(items, SortBy.SIZE, Show.ALL, false).map { it.name })
    }

    @Test
    fun `the filter keeps folders, the hidden rule hides dot names, and search matches names`() {
        val items = listOf(item("photo.jpg"), item("photo.jpg.gfglock"), item("old.gfglck"), item(".nomedia"), item(".secret", isDir = true),
            item("Trips", isDir = true))
        assertEquals(listOf("Trips", "photo.jpg"), Listing.arrange(items, SortBy.NAME, Show.NOT_ENCRYPTED, false).map { it.name })
        assertEquals(listOf("Trips", "old.gfglck", "photo.jpg.gfglock"), Listing.arrange(items, SortBy.NAME, Show.ENCRYPTED, false).map { it.name })
        assertEquals(6, Listing.arrange(items, SortBy.NAME, Show.ALL, true).size)
        assertEquals(listOf("photo.jpg", "photo.jpg.gfglock"), Listing.arrange(items, SortBy.NAME, Show.ALL, false, " PHOTO ").map { it.name })
        assertTrue(items[3].hidden)
        assertFalse(items[1].isDir || !items[1].encrypted)
    }

    private val vault = listOf(Entry("Videos", "dir"), Entry("Videos/Trip", "dir"), Entry("Videos/Trip/sea.mp4", "file", "1", 9, 5_000_000),
        Entry("Videos/a.mp4", "file", "2"), Entry("Videos2", "dir"), Entry("Videos2/b.mp4", "file", "3"), Entry("song.mp3", "file", "4"),
        Entry("Thumbs.db", "file", "5", attributes = 2))

    private fun inVault(path: String, deep: Boolean = false, kind: FileKind? = null) = Listing.ofVault(vault, path, deep, kind) { it.path }

    @Test
    fun `a vault's folder shows its own entries, with how many are in each folder`() {
        val top = inVault("")
        assertEquals(listOf("Videos", "Videos2", "song.mp3", "Thumbs.db"), top.map { it.name })
        assertEquals(listOf(2, 1, -1, -1), top.map { it.childCount })
        assertEquals(listOf("song.mp3"), Listing.arrange(top, SortBy.NAME, Show.ALL, false).filter { !it.isDir }.map { it.name })
        assertEquals(Item("Videos/Trip/sea.mp4", "sea.mp4", false, 9, 5), inVault("videos/trip").single())
    }

    @Test
    fun `a kind and a search reach into the folder's own subfolders only`() {
        assertEquals(listOf("sea.mp4", "a.mp4"), inVault("Videos", deep = true, kind = FileKind.VIDEO).map { it.name })
        assertEquals(listOf("sea.mp4", "a.mp4", "b.mp4"), inVault("", deep = true, kind = FileKind.VIDEO).map { it.name })
        assertEquals(8, inVault("", deep = true).size)
    }

    @Test
    fun `what is in a hidden folder is found only when hidden files show`() {
        val entries = listOf(Entry(".secret", "dir"), Entry(".secret/In", "dir"), Entry(".secret/In/a.mp4", "file", "1"), Entry("b.mp4", "file", "2"))
        fun videos(path: String, showHidden: Boolean) =
            Listing.arrange(Listing.ofVault(entries, path, deep = true, FileKind.VIDEO) { it.path }, SortBy.NAME, Show.ALL, showHidden).map { it.name }
        assertEquals(listOf("b.mp4"), videos("", false))
        assertEquals(listOf("a.mp4", "b.mp4"), videos("", true))
        assertEquals(listOf("a.mp4"), videos(".secret", false)) // opened on purpose
    }

    @Test
    fun `chosen folders give their files, each once`() {
        val chosen = vault.filter { it.path in setOf("Videos", "Videos/a.mp4", "song.mp3") }
        assertEquals(listOf("Videos/Trip/sea.mp4", "Videos/a.mp4", "song.mp3"), Listing.filesOf(vault, chosen).map { it.path })
    }

    @Test
    fun `a folder walk takes files to encrypt, or encrypted ones to decrypt`() {
        file("a.txt")
        file("sub/b.jpg")
        file("sub/deeper/c.pdf")
        file("sub/c.pdf.gfglock")
        file("sub/old.gfglck")
        file("sub/.0123456789abcdef.gfgpart")
        file(".hidden/d.txt")
        file("sub/.e.txt")
        val names = { files: List<File> -> files.map { it.relativeTo(root).invariantSeparatorsPath }.sorted() }
        assertEquals(listOf("a.txt", "sub/b.jpg", "sub/deeper/c.pdf"), names(Listing.walk(root, showHidden = false)))
        assertEquals(listOf(".hidden/d.txt", "a.txt", "sub/.e.txt", "sub/b.jpg", "sub/deeper/c.pdf"), names(Listing.walk(root, showHidden = true)))
        assertEquals(listOf("sub/c.pdf.gfglock", "sub/old.gfglck"), names(Listing.walk(root, showHidden = false, encrypted = true)))
    }

    @Test
    fun `a folder walk leaves vaults alone, and a vault is found wherever it is`() {
        file("a.txt")
        file("vaults/Vault 1/vault.gfgv")
        file("vaults/Vault 1/data/ab/abcd")
        file("vaults/notes.txt")
        val names = { files: List<File> -> files.map { it.relativeTo(root).invariantSeparatorsPath }.sorted() }
        assertEquals(listOf("a.txt", "vaults/notes.txt"), names(Listing.walk(root, showHidden = true)))
        assertEquals(emptyList(), Listing.walk(File(root, "vaults/Vault 1"), showHidden = true))
        assertTrue(Listing.holdsVault(root))
        assertTrue(Listing.holdsVault(File(root, "vaults/Vault 1")))
        assertFalse(Listing.holdsVault(File(root, "vaults/Vault 1/data")))
    }

    @Test
    fun `an album shows the files of its kind, encrypted ones too, and nothing else`() {
        file("beach.jpg")
        file("beach.jpg.gfglock")
        file("clip.mp4")
        file("notes.txt")
        file("more/inside.jpg")
        assertEquals(setOf("beach.jpg", "beach.jpg.gfglock"), Listing.ofKind(root, FileKind.IMAGE)!!.map { it.name }.toSet())
        assertEquals(listOf("clip.mp4"), Listing.ofKind(root, FileKind.VIDEO)!!.map { it.name })
        assertEquals(null, Listing.ofKind(File(root, "gone"), FileKind.IMAGE))
    }

    @Test
    fun `links are listed but never followed or walked`() {
        file("real/inside.txt")
        val link = File(root, "link")
        val made = runCatching { Files.createSymbolicLink(link.toPath(), File(root, "real").toPath()) }.isSuccess
        if (!made) return // creating links needs a privilege on some systems; nothing to check then
        assertEquals(listOf("real/inside.txt"), Listing.walk(root, showHidden = false).map { it.relativeTo(root).invariantSeparatorsPath })
        assertFalse(Listing.item(link).isDir)
        assertEquals(listOf("inside.txt"), Listing.search(root, "inside", subfolders = true, showHidden = false).map { it.name })
    }

    @Test
    fun `search looks into subfolders only when asked, and stops at its limit`() {
        file("Notes.txt")
        file("deep/notes-2.txt")
        file(".private/notes-3.txt")
        assertEquals(listOf("Notes.txt"), Listing.search(root, "notes", subfolders = false, showHidden = false).map { it.name })
        assertEquals(listOf("Notes.txt", "notes-2.txt"), Listing.search(root, "notes", subfolders = true, showHidden = false).map { it.name })
        assertEquals(3, Listing.search(root, "notes", subfolders = true, showHidden = true).size)
        assertEquals(1, Listing.search(root, "notes", subfolders = true, showHidden = true, limit = 1).size)
        assertEquals(emptyList(), Listing.search(root, "  ", subfolders = true, showHidden = true))
    }

    @Test
    fun `deleting a folder takes everything in it`() {
        file("trash/a.txt")
        file("trash/sub/b.txt")
        val gone = ArrayList<String>()
        assertTrue(Listing.deleteTree(File(root, "trash")) { gone.add(it.name) })
        assertFalse(File(root, "trash").exists())
        assertEquals(setOf("a.txt", "b.txt", "sub", "trash"), gone.toSet())
    }

    @Test
    fun `apps' own folders are recognised`() {
        assertTrue(Listing.isAppPrivate("/storage/emulated/0/Android/data"))
        assertTrue(Listing.isAppPrivate("/storage/emulated/0/Android/obb/com.game"))
        assertFalse(Listing.isAppPrivate("/storage/emulated/0/Android/media"))
        assertFalse(Listing.isAppPrivate("/storage/emulated/0/Download/data"))
    }
}
