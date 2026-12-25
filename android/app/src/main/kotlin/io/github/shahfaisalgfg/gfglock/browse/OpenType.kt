// OpenType.kt - what one of gfgLock's default apps is chosen for: all videos, all music, all pictures,
// or the files with one ending, as an app for PDFs rarely opens spreadsheets too.

package io.github.shahfaisalgfg.gfglock.browse

import java.util.Locale

object OpenType {
    const val VIDEOS = "videos"
    const val MUSIC = "music"
    const val PICTURES = "pictures"

    /** The type of the file called [name]: one of the three above, or its ending (".pdf"; "." without one). */
    fun of(name: String): String = when (FileKind.of(name)) {
        FileKind.VIDEO -> VIDEOS
        FileKind.AUDIO -> MUSIC
        FileKind.IMAGE -> PICTURES
        else -> "." + name.substringAfterLast('.', "").lowercase(Locale.ROOT)
    }

    /** The name of a common file of this [type], to look up the apps for it. */
    fun example(type: String): String = when (type) {
        VIDEOS -> "file.mp4"
        MUSIC -> "file.mp3"
        PICTURES -> "file.jpg"
        else -> "file$type"
    }
}
