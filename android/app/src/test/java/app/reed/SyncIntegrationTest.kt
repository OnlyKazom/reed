package app.reed

import android.content.Context
import android.os.Looper
import androidx.test.core.app.ApplicationProvider
import app.reed.data.AppData
import app.reed.sync.SyncManager
import org.json.JSONArray
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import java.io.File
import java.net.ServerSocket
import java.util.concurrent.TimeUnit

/**
 * The tablet's sync code against the real sync server from desktop reed (reed/syncd.py), started here, with the
 * computer's side (reed/syncclient.py on a sandboxed computer library) syncing with the same server on its own:
 * the account, first syncs, books going both ways through the server, positions, a deletion, the planner.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class SyncIntegrationTest {
    private val context: Context = ApplicationProvider.getApplicationContext()
    private val reedDir = File(System.getProperty("user.dir"), "../../linux").canonicalFile
    private val python = File(reedDir, ".venv/bin/python")
    // under the home directory (the computer's trash doesn't work in /tmp), cleaned up afterwards
    private val box = File(System.getProperty("user.home"), ".cache/reed-sync-it-${System.nanoTime()}")
    private val pcDocs = File(box, "docs/reed")
    private var server: Process? = null
    private var port = 0
    private val env by lazy {
        mapOf("PYTHONPATH" to reedDir.path, "XDG_CONFIG_HOME" to File(box, "config").path, "XDG_DATA_HOME" to File(box, "data").path,
            "XDG_CACHE_HOME" to File(box, "cache").path, "XDG_RUNTIME_DIR" to File(box, "rt").apply { mkdirs() }.path, "QT_QPA_PLATFORM" to "offscreen")
    }

    @Before fun start() {
        assumeTrue("desktop reed is next to this project", python.canExecute())
        AppData.forgetForTests(); AppData.accessForTests = null
        context.getSharedPreferences("reed", Context.MODE_PRIVATE).edit().clear().commit()
        for (d in listOf("config", "data", "cache")) File(box, d).mkdirs()
        File(box, "config/user-dirs.dirs").writeText("XDG_DOCUMENTS_DIR=\"${File(box, "docs").path}\"\n")
        port = ServerSocket(0).use { it.localPort }
        server = ProcessBuilder(python.path, "-m", "reed.syncd", "--port", "$port", "--data", File(box, "server").path).apply {
            environment().putAll(mapOf("PYTHONPATH" to reedDir.path))
            redirectErrorStream(true)
            redirectOutput(File(box, "server.log"))
        }.start()
        val end = System.currentTimeMillis() + 15000
        while (System.currentTimeMillis() < end && runCatching { java.net.Socket("127.0.0.1", port).close() }.isFailure) Thread.sleep(100)
        File(box, "pc.py").writeText("""
            import sys
            from reed.syncclient import Client
            c = Client()
            if sys.argv[1] in ("set", "get"):
                from PySide6.QtCore import QSettings
                s = QSettings("reed", "reed")
                if sys.argv[1] == "set":
                    s.setValue(sys.argv[2], sys.argv[3]); s.sync(); print("OK")
                else:
                    print(s.value(sys.argv[2], "-"))
            elif sys.argv[1] in ("create", "login"):
                print(c.login("127.0.0.1", int(sys.argv[2]), "me", "pw", create=sys.argv[1] == "create") or "OK")
            else:
                from reed.syncpc import PcLibrary
                r = c.sync_once(PcLibrary())
                print("OK" if r["ok"] else r["note"])
        """.trimIndent())
    }

    @After fun stop() {
        server?.destroy()
        AppData.forgetForTests()
        box.deleteRecursively()
    }

    /** The computer's side: create the account / log in / sync once. */
    private fun pc(vararg args: String): String {
        val p = ProcessBuilder(python.path, File(box, "pc.py").path, *args).apply { environment().putAll(env); redirectErrorStream(true) }.start()
        val out = p.inputStream.bufferedReader().readText()
        p.waitFor(60, TimeUnit.SECONDS)
        return out.trim().lines().last()
    }

    private fun pdf(dir: File, name: String, kb: Int = 30) = File(dir, name).apply {
        parentFile!!.mkdirs(); writeText(("%PDF $name\n").repeat(kb * 60))
    }

    /** The computer's library as desktop reed stores it. */
    private fun seedComputer(vararg books: String) {
        val im = File(pcDocs, "Internal medicine")
        val items = JSONArray(books.map { pdf(im, it).path })
        val lib = JSONObject().put("version", 2).put("folders", JSONArray().put(JSONObject().put("id", "pcfolder1").put("name", "Internal medicine")
            .put("dir", "Internal medicine").put("color", "#ac2727").put("emoji", "♈").put("columns", JSONArray().put(
                JSONObject().put("id", "pccol1").put("title", "theory").put("groups", JSONArray().put(
                    JSONObject().put("id", "pcgroup1").put("title", "cardio").put("items", items)))))))
        File(box, "data/reed").mkdirs()
        File(box, "data/reed/library.json").writeText(lib.toString())
    }

    private fun computerLibrary() = JSONObject(File(box, "data/reed/library.json").readText())
    private fun computerBooks() = computerLibrary().getJSONArray("folders").let { fs ->
        (0 until fs.length()).flatMap { i -> fs.getJSONObject(i).getJSONArray("columns").let { cs -> (0 until cs.length()).flatMap { c ->
            cs.getJSONObject(c).getJSONArray("groups").let { gs -> (0 until gs.length()).flatMap { g ->
                gs.getJSONObject(g).getJSONArray("items").let { it -> (0 until it.length()).map { k -> File(it.getString(k)).name } } } } } } } }.sorted()

    private fun waitFor(what: String, cond: () -> Boolean) {
        val end = System.currentTimeMillis() + 30000
        while (!cond() && System.currentTimeMillis() < end) { shadowOf(Looper.getMainLooper()).idleFor(50, TimeUnit.MILLISECONDS); Thread.sleep(20) }
        assertTrue("timed out: $what\n" + File(box, "server.log").takeIf { it.exists() }?.readText().orEmpty(), cond())
    }

    private fun syncAndWait(data: AppData) {
        data.sync.syncNow()
        waitFor("sync") { data.sync.state != SyncManager.State.SYNCING }
        assertEquals(data.sync.message, SyncManager.State.OK, data.sync.state)
    }

    /** Log the tablet in (it syncs right away); returns the error, or null. */
    private fun login(data: AppData, password: String = "pw"): String? {
        var err: String? = "waiting"
        data.sync.login(SyncManager.Found("server", "127.0.0.1", port, "", true), "Me", password) { err = it }
        waitFor("login") { err != "waiting" }
        if (err == null) waitFor("first sync") { data.sync.state == SyncManager.State.OK || data.sync.state == SyncManager.State.ERROR }
        return err
    }

    /** Seen on the tablet: a book named "lec 1: the approach.pdf" on the computer stopped every sync (Android refuses ':'). */
    @Test fun aNameTheTabletCantStoreIsSwappedOnBoth() {
        seedComputer("lec 1: the approach.pdf", "L2.pdf")
        assertEquals("OK", pc("create", "$port"))
        assertEquals("OK", pc("sync"))
        val data = AppData.get(context)
        assertNull(login(data))
        assertEquals(data.sync.message, SyncManager.State.OK, data.sync.state)
        val safe = "lec 1꞉ the approach.pdf"
        assertEquals(listOf("L2.pdf", safe), data.store.files(data.store.folders.single()).map { File(it).name }.sorted())
        assertEquals("OK", pc("sync"))
        assertEquals("the computer's file got the same name", listOf("L2.pdf", safe), computerBooks())
        assertTrue(File(pcDocs, "Internal medicine/$safe").isFile)
        assertFalse(File(pcDocs, "Internal medicine/lec 1: the approach.pdf").exists())
        syncAndWait(data)                                     // and the next sync has nothing to change
        assertEquals("Up to date", data.sync.message)
    }

    /** The tablet can be the first device: it creates the account; a wrong password is refused elsewhere. */
    @Test fun theTabletCreatesTheAccountAndTheComputerLogsIn() {
        val data = AppData.get(context)
        assertNull(login(data))
        assertTrue(data.sync.loggedIn)
        assertEquals("Me", data.sync.user)
        assertFalse("the password isn't kept", context.getSharedPreferences("reed", Context.MODE_PRIVATE).all.values.any { it == "pw" })
        assertEquals("the computer logs in with the same name (any case) and password", "OK", pc("login", "$port"))
        AppData.forgetForTests()
        context.getSharedPreferences("reed", Context.MODE_PRIVATE).edit().clear().commit()
        val other = AppData.get(context)
        assertEquals("Wrong name or password.", login(other, "nope"))
        assertFalse(other.sync.loggedIn)
    }

    @Test fun booksGoBothWaysThroughTheServer() {
        seedComputer("L1.pdf", "L2.pdf", "L3.pdf")
        val data = AppData.get(context)
        // the tablet already has L1 (same file) in a folder of the same name, plus a book the computer doesn't have
        val outside = TestSupport.createTempDir()
        val f = data.store.addFolder("Internal medicine")
        data.store.placeFiles(f.id, listOf(pdf(outside, "L1.pdf").path, pdf(outside, "tablet notes.pdf").path))
        data.store.renameGroup(f.id, 0, 0, "cardio")
        val l1 = data.store.files(f).first()
        data.savePosition(l1, AppData.Position(12, 0.5f, 1f, "width"), 40)

        // the computer goes first and puts its library on the server; later the tablet logs in
        assertEquals("OK", pc("create", "$port"))
        assertEquals("OK", pc("sync"))
        assertNull(login(data))
        assertEquals(data.sync.message, SyncManager.State.OK, data.sync.state)
        // the tablet has all four books; its folder took the computer's ids; nothing was copied twice
        val tf = data.store.folders.single()
        assertEquals("pcfolder1", tf.id)
        assertEquals(listOf("L1.pdf", "L2.pdf", "L3.pdf", "tablet notes.pdf"), data.store.files(tf).map { File(it).name }.sorted())
        // the computer, next time it's on, gets the tablet's book and reading position from the server
        assertEquals("OK", pc("sync"))
        assertEquals(listOf("L1.pdf", "L2.pdf", "L3.pdf", "tablet notes.pdf"), computerBooks())
        assertTrue(File(pcDocs, "Internal medicine/tablet notes.pdf").isFile)
        val conf = File(box, "config/reed/reed.conf").readText()
        assertTrue("position on the computer:\n$conf", conf.contains("page=12"))

        // delete a book on the tablet: it goes on the computer too (into its trash)
        val l2 = data.store.files(data.store.folders.single()).first { it.endsWith("L2.pdf") }
        data.store.deleteFile(tf.id, l2)
        syncAndWait(data)
        assertEquals("OK", pc("sync"))
        assertEquals(listOf("L1.pdf", "L3.pdf", "tablet notes.pdf"), computerBooks())
        assertFalse(File(pcDocs, "Internal medicine/L2.pdf").exists())
        assertTrue("in the computer's trash", File(box, "data/Trash/files").listFiles().orEmpty().any { it.name.startsWith("L2") })

        // the computer adds a book and renames a group: the tablet follows
        val lib = computerLibrary()
        val g = lib.getJSONArray("folders").getJSONObject(0).getJSONArray("columns").getJSONObject(0).getJSONArray("groups").getJSONObject(0)
        g.put("title", "cardiology")
        g.getJSONArray("items").put(pdf(File(pcDocs, "Internal medicine"), "L4.pdf").path)
        File(box, "data/reed/library.json").writeText(lib.toString())
        assertEquals("OK", pc("sync"))
        syncAndWait(data)
        val after = data.store.folders.single()
        assertEquals("cardiology", after.columns[0].groups[0].title)
        assertTrue(data.store.files(after).any { it.endsWith("L4.pdf") && File(it).isFile })

        // deadlines and to-dos travel both ways
        data.planner.addDeadline("OSCE", java.time.LocalDate.now().plusDays(3))
        data.planner.addTodo(after.id, "Revise ECG")
        File(box, "data/reed/planner.json").writeText("""{"deadlines": [{"id": "pc1", "title": "Cardiology exam", "date": "2026-11-01", "done": false}], "todos": {}}""")
        syncAndWait(data)
        assertEquals("OK", pc("sync"))
        syncAndWait(data)
        val pcPlan = JSONObject(File(box, "data/reed/planner.json").readText())
        val pcTitles = pcPlan.getJSONArray("deadlines").let { a -> (0 until a.length()).map { a.getJSONObject(it).getString("title") } }.toSet()
        assertEquals(setOf("OSCE", "Cardiology exam"), pcTitles)
        assertEquals("Revise ECG", pcPlan.getJSONObject("todos").getJSONArray(after.id).getJSONObject(0).getString("text"))
        assertEquals(setOf("OSCE", "Cardiology exam"), data.planner.deadlines(false).map { it.title }.toSet())

        // nothing changed: a sync changes nothing, and doesn't even touch the library (no redraw)
        syncAndWait(data)
        val before = data.store.files(after).toList()
        val rev = data.store.revision.value
        syncAndWait(data)
        assertEquals(before, data.store.files(data.store.folders.single()).toList())
        assertEquals("Up to date", data.sync.message)
        assertEquals(rev, data.store.revision.value)
    }

    /** Where the stars and boxes sit and the stars' icons: the computer's reach the tablet, and the tablet's later moves reach the computer. */
    @Test fun starAndBoxPlacesAndIconsTravel() {
        seedComputer("L1.pdf")
        for ((k, v) in listOf("map/stars/pcfolder1" to "100.0,-50.0", "map/when/star/pcfolder1" to "1000",
                              "map/icons/pcfolder1" to "heart", "map/when/icon/pcfolder1" to "1000")) assertEquals("OK", pc("set", k, v))
        assertEquals("OK", pc("create", "$port"))
        assertEquals("OK", pc("sync"))
        val data = AppData.get(context)
        assertNull(login(data))
        assertEquals("100.0,-50.0", data.prefs.getString("map_star_pcfolder1", null))
        assertEquals("heart", data.prefs.getString("map_icon_pcfolder1", null))
        assertTrue("the map is told to move its stars", data.placesRevision.value > 0)

        // moved on the tablet later (and its box placed, its icon taken off): the computer follows
        val now = System.currentTimeMillis()
        data.prefs.edit().putString("map_star_pcfolder1", "300.0,20.0").putLong("map_t_star_pcfolder1", now)
            .putString("map_box_pccol1", "80.0,-30.0").putLong("map_t_box_pccol1", now)
            .remove("map_icon_pcfolder1").putLong("map_t_icon_pcfolder1", now).commit()
        syncAndWait(data)
        assertEquals("OK", pc("sync"))
        assertEquals("300.0,20.0", pc("get", "map/stars/pcfolder1"))
        assertEquals("80.0,-30.0", pc("get", "map/boxes/pccol1"))
        assertEquals("-", pc("get", "map/icons/pcfolder1"))

        // nothing new: up to date
        syncAndWait(data)
        assertEquals("Up to date", data.sync.message)
    }
}
