package app.reed.data

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.runtime.toMutableStateList
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.UUID

/**
 * reed's library: folders → columns → groups → ordered files. Same model as desktop reed.
 *
 * Each folder owns a real directory under [root] and the files in it. Adding a file copies it
 * there; deleting a file, group, column or folder deletes its files (after the UI confirms).
 * Columns and groups are reed-only organisation and never move files around on disk.
 * Safety rule: nothing outside [root] is ever deleted.
 *
 * The structure is one JSON file, written atomically with the previous version kept as .bak.
 */
class LibraryStore(root: File, file: File) {
    /** The library directory (each folder owns a sub-directory) and the structure file. They change
     *  only when the whole library moves (to Documents/reed) — see [relocate] and [reopen]. */
    var root: File = root; private set
    private var file: File = file
    /** While the library can't be reached (storage permission withdrawn), nothing is written. */
    var readOnly = false

    // Everything is Compose snapshot state, so any screen showing the library redraws the moment it changes.
    class Group(val id: String, title: String, items: List<String>) {
        var title by mutableStateOf(title)
        val items: MutableList<String> = items.toMutableStateList()
    }
    class Column(val id: String, title: String, groups: List<Group>) {
        var title by mutableStateOf(title)
        val groups: MutableList<Group> = groups.toMutableStateList()
    }
    class Folder(id: String, name: String, color: String, emoji: String, dir: String, columns: List<Column>) {
        val id = id
        var name by mutableStateOf(name)
        var color by mutableStateOf(color)
        var emoji by mutableStateOf(emoji)
        var dir by mutableStateOf(dir)
        val columns: MutableList<Column> = columns.toMutableStateList()
    }

    /** (old path, new path or null when deleted, copied?) — lets the app carry reading positions/ink along. */
    data class PathChange(val old: String, val new: String?, val copied: Boolean)

    val folders: MutableList<Folder> = mutableStateListOf()
    private val _revision = MutableStateFlow(0)
    val revision: StateFlow<Int> = _revision           // bumps on every change, for the UI
    var onPathsChanged: (List<PathChange>) -> Unit = {}

    init {
        root.mkdirs()
        load()
    }

    // ------------------------------------------------------------------ persistence

    private fun load() {
        for (candidate in listOf(file, File(file.path + ".bak"))) {
            try {
                if (!candidate.exists()) continue
                val json = JSONObject(candidate.readText())
                folders.clear()
                val arr = json.getJSONArray("folders")
                for (i in 0 until arr.length()) folders += folderFrom(arr.getJSONObject(i))
                return
            } catch (_: Exception) {
            }
        }
    }

    private fun folderFrom(o: JSONObject): Folder {
        val cols = mutableListOf<Column>()
        val ca = o.getJSONArray("columns")
        for (c in 0 until ca.length()) {
            val co = ca.getJSONObject(c)
            val groups = mutableListOf<Group>()
            val ga = co.getJSONArray("groups")
            for (g in 0 until ga.length()) {
                val go = ga.getJSONObject(g)
                val items = mutableListOf<String>()
                val ia = go.getJSONArray("items")
                for (k in 0 until ia.length()) items += ia.getString(k)
                groups += Group(go.optString("id", newId()), go.optString("title"), items)
            }
            cols += Column(co.optString("id", newId()), co.optString("title"), groups)
        }
        return Folder(o.getString("id"), o.getString("name"), o.optString("color", COLORS[0]),
            o.optString("emoji"), o.optString("dir"), cols)
    }

    private fun toJson(): JSONObject {
        val arr = JSONArray()
        for (f in folders) {
            val cols = JSONArray()
            for (c in f.columns) {
                val groups = JSONArray()
                for (g in c.groups) groups.put(JSONObject().put("id", g.id).put("title", g.title).put("items", JSONArray(g.items)))
                cols.put(JSONObject().put("id", c.id).put("title", c.title).put("groups", groups))
            }
            arr.put(JSONObject().put("id", f.id).put("name", f.name).put("color", f.color).put("emoji", f.emoji)
                .put("dir", f.dir).put("columns", cols))
        }
        return JSONObject().put("version", 2).put("folders", arr)
    }

    private fun tidy() {
        // drop leftover empty untitled groups (a column keeps at least one group)
        for (f in folders) for (c in f.columns) {
            val kept = c.groups.filter { it.items.isNotEmpty() || it.title.isNotEmpty() }
            val keep = kept.ifEmpty { listOf(c.groups.firstOrNull() ?: newGroup()) }
            c.groups.clear(); c.groups.addAll(keep)
        }
    }

    fun save() {
        if (readOnly) return
        tidy()
        file.parentFile?.mkdirs()
        val tmp = File(file.path + ".tmp")
        tmp.writeText(toJson().toString(1))
        if (file.exists()) file.renameTo(File(file.path + ".bak"))
        tmp.renameTo(file)
        _revision.value += 1
    }

    /** Switch to another library directory and structure file, reading it from disk. */
    fun reopen(newRoot: File, newFile: File) {
        root = newRoot; file = newFile
        root.mkdirs()
        folders.clear()
        load()
        _revision.value += 1
    }

    /** The folders' directories were moved to [newRoot]: point every file at its new place and save the
     *  structure in [newFile]. [moved] maps old → new paths for files that got a different name; the rest
     *  simply change their root. Returns the changes, so reading positions and ink can follow. */
    fun relocate(newRoot: File, newFile: File, moved: Map<String, String> = emptyMap()): List<PathChange> {
        val oldRoot = root.path + File.separator
        val changes = mutableListOf<PathChange>()
        for (f in folders) for (c in f.columns) for (g in c.groups) {
            for (k in g.items.indices) {
                val old = g.items[k]
                val new = moved[old] ?: if (old.startsWith(oldRoot)) File(newRoot, old.removePrefix(oldRoot)).path else continue
                if (new != old) { g.items[k] = new; changes += PathChange(old, new, false) }
            }
        }
        root = newRoot; file = newFile
        save()
        return changes
    }

    // ------------------------------------------------------------------ disk helpers

    fun folderDir(f: Folder) = File(root, f.dir)

    fun insideRoot(path: String): Boolean =
        File(path).canonicalPath.startsWith(root.canonicalPath + File.separator)

    /** Delete a file/directory, but only if it lives inside the library. */
    private fun remove(path: String) {
        val f = File(path)
        if (f.exists() && insideRoot(path)) f.deleteRecursively()
    }

    /** When the layout last changed (syncing: the more recent side wins a conflict). */
    fun changedAt(): Long = file.lastModified()

    /** Syncing: the whole layout at once (the merged one). */
    fun replaceFolders(list: List<Folder>) {
        folders.clear(); folders.addAll(list)
        save()
    }

    /** A free directory name for a new folder. */
    fun freeDirName(name: String, folder: Folder?) = dirName(name, folder)

    private fun dirName(name: String, folder: Folder?): String {
        val base = safeFileName(name.replace('/', '-')).trim().trim('.').ifEmpty { "Folder" }
        val taken = folders.filter { it !== folder }.map { it.dir }.toSet()
        var candidate = base
        var n = 2
        while (candidate in taken || (File(root, candidate).exists() && folder?.dir != candidate)) {
            candidate = "$base ($n)"; n++
        }
        return candidate
    }

    /** Make sure src lives in the folder's directory (copying it in if not); returns the path to use. */
    private fun import(folder: Folder, src: String, changes: MutableList<PathChange>): String {
        val dir = folderDir(folder)
        val source = File(src)
        if (source.parentFile?.canonicalPath == dir.canonicalPath) return src
        if (!source.exists()) return src
        dir.mkdirs()
        var dst = File(dir, source.name)
        val stem = source.name.substringBeforeLast('.', source.name)
        val ext = if (source.name.contains('.')) "." + source.name.substringAfterLast('.') else ""
        var n = 2
        while (dst.exists()) {
            if (dst.length() == source.length() && sameContent(dst, source)) return dst.path
            dst = File(dir, "$stem ($n)$ext"); n++
        }
        source.copyTo(dst)
        changes += PathChange(src, dst.path, true)
        return dst.path
    }

    private fun sameContent(a: File, b: File): Boolean {
        a.inputStream().buffered().use { x -> b.inputStream().buffered().use { y ->
            val ba = ByteArray(65536); val bb = ByteArray(65536)
            while (true) {
                val ra = x.read(ba); val rb = y.read(bb)
                if (ra != rb) return false
                if (ra < 0) return true
                if (!ba.copyOf(ra).contentEquals(bb.copyOf(rb))) return false
            }
        } }
    }

    /** Pick up files and folders added to the library directory from outside reed. */
    fun sync() {
        var dirty = false
        root.mkdirs()
        for (f in folders) {
            if (f.dir.isEmpty()) { f.dir = dirName(f.name, f); dirty = true }
            val dir = folderDir(f)
            if (dir.isDirectory) {
                val known = files(f).map { File(it).canonicalPath }.toSet()
                val extra = dir.listFiles().orEmpty()
                    .filter { it.isFile && !it.name.startsWith(".") && Formats.isSupported(it.name) && it.canonicalPath !in known }
                    .sortedBy { Formats.naturalKey(it.name) }
                if (extra.isNotEmpty()) {
                    ensureGroup(f, 0)
                    f.columns[0].groups.last().items += extra.map { it.path }
                    dirty = true
                }
            }
        }
        val owned = folders.map { it.dir }.toSet()
        for (d in root.listFiles().orEmpty().sortedBy { it.name.lowercase() }) {
            if (d.isDirectory && !d.name.startsWith(".") && d.name !in owned) {
                val files = d.listFiles().orEmpty()
                    .filter { it.isFile && !it.name.startsWith(".") && Formats.isSupported(it.name) }
                    .sortedBy { Formats.naturalKey(it.name) }.map { it.path }.toMutableList()
                folders += Folder(newId(), d.name, COLORS[folders.size % COLORS.size], "", d.name,
                    mutableListOf(Column(newId(), "", mutableListOf(Group(newId(), "", files)))))
                dirty = true
            }
        }
        if (dirty) save()
    }

    /**
     * Arrange folders the way desktop reed has them (sent over by a computer):
     * {"folders": [{"name", "dir", "color", "emoji", "columns": [{"title", "groups": [{"title", "items": [file names]}]}]}]}.
     * Item names are files already in that folder's directory. A folder found by name gets the plan's
     * columns and groups (its own name, colour and emoji stay); a new one is created. Files of a folder
     * the plan doesn't mention keep their groups, after the planned ones. Nothing is deleted, and files
     * already in the library keep their paths (so reading positions, ink and check marks stay with them).
     */
    fun importLayout(plan: JSONObject) {
        val arr = plan.getJSONArray("folders")
        for (i in 0 until arr.length()) {
            val o = arr.getJSONObject(i)
            val name = o.getString("name")
            val f = folders.firstOrNull { it.name == name } ?: folders.firstOrNull { it.name.equals(name, ignoreCase = true) }
                ?: Folder(newId(), name, o.optString("color", COLORS[0]), o.optString("emoji"), o.optString("dir").ifEmpty { name },
                    mutableListOf()).also { folders += it }
            val dir = folderDir(f).apply { mkdirs() }
            val existing = files(f)
            fun pathFor(fileName: String): String? {
                val file = File(dir, fileName)
                if (!file.isFile) return null
                return existing.firstOrNull { File(it).canonicalPath == file.canonicalPath } ?: file.path
            }
            val used = HashSet<String>()
            val cols = mutableListOf<Column>()
            val ca = o.getJSONArray("columns")
            for (c in 0 until ca.length()) {
                val co = ca.getJSONObject(c)
                val groups = mutableListOf<Group>()
                val ga = co.getJSONArray("groups")
                for (g in 0 until ga.length()) {
                    val go = ga.getJSONObject(g)
                    val items = mutableListOf<String>()
                    val ia = go.getJSONArray("items")
                    for (k in 0 until ia.length()) pathFor(ia.getString(k))?.let { if (used.add(it)) items += it }
                    groups += Group(newId(), go.optString("title"), items)
                }
                if (groups.isEmpty()) groups += newGroup()
                cols += Column(newId(), co.optString("title"), groups)
            }
            // what this device had that the plan doesn't mention stays, in its own groups, after the planned ones
            for (oc in f.columns) for (og in oc.groups) {
                val rest = og.items.filter { it !in used }
                if (rest.isEmpty()) continue
                if (cols.isEmpty()) cols += newColumn()
                cols.last().groups += Group(newId(), og.title, rest)
                used += rest
            }
            if (cols.isEmpty()) cols += newColumn()
            f.columns.clear(); f.columns.addAll(cols)
        }
        save()
    }

    // ------------------------------------------------------------------ folders

    fun folder(id: String?) = folders.firstOrNull { it.id == id }

    fun files(f: Folder) = f.columns.flatMap { c -> c.groups.flatMap { it.items } }

    fun addFolder(name: String, color: String = COLORS[0], emoji: String = ""): Folder {
        val f = Folder(newId(), name, color, emoji, "", mutableListOf(newColumn()))
        f.dir = dirName(name, f)
        folderDir(f).mkdirs()
        folders += f
        save()
        return f
    }

    fun updateFolder(id: String, name: String, color: String, emoji: String) {
        val f = folder(id) ?: return
        f.name = name; f.color = color; f.emoji = emoji
        val changes = mutableListOf<PathChange>()
        val newDir = dirName(name, f)
        if (newDir != f.dir) {
            val old = folderDir(f)
            val new = File(root, newDir)
            if (old.isDirectory) old.renameTo(new)
            f.dir = newDir
            for (c in f.columns) for (g in c.groups) g.items.replaceAll { p ->
                if (File(p).parentFile?.path == old.path) File(new, File(p).name).path.also { changes += PathChange(p, it, false) } else p
            }
        }
        save()
        if (changes.isNotEmpty()) onPathsChanged(changes)
    }

    /** Delete a folder and every file in it. */
    fun deleteFolder(id: String) {
        val f = folder(id) ?: return
        val gone = files(f)
        remove(folderDir(f).path)
        folders.remove(f)
        save()
        onPathsChanged(gone.map { PathChange(it, null, false) })
    }

    fun moveFolder(id: String, index: Int) {
        val f = folder(id) ?: return
        val old = folders.indexOf(f)
        folders.removeAt(old)
        folders.add((if (index > old) index - 1 else index).coerceIn(0, folders.size), f)
        save()
    }

    // ------------------------------------------------------------------ files

    fun locate(f: Folder, path: String): Triple<Int, Int, Int>? {
        f.columns.forEachIndexed { ci, c -> c.groups.forEachIndexed { gi, g ->
            val i = g.items.indexOf(path)
            if (i >= 0) return Triple(ci, gi, i)
        } }
        return null
    }

    private fun ensureGroup(f: Folder, ci: Int): Int {
        if (f.columns.isEmpty()) f.columns += newColumn()
        val c = ci.coerceIn(0, f.columns.size - 1)
        if (f.columns[c].groups.isEmpty()) f.columns[c].groups += newGroup()
        return c
    }

    /** Put files at a position (default: end of the first column's last group). Files from elsewhere are
     *  copied into the folder first; a file already in the folder is moved, so it appears once. */
    fun placeFiles(id: String, paths: List<String>, column: Int? = null, group: Int? = null, index: Int? = null) {
        val f = folder(id) ?: return
        val changes = mutableListOf<PathChange>()
        val local = paths.map { import(f, it, changes) }
        val ci = ensureGroup(f, column ?: 0)
        val groups = f.columns[ci].groups
        val gi = (group ?: (groups.size - 1)).coerceIn(0, groups.size - 1)
        val target = groups[gi].items
        var at = index ?: target.size
        for (p in local) {
            val where = locate(f, p)
            if (where != null) {
                val (oc, og, oi) = where
                f.columns[oc].groups[og].items.removeAt(oi)
                if (oc == ci && og == gi && oi < at) at--
            }
            at = at.coerceIn(0, target.size)
            target.add(at, p)
            at++
        }
        save()
        if (changes.isNotEmpty()) onPathsChanged(changes)
    }

    /** Forget a file without touching the disk (for files that no longer exist). */
    fun forgetFile(id: String, path: String) {
        val f = folder(id) ?: return
        val (c, g, i) = locate(f, path) ?: return
        f.columns[c].groups[g].items.removeAt(i)
        save()
    }

    fun deleteFile(id: String, path: String) {
        remove(path)
        forgetFile(id, path)
        onPathsChanged(listOf(PathChange(path, null, false)))
    }

    fun renamePath(old: String, new: String) {
        var changed = false
        for (f in folders) for (c in f.columns) for (g in c.groups) g.items.replaceAll { if (it == old) new.also { changed = true } else it }
        if (changed) save()
    }

    // ------------------------------------------------------------------ groups

    fun addGroup(id: String, column: Int, title: String): Int {
        val f = folder(id) ?: return 0
        val ci = ensureGroup(f, column)
        f.columns[ci].groups += newGroup(title)
        save()
        return f.columns[ci].groups.size - 1
    }

    fun renameGroup(id: String, column: Int, group: Int, title: String) {
        folder(id)?.columns?.getOrNull(column)?.groups?.getOrNull(group)?.title = title
        save()
    }

    /** Delete a group and its files — or, with keepFiles, just dissolve it into the group above. */
    fun deleteGroup(id: String, column: Int, group: Int, keepFiles: Boolean = false) {
        val f = folder(id) ?: return
        val groups = f.columns[column].groups
        val items = groups.removeAt(group).items
        if (keepFiles) {
            if (items.isNotEmpty()) {
                when {
                    groups.isEmpty() -> groups += Group(newId(), "", items)
                    group > 0 -> groups[group - 1].items += items
                    else -> groups[0].items.addAll(0, items)
                }
            }
        } else items.forEach { remove(it) }
        save()
        if (!keepFiles && items.isNotEmpty()) onPathsChanged(items.map { PathChange(it, null, false) })
    }

    fun moveGroup(id: String, column: Int, group: Int, toColumn: Int, index: Int) {
        val cols = folder(id)?.columns ?: return
        val g = cols[column].groups.removeAt(group)
        val at = if (column == toColumn && index > group) index - 1 else index
        val dest = cols[toColumn].groups
        dest.add(at.coerceIn(0, dest.size), g)
        save()
    }

    // ------------------------------------------------------------------ columns

    fun addColumn(id: String, title: String = ""): Int {
        val cols = folder(id)?.columns ?: return 0
        cols += newColumn(title)
        save()
        return cols.size - 1
    }

    fun renameColumn(id: String, column: Int, title: String) {
        folder(id)?.columns?.getOrNull(column)?.title = title
        save()
    }

    fun deleteColumn(id: String, column: Int, keepFiles: Boolean = false) {
        val cols = folder(id)?.columns ?: return
        val groups = cols.removeAt(column).groups
        val items = groups.flatMap { it.items }
        if (keepFiles) {
            if (cols.isEmpty()) cols += Column(newId(), "", if (items.isNotEmpty()) groups else mutableListOf(newGroup()))
            else if (items.isNotEmpty()) cols[if (column > 0) column - 1 else 0].groups += groups.filter { it.items.isNotEmpty() || it.title.isNotEmpty() }
        } else {
            items.forEach { remove(it) }
            if (cols.isEmpty()) cols += newColumn()
        }
        save()
        if (!keepFiles && items.isNotEmpty()) onPathsChanged(items.map { PathChange(it, null, false) })
    }

    fun moveColumn(id: String, column: Int, index: Int) {
        val cols = folder(id)?.columns ?: return
        val c = cols.removeAt(column)
        cols.add((if (index > column) index - 1 else index).coerceIn(0, cols.size), c)
        save()
    }

    companion object {
        val COLORS = listOf("#8ab4ff", "#7ad7c4", "#9ee493", "#f6d365", "#ffb37a", "#ff8fa3",
            "#d29bff", "#a3a8b8", "#5fb3ff", "#ff7a7a", "#c7a27a", "#6be0ff")

        fun newId() = UUID.randomUUID().toString().replace("-", "").take(10)

        /**
         * A file or folder name this tablet's storage accepts: what Android refuses (: ? * " < > | \ and control
         * characters) becomes a look-alike, so "lec 1: the approach.pdf" reads "lec 1꞉ the approach.pdf". The same swap
         * as the computer's sync makes (reed.syncengine.safe_name), so both sides end up with one name.
         */
        fun safeFileName(name: String): String = buildString {
            for (ch in name) when (ch) {
                ':' -> append('\uA789'); '?' -> append('\uFF1F'); '*' -> append('\uFF0A'); '"' -> append('\uFF02')
                '<' -> append('\uFF1C'); '>' -> append('\uFF1E'); '|' -> append('\uFF5C'); '\\' -> append('\uFF3C')
                else -> if (ch.code >= 32 && ch.code != 127) append(ch)
            }
        }

        fun newGroup(title: String = "") = Group(newId(), title, mutableListOf())
        fun newColumn(title: String = "") = Column(newId(), title, mutableListOf(newGroup()))
    }
}
