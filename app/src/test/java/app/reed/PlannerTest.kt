package app.reed

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.width
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.compose.ui.unit.dp
import androidx.test.core.app.ApplicationProvider
import app.reed.data.AppData
import app.reed.data.Planner
import app.reed.ui.PlannerPanel
import app.reed.ui.ReedTheme
import com.github.takahirom.roborazzi.captureRoboImage
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File
import java.time.LocalDate

/** Deadlines (closest first, days left), a folder's to-dos (reorder, finish), and the file format desktop reed uses. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(qualifiers = "w1280dp-h800dp-land-xhdpi", sdk = [35])
class PlannerTest {
    @get:org.junit.Rule val compose = createComposeRule()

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

    @Test fun panelShowsThem() {
        val data = AppData.get(ApplicationProvider.getApplicationContext())
        val today = LocalDate.now()
        data.planner.addDeadline("Surgery assignment", today.minusDays(2))
        data.planner.addDeadline("Pediatrics OSCE", today.plusDays(1))
        data.planner.addDeadline("Anatomy quiz", today.plusDays(5))
        data.planner.addDeadline("Cardiology exam", today.plusDays(12))
        compose.setContent { ReedTheme { Box(Modifier.fillMaxSize().background(Color(0xFF10121A))) {
            PlannerPanel(data, null, Modifier.width(320.dp).height(420.dp)) } } }
        compose.onNodeWithText("2 days late").assertExists()
        compose.onNodeWithText("tomorrow").assertExists()
        compose.onRoot().captureRoboImage(File(TestSupport.shots, "planner-deadlines.png").path)
        compose.onNodeWithText("Pediatrics OSCE").performClick()          // opens the edit window
        compose.onNodeWithText("Deadline").assertExists()
    }
}
