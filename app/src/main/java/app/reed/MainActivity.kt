package app.reed

import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.view.WindowManager
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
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
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import app.reed.data.AppData
import app.reed.ui.DragController
import app.reed.ui.LibraryScreen
import app.reed.ui.ReaderScreen
import androidx.compose.ui.graphics.toArgb
import app.reed.ui.Reed
import app.reed.ui.ReedTheme
import app.reed.ui.dragFingers
import app.reed.ui.panel
import kotlin.math.roundToInt

class MainActivity : ComponentActivity() {
    private val openRequest = mutableStateOf<String?>(null)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        val data = AppData.get(this)
        Reed.secondary = androidx.compose.ui.graphics.Color(data.int("secondary", Reed.secondary.toArgb()))
        applyBackdrop(data)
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

    /**
     * The library shows the home-screen wallpaper through a dark tint (blurred where the device
     * supports window blur, Android 12+), like the translucent window of desktop reed.
     */
    private fun applyBackdrop(data: AppData) {
        if (!data.bool("transparent", true)) {
            window.setBackgroundDrawableResource(R.color.backdrop)
            window.clearFlags(WindowManager.LayoutParams.FLAG_SHOW_WALLPAPER)
            return
        }
        window.addFlags(WindowManager.LayoutParams.FLAG_SHOW_WALLPAPER)
        window.setBackgroundDrawable(android.graphics.drawable.ColorDrawable(android.graphics.Color.TRANSPARENT))
        if (Build.VERSION.SDK_INT >= 31) {
            val wm = getSystemService(WindowManager::class.java)
            fun update(enabled: Boolean) {
                if (enabled) {
                    window.addFlags(WindowManager.LayoutParams.FLAG_BLUR_BEHIND)
                    window.attributes = window.attributes.apply { blurBehindRadius = (60 * resources.displayMetrics.density).toInt() }
                } else window.clearFlags(WindowManager.LayoutParams.FLAG_BLUR_BEHIND)
                blurOn.value = enabled
            }
            update(wm.isCrossWindowBlurEnabled)
            wm.addCrossWindowBlurEnabledListener(mainExecutor) { update(it) }
        }
    }

    companion object {
        val blurOn = mutableStateOf(false)
    }
}

@Composable
private fun App(data: AppData, openRequest: androidx.compose.runtime.MutableState<String?>) {
    val drag = remember { DragController() }
    val reading = openRequest.value
    val animate = data.bool("animations", true)
    val transparent = data.bool("transparent", true)
    // tint over the (blurred) wallpaper: lighter when the system blurs it, darker when it can't
    val tint = if (!transparent) 1f else if (MainActivity.blurOn.value) 0.72f else 0.88f
    Box(Modifier.fillMaxSize().dragFingers(drag).drawBehind {
        drawRect(Reed.backdrop.copy(alpha = tint))
        drawRect(Brush.radialGradient(listOf(Reed.accent.copy(alpha = 0.10f), Color.Transparent), Offset(size.width * 0.15f, 0f), size.maxDimension * 0.6f))
    }) {
        AnimatedContent(reading, label = "screen", transitionSpec = {
            if (!animate) fadeIn(tween(0)) togetherWith fadeOut(tween(0))
            else if (targetState != null) (fadeIn(tween(180)) + scaleIn(tween(180), initialScale = 0.965f)) togetherWith (fadeOut(tween(120)) + scaleOut(tween(180), targetScale = 1.035f))
            else (fadeIn(tween(180)) + scaleIn(tween(180), initialScale = 1.035f)) togetherWith (fadeOut(tween(120)) + scaleOut(tween(180), targetScale = 0.965f))
        }) { path ->
            if (path == null) LibraryScreen(data, drag, onOpen = { openRequest.value = it })
            else Box(Modifier.fillMaxSize().background(Reed.backdrop)) { ReaderScreen(data, path, onBack = { openRequest.value = null }) }
        }
        // the item being dragged follows the finger, and a line shows where it would land
        drag.item?.let { item ->
            Text(item.label, style = Reed.body, maxLines = 1, modifier = Modifier
                .offset { IntOffset(drag.pos.x.roundToInt() + 24, drag.pos.y.roundToInt() - 64) }
                .panel().padding(horizontal = 14.dp, vertical = 10.dp))
        }
        drag.indicator?.let { r ->
            Box(Modifier.fillMaxSize().drawBehind { drawRect(Reed.accent, Offset(r.left, r.top), Size(r.width.coerceAtLeast(4f), r.height.coerceAtLeast(4f))) })
        }
    }
}
