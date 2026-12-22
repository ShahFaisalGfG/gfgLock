// PyJson.kt - JSON read and written exactly as Python's json module does with ensure_ascii=False.
//
// The vault header's MAC covers json.dumps(fields, sort_keys=True, separators=(",", ":")), and the
// index, journal records, and blob metadata are Python JSON too, so writing the same bytes the
// desktop writes is part of the format. Objects keep their key order (LinkedHashMap); integers are
// Long; a repeated key keeps its last value, as in Python.

package io.github.shahfaisalgfg.gfglock.format

import java.math.BigInteger

internal object PyJson {
    /** Separators of json.dumps: (", ", ": ") by default, (",", ":") compact. */
    enum class Style(val item: String, val key: String) {
        DEFAULT(", ", ": "),
        COMPACT(",", ":"),
    }

    /** json.dumps(value, ensure_ascii=False, separators=style, sort_keys=sortKeys). */
    fun dumps(value: Any?, style: Style = Style.DEFAULT, sortKeys: Boolean = false): String =
        StringBuilder().also { write(it, value, style, sortKeys) }.toString()

    /** json.dumps(value, ensure_ascii=False, indent=2) (item separator "," and key separator ": "). */
    fun dumpsIndented(value: Any?, indent: Int = 2): String =
        StringBuilder().also { writeIndented(it, value, indent, 0) }.toString()

    private fun write(out: StringBuilder, value: Any?, style: Style, sortKeys: Boolean) {
        when (value) {
            is Map<*, *> -> {
                out.append('{')
                val entries = if (sortKeys) value.entries.sortedWith { a, b -> compareCodePoints(a.key as String, b.key as String) } else value.entries
                entries.forEachIndexed { i, (k, v) ->
                    if (i > 0) out.append(style.item)
                    writeString(out, k as String)
                    out.append(style.key)
                    write(out, v, style, sortKeys)
                }
                out.append('}')
            }
            is List<*> -> {
                out.append('[')
                value.forEachIndexed { i, v ->
                    if (i > 0) out.append(style.item)
                    write(out, v, style, sortKeys)
                }
                out.append(']')
            }
            else -> writeScalar(out, value)
        }
    }

    private fun writeIndented(out: StringBuilder, value: Any?, indent: Int, level: Int) {
        val inner = " ".repeat(indent * (level + 1))
        val outer = " ".repeat(indent * level)
        when {
            value is Map<*, *> && value.isNotEmpty() -> {
                out.append("{\n")
                value.entries.forEachIndexed { i, (k, v) ->
                    if (i > 0) out.append(",\n")
                    out.append(inner)
                    writeString(out, k as String)
                    out.append(": ")
                    writeIndented(out, v, indent, level + 1)
                }
                out.append('\n').append(outer).append('}')
            }
            value is List<*> && value.isNotEmpty() -> {
                out.append("[\n")
                value.forEachIndexed { i, v ->
                    if (i > 0) out.append(",\n")
                    out.append(inner)
                    writeIndented(out, v, indent, level + 1)
                }
                out.append('\n').append(outer).append(']')
            }
            value is Map<*, *> -> out.append("{}")
            value is List<*> -> out.append("[]")
            else -> writeScalar(out, value)
        }
    }

    private fun writeScalar(out: StringBuilder, value: Any?) {
        when (value) {
            null -> out.append("null")
            true -> out.append("true")
            false -> out.append("false")
            is String -> writeString(out, value)
            is Int, is Long, is BigInteger -> out.append(value.toString())
            else -> throw IllegalArgumentException("not a JSON value: ${value::class}")
        }
    }

    /** A string as Python's encoder writes it with ensure_ascii=False. */
    fun writeString(out: StringBuilder, text: String) {
        out.append('"')
        for (c in text) {
            when (c) {
                '"' -> out.append("\\\"")
                '\\' -> out.append("\\\\")
                '\n' -> out.append("\\n")
                '\r' -> out.append("\\r")
                '\t' -> out.append("\\t")
                '\b' -> out.append("\\b")
                '\u000c' -> out.append("\\f")
                else -> if (c < ' ') out.append("\\u%04x".format(c.code)) else out.append(c)
            }
        }
        out.append('"')
    }

    /** map[name], which must be present (Python's KeyError otherwise). */
    fun Map<*, *>.field(name: String): Any? {
        if (!containsKey(name)) throw NoSuchElementException("no \"$name\"")
        return get(name)
    }

    /** repr(text) as Python writes it: quotes, and escapes for what isn't printable. */
    fun repr(text: String): String {
        val quote = if ('\'' in text && '"' !in text) '"' else '\''
        val out = StringBuilder().append(quote)
        var i = 0
        while (i < text.length) {
            val cp = text.codePointAt(i)
            i += Character.charCount(cp)
            when {
                cp == quote.code || cp == '\\'.code -> out.append('\\').appendCodePoint(cp)
                cp == '\t'.code -> out.append("\\t")
                cp == '\n'.code -> out.append("\\n")
                cp == '\r'.code -> out.append("\\r")
                isPrintable(cp) -> out.appendCodePoint(cp)
                cp < 0x100 -> out.append("\\x%02x".format(cp))
                cp < 0x10000 -> out.append("\\u%04x".format(cp))
                else -> out.append("\\U%08x".format(cp))
            }
        }
        return out.append(quote).toString()
    }

    // str.isprintable(): everything but the Other and Separator categories, the space excepted.
    private fun isPrintable(cp: Int): Boolean = cp == ' '.code || when (Character.getType(cp).toByte()) {
        Character.CONTROL, Character.FORMAT, Character.SURROGATE, Character.PRIVATE_USE, Character.UNASSIGNED,
        Character.LINE_SEPARATOR, Character.PARAGRAPH_SEPARATOR, Character.SPACE_SEPARATOR -> false
        else -> true
    }

    /** Python's str ordering: by code point (Kotlin's compareTo goes by UTF-16 unit). */
    fun compareCodePoints(a: String, b: String): Int {
        var i = 0
        var j = 0
        while (i < a.length && j < b.length) {
            val x = a.codePointAt(i)
            val y = b.codePointAt(j)
            if (x != y) return x.compareTo(y)
            i += Character.charCount(x)
            j += Character.charCount(y)
        }
        return (a.length - i).compareTo(b.length - j)
    }

    /** json.loads: objects as LinkedHashMap, arrays as List, integers as Long (BigInteger past it), floats as Double. */
    fun loads(text: String): Any? {
        val parser = Parser(text)
        parser.skipSpace()
        val value = parser.value()
        parser.skipSpace()
        if (parser.pos != text.length) throw IllegalArgumentException("extra data at ${parser.pos}")
        return value
    }

    private class Parser(val text: String) {
        var pos = 0

        fun skipSpace() {
            while (pos < text.length && text[pos] in " \t\n\r") pos++
        }

        fun value(): Any? {
            if (pos >= text.length) fail("unexpected end")
            return when (val c = text[pos]) {
                '{' -> obj()
                '[' -> array()
                '"' -> string()
                't' -> literal("true", true)
                'f' -> literal("false", false)
                'n' -> literal("null", null)
                else -> if (c == '-' || c in '0'..'9') number() else fail("unexpected '$c'")
            }
        }

        fun obj(): Map<String, Any?> {
            pos++
            val map = LinkedHashMap<String, Any?>()
            skipSpace()
            if (peek() == '}') {
                pos++
                return map
            }
            while (true) {
                skipSpace()
                if (peek() != '"') fail("expected a key")
                val key = string()
                skipSpace()
                expect(':')
                skipSpace()
                map[key] = value() // a repeated key keeps its first position and last value, as in Python
                skipSpace()
                when (peek()) {
                    ',' -> pos++
                    '}' -> {
                        pos++
                        return map
                    }
                    else -> fail("expected ',' or '}'")
                }
            }
        }

        fun array(): List<Any?> {
            pos++
            val list = ArrayList<Any?>()
            skipSpace()
            if (peek() == ']') {
                pos++
                return list
            }
            while (true) {
                skipSpace()
                list.add(value())
                skipSpace()
                when (peek()) {
                    ',' -> pos++
                    ']' -> {
                        pos++
                        return list
                    }
                    else -> fail("expected ',' or ']'")
                }
            }
        }

        fun string(): String {
            pos++
            val out = StringBuilder()
            while (true) {
                if (pos >= text.length) fail("unterminated string")
                val c = text[pos++]
                when {
                    c == '"' -> return out.toString()
                    c == '\\' -> {
                        if (pos >= text.length) fail("unterminated string")
                        when (val e = text[pos++]) {
                            '"' -> out.append('"')
                            '\\' -> out.append('\\')
                            '/' -> out.append('/')
                            'b' -> out.append('\b')
                            'f' -> out.append('\u000c')
                            'n' -> out.append('\n')
                            'r' -> out.append('\r')
                            't' -> out.append('\t')
                            'u' -> {
                                if (pos + 4 > text.length) fail("bad \\u escape")
                                val code = text.substring(pos, pos + 4).toIntOrNull(16) ?: fail("bad \\u escape")
                                pos += 4
                                out.append(code.toChar())
                            }
                            else -> fail("bad escape '\\$e'")
                        }
                    }
                    c < ' ' -> fail("control character in string")
                    else -> out.append(c)
                }
            }
        }

        fun number(): Any {
            val start = pos
            if (peek() == '-') pos++
            if (peek() == '0') pos++ else digits()
            var isFloat = false
            if (peek() == '.') {
                isFloat = true
                pos++
                digits()
            }
            if (peek() == 'e' || peek() == 'E') {
                isFloat = true
                pos++
                if (peek() == '+' || peek() == '-') pos++
                digits()
            }
            val raw = text.substring(start, pos)
            if (isFloat) return raw.toDouble()
            return raw.toLongOrNull() ?: BigInteger(raw)
        }

        fun digits() {
            val start = pos
            while (pos < text.length && text[pos] in '0'..'9') pos++
            if (pos == start) fail("expected a digit")
        }

        fun literal(word: String, value: Any?): Any? {
            if (!text.startsWith(word, pos)) fail("unexpected text")
            pos += word.length
            return value
        }

        fun peek(): Char = if (pos < text.length) text[pos] else '\u0000'

        fun expect(c: Char) {
            if (peek() != c) fail("expected '$c'")
            pos++
        }

        fun fail(message: String): Nothing = throw IllegalArgumentException("$message at $pos")
    }
}
