package app.reed.data

import android.content.Context
import android.content.SharedPreferences
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import android.provider.OpenableColumns
import android.util.LruCache
import androidx.documentfile.provider.DocumentFile
import app.reed.ink.InkDoc
import app.reed.pdf.DocEngine
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import org.json.JSONArray
import java.io.File
import java.io.FileOutputStream
import java.security.MessageDigest

/**
 * Everything the screens share: the library, recents, reading positions, settings, ink files,
 * thumbnails and importing. One instance for the app's lifetime.
 */
class AppData private constructor(context: Context) {
    private val app = context.applicationContext
    val prefs: SharedPreferences = app.getSharedPreferences("reed", Context.MODE_PRIVATE)
    val libraryRoot: File = File(app.getExternalFilesDir(null) ?: app.filesDir, "library")
    val store = LibraryStore(libraryRoot, File(app.filesDir, "library.json"))
    private val inbox = File(app.filesDir, "inbox")          // files opened from other apps
    private val inkDir = File(app.filesDir, "ink")
    private val thumbDir = File(app.cacheDir, "thumbs")

    /** The reader's engine, and a separate one for thumbnails so previews never slow reading down. */
    val engine = DocEngine()
    private val thumbEngine = DocEngine()

    private val _recents = MutableStateFlow(loadRecents())
    val recents: StateFlow<List<String>> = _recents
    private val _progressRevision = MutableStateFlow(0)
    val progressRevision: StateFlow<Int> = _progressRevision     // bumps when reading positions change

    init {
        store.onPathsChanged = { changes -> carryOver(changes) }
        importFromComputer()
        runCatching { store.sync() }
    }

    /** A computer can copy files into the library over USB and leave import/library.json (desktop reed's
     *  folders and groups) next to it; it's applied once, the next time reed starts. */
    private fun importFromComputer() {
        val plan = File(app.getExternalFilesDir(null) ?: return, "import/library.json")
        if (!plan.isFile) return
        runCatching { store.importLayout(org.json.JSONObject(plan.readText())) }
            .onSuccess { plan.renameTo(File(plan.parentFile, "library.imported.json")) }
    }

    // ------------------------------------------------------------------ recents

    private fun loadRecents(): List<String> = runCatching {
        val a = JSONArray(prefs.getString("recents", "[]"))
        List(a.length()) { a.getString(it) }
    }.getOrDefault(emptyList())

    fun recents(): List<String> = _recents.value.filter { File(it).exists() }

    fun addRecent(path: String) = setRecents(listOf(path) + _recents.value.filter { it != path })

    fun forgetRecent(path: String) = setRecents(_recents.value.filter { it != path })

    /** Empty the recently opened list. It only holds links, so no file is touched. */
    fun clearRecents() = setRecents(emptyList())

    private fun setRecents(list: List<String>) {
        val l = list.take(40)
        prefs.edit().putString("recents", JSONArray(l).toString()).apply()
        _recents.value = l
    }

    // ------------------------------------------------------------------ reading positions

    fun docKey(path: String) = sha1(File(path).absolutePath).take(20)

    class Position(val page: Int, val frac: Float, val zoom: Float, val fit: String?)

    fun position(path: String): Position? {
        val k = "doc_${docKey(path)}"
        if (!prefs.contains("${k}_page")) return null
        return Position(prefs.getInt("${k}_page", 0), prefs.getFloat("${k}_frac", 0f), prefs.getFloat("${k}_zoom", 1f),
            prefs.getString("${k}_fit", null))
    }

    fun savePosition(path: String, pos: Position, pages: Int) {
        val k = "doc_${docKey(path)}"
        prefs.edit().putInt("${k}_page", pos.page).putFloat("${k}_frac", pos.frac).putFloat("${k}_zoom", pos.zoom)
            .putString("${k}_fit", pos.fit).putInt("${k}_pages", pages).apply()
        _progressRevision.value += 1
    }

    // ------------------------------------------------------------------ check marks

    // Files you've marked done. Kept next to the reading position (doc_<key>_done), so renames and
    // moves carry the mark along; mirrored in snapshot state so the library redraws at once.
    private val doneKeys = androidx.compose.runtime.mutableStateMapOf<String, Boolean>().apply {
        prefs.all.forEach { (key, v) -> if (key.startsWith("doc_") && key.endsWith("_done") && v == true) put(key.removeSuffix("_done"), true) }
    }

    fun isDone(path: String) = doneKeys["doc_${docKey(path)}"] == true

    fun setDone(path: String, done: Boolean) {
        val k = "doc_${docKey(path)}"
        if (done) { doneKeys[k] = true; prefs.edit().putBoolean("${k}_done", true).apply() }
        else { doneKeys.remove(k); prefs.edit().remove("${k}_done").apply() }
    }

    // ------------------------------------------------------------------ ink

    fun inkFile(path: String) = File(inkDir, "${InkDoc.keyFor(path)}.json")

    fun loadInk(path: String) = InkDoc.load(inkFile(path))

    // ------------------------------------------------------------------ settings

    fun bool(key: String, def: Boolean) = prefs.getBoolean(key, def)
    fun setBool(key: String, v: Boolean) = prefs.edit().putBoolean(key, v).apply()
    fun int(key: String, def: Int) = prefs.getInt(key, def)
    fun setInt(key: String, v: Int) = prefs.edit().putInt(key, v).apply()
    fun float(key: String, def: Float) = prefs.getFloat(key, def)
    fun setFloat(key: String, v: Float) = prefs.edit().putFloat(key, v).apply()

    // ------------------------------------------------------------------ files moving around

    /** Files were copied / renamed / deleted: reading positions, ink and recents follow them. */
    private fun carryOver(changes: List<LibraryStore.PathChange>) {
        val edit = prefs.edit()
        for (c in changes) {
            val oldK = "doc_${docKey(c.old)}"
            val suffixes = listOf("_page", "_frac", "_zoom", "_fit", "_pages", "_done")
            if (c.new != null) {
                val newK = "doc_${docKey(c.new)}"
                prefs.all.forEach { (key, v) ->
                    if (key.startsWith(oldK)) {
                        val s = key.removePrefix(oldK)
                        if (s in suffixes) when (v) {
                            is Int -> edit.putInt(newK + s, v); is Float -> edit.putFloat(newK + s, v); is String -> edit.putString(newK + s, v)
                            is Boolean -> edit.putBoolean(newK + s, v)
                        }
                    }
                }
                if (doneKeys[oldK] == true) doneKeys[newK] = true
                val ink = inkFile(c.old)
                if (ink.exists()) runCatching { ink.copyTo(inkFile(c.new), overwrite = true) }
            }
            if (!c.copied) {
                suffixes.forEach { edit.remove(oldK + it) }
                doneKeys.remove(oldK)
                inkFile(c.old).delete()
                setRecents(_recents.value.mapNotNull { if (it == c.old) c.new else it })
            }
        }
        edit.apply()
        _progressRevision.value += 1
    }

    /** Rename a file on disk (keeping its extension); everything that refers to it follows. */
    fun renameFile(path: String, newName: String): String? {
        val f = File(path)
        val ext = if (f.name.contains('.')) "." + f.name.substringAfterLast('.') else ""
        var name = newName.trim()
        if (ext.isNotEmpty() && name.lowercase().endsWith(ext.lowercase())) name = name.dropLast(ext.length).trim()
        if (name.isEmpty() || name.contains('/')) return null
        val target = File(f.parentFile, name + ext)
        if (target.exists() || !f.renameTo(target)) return null
        carryOver(listOf(LibraryStore.PathChange(path, target.path, false)))
        store.renamePath(path, target.path)
        return target.path
    }

    // ------------------------------------------------------------------ importing

    private fun nameOf(uri: Uri): String {
        var name: String? = null
        runCatching {
            app.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
                if (c.moveToFirst()) name = c.getString(0)
            }
        }
        return (name ?: uri.lastPathSegment?.substringAfterLast('/') ?: "file").replace('/', '-')
    }

    private fun extensionFor(uri: Uri, name: String): String {
        if (Formats.isSupported(name)) return name
        val mime = app.contentResolver.getType(uri) ?: return name
        val ext = android.webkit.MimeTypeMap.getSingleton().getExtensionFromMimeType(mime) ?: return name
        return "$name.$ext"
    }

    /** Copy a content:// file into dir under a free name. Returns the new path, or null if unsupported. */
    private fun copyIn(uri: Uri, dir: File): String? {
        val name = extensionFor(uri, nameOf(uri))
        if (!Formats.isSupported(name)) return null
        dir.mkdirs()
        var dst = File(dir, name)
        val stem = name.substringBeforeLast('.'); val ext = "." + name.substringAfterLast('.')
        var n = 2
        while (dst.exists()) { dst = File(dir, "$stem ($n)$ext"); n++ }
        app.contentResolver.openInputStream(uri)?.use { input -> FileOutputStream(dst).use { input.copyTo(it) } } ?: return null
        return dst.path
    }

    /** A file opened from another app ("Open with reed" / share): kept in the inbox so it stays in recents. */
    fun openFromOtherApp(uri: Uri): String? {
        if (uri.scheme == "file") return uri.path
        val path = copyIn(uri, inbox) ?: return null
        // the same file opened again: reuse the earlier copy
        val f = File(path)
        inbox.listFiles().orEmpty().firstOrNull { it != f && it.length() == f.length() && it.name.startsWith(f.nameWithoutExtension.substringBefore(" (")) }
            ?.let { f.delete(); return it.path }
        return path
    }

    /** Files picked in the system file picker → into a folder. */
    fun importInto(folderId: String, uris: List<Uri>): Int {
        val f = store.folder(folderId) ?: return 0
        val dir = store.folderDir(f)
        val paths = uris.mapNotNull { runCatching { copyIn(it, dir) }.getOrNull() }.sortedBy { Formats.naturalKey(File(it).name) }
        if (paths.isNotEmpty()) store.placeFiles(folderId, paths)
        return paths.size
    }

    /** A whole folder picked in the system picker becomes a reed folder; its sub-folders become groups. */
    fun importTree(treeUri: Uri): String? {
        val tree = DocumentFile.fromTreeUri(app, treeUri) ?: return null
        val folder = store.addFolder(tree.name ?: "Imported", LibraryStore.COLORS[store.folders.size % LibraryStore.COLORS.size])
        val dir = store.folderDir(folder)
        fun walk(d: DocumentFile, title: String) {
            val files = d.listFiles().filter { it.isFile && Formats.isSupported(it.name ?: "") }.sortedBy { Formats.naturalKey(it.name ?: "") }
            val paths = files.mapNotNull { runCatching { copyIn(it.uri, dir) }.getOrNull() }
            if (paths.isNotEmpty()) {
                if (title.isEmpty()) store.placeFiles(folder.id, paths, 0, 0, 0)
                else store.placeFiles(folder.id, paths, 0, store.addGroup(folder.id, 0, title))
            }
            d.listFiles().filter { it.isDirectory && !(it.name ?: ".").startsWith(".") }.sortedBy { Formats.naturalKey(it.name ?: "") }
                .forEach { walk(it, if (title.isEmpty()) it.name ?: "" else "$title › ${it.name}") }
        }
        walk(tree, "")
        return folder.id
    }

    // ------------------------------------------------------------------ thumbnails

    private val thumbMemory = LruCache<String, Bitmap>(120)
    private val thumbAsked = HashSet<String>()

    private fun thumbFile(path: String): File? {
        val f = File(path)
        if (!f.exists()) return null
        return File(thumbDir, sha1("$path|${f.lastModified()}|${f.length()}") + ".png")
    }

    /** A thumbnail now if one is ready; otherwise null, and done(bitmap) is called once it's made. */
    fun thumbnail(path: String, done: (Bitmap?) -> Unit): Bitmap? {
        thumbMemory.get(path)?.let { return it }
        val file = thumbFile(path) ?: return null
        if (file.exists()) BitmapFactory.decodeFile(file.path)?.let { thumbMemory.put(path, it); return it }
        if (!thumbAsked.add(path)) return null
        thumbEngine.thumbnail(path, 200) { bmp ->
            if (bmp != null) {
                thumbMemory.put(path, bmp)
                runCatching { thumbDir.mkdirs(); FileOutputStream(file).use { bmp.compress(Bitmap.CompressFormat.PNG, 90, it) } }
            }
            done(bmp)
        }
        return null
    }

    companion object {
        @Volatile private var instance: AppData? = null
        fun get(context: Context): AppData = instance ?: synchronized(this) { instance ?: AppData(context).also { instance = it } }

        /** Tests start each run with a fresh app (and stop the old engines). */
        fun resetForTests() = synchronized(this) {
            instance?.let { it.engine.shutdown(); it.thumbEngine.shutdown() }
            instance = null
        }

        fun sha1(s: String): String = MessageDigest.getInstance("SHA-1").digest(s.toByteArray()).joinToString("") { "%02x".format(it) }
    }
}
