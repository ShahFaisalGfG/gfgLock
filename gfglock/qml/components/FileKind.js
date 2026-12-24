.pragma library

// What kind of file a name's extension says it is, which picks its icon in a list. An encrypted file
// is the kind it was before: "photo.jpg.gfglock" is a picture. The Android app sorts files the same way.
var _KINDS = {
    "fileImage": "jpg jpeg jpe png gif webp bmp heic heif avif svg dng ico tif tiff psd",
    "fileVideo": "mp4 m4v mkv webm mov avi 3gp 3gpp ts mpg mpeg flv wmv",
    "fileAudio": "mp3 m4a aac opus ogg oga flac wav wma amr mid midi",
    "fileApp": "exe msi msix appx bat cmd ps1 apk apks apkm xapk aab",
    "filePdf": "pdf",
    "fileDocument": "doc docx odt rtf txt md log csv xls xlsx ods ppt pptx odp epub mobi html htm json xml srt vtt lrc",
    "fileArchive": "zip rar 7z tar gz tgz bz2 xz zst iso jar"
}
var _byExtension = {}
for (var kind in _KINDS) {
    _KINDS[kind].split(" ").forEach(function (extension) { _byExtension[extension] = kind })
}

// The icon for a file name; `encryptedExtensions` are gfgLock's own (".gfglock").
function iconOf(name, encryptedExtensions) {
    var plain = name.toLowerCase()
    encryptedExtensions.forEach(function (extension) {
        if (plain.endsWith(extension)) plain = plain.slice(0, -extension.length)
    })
    var dot = plain.lastIndexOf(".")
    return (dot >= 0 && _byExtension[plain.slice(dot + 1)]) || "file"
}
