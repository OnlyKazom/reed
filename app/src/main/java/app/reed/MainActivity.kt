package app.reed

import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.SystemBarStyle
import androidx.activity.enableEdgeToEdge
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.scaleIn
import androidx.compose.animation.scaleOut
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import app.reed.ui.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import app.reed.data.AppData
import app.reed.ui.DragController
import app.reed.ui.LibraryScreen
import app.reed.ui.ReaderScreen
import app.reed.ui.Reed
import app.reed.ui.ReedTheme
import app.reed.ui.dragFingers
import app.reed.ui.LocalOutlined
import app.reed.ui.Space.sky
import app.reed.ui.nightBox
import androidx.compose.runtime.CompositionLocalProvider
import kotlin.math.roundToInt

class MainActivity : ComponentActivity() {
    private val openRequest = mutableStateOf<String?>(null)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge(SystemBarStyle.dark(android.graphics.Color.TRANSPARENT))   // light icons on the night sky
        val data = AppData.get(this)
        handleIntent(intent)
        setContent {
            ReedTheme { App(data, openRequest) }
        }
    }

    override fun onResume() {
        super.onResume()
        AppData.get(this).onResume()        // back from the "All files access" page: move / reopen the library
        AppData.get(this).sync.onForeground()    // sync now, then every minute while reed is in front
    }

    override fun onPause() {
        super.onPause()
        AppData.get(this).sync.onBackground()
    }

    // ---- smooth movement: Android keeps reed at 60 pictures a second unless it asks for more. The screen's fastest
    //      rate is asked for while the screen is touched and a moment after (things gliding on), to spare the battery.

    private val handler = android.os.Handler(android.os.Looper.getMainLooper())
    private val calm = Runnable { screenRate(fast = false) }

    private fun screenRate(fast: Boolean) {
        val now = window.decorView.display?.mode ?: return
        val mode = if (!fast) 0 else window.decorView.display.supportedModes
            .filter { it.physicalWidth == now.physicalWidth && it.physicalHeight == now.physicalHeight }.maxBy { it.refreshRate }.modeId
        if (window.attributes.preferredDisplayModeId != mode) window.attributes = window.attributes.apply { preferredDisplayModeId = mode }
    }

    private fun lively() {
        screenRate(fast = true)
        handler.removeCallbacks(calm)
        handler.postDelayed(calm, 4000)
    }

    override fun onUserInteraction() { super.onUserInteraction(); lively() }          // (a press or a key)

    override fun dispatchTouchEvent(e: android.view.MotionEvent): Boolean { lively(); return super.dispatchTouchEvent(e) }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handleIntent(intent)
    }

    /** "Open with reed" or "Share to reed" from another app. */
    private fun handleIntent(intent: Intent?) {
        val uri: Uri = when (intent?.action) {
            Intent.ACTION_VIEW -> intent.data
            Intent.ACTION_SEND -> if (Build.VERSION.SDK_INT >= 33) intent.getParcelableExtra(Intent.EXTRA_STREAM, Uri::class.java)
                else @Suppress("DEPRECATION") intent.getParcelableExtra(Intent.EXTRA_STREAM)
            else -> null
        } ?: return
        Thread {
            val path = runCatching { AppData.get(this).openFromOtherApp(uri) }.getOrNull()
            runOnUiThread {
                if (path != null) openRequest.value = path
                else Toast.makeText(this, "reed can't open that file type", Toast.LENGTH_SHORT).show()
            }
        }.start()
    }
}

@Composable
private fun App(data: AppData, openRequest: androidx.compose.runtime.MutableState<String?>) {
    val drag = remember { DragController() }
    val reading = openRequest.value
    val animate = data.bool("animations", true)
    // the night sky (the reader covers it with black)
    Box(Modifier.fillMaxSize().dragFingers(drag).sky()) {
        AnimatedContent(reading, label = "screen", transitionSpec = {
            if (!animate) fadeIn(tween(0)) togetherWith fadeOut(tween(0))
            else if (targetState != null) (fadeIn(tween(180)) + scaleIn(tween(180), initialScale = 0.965f)) togetherWith (fadeOut(tween(120)) + scaleOut(tween(180), targetScale = 1.035f))
            else (fadeIn(tween(180)) + scaleIn(tween(180), initialScale = 1.035f)) togetherWith (fadeOut(tween(120)) + scaleOut(tween(180), targetScale = 0.965f))
        }) { path ->
            if (path == null) LibraryScreen(data, drag, onOpen = { openRequest.value = it })
            else Box(Modifier.fillMaxSize().background(Color.Black)) { ReaderScreen(data, path, onBack = { openRequest.value = null }) }
        }
        // the item being dragged follows the finger, and a line shows where it would land
        drag.item?.let { item ->
            if (drag.moved) CompositionLocalProvider(LocalOutlined provides false) {
                Text(item.label, style = Reed.body, maxLines = 1, modifier = Modifier
                    .offset { IntOffset(drag.pos.x.roundToInt() + 24, drag.pos.y.roundToInt() - 64) }
                    .nightBox().padding(horizontal = 14.dp, vertical = 10.dp))
            }
        }
        drag.indicator?.let { r ->
            Box(Modifier.fillMaxSize().drawBehind { drawRoundRect(Color.White, Offset(r.left, r.top), Size(r.width.coerceAtLeast(3f), r.height.coerceAtLeast(3f)),
                androidx.compose.ui.geometry.CornerRadius(2f)) })
        }
    }
}
