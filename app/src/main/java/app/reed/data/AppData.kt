package app.reed.data

import android.content.Context
import android.content.SharedPreferences
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.provider.OpenableColumns
import android.util.LruCache
import androidx.documentfile.provider.DocumentFile
import app.reed.ink.InkDoc
import app.reed.pdf.DocEngine
import app.reed.sync.SyncManager
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import org.json.JSONArray
import org.json.JSONObject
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

    // ---- where the library lives
    // At first inside reed's own app storage. Uninstalling reed would delete that — books, pen notes,
    // reading positions and all — so it can move to Documents/reed (like desktop reed's ~/Documents/reed):
    // the folders there, and reed's own data (structure, ink, a backup of the settings) in Documents/reed/.reed.
    // That needs Android's "All files access", which the person grants in Settings.
    private val appRoot = File(app.getExternalFilesDir(null) ?: app.filesDir, "library")
    private val appJson = File(app.filesDir, "library.json")
    private val appInk = File(app.filesDir, "ink")
    private val appInbox = File(app.filesDir, "inbox")
    /** Documents/reed. Outside the app, so uninstalling reed can't delete it. */
    val safeHome: File = File(Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOCUMENTS), "reed")
    private val safeData get() = File(safeHome, ".reed")

    enum class Home { APP, SAFE, LOCKED }          // LOCKED: in Documents/reed, but reed may not reach it right now
    private val movedHome = prefs.getString("library_home", null) != null
    var home by mutableStateOf(if (!movedHome) Home.APP else if (canUseSafeHome()) Home.SAFE else Home.LOCKED); private set
    /** (files done, files in all) while the library is being moved; null otherwise. */
    var moving by mutableStateOf<Pair<Int, Int>?>(null); private set
    var moveError by mutableStateOf<String?>(null)

    val store = if (movedHome) LibraryStore(safeHome, File(safeData, "library.json")).also { it.readOnly = home == Home.LOCKED }
                else LibraryStore(appRoot, appJson)
    private var inbox = if (movedHome) File(safeData, "inbox") else appInbox          // files opened from other apps
    private var inkDir = if (movedHome) File(safeData, "ink") else appInk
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
        if (home != Home.LOCKED) {
            importFromComputer()
            runCatching { store.sync() }
            emptyOldTrash()
        }
    }

    // ------------------------------------------------------------------ syncing with the computer

    val sync by lazy { SyncManager(this, app) }

    /** Deadlines and to-dos, next to the library (Documents/reed/.reed once it's kept safe there). */
    val planner by lazy { Planner(if (home == Home.SAFE) File(safeData, "planner.json") else File(app.filesDir, "planner.json")) }

    /** reed's own trash (Documents/reed/.reed/trash): books a sync removes go here first, kept for 30 days. */
    private val trashDir get() = File(if (home == Home.APP) app.filesDir else safeData, "trash")

    fun trash(f: File) {
        val dst = File(trashDir, "${System.currentTimeMillis()}-${f.name}")
        dst.parentFile?.mkdirs()
        if (!f.renameTo(dst)) { f.copyTo(dst, overwrite = true); f.delete() }
    }

    private fun emptyOldTrash() = runCatching {
        val cutoff = System.currentTimeMillis() - 30L * 24 * 3600 * 1000
        trashDir.listFiles()?.forEach { if (it.lastModified() < cutoff) it.delete() }
    }

    // ------------------------------------------------------------------ the library's safe home

    fun canUseSafeHome() = accessForTests ?: (Build.VERSION.SDK_INT >= 30 && runCatching { Environment.isExternalStorageManager() }.getOrDefault(false))

    /** reed came back to the front (perhaps from the "All files access" settings page). */
    fun onResume() {
        if (home == Home.LOCKED && canUseSafeHome()) {           // access given back: open the library again
            store.readOnly = false
            store.reopen(safeHome, File(safeData, "library.json"))
            home = Home.SAFE
            runCatching { store.sync() }
        } else if (home == Home.APP && moving == null && canUseSafeHome() && prefs.getBoolean("safe_home_asked", false)) {
            moveToSafeHome()
        }
    }

    /** The person asked for the library to be kept safe: remember it (the move starts once access is given). */
    fun askedForSafeHome() = prefs.edit().putBoolean("safe_home_asked", true).apply()

    /**
     * Move the library to Documents/reed, on a background thread (1.4 GB took about a minute on the tablet).
     * Files are copied, checked, and only then removed from app storage. If Documents/reed already holds a
     * reed library (reed was reinstalled), that one is taken back instead — with its notes and positions —
     * as long as this one is still empty.
     */
    fun moveToSafeHome(done: () -> Unit = {}) {
        if (home != Home.APP || moving != null) return
        val main = android.os.Handler(android.os.Looper.getMainLooper())
        val existing = File(safeData, "library.json")
        if (existing.exists()) {
            if (store.folders.any { store.files(it).isNotEmpty() }) {
                moveError = "Documents/reed already has a reed library, and this one isn't empty — left both as they are."
                return
            }
            restoreState()
            store.reopen(safeHome, existing)
            planner.reopen(File(safeData, "planner.json"))
            inbox = File(safeData, "inbox"); inkDir = File(safeData, "ink")
            prefs.edit().putString("library_home", safeHome.path).apply()
            home = Home.SAFE
            _recents.value = loadRecents()
            runCatching { store.sync() }
            done(); return
        }
        // everything to move: each folder's directory, the ink files and the inbox
        val jobs = ArrayList<Pair<File, File>>()          // (from, to)
        for (f in store.folders) {
            val from = store.folderDir(f)
            from.listFiles().orEmpty().filter { it.isFile }.forEach { jobs += it to File(File(safeHome, f.dir), it.name) }
        }
        appInk.listFiles().orEmpty().filter { it.isFile }.forEach { jobs += it to File(File(safeData, "ink"), it.name) }
        appInbox.listFiles().orEmpty().filter { it.isFile }.forEach { jobs += it to File(File(safeData, "inbox"), it.name) }
        moving = 0 to jobs.size
        moveError = null
        Thread {
            val renamed = HashMap<String, String>()        // a name already taken in Documents/reed: kept both
            val result = runCatching {
                jobs.forEachIndexed { k, (from, to) ->
                    var dst = to
                    if (dst.exists() && !(dst.length() == from.length())) {
                        var n = 2
                        while (dst.exists()) { dst = File(to.parentFile, "${to.nameWithoutExtension} ($n).${to.extension}"); n++ }
                        renamed[from.path] = dst.path
                    }
                    dst.parentFile?.mkdirs()
                    if (!dst.exists()) {
                        if (!from.renameTo(dst)) {
                            val tmp = File(dst.parentFile, ".${dst.name}.part")
                            from.inputStream().use { i -> FileOutputStream(tmp).use { o -> i.copyTo(o, 1 shl 20) } }
                            if (tmp.length() != from.length() || !tmp.renameTo(dst)) { tmp.delete(); error("Couldn't copy ${from.name}") }
                        }
                    }
                    main.post { moving = (k + 1) to jobs.size }
                }
            }
            main.post {
                moving = null
                result.onFailure { moveError = "Moving stopped: ${it.message}. Your library is still where it was."; return@post }
                // switch over: the structure, ink and inbox now live in Documents/reed
                val oldInbox = appInbox.path + File.separator
                inkDir = File(safeData, "ink"); inbox = File(safeData, "inbox")
                val changes = store.relocate(safeHome, File(safeData, "library.json"), renamed)
                store.folders.forEach { store.folderDir(it).mkdirs() }        // empty folders too
                File(app.filesDir, "planner.json").let { f -> if (f.exists()) runCatching { f.copyTo(File(safeData, "planner.json"), overwrite = true); f.delete() } }
                planner.reopen(File(safeData, "planner.json"))
                val inboxChanges = _recents.value.filter { it.startsWith(oldInbox) }
                    .map { LibraryStore.PathChange(it, File(inbox, it.removePrefix(oldInbox)).path, false) }
                carryOver(changes + inboxChanges)
                prefs.edit().putString("library_home", safeHome.path).apply()
                home = Home.SAFE
                backupState()
                // only now clear out app storage (every file was copied and checked)
                jobs.forEach { (from, _) -> from.delete() }
                appRoot.listFiles().orEmpty().forEach { if (it.isDirectory && it.listFiles().isNullOrEmpty()) it.delete() }
                appJson.renameTo(File(appJson.path + ".moved"))
                File(appJson.path + ".bak").delete()
                done()
            }
        }.start()
    }

    // ---- a copy of the settings (reading positions, check marks, recents…) next to the library,
    //      so a reinstalled reed gets them back along with the books and notes

    private val backupHandler = android.os.Handler(android.os.Looper.getMainLooper())
    private val backupSoon = Runnable { backupState() }
    private val prefsListener = SharedPreferences.OnSharedPreferenceChangeListener { _, _ ->
        if (home == Home.SAFE) { backupHandler.removeCallbacks(backupSoon); backupHandler.postDelayed(backupSoon, 2000) }
    }
    init { prefs.registerOnSharedPreferenceChangeListener(prefsListener) }

    private fun backupState() {
        if (home != Home.SAFE) return
        val o = JSONObject()
        for ((k, v) in prefs.all) when (v) {
            is Int -> o.put(k, JSONObject().put("i", v)); is Long -> o.put(k, JSONObject().put("l", v))
            is Float -> o.put(k, JSONObject().put("f", v.toDouble())); is Boolean -> o.put(k, JSONObject().put("b", v))
            is String -> o.put(k, JSONObject().put("s", v))
        }
        val text = o.toString(1)
        Thread {
            runCatching {
                safeData.mkdirs()
                val tmp = File(safeData, "state.json.tmp")
                tmp.writeText(text)
                tmp.renameTo(File(safeData, "state.json"))
            }
        }.start()
    }

    /** Settings from the backup next to the library, for keys this (fresh) install doesn't have yet. */
    private fun restoreState() {
        val o = runCatching { JSONObject(File(safeData, "state.json").readText()) }.getOrNull() ?: return
        val e = prefs.edit()
        for (k in o.keys()) {
            if (prefs.contains(k)) continue
            val v = o.getJSONObject(k)
            when {
                v.has("i") -> e.putInt(k, v.getInt("i")); v.has("l") -> e.putLong(k, v.getLong("l"))
                v.has("f") -> e.putFloat(k, v.getDouble("f").toFloat()); v.has("b") -> e.putBoolean(k, v.getBoolean("b"))
                v.has("s") -> e.putString(k, v.getString("s"))
            }
        }
        e.commit()
        prefs.all.forEach { (key, v) -> if (key.startsWith("doc_") && key.endsWith("_done") && v == true) doneKeys[key.removeSuffix("_done")] = true }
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
        val e = prefs.edit()
        // time-stamped only when you really moved on (syncing goes by this, so just opening a book changes nothing)
        val moved = prefs.getInt("${k}_page", -1) != pos.page ||
            Math.round(prefs.getFloat("${k}_frac", -1f) * 1000) != Math.round(pos.frac * 1000)
        if (moved) e.putLong("${k}_t", System.currentTimeMillis())
        e.putInt("${k}_page", pos.page).putFloat("${k}_frac", pos.frac).putFloat("${k}_zoom", pos.zoom)
            .putString("${k}_fit", pos.fit).putInt("${k}_pages", pages).apply()
        _progressRevision.value += 1
    }

    /** The reading position as syncing sees it (t = when you last moved on; 0 = never stamped). */
    fun positionStamp(path: String): Long = prefs.getLong("doc_${docKey(path)}_t", 0L)
    fun doneStamp(path: String): Long = prefs.getLong("doc_${docKey(path)}_done_t", 0L)
    fun hasDoneMark(path: String) = prefs.contains("doc_${docKey(path)}_done")

    /** A position or check mark that came from the other device (with its own time stamp). */
    fun putSyncedPosition(path: String, pos: Position, pages: Int, t: Long) {
        val k = "doc_${docKey(path)}"
        prefs.edit().putInt("${k}_page", pos.page).putFloat("${k}_frac", pos.frac).putFloat("${k}_zoom", pos.zoom)
            .putString("${k}_fit", pos.fit).putInt("${k}_pages", pages).putLong("${k}_t", t).apply()
        _progressRevision.value += 1
    }

    fun putSyncedDone(path: String, done: Boolean, t: Long) {
        val k = "doc_${docKey(path)}"
        if (done) doneKeys[k] = true else doneKeys.remove(k)
        prefs.edit().putBoolean("${k}_done", done).putLong("${k}_done_t", t).apply()
    }

    // ------------------------------------------------------------------ check marks

    // Files you've marked done. Kept next to the reading position (doc_<key>_done), so renames and
    // moves carry the mark along; mirrored in snapshot state so the library redraws at once.
    private val doneKeys = androidx.compose.runtime.mutableStateMapOf<String, Boolean>().apply {
        prefs.all.forEach { (key, v) -> if (key.startsWith("doc_") && key.endsWith("_done") && v == true) put(key.removeSuffix("_done"), true) }
    }

    fun isDone(path: String) = doneKeys["doc_${docKey(path)}"] == true

    fun setDone(path: String, done: Boolean) {
        // ticking and unticking are both kept with the time, so syncing knows which change was the latest
        val k = "doc_${docKey(path)}"
        if (done) doneKeys[k] = true else doneKeys.remove(k)
        prefs.edit().putBoolean("${k}_done", done).putLong("${k}_done_t", System.currentTimeMillis()).apply()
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

    // ------------------------------------------------------------------ background picture

    /** The background picture you chose: a copy in reed's own storage, so the original can be moved or deleted. */
    private val backgroundFile get() = File(app.filesDir, "background")
    /** The picture, decoded about as big as the screen (null: plain paper). Compose state: the window follows it. */
    var background by mutableStateOf<Bitmap?>(loadBackground()); private set
    /** How much paper is washed over the picture (0..0.85), so text stays easy to read over a busy one. */
    var pictureFade by mutableStateOf(prefs.getFloat("picture_fade", 0.35f)); private set

    private fun loadBackground(): Bitmap? {
        val f = backgroundFile
        if (!f.exists()) return null
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeFile(f.path, bounds)
        val screen = maxOf(app.resources.displayMetrics.widthPixels, app.resources.displayMetrics.heightPixels).coerceAtLeast(1)
        var sample = 1
        while (maxOf(bounds.outWidth, bounds.outHeight) / (sample * 2) >= screen) sample *= 2
        return BitmapFactory.decodeFile(f.path, BitmapFactory.Options().apply { inSampleSize = sample })
    }

    /** Use the picture at [uri] as the background (null: back to plain paper). False if it isn't a picture. */
    fun setBackground(uri: Uri?): Boolean {
        if (uri == null) { backgroundFile.delete(); background = null; return true }
        val tmp = File(app.filesDir, "background.new")
        runCatching { app.contentResolver.openInputStream(uri)!!.use { input -> FileOutputStream(tmp).use { input.copyTo(it) } } }
            .onFailure { tmp.delete(); return false }
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeFile(tmp.path, bounds)
        if (bounds.outWidth <= 0) { tmp.delete(); return false }
        tmp.renameTo(backgroundFile)
        background = loadBackground()
        return true
    }

    fun changePictureFade(v: Float) {
        pictureFade = v.coerceIn(0f, 0.85f)
        prefs.edit().putFloat("picture_fade", pictureFade).apply()
    }

    /** The window's size in px (set where the background is drawn): where the picture lies, to measure it. */
    var windowSize by mutableStateOf(0 to 0)

    private var lumaKey: Any? = null
    private var luma = FloatArray(0)
    private var lumaW = 0
    private var lumaH = 0

    /** Is the background dark behind [r] (window px)? Then text drawn straight on it is drawn white.
     *  Reads Compose state (the picture, its fade, the window size), so callers follow changes. */
    fun darkBehind(r: androidx.compose.ui.geometry.Rect): Boolean {
        val bmp = background ?: return false
        val (ww, wh) = windowSize
        if (ww <= 0 || wh <= 0 || r.isEmpty) return false
        val key = Triple(bmp, pictureFade, windowSize)
        if (key != lumaKey) {                         // the picture as it covers the window, washed with paper, 64 px wide
            val scale = maxOf(ww.toFloat() / bmp.width, wh.toFloat() / bmp.height)
            val sw = (ww / scale).toInt().coerceIn(1, bmp.width); val sh = (wh / scale).toInt().coerceIn(1, bmp.height)
            val part = Bitmap.createBitmap(bmp, (bmp.width - sw) / 2, (bmp.height - sh) / 2, sw, sh)
            lumaW = 64; lumaH = maxOf(1, 64 * wh / ww)
            val small = Bitmap.createScaledBitmap(part, lumaW, lumaH, true)
            val px = IntArray(lumaW * lumaH).also { small.getPixels(it, 0, lumaW, 0, 0, lumaW, lumaH) }
            val paper = 0.94f
            luma = FloatArray(px.size) { k ->
                val c = px[k]
                val l = (0.2126f * ((c shr 16) and 255) + 0.7152f * ((c shr 8) and 255) + 0.0722f * (c and 255)) / 255f
                l * (1 - pictureFade) + paper * pictureFade
            }
            lumaKey = key
        }
        val x0 = (r.left / ww * lumaW).toInt().coerceIn(0, lumaW - 1); val x1 = (r.right / ww * lumaW).toInt().coerceIn(x0, lumaW - 1)
        val y0 = (r.top / wh * lumaH).toInt().coerceIn(0, lumaH - 1); val y1 = (r.bottom / wh * lumaH).toInt().coerceIn(y0, lumaH - 1)
        var sum = 0f; var n = 0
        for (y in y0..y1) for (x in x0..x1) { sum += luma[y * lumaW + x]; n++ }
        return sum / n < 0.45f
    }

    // ------------------------------------------------------------------ files moving around

    /** Files were copied / renamed / deleted: reading positions, ink and recents follow them. */
    internal fun carryOver(changes: List<LibraryStore.PathChange>) {
        val edit = prefs.edit()
        for (c in changes) {
            val oldK = "doc_${docKey(c.old)}"
            val suffixes = listOf("_page", "_frac", "_zoom", "_fit", "_pages", "_done", "_t", "_done_t")
            if (c.new != null) {
                val newK = "doc_${docKey(c.new)}"
                prefs.all.forEach { (key, v) ->
                    if (key.startsWith(oldK)) {
                        val s = key.removePrefix(oldK)
                        if (s in suffixes) when (v) {
                            is Int -> edit.putInt(newK + s, v); is Long -> edit.putLong(newK + s, v)
                            is Float -> edit.putFloat(newK + s, v); is String -> edit.putString(newK + s, v)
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
        var name = LibraryStore.safeFileName(newName.trim())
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
        return LibraryStore.safeFileName((name ?: uri.lastPathSegment?.substringAfterLast('/') ?: "file").replace('/', '-'))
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
        /** Tests: pretend "All files access" is (or isn't) given. */
        internal var accessForTests: Boolean? = null
        /** Tests: start over as if the app had just been launched (e.g. after a reinstall). */
        internal fun forgetForTests() { instance?.let { it.prefs.unregisterOnSharedPreferenceChangeListener(it.prefsListener) }; instance = null }

        /** Tests start each run with a fresh app (and stop the old engines). */
        fun resetForTests() = synchronized(this) {
            instance?.let { it.engine.shutdown(); it.thumbEngine.shutdown() }
            instance = null
        }

        fun sha1(s: String): String = MessageDigest.getInstance("SHA-1").digest(s.toByteArray()).joinToString("") { "%02x".format(it) }
    }
}
