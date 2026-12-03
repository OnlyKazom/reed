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
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.layout.positionOnScreen
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.unit.dp
import app.reed.data.AppData
import app.reed.ui.DragController
import app.reed.ui.LibraryScreen
import app.reed.ui.ReaderScreen
import app.reed.ui.Glass
import app.reed.ui.Reed
import app.reed.ui.ReedTheme
import app.reed.ui.dragFingers
import app.reed.ui.panel
import kotlin.math.roundToInt

class MainActivity : ComponentActivity() {
    private val openRequest = mutableStateOf<String?>(null)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge(SystemBarStyle.light(android.graphics.Color.TRANSPARENT, android.graphics.Color.TRANSPARENT))   // dark icons on paper
        val data = AppData.get(this)
        Reed.panelOpacity = 1f - data.float("panel_transparency", 0.12f)
        handleIntent(intent)
        data.background?.let { picture ->             // start blurring the picture for the glass now, while the screen is built
            val win = windowManager.currentWindowMetrics.bounds
            val density = resources.displayMetrics.density
            Thread { Glass.frosted(picture, win.width(), win.height(), density, Glass.radiusDp(Reed.panelOpacity)) }.start()
        }
        setContent {
            ReedTheme { App(data, openRequest) }
        }
        // keep the start screen up until the library is drawn with its final look (glass in place, white/ink worked
        // out), instead of showing paper panels that turn into glass a moment later
        val content = findViewById<android.view.View>(android.R.id.content)
        val started = android.os.SystemClock.uptimeMillis()
        var settled = 0
        content.viewTreeObserver.addOnPreDrawListener(object : android.view.ViewTreeObserver.OnPreDrawListener {
            override fun onPreDraw(): Boolean {
                if (Glass.ready) settled++                // two more frames: each label has measured where it sits
                val go = settled > 2 || android.os.SystemClock.uptimeMillis() - started > 1500
                if (go) content.viewTreeObserver.removeOnPreDrawListener(this)
                return go
            }
        })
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
}

@Composable
private fun App(data: AppData, openRequest: androidx.compose.runtime.MutableState<String?>) {
    val drag = remember { DragController() }
    val reading = openRequest.value
    val animate = data.bool("animations", true)
    // plain paper, or the picture you chose (Settings), filling the window, washed over with paper so text stays easy to read
    val bitmap = data.background
    val picture = remember(bitmap) { bitmap?.asImageBitmap() }
    val density = androidx.compose.ui.platform.LocalDensity.current.density
    val radius = Glass.radiusDp(Reed.panelOpacity)                // how blurred: Panel transparency
    LaunchedEffect(bitmap, data.windowSize, radius) {             // the blurred picture for glassy panels, worked out off the main thread
        val (w, h) = data.windowSize
        if (w <= 0 || h <= 0) return@LaunchedEffect           // not laid out yet
        val frost = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.Default) { Glass.frosted(bitmap, w, h, density, radius) }
        Glass.show(frost, w, h)
    }
    val ready = bitmap == null || Glass.image != null
    SideEffect { Glass.ready = ready }
    Box(Modifier.fillMaxSize().dragFingers(drag).onSizeChanged { data.windowSize = it.width to it.height }
        .onGloballyPositioned { Glass.origin = it.positionOnScreen() }.drawBehind {
        if (picture == null) { drawRect(Reed.paper); return@drawBehind }
        val scale = maxOf(size.width / picture.width, size.height / picture.height)
        val w = picture.width * scale; val h = picture.height * scale
        drawImage(picture, dstOffset = IntOffset(((size.width - w) / 2).roundToInt(), ((size.height - h) / 2).roundToInt()),
            dstSize = IntSize(w.roundToInt(), h.roundToInt()))
    }) {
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
            Text(item.label, style = Reed.body, maxLines = 1, modifier = Modifier
                .offset { IntOffset(drag.pos.x.roundToInt() + 24, drag.pos.y.roundToInt() - 64) }
                .panel().padding(horizontal = 14.dp, vertical = 10.dp))
        }
        drag.indicator?.let { r ->
            Box(Modifier.fillMaxSize().drawBehind { drawRect(Reed.accent, Offset(r.left, r.top), Size(r.width.coerceAtLeast(4f), r.height.coerceAtLeast(4f))) })
        }
    }
}
