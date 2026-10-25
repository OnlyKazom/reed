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
 * The tablet's sync code against the real helper from desktop reed (reed/syncd.py), started here
 * with a sandboxed computer library: pairing, a first sync, books both ways, positions, a deletion.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class SyncIntegrationTest {
    private val context: Context = ApplicationProvider.getApplicationContext()
    private val reedDir = File(System.getProperty("user.dir"), "../../reed").canonicalFile
    private val python = File(reedDir, ".venv/bin/python")
    // under the home directory (the computer's trash doesn't work in /tmp), cleaned up afterwards
    private val box = File(System.getProperty("user.home"), ".cache/reed-sync-it-${System.nanoTime()}")
    private val pcDocs = File(box, "docs/reed")
    private var helper: Process? = null
    private var port = 0

    @Before fun start() {
        assumeTrue("desktop reed is next to this project", python.canExecute())
        AppData.forgetForTests(); AppData.accessForTests = null
        context.getSharedPreferences("reed", Context.MODE_PRIVATE).edit().clear().commit()
        for (d in listOf("config", "data", "cache")) File(box, d).mkdirs()
        File(box, "config/user-dirs.dirs").writeText("XDG_DOCUMENTS_DIR=\"${File(box, "docs").path}\"\n")
        port = ServerSocket(0).use { it.localPort }
        helper = ProcessBuilder(python.path, "-m", "reed.syncd", "--port", "$port", "--forever").apply {
            environment().putAll(mapOf("PYTHONPATH" to reedDir.path, "XDG_CONFIG_HOME" to File(box, "config").path,
                "XDG_DATA_HOME" to File(box, "data").path, "XDG_CACHE_HOME" to File(box, "cache").path,
                "XDG_RUNTIME_DIR" to File(box, "rt").apply { mkdirs() }.path, "QT_QPA_PLATFORM" to "offscreen"))
            redirectErrorStream(true)
            redirectOutput(File(box, "helper.log"))
        }.start()
        val end = System.currentTimeMillis() + 15000
        while (System.currentTimeMillis() < end && runCatching { java.net.Socket("127.0.0.1", port).close() }.isFailure) Thread.sleep(100)
    }

    @After fun stop() {
        helper?.destroy()
        AppData.forgetForTests()
        box.deleteRecursively()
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
        assertTrue("timed out: $what\n" + File(box, "helper.log").takeIf { it.exists() }?.readText().orEmpty(), cond())
    }

    private fun syncAndWait(data: AppData) {
        data.sync.syncNow()
        waitFor("sync") { data.sync.state != SyncManager.State.SYNCING }
        assertEquals(data.sync.message, SyncManager.State.OK, data.sync.state)
    }

    /** Seen on the tablet: a book named "lec 1: the approach.pdf" on the computer stopped every sync (Android refuses ':'). */
    @Test fun aNameTheTabletCantStoreIsSwappedOnBoth() {
        seedComputer("lec 1: the approach.pdf", "L2.pdf")
        val data = AppData.get(context)
        File(box, "data/reed/sync").mkdirs()
        File(box, "data/reed/sync/pairing.json").writeText("""{"code": "246810", "expires": ${System.currentTimeMillis() + 60000}}""")
        var pairErr: String? = "waiting"
        data.sync.pair("127.0.0.1", port, "246 810") { pairErr = it }
        waitFor("pairing") { pairErr != "waiting" }
        waitFor("first sync") { data.sync.state == SyncManager.State.OK || data.sync.state == SyncManager.State.ERROR }
        assertEquals(data.sync.message, SyncManager.State.OK, data.sync.state)
        val safe = "lec 1\uA789 the approach.pdf"
        assertEquals(listOf("L2.pdf", safe), data.store.files(data.store.folders.single()).map { File(it).name }.sorted())
        assertEquals("the computer's file got the same name", listOf("L2.pdf", safe), computerBooks())
        assertTrue(File(pcDocs, "Internal medicine/$safe").isFile)
        assertFalse(File(pcDocs, "Internal medicine/lec 1: the approach.pdf").exists())
        syncAndWait(data)                                     // and the next sync has nothing to change
        assertEquals(listOf("L2.pdf", safe), computerBooks())
    }

    /** The computer's sync button: it asks reed on the tablet (listening while it's open) to sync now. */
    @Test fun theComputersSyncButtonAsksTheTabletToSync() {
        seedComputer("L1.pdf")
        val data = AppData.get(context)
        File(box, "data/reed/sync").mkdirs()
        File(box, "data/reed/sync/pairing.json").writeText("""{"code": "246810", "expires": ${System.currentTimeMillis() + 60000}}""")
        var pairErr: String? = "waiting"
        data.sync.pair("127.0.0.1", port, "246 810") { pairErr = it }
        waitFor("pairing") { pairErr != "waiting" }
        waitFor("first sync") { data.sync.state == SyncManager.State.OK || data.sync.state == SyncManager.State.ERROR }
        assertEquals(data.sync.message, SyncManager.State.OK, data.sync.state)
        data.sync.nudgePort = ServerSocket(0).use { it.localPort }
        data.sync.listenForNudges()

        // the computer gets a new book; its sync button is pressed
        val lib = computerLibrary()
        lib.getJSONArray("folders").getJSONObject(0).getJSONArray("columns").getJSONObject(0).getJSONArray("groups").getJSONObject(0)
            .getJSONArray("items").put(pdf(File(pcDocs, "Internal medicine"), "L2.pdf").path)
        File(box, "data/reed/library.json").writeText(lib.toString())
        val press = ProcessBuilder(python.path, "-c", "import sys; from reed import syncd; h = syncd.Helper(); " +
            "print(syncd.nudge(next(iter(h.devices().values())), h.me['id'], port=int(sys.argv[1])))", "${data.sync.nudgePort}").apply {
            environment().putAll(mapOf("PYTHONPATH" to reedDir.path, "XDG_DATA_HOME" to File(box, "data").path, "XDG_CONFIG_HOME" to File(box, "config").path))
            redirectErrorStream(true)
        }.start()
        var answer = ""
        val reader = Thread { answer = press.inputStream.bufferedReader().readText() }.apply { start() }
        waitFor("the button's answer") { !reader.isAlive }
        assertEquals("the tablet said yes", "None", answer.trim())
        waitFor("a sync after the nudge, bringing the new book") {
            data.sync.state == SyncManager.State.OK && data.store.files(data.store.folders.single()).any { it.endsWith("L2.pdf") }
        }
    }

    @Test fun pairSyncBothWaysPositionsAndDeletion() {
        seedComputer("L1.pdf", "L2.pdf", "L3.pdf")
        val data = AppData.get(context)
        // the tablet already has L1 (same file) in a folder of the same name, plus a book the computer doesn't have
        val outside = TestSupport.createTempDir()
        val f = data.store.addFolder("Internal medicine")
        data.store.placeFiles(f.id, listOf(pdf(outside, "L1.pdf").path, pdf(outside, "tablet notes.pdf").path))
        data.store.renameGroup(f.id, 0, 0, "cardio")
        val l1 = data.store.files(f).first()
        data.savePosition(l1, AppData.Position(12, 0.5f, 1f, "width"), 40)

        // pairing with the code shown on the computer
        File(box, "data/reed/sync").mkdirs()
        File(box, "data/reed/sync/pairing.json").writeText("""{"code": "246810", "expires": ${System.currentTimeMillis() + 60000}}""")
        var pairErr: String? = "waiting"
        data.sync.pair("127.0.0.1", port, "246 810") { pairErr = it }
        waitFor("pairing") { pairErr != "waiting" }
        assertEquals(null, pairErr)
        waitFor("first sync") { data.sync.state == SyncManager.State.OK || data.sync.state == SyncManager.State.ERROR }
        assertEquals(data.sync.message, SyncManager.State.OK, data.sync.state)

        // both have all four books; the tablet's folder took the computer's ids; nothing was copied twice
        assertEquals(listOf("L1.pdf", "L2.pdf", "L3.pdf", "tablet notes.pdf"), computerBooks())
        val tf = data.store.folders.single()
        assertEquals("pcfolder1", tf.id)
        assertEquals(listOf("L1.pdf", "L2.pdf", "L3.pdf", "tablet notes.pdf"), data.store.files(tf).map { File(it).name }.sorted())
        assertTrue(File(pcDocs, "Internal medicine/tablet notes.pdf").isFile)
        // the reading position went to the computer
        val conf = File(box, "config/reed/reed.conf").readText()
        assertTrue("position on the computer:\n$conf", conf.contains("page=12"))

        // delete a book on the tablet: it goes on the computer too (into its trash)
        val l2 = data.store.files(data.store.folders.single()).first { it.endsWith("L2.pdf") }
        data.store.deleteFile(tf.id, l2)
        syncAndWait(data)
        assertEquals(listOf("L1.pdf", "L3.pdf", "tablet notes.pdf"), computerBooks())
        assertFalse(File(pcDocs, "Internal medicine/L2.pdf").exists())
        assertTrue("in the computer's trash", File(box, "data/Trash/files").listFiles().orEmpty().any { it.name.startsWith("L2") })

        // the computer adds a book and renames a group: the tablet follows
        val lib = computerLibrary()
        val g = lib.getJSONArray("folders").getJSONObject(0).getJSONArray("columns").getJSONObject(0).getJSONArray("groups").getJSONObject(0)
        g.put("title", "cardiology")
        g.getJSONArray("items").put(pdf(File(pcDocs, "Internal medicine"), "L4.pdf").path)
        File(box, "data/reed/library.json").writeText(lib.toString())
        syncAndWait(data)
        val after = data.store.folders.single()
        assertEquals("cardiology", after.columns[0].groups[0].title)
        assertTrue(data.store.files(after).any { it.endsWith("L4.pdf") && File(it).isFile })

        // deadlines and to-dos travel both ways
        data.planner.addDeadline("OSCE", java.time.LocalDate.now().plusDays(3))
        data.planner.addTodo(after.id, "Revise ECG")
        File(box, "data/reed/planner.json").writeText("""{"deadlines": [{"id": "pc1", "title": "Cardiology exam", "date": "2026-11-01", "done": false}], "todos": {}}""")
        syncAndWait(data)
        val pcPlan = JSONObject(File(box, "data/reed/planner.json").readText())
        val pcTitles = pcPlan.getJSONArray("deadlines").let { a -> (0 until a.length()).map { a.getJSONObject(it).getString("title") } }.toSet()
        assertEquals(setOf("OSCE", "Cardiology exam"), pcTitles)
        assertEquals("Revise ECG", pcPlan.getJSONObject("todos").getJSONArray(after.id).getJSONObject(0).getString("text"))
        assertEquals(setOf("OSCE", "Cardiology exam"), data.planner.deadlines(false).map { it.title }.toSet())

        // nothing changed: a sync changes nothing
        val before = data.store.files(after).toList()
        syncAndWait(data)
        assertEquals(before, data.store.files(data.store.folders.single()).toList())
        assertEquals("Up to date", data.sync.message)
    }
}
