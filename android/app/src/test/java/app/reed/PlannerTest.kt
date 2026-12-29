package app.reed

import app.reed.data.Planner
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File
import java.time.LocalDate

/** The planner's data — deadlines (closest first) and a folder's to-dos — in the file format desktop reed uses. reed no longer
 *  shows them, but the file still syncs (the planner went from the screens on 2026-12-03). */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(qualifiers = "w1280dp-h800dp-land-xhdpi", sdk = [35])
class PlannerTest {

    @Test fun deadlinesAndTodos() {
        val dir = TestSupport.createTempDir()
        val p = Planner(File(dir, "planner.json"))
        val today = LocalDate.now()
        p.addDeadline("Cardiology exam", today.plusDays(12))
        p.addDeadline("Pediatrics OSCE", today.plusDays(1))
        p.addDeadline("Surgery assignment", today.minusDays(2))
        p.addDeadline("Lab report", today)
        assertEquals(listOf("Surgery assignment", "Lab report", "Pediatrics OSCE", "Cardiology exam"), p.deadlines(false).map { it.title })
        assertEquals("2 days late" to "late", Planner.daysLeft(today.minusDays(2).toString()))
        assertEquals("tomorrow" to "soon", Planner.daysLeft(today.plusDays(1).toString()))
        assertEquals("in 12 days" to "later", Planner.daysLeft(today.plusDays(12).toString()))
        p.setDone(p.deadlines(false)[1].id, true)
        assertEquals(listOf("Lab report"), p.deadlines(true).map { it.title })

        p.addTodo("f1", "Revise ECG"); p.addTodo("f1", "Read ch. 270"); p.addTodo("f1", "Heart sounds")
        p.moveTodo("f1", 2, 0); p.save()
        assertEquals(listOf("Heart sounds", "Revise ECG", "Read ch. 270"), p.todos("f1", false).map { it.text })
        assertEquals(emptyList<String>(), p.todos("f2", false).map { it.text })
        // the same file desktop reed reads
        val o = JSONObject(File(dir, "planner.json").readText())
        assertEquals(4, o.getJSONArray("deadlines").length())
        assertEquals("Heart sounds", o.getJSONObject("todos").getJSONArray("f1").getJSONObject(0).getString("text"))
        assertEquals(listOf("Heart sounds", "Revise ECG", "Read ch. 270"), Planner(File(dir, "planner.json")).todos("f1", false).map { it.text })
    }
}
