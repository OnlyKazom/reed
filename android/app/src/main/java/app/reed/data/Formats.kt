package app.reed.data

import java.io.File

/** Which file types reed opens (same list as desktop reed, minus PowerPoint which needs LibreOffice). */
object Formats {
    val DOCUMENTS = listOf("pdf", "xps", "oxps")
    val BOOKS = listOf("epub", "mobi", "fb2")              // reflowable: laid out into pages when opened
    val COMICS = listOf("cbz")
    val IMAGES = listOf("png", "jpg", "jpeg", "gif", "bmp", "tif", "tiff", "svg", "webp")
    val EXTENSIONS = DOCUMENTS + BOOKS + COMICS + IMAGES

    /** MIME types offered to the system file picker and used for "Open with reed". */
    val MIME_TYPES = arrayOf(
        "application/pdf", "application/epub+zip", "application/x-mobipocket-ebook",
        "application/x-fictionbook+xml", "application/vnd.comicbook+zip", "application/x-cbz",
        "application/oxps", "application/vnd.ms-xpsdocument", "image/svg+xml", "image/png", "image/jpeg",
        "image/gif", "image/bmp", "image/tiff", "image/webp", "application/octet-stream",
    )

    fun extension(path: String): String = path.substringAfterLast('/').substringAfterLast('.', "").lowercase()

    fun isSupported(path: String) = extension(path) in EXTENSIONS

    fun isImage(path: String) = extension(path) in IMAGES

    /** File name without its extension (only when it's one we open, so "v1.2 notes" stays intact). */
    fun displayName(path: String): String {
        val name = File(path).name
        return if (isSupported(name)) name.substringBeforeLast('.') else name
    }

    /** The MIME type a file is handed to other apps with (share). */
    fun mimeType(path: String): String = when (val ext = extension(path)) {
        "pdf" -> "application/pdf"
        "xps" -> "application/vnd.ms-xpsdocument"
        "oxps" -> "application/oxps"
        "epub" -> "application/epub+zip"
        "mobi" -> "application/x-mobipocket-ebook"
        "fb2" -> "application/x-fictionbook+xml"
        "cbz" -> "application/vnd.comicbook+zip"
        "jpg" -> "image/jpeg"
        "tif" -> "image/tiff"
        "svg" -> "image/svg+xml"
        in IMAGES -> "image/$ext"               // png, jpeg, gif, bmp, tiff, webp
        else -> "application/octet-stream"
    }

    /** Images and comics show a whole page when opened; documents and books fit the width. */
    fun defaultFit(path: String): String = if (extension(path) in IMAGES || extension(path) in COMICS) "page" else "width"

    /** Natural sort key so "Lecture 2" comes before "Lecture 10". */
    fun naturalKey(name: String): String =
        Regex("\\d+").replace(name.lowercase()) { it.value.padStart(12, '0') }
}
