// Playable.kt - which files Media Downloader's viewer and players can show, and the neighbours they
// step through. Kept apart from Android so it can be tested.

package io.github.shahfaisalgfg.gfglock.browse

import io.github.shahfaisalgfg.gfglock.format.FileNames
import java.util.Locale

object Playable {
    /** How many files go along at most: an intent has room for about a megabyte. */
    const val MOST = 100
    private val KINDS = setOf(FileKind.IMAGE, FileKind.VIDEO, FileKind.AUDIO)

    /** Formats its players have no decoder for. */
    private val OTHERS = setOf("svg", "dng", "wmv", "wma", "mid", "midi", "mpg", "mpeg")

    fun inMediaDownloader(name: String): Boolean = !FileNames.isEncryptedName(name) && FileKind.of(name) in KINDS &&
        name.substringAfterLast('.', "").lowercase(Locale.ROOT) !in OTHERS

    /** The files of [file]'s kind around it in [all], in order: at most [MOST], with [file] among them. */
    fun <T> around(all: List<T>, file: T, name: (T) -> String): List<T> {
        val kind = FileKind.of(name(file))
        val same = all.filter { it == file || (FileKind.of(name(it)) == kind && inMediaDownloader(name(it))) }
        val at = same.indexOf(file)
        if (at < 0) return listOf(file)
        val from = (at - MOST / 2).coerceIn(0, (same.size - MOST).coerceAtLeast(0))
        return same.subList(from, minOf(from + MOST, same.size))
    }
}
