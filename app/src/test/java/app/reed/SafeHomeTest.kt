package app.reed

import android.content.Context
import android.os.Looper
import androidx.test.core.app.ApplicationProvider
import app.reed.data.AppData
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import java.io.File
import java.util.concurrent.TimeUnit

/** Moving the library to Documents/reed keeps everything; a reinstalled reed takes it all back. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class SafeHomeTest {
    private val context: Context = ApplicationProvider.getApplicationContext()

    @Before fun fresh() { AppData.forgetForTests(); context.getSharedPreferences("reed", Context.MODE_PRIVATE).edit().clear().commit() }
    @After fun done() { AppData.forgetForTests(); AppData.accessForTests = null }

    private fun waitFor(cond: () -> Boolean) {
        val end = System.currentTimeMillis() + 20000
        while (!cond() && System.currentTimeMillis() < end) { shadowOf(Looper.getMainLooper()).idleFor(50, TimeUnit.MILLISECONDS); Thread.sleep(10) }
        assertTrue("timed out", cond())
    }

    @Test fun moveKeepsBooksNotesPositionsAndMarks_andAReinstallGetsThemBack() {
        val data = AppData.get(context)
        val outside = TestSupport.createTempDir()
        val lectures = (1..3).map { n -> File(outside, "Lecture $n.pdf").apply { writeText("pdf $n".repeat(1000)) }.path }
        val f = data.store.addFolder("Internal medicine", emoji = "🫀")
        data.store.placeFiles(f.id, lectures)
        data.store.renameGroup(f.id, 0, 0, "cardio")
        val (a, b, _) = data.store.files(f)
        data.savePosition(a, AppData.Position(41, 0.25f, 1.5f, null), 120)
        data.setDone(b, true)
        data.inkFile(a).apply { parentFile!!.mkdirs(); writeText("""{"pages":{}}""") }
        data.addRecent(a)
        assertEquals(AppData.Home.APP, data.home)

        // without "All files access" nothing happens; with it, everything moves
        AppData.accessForTests = (true)
        data.moveToSafeHome()
        waitFor { data.moving == null && data.home == AppData.Home.SAFE }
        val home = data.safeHome
        val moved = data.store.files(data.store.folder(f.id)!!)
        assertTrue("files now in Documents/reed", moved.all { it.startsWith(home.path) && File(it).exists() })
        assertFalse("and gone from app storage", File(a).exists())
        val a2 = moved[0]; val b2 = moved[1]
        assertEquals(41, data.position(a2)!!.page)
        assertTrue(data.isDone(b2))
        assertTrue("pen notes moved along", data.inkFile(a2).exists() && data.inkFile(a2).path.startsWith(File(home, ".reed").path))
        assertEquals(a2, data.recents.value.first())
        assertTrue(File(home, ".reed/library.json").exists())
        waitFor { File(home, ".reed/state.json").exists() }

        // reed is uninstalled and installed again: app storage and settings are gone, Documents/reed stays
        AppData.forgetForTests()
        context.getSharedPreferences("reed", Context.MODE_PRIVATE).edit().clear().commit()
        context.filesDir.listFiles()?.forEach { it.deleteRecursively() }
        context.getExternalFilesDir(null)?.deleteRecursively()
        AppData.accessForTests = (false)
        val again = AppData.get(context)
        assertEquals(AppData.Home.APP, again.home)
        assertTrue(again.store.folders.isEmpty())
        AppData.accessForTests = (true)
        again.moveToSafeHome()
        waitFor { again.home == AppData.Home.SAFE }
        val back = again.store.folders.single()
        assertEquals("Internal medicine", back.name)
        assertEquals("cardio", back.columns[0].groups[0].title)
        assertEquals(moved, again.store.files(back))
        assertEquals("reading position back", 41, again.position(a2)!!.page)
        assertTrue("check mark back", again.isDone(b2))
        assertTrue("pen notes back", again.inkFile(a2).exists())
    }

    @Test fun losingAccessLocksTheLibraryUntilItIsGivenBack() {
        val data = AppData.get(context)
        val outside = TestSupport.createTempDir()
        val f = data.store.addFolder("surgery")
        data.store.placeFiles(f.id, listOf(File(outside, "thyroid.pdf").apply { writeText("x") }.path))
        AppData.accessForTests = (true)
        data.moveToSafeHome()
        waitFor { data.home == AppData.Home.SAFE }
        // access taken away, reed restarted
        AppData.forgetForTests()
        AppData.accessForTests = (false)
        val locked = AppData.get(context)
        assertEquals(AppData.Home.LOCKED, locked.home)
        assertTrue(locked.store.readOnly)
        AppData.accessForTests = (true)
        locked.onResume()
        assertEquals(AppData.Home.SAFE, locked.home)
        assertEquals(1, locked.store.files(locked.store.folders.single()).size)
    }
}
