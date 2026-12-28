// FileNames.kt - the names of encrypted files and of the files they restore, by the desktop's
// rules (gfglock/core/file_ops.py), so a file restored on the phone gets the name the PC would give.

package io.github.shahfaisalgfg.gfglock.format

import java.util.Locale

/** Naming rules shared with the desktop. */
public object FileNames {
    /** NTFS's limit for one name, in UTF-16 code units. */
    public const val MAX_NAME_LENGTH: Int = 255

    /** The suffix of the desktop's temporary outputs, which it deletes as leftovers. */
    public const val TEMP_SUFFIX: String = ".gfgpart"

    private const val INVALID_NAME_CHARS = "<>:\"/\\|?*"

    // Zero-width non-joiner and joiner are format characters that Persian, Urdu and Hindi names and
    // emoji sequences need; every other format character (bidi overrides such as U+202E) is refused.
    private val ALLOWED_FORMAT_CHARS = setOf(0x200C, 0x200D)

    private val RESERVED_NAMES: Set<String> = buildSet {
        addAll(listOf("CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$", "CLOCK$"))
        for (port in listOf("COM", "LPT")) for (digit in "0123456789¹²³") add("$port$digit")
    }

    /** Every extension gfgLock writes or reads, lower case. */
    public val ENCRYPTED_EXTENSIONS: Set<String> = setOf(".gfglock", ".gfgcha", ".gfglck")

    /** True when the name ends with one of gfgLock's extensions (any case). */
    public fun isEncryptedName(name: String): Boolean {
        val lower = name.lowercase(Locale.ROOT)
        return ENCRYPTED_EXTENSIONS.any { lower.endsWith(it) }
    }

    /** The encrypted file's name: the full original name plus the method's extension. */
    public fun encryptedName(name: String, algorithm: Algorithm): String = name + algorithm.extension

    /**
     * The stored file name when it is a single, ordinary file name, else null: no path separators,
     * drive letters or streams, device names, '.'/'..', control or invisible format characters,
     * trailing dots or spaces, names over 255 UTF-16 units, or invalid UTF-8.
     */
    public fun safeOriginalName(raw: ByteArray): String? {
        val name = decodeUtf8OrNull(raw) ?: return null
        if (name.isEmpty() || name.length > MAX_NAME_LENGTH || name == "." || name == "..") return null
        var i = 0
        while (i < name.length) {
            val cp = name.codePointAt(i)
            if (cp < 32 || (cp < 0x10000 && cp.toChar() in INVALID_NAME_CHARS) || isHiddenFormat(cp)) return null
            i += Character.charCount(cp)
        }
        if (name.last() == ' ' || name.last() == '.') return null
        if (name.substringBefore('.').trimEnd(' ').uppercase(Locale.ROOT) in RESERVED_NAMES) return null
        if (name.lowercase(Locale.ROOT).endsWith(TEMP_SUFFIX)) return null
        return name
    }

    /**
     * The stored file name, changed where the phone can't have it or it isn't safe: "a:b.txt" from
     * Linux becomes "a_b.txt". Always a name [safeOriginalName] accepts.
     */
    public fun restoredName(raw: ByteArray): String {
        safeOriginalName(raw)?.let { return it }
        val shown = buildString {
            for (cp in String(raw, Charsets.UTF_8).codePoints()) {
                if (cp < 32 || isHiddenFormat(cp)) append('_') else appendCodePoint(cp)
            }
        }
        var (stem, ext) = splitExtension(cleanName(shown))
        if (ext.lowercase(Locale.ROOT) == TEMP_SUFFIX) ext += "_"
        while (stem.isNotEmpty() && stem.length + ext.length > MAX_NAME_LENGTH) {
            if (stem.codePointCount(0, stem.length) > 1) {
                stem = stem.substring(0, stem.offsetByCodePoints(stem.length, -1))
            } else {
                stem = ext
                ext = ""
            }
        }
        val name = cleanName(stem + ext)
        return if (safeOriginalName(name.encodeToByteArray()) == name) name else "Restored file"
    }

    /** "a:b." made "a_b", and "NUL.txt" "NUL_.txt". */
    private fun cleanName(raw: String): String {
        val name = raw.map { if (it in INVALID_NAME_CHARS) '_' else it }.joinToString("").trimEnd(' ', '.')
        val device = name.substringBefore('.').trimEnd(' ')
        return if (device.uppercase(Locale.ROOT) in RESERVED_NAMES) {
            device + "_" + name.substring(name.substringBefore('.').length)
        } else {
            name
        }
    }

    /** True when an encrypted file's own name matches the name stored inside it (a CFB file decrypted in place). */
    public fun isOwnName(encryptedName: String, storedName: String): Boolean =
        splitExtension(encryptedName).first.lowercase(Locale.ROOT) == storedName.lowercase(Locale.ROOT)

    /** (stem, extension) as Python's os.path.splitext splits a name: leading dots belong to the stem. */
    public fun splitExtension(name: String): Pair<String, String> {
        val dot = name.lastIndexOf('.')
        if (dot <= 0 || name.substring(0, dot).all { it == '.' }) return name to ""
        return name.substring(0, dot) to name.substring(dot)
    }

    /** [name], or "stem (2).ext" and so on, the first one [taken] says is free. */
    public fun uniqueName(name: String, taken: (String) -> Boolean): String {
        if (!taken(name)) return name
        val (stem, ext) = splitExtension(name)
        for (n in 2 until 10_000) {
            val candidate = "$stem ($n)$ext"
            if (!taken(candidate)) return candidate
        }
        throw GfgLockException("no free file name for $name")
    }

    private fun isHiddenFormat(cp: Int): Boolean = Character.getType(cp) == Character.FORMAT.toInt() && cp !in ALLOWED_FORMAT_CHARS
}
