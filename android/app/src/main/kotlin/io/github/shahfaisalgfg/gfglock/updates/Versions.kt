// Versions.kt - which of the project's release tags is a newer gfgLock for Android.

package io.github.shahfaisalgfg.gfglock.updates

object Versions {
    /** Android releases are tagged "android-v1.2.3"; the desktop's "v1.2.3" tags are not for this app. */
    const val TAG_PREFIX = "android-v"

    private val VERSION = Regex("""(\d{1,5})\.(\d{1,5})\.(\d{1,5})""")

    /** The newest version among [tags] that is newer than [current], or null. */
    fun newer(tags: List<String>, current: String): String? {
        val own = parse(current) ?: return null
        return tags.filter { it.startsWith(TAG_PREFIX) }.map { it.removePrefix(TAG_PREFIX) }
            .mapNotNull { name -> parse(name)?.let { it to name } }
            .filter { (version, _) -> ORDER.compare(version, own) > 0 }
            .maxWithOrNull(compareBy(ORDER) { it.first })?.second
    }

    private val ORDER = compareBy<List<Int>>({ it[0] }, { it[1] }, { it[2] })

    private fun parse(text: String): List<Int>? = VERSION.matchEntire(text)?.groupValues?.drop(1)?.map(String::toInt)
}
