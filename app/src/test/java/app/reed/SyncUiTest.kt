package app.reed

import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import com.github.takahirom.roborazzi.captureRoboImage
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File

/** Settings → Sync with computer: the pairing window. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(qualifiers = "w1280dp-h800dp-land-xhdpi", sdk = [35])
class SyncUiTest {
    @get:Rule val compose = createAndroidComposeRule<MainActivity>()

    @Test fun pairingWindow() {
        compose.onNodeWithContentDescription("Settings").performClick()
        compose.onNodeWithText("Sync with computer…").performClick()
        compose.mainClock.advanceTimeBy(5000)
        compose.onNodeWithText("Type its address instead").performClick()
        compose.waitForIdle()
        compose.onRoot().captureRoboImage(File(TestSupport.shots, "sync-pairing.png").path)
    }
}
