// Albums.kt - the Pictures, Movies, and Music places: every folder on the phone that holds files of
// that kind, each pictured by its newest one. The grouping is kept apart from Android so it can be
// tested; MediaIndex reads the files from the phone's media index.

package io.github.shahfaisalgfg.gfglock.browse

import io.github.shahfaisalgfg.gfglock.format.FileNames
import java.io.File

/** A file the phone's media index lists. */
data class MediaFile(val path: String, val modifiedMs: Long)

object Albums {
    /** The newest files tried for a folder's picture: a song may have no cover, a picture may be damaged. */
    const val COVERS = 4
    private const val PREFIX = "media:"

    /** The address of the place that shows every folder holding [kind]. */
    fun id(kind: FileKind): String = PREFIX + kind.name

    /** The kind a place's address shows, or null for an ordinary folder's. */
    fun kindOf(id: String): FileKind? = if (id.startsWith(PREFIX)) FileKind.entries.firstOrNull { it.name == id.removePrefix(PREFIX) } else null

    /**
     * The folders holding [files], each with how many it holds and its newest for a picture. Hidden
     * folders are left out unless [showHidden]. Two folders of one name also say which folder they
     * are in; [names] gives a storage's top folder the name people know it by.
     */
    fun of(files: List<MediaFile>, showHidden: Boolean, names: Map<String, String> = emptyMap()): List<Item> {
        val folders = files.sortedByDescending { it.modifiedMs }.groupBy { it.path.substringBeforeLast('/') }
            .filterKeys { showHidden || "/." !in it }
        val shared = folders.keys.groupBy { it.substringAfterLast('/').lowercase() }.filterValues { it.size > 1 }.values.flatten().toSet()
        return folders.map { (path, inside) ->
            val name = path.substringAfterLast('/')
            Item(
                id = File(path).toURI().toString(),
                name = names[path] ?: if (path in shared) path.substringBeforeLast('/').substringAfterLast('/') + "/" + name else name,
                isDir = true,
                size = -1,
                modifiedMs = inside.first().modifiedMs,
                childCount = inside.size,
                covers = covers(inside),
            )
        }
    }

    /** The newest of [files] (newest first) a picture can be made from: an encrypted one never gives one. */
    fun covers(files: List<MediaFile>): List<Item> = files.asSequence().filterNot { FileNames.isEncryptedName(it.path) }.take(COVERS)
        .map { Item(File(it.path).toURI().toString(), it.path.substringAfterLast('/'), false, -1, it.modifiedMs) }.toList()
}
