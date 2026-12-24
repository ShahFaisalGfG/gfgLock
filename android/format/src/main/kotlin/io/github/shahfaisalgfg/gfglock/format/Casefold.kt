// Casefold.kt - Python's str.casefold(), which a vault's index uses to compare paths without case.
//
// Java has no full case folding ("ß" folds to "ss", Cherokee to upper case), and an Android
// release's Unicode tables differ from the desktop's, so the table comes from the desktop's Python:
// scripts/make_test_vectors.py writes casefold.txt (one line per code point that folds to something
// else: the code point, then what it folds to, in hex). Two names the desktop treats as one name
// must be one name here too, or a vault written here would hide a file from the desktop.

package io.github.shahfaisalgfg.gfglock.format

internal object Casefold {
    // An absolute path: a release build's R8 may move this class to another package.
    private const val RESOURCE = "/io/github/shahfaisalgfg/gfglock/format/casefold.txt"
    private val table: Map<Int, String> by lazy(::load)

    /** The text as Python's str.casefold() gives it. */
    fun fold(text: String): String {
        val out = StringBuilder(text.length)
        var i = 0
        while (i < text.length) {
            val cp = text.codePointAt(i)
            val folded = table[cp]
            if (folded != null) out.append(folded) else out.appendCodePoint(cp)
            i += Character.charCount(cp)
        }
        return out.toString()
    }

    private fun load(): Map<Int, String> {
        val stream = Casefold::class.java.getResourceAsStream(RESOURCE)
            ?: throw IllegalStateException("$RESOURCE is missing from the :format resources")
        val map = HashMap<Int, String>(2048)
        stream.bufferedReader(Charsets.US_ASCII).useLines { lines ->
            for (line in lines) {
                if (line.isBlank() || line.startsWith("#")) continue
                val parts = line.trim().split(' ')
                val target = StringBuilder()
                for (part in parts.drop(1)) target.appendCodePoint(part.toInt(16))
                map[parts[0].toInt(16)] = target.toString()
            }
        }
        return map
    }
}
