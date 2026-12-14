package app.reed

import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.test.core.app.ApplicationProvider
import app.reed.data.AppData
import app.reed.pdf.DocEngine
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** A tablet set to Arabic must show the same library, not a mirrored one (the boxes landed on the other side of
 *  their star, with the file numbers on the right). */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(qualifiers = "ar-w1138dp-h711dp-land-xhdpi")
class ArabicLayoutTest {
    private lateinit var surgery: String

    init {
        DocEngine.testRenderer = DocEngine::pixmapRender
        AppData.resetForTests()
        val d = AppData.get(ApplicationProvider.getApplicationContext())
        surgery = d.store.addFolder("surgery").id
        d.store.placeFiles(surgery, listOf(TestSupport.sample("sample.pdf", TestSupport.createTempDir()).path))
        Sky.place(d, surgery to LibraryUiTest.SURGERY)
        d.prefs.edit().putString("map_open", surgery).apply()
    }

    @get:Rule val compose = createAndroidComposeRule<MainActivity>()

    @Test fun libraryIsNotMirrored() {
        compose.waitForIdle()
        assertTrue("device really in Arabic", compose.activity.resources.configuration.layoutDirection == android.view.View.LAYOUT_DIRECTION_RTL)
        val name = compose.onNodeWithText("sample").fetchSemanticsNode().boundsInRoot
        val number = compose.onNodeWithText("1").fetchSemanticsNode().boundsInRoot
        assertTrue("file number left of its name", number.right <= name.left)
        val star = Sky.screen(compose, LibraryUiTest.SURGERY)
        // a star left of the centre opens its box further left (outwards) in English; mirrored it opened to the right
        assertTrue("box left of its star, as in English (star ${star.x}, box ${name.right})", name.right < star.x)
    }
}
