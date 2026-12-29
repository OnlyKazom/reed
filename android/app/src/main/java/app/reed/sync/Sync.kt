package app.reed.sync

import android.content.Context
import android.os.Build
import android.os.Handler
import android.os.Looper
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import app.reed.data.AppData
import app.reed.data.LibraryStore
import org.json.JSONArray
import org.json.JSONObject
import java.io.BufferedInputStream
import java.io.BufferedOutputStream
import java.io.Closeable
import java.io.DataInputStream
import java.io.DataOutputStream
import java.io.File
import java.io.IOException
import java.io.RandomAccessFile
import java.net.Inet4Address
import java.net.InetSocketAddress
import java.net.NetworkInterface
import java.net.Socket
import java.security.MessageDigest
import java.security.SecureRandom
import java.util.UUID
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import javax.crypto.Mac
import javax.crypto.SecretKeyFactory
import javax.crypto.spec.PBEKeySpec
import javax.crypto.spec.SecretKeySpec

/*
 * Syncing the library with reed's sync server on the home server (an old phone running Homedroid) — the tablet's side.
 * The server (reed/syncd.py in desktop reed) keeps the library and does the merging; see there for the whole
 * conversation. The computer syncs with the same server on its own, so the two never need to be on together.
 * Books are known by a fingerprint of their contents; pen notes and highlights stay on the tablet.
 */

const val SYNC_PORT = 47121
private const val KDF_ROUNDS = 100_000           // same as reed.syncd.derive_key


/** Messages: 4-byte big-endian length + JSON; a file's bytes follow its header. */
class SyncConn(private val sock: Socket) : Closeable {
    private val input = DataInputStream(BufferedInputStream(sock.getInputStream(), 1 shl 16))
    private val output = DataOutputStream(BufferedOutputStream(sock.getOutputStream(), 1 shl 16))

    fun send(msg: JSONObject) {
        val b = msg.toString().toByteArray(Charsets.UTF_8)
        output.writeInt(b.size); output.write(b); output.flush()
    }

    fun recv(): JSONObject {
        val n = input.readInt()
        if (n < 0 || n > (64 shl 20)) throw IOException("message too large")
        val b = ByteArray(n); input.readFully(b)
        return JSONObject(String(b, Charsets.UTF_8))
    }

    fun sendFile(fp: String, f: File) {
        send(JSONObject().put("op", "file").put("fp", fp).put("size", f.length()))
        f.inputStream().use { it.copyTo(output, 1 shl 16) }
        output.flush()
    }

    fun recvFileInto(size: Long, dst: File) {
        dst.parentFile?.mkdirs()
        dst.outputStream().use { out ->
            var left = size
            val buf = ByteArray(1 shl 16)
            while (left > 0) {
                val n = input.read(buf, 0, minOf(buf.size.toLong(), left).toInt())
                if (n < 0) throw IOException("the computer went away")
                out.write(buf, 0, n); left -= n
            }
        }
    }

    override fun close() = sock.close()
}

/** Size + first and last MiB (the whole file when small), exactly like reed.syncengine.fingerprint. */
object Fingerprint {
    private const val CHUNK = 1 shl 20
    fun of(f: File): String {
        val size = f.length()
        val md = MessageDigest.getInstance("SHA-1")
        md.update(size.toString().toByteArray())
        RandomAccessFile(f, "r").use { r ->
            if (size <= 2L * CHUNK) { val b = ByteArray(size.toInt()); r.readFully(b); md.update(b) }
            else { val b = ByteArray(CHUNK); r.readFully(b); md.update(b); r.seek(size - CHUNK); r.readFully(b); md.update(b) }
        }
        return md.digest().joinToString("") { "%02x".format(it) }
    }
}

/** Fingerprints remembered by path + size + modification time, so a sync doesn't re-read every book. */
class Fingerprints(private val file: File) {
    private val known: JSONObject = runCatching { JSONObject(file.readText()) }.getOrDefault(JSONObject())
    private var dirty = false

    @Synchronized fun of(f: File): String {
        val k = known.optJSONArray(f.path)
        if (k != null && k.optLong(0) == f.length() && k.optLong(1) == f.lastModified()) return k.getString(2)
        val fp = Fingerprint.of(f)
        known.put(f.path, JSONArray().put(f.length()).put(f.lastModified()).put(fp)); dirty = true
        return fp
    }

    @Synchronized fun save() {
        if (!dirty) return
        runCatching { file.parentFile?.mkdirs(); file.writeText(known.toString()) }
        dirty = false
    }
}


/** The password is never sent or kept: it's stretched (PBKDF2) and only proofs made from that travel — like reed.syncd. */
object Account {
    fun key(password: String, saltHex: String): String {
        val spec = PBEKeySpec(password.toCharArray(), hex(saltHex), KDF_ROUNDS, 256)
        return SecretKeyFactory.getInstance("PBKDF2WithHmacSHA256").generateSecret(spec).encoded.toHexString()
    }
    fun proof(keyHex: String, nonce: String): String = Mac.getInstance("HmacSHA256").apply { init(SecretKeySpec(hex(keyHex), "HmacSHA256")) }
        .doFinal(nonce.toByteArray()).toHexString()
    fun newSalt(): String = ByteArray(16).also { SecureRandom().nextBytes(it) }.toHexString()
    internal fun hex(s: String) = ByteArray(s.length / 2) { s.substring(2 * it, 2 * it + 2).toInt(16).toByte() }
    private fun ByteArray.toHexString() = joinToString("") { "%02x".format(it) }
}

class SyncManager(private val data: AppData, private val context: Context) {
    enum class State { OFF, IDLE, SYNCING, OK, ERROR }
    /** A sync server on the home network; [account]: it has an account already (else the first login creates it). */
    class Found(val name: String, val host: String, val port: Int, val server: String, val account: Boolean)
    /** The sync would delete a lot at once (perhaps a library failed to load): ask first. */
    class Question(val deleteServer: List<String>, val deleteHere: List<String>) {
        internal val latch = CountDownLatch(1)
        internal var delete = false
        fun answer(delete: Boolean) { this.delete = delete; latch.countDown() }
    }

    private val prefs = data.prefs
    private val main = Handler(Looper.getMainLooper())
    init {
        // paired with the computer itself (before the home server): that pairing is no use any more — log in instead
        if (prefs.getString("sync_token", null) != null && prefs.getString("sync_user", null) == null)
            prefs.edit().remove("sync_token").remove("sync_server").remove("sync_server_name").remove("sync_host").remove("sync_port").apply()
    }
    val deviceId: String = prefs.getString("sync_device", null) ?: UUID.randomUUID().toString().also { prefs.edit().putString("sync_device", it).apply() }
    var state by mutableStateOf(if (prefs.getString("sync_token", null) == null) State.OFF else State.IDLE); private set
    var message by mutableStateOf(""); private set
    var lastSync by mutableLongStateOf(prefs.getLong("sync_last", 0L)); private set
    var question by mutableStateOf<Question?>(null); private set
    // Compose state, so the sync window and the header icon update the moment the login changes
    var serverName by mutableStateOf(prefs.getString("sync_server_name", null)); private set
    var user by mutableStateOf(prefs.getString("sync_user", null)); private set
    var loggedIn by mutableStateOf(prefs.getString("sync_token", null) != null); private set
    /** Not while a book is open (a sync could move or remove it); the sync waits until it's closed. */
    var reading = false
    private var applying = false
    @Volatile private var busy = false
    private val fps by lazy { Fingerprints(File(context.cacheDir, "fingerprints.json")) }

    // ---------------------------------------------------------------- when to sync

    private val soon = Runnable { syncNow() }
    private val every = object : Runnable { override fun run() { syncNow(); main.postDelayed(this, 15_000) } }   // what changed elsewhere

    /** Sync a moment from now (calls close together make one sync). */
    fun syncSoon(delayMs: Long = 1500) {
        if (!loggedIn) return
        main.removeCallbacks(soon); main.postDelayed(soon, delayMs)
    }

    fun onForeground() { syncSoon(800); main.removeCallbacks(every); main.postDelayed(every, 15_000) }
    fun onBackground() { main.removeCallbacks(every); main.removeCallbacks(soon) }

    /** The library changed here (not by a sync): share it soon. */
    fun libraryChanged() { if (!applying) syncSoon(1000) }

    // ---------------------------------------------------------------- finding the server

    /** Asks whoever answers at host:port; the hello of a reed sync server (version 2 or later), or null. */
    private fun hello(host: String, port: Int, timeoutMs: Int): Pair<SyncConn, JSONObject>? {
        val s = Socket()
        return try {
            s.connect(InetSocketAddress(host, port), timeoutMs); s.soTimeout = timeoutMs
            val c = SyncConn(s)
            val h = c.recv()
            if (h.optString("op") == "hello" && h.optInt("version", 1) >= 2) { s.soTimeout = 120_000; c to h } else { s.close(); null }
        } catch (e: Exception) { runCatching { s.close() }; null }
    }

    /** reed sync servers on this Wi-Fi: every address of the home network is asked at once (a second or two). */
    fun scan(port: Int = SYNC_PORT): List<Found> {
        val prefixes = runCatching {
            NetworkInterface.getNetworkInterfaces().toList().filter { it.isUp && !it.isLoopback }
                .flatMap { it.inetAddresses.toList() }.filterIsInstance<Inet4Address>().filter { it.isSiteLocalAddress }
                .map { it.hostAddress!!.substringBeforeLast('.') }.distinct()
        }.getOrDefault(emptyList())
        val pool = Executors.newFixedThreadPool(48)
        try {
            val jobs = prefixes.flatMap { p -> (1..254).map { "$p.$it" } }.map { host ->
                pool.submit<Found?> {
                    hello(host, port, 800)?.let { (c, h) ->
                        c.close(); Found(h.optString("name", host), host, port, h.getString("server"), h.optBoolean("account"))
                    }
                }
            }
            return jobs.mapNotNull { runCatching { it.get(10, TimeUnit.SECONDS) }.getOrNull() }
        } finally { pool.shutdownNow() }
    }

    /** How servers are looked for (tests replace it, so they don't ask the real network). */
    var scanner: () -> List<Found> = { scan() }

    /** Looks for servers in the background, then calls back on the main thread. */
    fun discover(found: (List<Found>) -> Unit) { Thread { val r = scanner(); main.post { found(r) } }.start() }

    /** The server at a typed address, or null. */
    fun probe(host: String, done: (Found?) -> Unit) {
        Thread {
            val r = hello(host.trim(), SYNC_PORT, 3000)?.let { (c, h) -> c.close(); Found(h.optString("name", host), host.trim(), SYNC_PORT, h.getString("server"), h.optBoolean("account")) }
            main.post { done(r) }
        }.start()
    }

    // ---------------------------------------------------------------- logging in

    /** Log in to the server (or, when it has no account yet, create it). Calls back on the main thread with an error, or null. */
    fun login(server: Found, name: String, password: String, done: (String?) -> Unit) {
        Thread {
            val err = runCatching {
                val (c, hello) = hello(server.host, server.port, 5000) ?: return@runCatching "No reed server answers at ${server.host}."
                c.use {
                    val device = (runCatching { android.provider.Settings.Global.getString(context.contentResolver, "device_name") }.getOrNull() ?: Build.MODEL)
                    val msg = JSONObject().put("user", name.trim()).put("device", deviceId).put("name", device)
                    if (!hello.optBoolean("account")) {
                        val salt = Account.newSalt()
                        c.send(msg.put("op", "create").put("salt", salt).put("key", Account.key(password, salt)))
                    } else {
                        c.send(msg.put("op", "login").put("proof", Account.proof(Account.key(password, hello.getString("salt")), hello.getString("nonce"))))
                    }
                    val r = c.recv()
                    if (r.optString("op") != "loggedin") return@runCatching r.optString("msg", "That didn't work.")
                    prefs.edit().putString("sync_token", r.getString("token")).putString("sync_server", hello.getString("server"))
                        .putString("sync_server_name", hello.optString("name")).putString("sync_host", server.host).putInt("sync_port", server.port)
                        .putString("sync_user", name.trim()).apply()
                    null
                }
            }.getOrElse { "Couldn't reach the server: ${it.message}" }
            main.post {
                if (err == null) {
                    loggedIn = true; serverName = prefs.getString("sync_server_name", null); user = prefs.getString("sync_user", null)
                    state = State.IDLE; syncNow()
                }
                done(err)
            }
        }.start()
    }

    fun logout() {
        prefs.edit().remove("sync_token").remove("sync_server").remove("sync_server_name").remove("sync_host").remove("sync_port").remove("sync_user").apply()
        loggedIn = false; serverName = null; user = null
        state = State.OFF; message = ""
    }

    // ---------------------------------------------------------------- one sync

    fun syncNow() {
        if (!loggedIn || busy) return
        if (reading || data.home == AppData.Home.LOCKED || data.moving != null) { syncSoon(10_000); return }
        busy = true
        state = State.SYNCING; message = "Syncing…"
        Thread {
            val result = runCatching { syncOnce() }
            main.post {
                busy = false
                result.onSuccess { (ok, note) ->
                    state = if (ok) State.OK else State.ERROR
                    message = note
                    if (ok) { lastSync = System.currentTimeMillis(); prefs.edit().putLong("sync_last", lastSync).apply() }
                }.onFailure {
                    state = State.ERROR
                    message = if (it is java.net.SocketTimeoutException || it is java.net.ConnectException || it is java.net.NoRouteToHostException)
                        "Can't reach ${serverName ?: "the server"} — is it on, and is this tablet on the home Wi-Fi?" else "Sync stopped: ${it.message}"
                }
            }
        }.start()
    }

    /** Runs on a background thread; library changes happen on the main thread. Returns (ok, message). */
    private fun syncOnce(): Pair<Boolean, String> {
        val (c, hello) = reach() ?: return false to "Can't find ${serverName ?: "the server"} — is it on, and is this tablet on the home Wi-Fi?"
        c.use {
            c.send(JSONObject().put("op", "auth").put("device", deviceId).put("mac", Account.proof(prefs.getString("sync_token", "")!!, hello.getString("nonce"))))
            val auth = c.recv()
            if (auth.optString("op") != "ok") {
                if (auth.optBoolean("unpaired")) main.post { logout() }
                return false to auth.optString("msg", "The server said no.")
            }
            // what this tablet has
            val layout = onMain { layoutNow() }
            val (snap, paths) = snapshot(layout)
            c.send(JSONObject().put("op", "sync").put("state", snap))
            var r = c.recv()
            if (r.optString("op") == "confirm") {
                val q = Question(r.optJSONArray("delete_server").strings(), r.optJSONArray("delete_here").strings())
                main.post { question = q }
                q.latch.await(5, TimeUnit.MINUTES)
                main.post { question = null }
                c.send(JSONObject().put("op", "decide").put("delete", q.delete))
                r = c.recv()
            }
            if (r.optString("op") != "need") return false to r.optString("msg", "The server stopped the sync.")
            // books the server needs
            val need = r.getJSONArray("fps")
            for (i in 0 until need.length()) {
                val fp = need.getString(i)
                val f = paths[fp]?.let(::File)
                if (f != null && f.isFile) c.sendFile(fp, f) else c.send(JSONObject().put("op", "missing").put("fp", fp))
            }
            // the merged library, and the books this tablet doesn't have yet
            r = c.recv()
            val merged = r.getJSONObject("merged")
            val idmap = r.optJSONObject("idmap")?.let { o -> o.keys().asSequence().associateWith { o.getString(it) } }.orEmpty()
            val incoming = File(data.store.root, ".reed-incoming").apply { mkdirs() }
            val staged = HashMap<String, File>()
            val send = r.getJSONArray("send")
            try {
                for (i in 0 until send.length()) {
                    val head = c.recv()
                    val dst = File(incoming, head.getString("fp").replace('#', '-') + ".part")
                    c.recvFileInto(head.getLong("size"), dst)
                    staged[head.getString("fp")] = dst
                }
                // nothing new: the library isn't touched (no redraw)
                val ok = if (staged.isEmpty() && idmap.isEmpty() && !differs(snap, merged)) merged.getJSONObject("books").keys().asSequence().all { it in paths }
                    else onMain { apply(merged, idmap, paths, staged) }
                c.send(JSONObject().put("op", "applied").put("ok", ok))
                runCatching { c.recv() }
                fps.save()
                val n = send.length() + need.length()
                return true to (if (n == 0) "Up to date" else "Synced ($n book${if (n == 1) "" else "s"} sent or received)")
            } finally {
                incoming.listFiles()?.forEach { it.delete() }; incoming.delete()
            }
        }
    }

    private var lastScan = 0L

    /** The server this tablet is logged in to: at its last address, or found again on the network (at most every 10 minutes). */
    private fun reach(): Pair<SyncConn, JSONObject>? {
        val want = prefs.getString("sync_server", null) ?: return null
        val port = prefs.getInt("sync_port", SYNC_PORT)
        prefs.getString("sync_host", null)?.let { host ->
            hello(host, port, 4000)?.let { (c, h) -> if (h.getString("server") == want) return c to h else c.close() }
        }
        if (System.currentTimeMillis() - lastScan < 10 * 60_000) return null
        lastScan = System.currentTimeMillis()
        val pick = scanner().firstOrNull { it.server == want && it.port == port } ?: return null
        prefs.edit().putString("sync_host", pick.host).apply()
        return hello(pick.host, port, 4000)
    }

    // ---------------------------------------------------------------- snapshot

    /** The layout with file paths (read on the main thread, where the library lives). */
    private class Layout(val folders: JSONArray, val changed: Long)

    private fun layoutNow(): Layout {
        runCatching { data.store.sync() }      // books on disk but missing from the list are still there — never "deleted"
        val arr = JSONArray()
        for (f in data.store.folders) {
            val cols = JSONArray()
            for (c in f.columns) {
                val groups = JSONArray()
                for (g in c.groups) groups.put(JSONObject().put("id", g.id).put("title", g.title).put("items", JSONArray(g.items.toList())))
                cols.put(JSONObject().put("id", c.id).put("title", c.title).put("groups", groups))
            }
            arr.put(JSONObject().put("id", f.id).put("name", f.name).put("color", f.color).put("emoji", f.emoji).put("columns", cols))
        }
        return Layout(arr, data.store.changedAt())
    }

    /** Paths → fingerprints (off the main thread: reading books takes a moment the first time). */
    private fun snapshot(layout: Layout): Pair<JSONObject, Map<String, String>> {
        val books = JSONObject()
        val paths = HashMap<String, String>()
        val folders = layout.folders
        for (i in 0 until folders.length()) {
            val cols = folders.getJSONObject(i).getJSONArray("columns")
            for (ci in 0 until cols.length()) {
                val groups = cols.getJSONObject(ci).getJSONArray("groups")
                for (gi in 0 until groups.length()) {
                    val g = groups.getJSONObject(gi)
                    val items = g.getJSONArray("items")
                    val fpItems = JSONArray()
                    for (k in 0 until items.length()) {
                        val f = File(items.getString(k))
                        if (!f.isFile) continue
                        val base = fps.of(f)
                        var fp = base; var n = 2
                        while (books.has(fp)) fp = "$base#${n++}"
                        books.put(fp, JSONObject().put("name", f.name).put("size", f.length()))
                        paths[fp] = f.path
                        fpItems.put(fp)
                    }
                    g.put("items", fpItems)
                }
            }
        }
        val state = JSONObject()
        onMain {
            for ((fp, p) in paths) {
                val e = JSONObject()
                data.position(p)?.let { pos ->
                    e.put("pos", JSONObject().put("page", pos.page).put("frac", pos.frac.toDouble()).put("pages", data.int("doc_${data.docKey(p)}_pages", 0))
                        .put("t", data.positionStamp(p)))
                }
                if (data.hasDoneMark(p)) e.put("done", JSONObject().put("v", data.isDone(p)).put("t", data.doneStamp(p)))
                if (e.length() > 0) state.put(fp, e)
            }
        }
        val planner = onMain { data.planner.toJson() }                // deadlines and to-dos travel along
        return JSONObject().put("changed", layout.changed).put("folders", folders).put("books", books).put("state", state)
            .put("planner", planner).put("map", mapPlaces(folders)) to paths
    }

    // ---------------------------------------------------------------- applying the merged library (main thread)

    private fun apply(merged: JSONObject, idmap: Map<String, String>, paths: Map<String, String>, staged: Map<String, File>): Boolean {
        applying = true
        try {
            val store = data.store
            val old = store.folders.associateBy { idmap[it.id] ?: it.id }
            val books = merged.getJSONObject("books")
            val changes = ArrayList<LibraryStore.PathChange>()
            val where = HashMap<String, String>()
            var complete = true
            val takenDirs = HashSet<String>()
            val newFolders = ArrayList<LibraryStore.Folder>()
            val mf = merged.getJSONArray("folders")
            for (i in 0 until mf.length()) {
                val o = mf.getJSONObject(i)
                val id = o.getString("id")
                val prev = old[id]
                var dir = prev?.dir?.takeIf { it.isNotEmpty() } ?: store.freeDirName(o.getString("name"), null)
                if (prev == null) { var n = 2; val b = dir; while (dir in takenDirs) dir = "$b (${n++})" }
                takenDirs += dir
                val fdir = File(store.root, dir).apply { mkdirs() }
                val cols = ArrayList<LibraryStore.Column>()
                val ca = o.getJSONArray("columns")
                for (ci in 0 until ca.length()) {
                    val co = ca.getJSONObject(ci)
                    val groups = ArrayList<LibraryStore.Group>()
                    val ga = co.getJSONArray("groups")
                    for (gi in 0 until ga.length()) {
                        val go = ga.getJSONObject(gi)
                        val items = ArrayList<String>()
                        val ia = go.getJSONArray("items")
                        for (k in 0 until ia.length()) {
                            val fp = ia.getString(k)
                            var target = File(fdir, LibraryStore.safeFileName(books.getJSONObject(fp).getString("name")))   // (an older computer may send any name)
                            var cur = paths[fp]?.let(::File)?.takeIf { it.exists() }
                            if (cur == null && target.isFile && runCatching { fps.of(target) }.getOrNull() == fp.substringBefore('#')) cur = target
                            when {
                                cur != null -> if (cur.canonicalPath != target.canonicalPath) {
                                    target = free(target); move(cur, target)
                                    changes += LibraryStore.PathChange(cur.path, target.path, false)
                                } else target = cur
                                staged[fp]?.exists() == true -> { target = free(target); move(staged.getValue(fp), target) }
                                else -> { complete = false; continue }        // not here yet: next time
                            }
                            where[fp] = target.path
                            items += target.path
                        }
                        groups += LibraryStore.Group(go.getString("id"), go.optString("title"), items)
                    }
                    cols += LibraryStore.Column(co.getString("id"), co.optString("title"), groups)
                }
                newFolders += LibraryStore.Folder(id, o.getString("name"), o.optString("color", prev?.color ?: LibraryStore.COLORS[0]),
                    o.optString("emoji"), dir, cols)
            }
            // books deleted on the computer: into reed's trash (Documents/reed/.reed/trash), not gone for good
            for ((fp, p) in paths) if (!books.has(fp)) {
                val f = File(p)
                if (f.exists()) { data.trash(f); changes += LibraryStore.PathChange(p, null, false) }
            }
            for ((id, f) in old) if (newFolders.none { it.id == id }) {
                val d = store.folderDir(f)
                if (d.isDirectory && d.listFiles().isNullOrEmpty()) d.delete()
            }
            store.replaceFolders(newFolders)
            data.carryOver(changes)
            merged.optJSONObject("planner")?.let { data.planner.replaceFrom(it) }
            merged.optJSONObject("map")?.let { if (writeMap(it)) data.placesRevision.value += 1 }
            // reading positions and check marks newer than this tablet's
            merged.optJSONObject("state")?.let { st ->
                for (fp in st.keys()) {
                    val p = where[fp] ?: continue
                    val e = st.getJSONObject(fp)
                    e.optJSONObject("pos")?.let { pos ->
                        val t = pos.optLong("t")
                        if (t > data.positionStamp(p)) {
                            val mine = data.position(p)
                            data.putSyncedPosition(p, AppData.Position(pos.optInt("page"), pos.optDouble("frac").toFloat(),
                                mine?.zoom ?: 1f, mine?.fit ?: "width"), pos.optInt("pages"), t)     // zoom stays this tablet's own
                        }
                    }
                    e.optJSONObject("done")?.let { d -> val t = d.optLong("t"); if (t > data.doneStamp(p)) data.putSyncedDone(p, d.optBoolean("v"), t) }
                }
            }
            return complete
        } finally {
            main.postDelayed({ applying = false }, 500)
        }
    }

    /** Would applying [merged] change anything here? Folders, books and their names, the planner, reading positions or check marks newer than this tablet's, star map places and icons. */
    private fun differs(snap: JSONObject, merged: JSONObject): Boolean {
        if (canon(snap.opt("folders")) != canon(merged.opt("folders")) || canon(snap.opt("books")) != canon(merged.opt("books"))) return true
        merged.optJSONObject("planner")?.let { if (plannerKey(it) != plannerKey(snap.optJSONObject("planner"))) return true }
        merged.optJSONObject("map")?.let { if (mapDiffers(snap.optJSONObject("map"), it)) return true }
        val mine = snap.optJSONObject("state") ?: JSONObject()
        merged.optJSONObject("state")?.let { st ->
            for (fp in st.keys()) for (field in listOf("pos", "done")) {
                val t = st.getJSONObject(fp).optJSONObject(field)?.optLong("t") ?: 0L
                if (t > (mine.optJSONObject(fp)?.optJSONObject(field)?.optLong("t") ?: 0L)) return true
            }
        }
        return false
    }

    // ---------------------------------------------------------------- the star map's places (ui/MapState.kt)
    // {"stars": {folder id: {"at": {"v": [x, y], "t"}, "icon": {"v": name or "", "t"}}}, "boxes": {column id: {"at": …}}}
    // t: when it last changed here (prefs map_t_<star|box|icon>_<id>); the server keeps the newest (reed.syncengine.merge_map).

    private fun xy(key: String): List<Double>? =
        prefs.getString(key, null)?.split(",")?.mapNotNull { it.toDoubleOrNull() }?.takeIf { it.size == 2 }

    private fun when_(key: String) = prefs.getLong("map_t_$key", 0L)

    private fun mapPlaces(folders: JSONArray): JSONObject {
        val stars = JSONObject(); val boxes = JSONObject()
        for (i in 0 until folders.length()) {
            val f = folders.getJSONObject(i); val fid = f.getString("id")
            val rec = JSONObject()
            xy("map_star_$fid")?.let { rec.put("at", JSONObject().put("v", JSONArray(it)).put("t", when_("star_$fid"))) }
            val icon = prefs.getString("map_icon_$fid", null).orEmpty(); val t = when_("icon_$fid")
            if (icon.isNotEmpty() || t > 0) rec.put("icon", JSONObject().put("v", icon).put("t", t))
            if (rec.length() > 0) stars.put(fid, rec)
            val cols = f.getJSONArray("columns")
            for (ci in 0 until cols.length()) {
                val cid = cols.getJSONObject(ci).getString("id")
                xy("map_box_$cid")?.let { boxes.put(cid, JSONObject().put("at", JSONObject().put("v", JSONArray(it)).put("t", when_("box_$cid")))) }
            }
        }
        return JSONObject().put("stars", stars).put("boxes", boxes)
    }

    /** Two icon names, or two places (the same to a tenth: the computer keeps them to one decimal). */
    private fun same(a: Any?, b: Any?): Boolean =
        if (a is JSONArray && b is JSONArray) a.length() == b.length() && (0 until a.length()).all { Math.abs(a.optDouble(it) - b.optDouble(it)) < 0.06 }
        else a?.toString() == b?.toString()

    /** Would taking [merged]'s places and icons change this tablet's ([mine])? */
    private fun mapDiffers(mine: JSONObject?, merged: JSONObject): Boolean {
        for (kind in listOf("stars", "boxes")) {
            val m = merged.optJSONObject(kind) ?: continue
            for (key in m.keys()) {
                val rec = m.getJSONObject(key)
                for (field in rec.keys()) {
                    val v = rec.getJSONObject(field)
                    val here = mine?.optJSONObject(kind)?.optJSONObject(key)?.optJSONObject(field)
                    if (here == null) { if (field != "icon" || v.optString("v").isNotEmpty()) return true }
                    else if (v.optLong("t") >= here.optLong("t") && !same(v.opt("v"), here.opt("v"))) return true
                }
            }
        }
        return false
    }

    /** Places and icons the other device changed more recently (or this tablet never had). True if anything changed. */
    private fun writeMap(m: JSONObject): Boolean {
        val e = prefs.edit()
        var changed = false
        fun take(kind: String, id: String, key: String, rec: JSONObject?) {
            if (rec == null || rec.optLong("t") < when_("${kind}_$id")) return
            if (kind == "icon") {
                val v = rec.optString("v")
                if (v == prefs.getString(key, null).orEmpty()) return
                if (v.isEmpty()) e.remove(key) else e.putString(key, v)
            } else {
                val v = rec.optJSONArray("v")?.takeIf { it.length() == 2 } ?: return
                val here = xy(key)
                if (here != null && same(v, JSONArray(here))) return
                e.putString(key, "${v.getDouble(0).toFloat()},${v.getDouble(1).toFloat()}")
            }
            e.putLong("map_t_${kind}_$id", rec.optLong("t"))
            changed = true
        }
        m.optJSONObject("stars")?.let { st -> for (fid in st.keys()) st.getJSONObject(fid).let {
            take("star", fid, "map_star_$fid", it.optJSONObject("at")); take("icon", fid, "map_icon_$fid", it.optJSONObject("icon")) } }
        m.optJSONObject("boxes")?.let { bx -> for (cid in bx.keys()) take("box", cid, "map_box_$cid", bx.getJSONObject(cid).optJSONObject("at")) }
        e.apply()
        return changed
    }

    /** The same JSON always gives the same text (keys sorted). */
    private fun canon(x: Any?): String = when (x) {
        is JSONObject -> x.keys().asSequence().sorted().joinToString(",", "{", "}") { JSONObject.quote(it) + ":" + canon(x.opt(it)) }
        is JSONArray -> (0 until x.length()).joinToString(",", "[", "]") { canon(x.opt(it)) }
        is String -> JSONObject.quote(x)
        null, JSONObject.NULL -> "null"
        else -> x.toString()
    }

    /** Deadlines and to-dos as the merge sees them (like reed.syncengine._planner_records). */
    private fun plannerKey(p: JSONObject?): String {
        if (p == null) return ""
        val d = p.optJSONArray("deadlines")?.let { a -> (0 until a.length()).map { a.getJSONObject(it) }
            .map { listOf(it.optString("id"), it.optString("title"), it.optString("date"), it.optBoolean("done"), it.optLong("done_at")) }
            .sortedBy { it[0] as String } }.orEmpty()
        val t = p.optJSONObject("todos")?.let { o -> o.keys().asSequence().sorted().map { fid -> fid to o.getJSONArray(fid).let { a ->
            (0 until a.length()).map { a.getJSONObject(it) }.map { listOf(it.optString("id"), it.optString("text"), it.optBoolean("done"), it.optLong("done_at")) } } }
            .filter { it.second.isNotEmpty() }.toList() }.orEmpty()
        return "$d|$t"
    }

    private fun free(f: File): File {
        if (!f.exists()) return f
        var n = 2
        while (true) { val c = File(f.parentFile, "${f.nameWithoutExtension} ($n)${if (f.extension.isEmpty()) "" else "." + f.extension}"); if (!c.exists()) return c; n++ }
    }

    private fun move(from: File, to: File) {
        to.parentFile?.mkdirs()
        if (!from.renameTo(to)) { from.copyTo(to); from.delete() }
    }

    // ---------------------------------------------------------------- bits

    private fun <T> onMain(block: () -> T): T {
        if (Looper.myLooper() == Looper.getMainLooper()) return block()
        val latch = CountDownLatch(1)
        var out: Result<T>? = null
        main.post { out = runCatching(block); latch.countDown() }
        latch.await()
        return out!!.getOrThrow()
    }

    private fun JSONArray?.strings() = if (this == null) emptyList() else List(length()) { getString(it) }
}
