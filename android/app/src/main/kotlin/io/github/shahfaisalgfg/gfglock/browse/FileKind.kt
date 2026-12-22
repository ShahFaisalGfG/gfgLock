// FileKind.kt - what kind of file a name's extension says it is, which picks its picture in the file
// browser. Kept apart from Android so it can be tested. An encrypted file is the kind it was before:
// "photo.jpg.gfglock" is a picture.

package io.github.shahfaisalgfg.gfglock.browse

import io.github.shahfaisalgfg.gfglock.format.FileNames
import java.util.Locale

enum class FileKind(vararg val extensions: String) {
    FOLDER,
    IMAGE("jpg", "jpeg", "jpe", "png", "gif", "webp", "bmp", "heic", "heif", "avif", "svg", "dng"),
    VIDEO("mp4", "m4v", "mkv", "webm", "mov", "avi", "3gp", "3gpp", "ts", "mpg", "mpeg", "flv", "wmv"),
    AUDIO("mp3", "m4a", "aac", "opus", "ogg", "oga", "flac", "wav", "wma", "amr", "mid", "midi"),
    APP("apk"),
    APP_BUNDLE("apks", "apkm", "xapk", "aab"),
    PDF("pdf"),
    DOCUMENT("doc", "docx", "odt", "rtf", "txt", "md", "log", "csv", "xls", "xlsx", "ods", "ppt", "pptx", "odp", "epub", "mobi", "html", "htm",
        "json", "xml", "srt", "vtt", "lrc"),
    ARCHIVE("zip", "rar", "7z", "tar", "gz", "tgz", "bz2", "xz", "zst", "iso", "jar"),
    OTHER,
    ;

    companion object {
        private val BY_EXTENSION = entries.flatMap { kind -> kind.extensions.map { it to kind } }.toMap()

        fun of(item: Item): FileKind = if (item.isDir) FOLDER else of(item.name)

        fun of(name: String): FileKind {
            val plain = if (FileNames.isEncryptedName(name)) name.substringBeforeLast('.') else name
            return BY_EXTENSION[plain.substringAfterLast('.', "").lowercase(Locale.ROOT)] ?: OTHER
        }
    }
}
