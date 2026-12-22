package io.github.shahfaisalgfg.gfglock.browse

import org.junit.Assert.assertEquals
import org.junit.Test

class FileKindTest {
    @Test
    fun aNameSaysItsKind() {
        val kinds = mapOf("App.apk" to FileKind.APP, "game.XAPK" to FileKind.APP_BUNDLE, "a.b.PDF" to FileKind.PDF, "photo.jpeg" to FileKind.IMAGE,
            "clip.mkv" to FileKind.VIDEO, "song.opus" to FileKind.AUDIO, "notes.txt" to FileKind.DOCUMENT, "backup.7z" to FileKind.ARCHIVE,
            "README" to FileKind.OTHER, ".apk" to FileKind.APP, "x.unknown" to FileKind.OTHER)
        for ((name, kind) in kinds) assertEquals(name, kind, FileKind.of(name))
    }

    @Test
    fun anEncryptedFileIsTheKindItWas() {
        assertEquals(FileKind.IMAGE, FileKind.of("photo.jpg.gfglock"))
        assertEquals(FileKind.APP, FileKind.of("App.apk.gfgcha"))
        assertEquals(FileKind.OTHER, FileKind.of("old.gfglck"))
    }

    @Test
    fun aFolderIsAFolderWhateverItsName() {
        assertEquals(FileKind.FOLDER, FileKind.of(Item("file:/x", "Photos.zip", isDir = true, size = -1, modifiedMs = 0)))
    }
}
