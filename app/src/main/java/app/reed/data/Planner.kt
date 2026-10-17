package app.reed.data

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.setValue
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.time.LocalDate
import java.time.temporal.ChronoUnit
import java.util.UUID

/**
 * The planner: deadlines (shown in the library) and a to-do list for each folder (shown inside it).
 * Same file and format as desktop reed's ~/.local/share/reed/planner.json:
 *   {"deadlines": [{"id", "title", "date": "YYYY-MM-DD", "done", "done_at"}],
 *    "todos": {folder id: [{"id", "text", "done", "done_at"}]}}       (to-dos in your order)
 */
class Planner(file: File) {
    class Deadline(val id: String, var title: String, var date: String, var done: Boolean = false, var doneAt: Long = 0)
    class Todo(val id: String, var text: String, var done: Boolean = false, var doneAt: Long = 0)

    var file = file
    private val deadlineList = mutableListOf<Deadline>()
    private val todoLists = LinkedHashMap<String, MutableList<Todo>>()
    /** Bumps on every change; screens read it so they redraw. */
    var revision by mutableIntStateOf(0); private set

    init { load() }

    /** Read another planner file instead (the library moved to Documents/reed, or was taken back there). */
    fun reopen(f: File) {
        file = f
        deadlineList.clear(); todoLists.clear()
        load()
        revision++
    }

    private fun load() {
        val o = runCatching { JSONObject(file.readText()) }.getOrNull() ?: return
        o.optJSONArray("deadlines")?.let { a ->
            for (i in 0 until a.length()) a.getJSONObject(i).let {
                deadlineList += Deadline(it.getString("id"), it.optString("title"), it.optString("date"), it.optBoolean("done"), it.optLong("done_at"))
            }
        }
        o.optJSONObject("todos")?.let { t ->
            for (fid in t.keys()) {
                val a = t.getJSONArray(fid)
                todoLists[fid] = MutableList(a.length()) { i -> a.getJSONObject(i).let {
                    Todo(it.getString("id"), it.optString("text"), it.optBoolean("done"), it.optLong("done_at")) } }
            }
        }
    }

    /** Syncing: what this planner holds (+ when it last changed), and taking the merged one. */
    fun toJson(): JSONObject = buildJson().put("changed", if (file.exists()) file.lastModified() else 0L)

    fun replaceFrom(o: JSONObject) {
        deadlineList.clear(); todoLists.clear()
        o.optJSONArray("deadlines")?.let { a ->
            for (i in 0 until a.length()) a.getJSONObject(i).let {
                deadlineList += Deadline(it.getString("id"), it.optString("title"), it.optString("date"), it.optBoolean("done"), it.optLong("done_at"))
            }
        }
        o.optJSONObject("todos")?.let { t ->
            for (fid in t.keys()) {
                val a = t.getJSONArray(fid)
                todoLists[fid] = MutableList(a.length()) { i -> a.getJSONObject(i).let {
                    Todo(it.getString("id"), it.optString("text"), it.optBoolean("done"), it.optLong("done_at")) } }
            }
        }
        save()
    }

    private fun buildJson(): JSONObject {
        val d = JSONArray()
        deadlineList.forEach { d.put(JSONObject().put("id", it.id).put("title", it.title).put("date", it.date).put("done", it.done).put("done_at", it.doneAt)) }
        val t = JSONObject()
        todoLists.forEach { (fid, list) ->
            t.put(fid, JSONArray().apply { list.forEach { put(JSONObject().put("id", it.id).put("text", it.text).put("done", it.done).put("done_at", it.doneAt)) } })
        }
        return JSONObject().put("deadlines", d).put("todos", t)
    }

    fun save() {
        val d = JSONArray()
        deadlineList.forEach { d.put(JSONObject().put("id", it.id).put("title", it.title).put("date", it.date).put("done", it.done).put("done_at", it.doneAt)) }
        val t = JSONObject()
        todoLists.forEach { (fid, list) ->
            t.put(fid, JSONArray().apply { list.forEach { put(JSONObject().put("id", it.id).put("text", it.text).put("done", it.done).put("done_at", it.doneAt)) } })
        }
        runCatching {
            file.parentFile?.mkdirs()
            val tmp = File(file.path + ".tmp")
            tmp.writeText(JSONObject().put("deadlines", d).put("todos", t).toString(1))
            tmp.renameTo(file)
        }
        revision++
    }

    private fun newId() = UUID.randomUUID().toString().replace("-", "").take(10)

    // ---- deadlines

    fun deadlines(done: Boolean): List<Deadline> {
        val l = deadlineList.filter { it.done == done }
        return if (done) l.sortedByDescending { it.doneAt } else l.sortedWith(compareBy({ it.date }, { it.title.lowercase() }))
    }

    fun addDeadline(title: String, date: LocalDate) { deadlineList += Deadline(newId(), title, date.toString()); save() }

    fun updateDeadline(id: String, title: String, date: LocalDate) {
        deadlineList.firstOrNull { it.id == id }?.let { it.title = title; it.date = date.toString(); save() }
    }

    // ---- to-dos

    fun todos(fid: String, done: Boolean): List<Todo> {
        val l = todoLists[fid].orEmpty().filter { it.done == done }
        return if (done) l.sortedByDescending { it.doneAt } else l
    }

    fun addTodo(fid: String, text: String) { todoLists.getOrPut(fid) { mutableListOf() } += Todo(newId(), text); save() }

    fun renameTodo(fid: String, id: String, text: String) { todoLists[fid]?.firstOrNull { it.id == id }?.let { it.text = text; save() } }

    /** Move an open to-do from one place to another among the open ones (while dragging; save() at the end). */
    fun moveTodo(fid: String, from: Int, to: Int) {
        val list = todoLists[fid] ?: return
        val open = list.filter { !it.done }.toMutableList()
        if (from !in open.indices || to !in open.indices) return
        open.add(to, open.removeAt(from))
        todoLists[fid] = (open + list.filter { it.done }).toMutableList()
        revision++
    }

    fun forgetFolder(fid: String) { if (todoLists.remove(fid) != null) save() }

    // ---- both

    fun setDone(id: String, done: Boolean, fid: String? = null) {
        val now = if (done) System.currentTimeMillis() else 0L
        if (fid == null) deadlineList.firstOrNull { it.id == id }?.let { it.done = done; it.doneAt = now }
        else todoLists[fid]?.firstOrNull { it.id == id }?.let { it.done = done; it.doneAt = now }
        save()
    }

    fun delete(id: String, fid: String? = null) {
        if (fid == null) deadlineList.removeAll { it.id == id } else todoLists[fid]?.removeAll { it.id == id }
        save()
    }

    companion object {
        /** ("in 3 days", urgency) — urgency: late, soon (≤ 2 days), week (≤ 7), later. */
        fun daysLeft(date: String): Pair<String, String> {
            val d = runCatching { LocalDate.parse(date) }.getOrNull() ?: return "" to "later"
            val n = ChronoUnit.DAYS.between(LocalDate.now(), d)
            return when {
                n < 0 -> "${-n} day${if (n == -1L) "" else "s"} late" to "late"
                n == 0L -> "today" to "soon"
                n == 1L -> "tomorrow" to "soon"
                else -> "in $n days" to (if (n <= 2) "soon" else if (n <= 7) "week" else "later")
            }
        }
    }
}
