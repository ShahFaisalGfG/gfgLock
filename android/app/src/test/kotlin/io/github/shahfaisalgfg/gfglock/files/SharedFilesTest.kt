package io.github.shahfaisalgfg.gfglock.files

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** The path of a shared file, from what its open descriptor points at. */
class SharedFilesTest {
    @Test
    fun aDescriptorsPathIsTheOneAppsUse() {
        assertEquals("/storage/emulated/0/Download/a.pdf", SharedFiles.storagePath("/storage/emulated/0/Download/a.pdf"))
        assertEquals("/storage/emulated/0/Download/a.pdf", SharedFiles.storagePath("/data/media/0/Download/a.pdf"))
        assertEquals("/storage/emulated/0/DCIM/b.jpg", SharedFiles.storagePath("/mnt/user/0/emulated/0/DCIM/b.jpg"))
        assertEquals("/storage/emulated/0/DCIM/b.jpg", SharedFiles.storagePath("/mnt/pass_through/0/emulated/0/DCIM/b.jpg"))
        assertEquals("/storage/1A2B-3C4D/c.txt", SharedFiles.storagePath("/mnt/media_rw/1A2B-3C4D/c.txt"))
    }

    @Test
    fun anythingElseHasNoPath() {
        for (link in listOf("pipe:[1234]", "/data/user/0/com.other.app/cache/a.pdf", "/data/media/Download/a.pdf",
            "/storage/emulated/0/a.pdf (deleted)", "/storage/emulated/0/../secret", "")) {
            assertNull(link, SharedFiles.storagePath(link))
        }
    }
}
