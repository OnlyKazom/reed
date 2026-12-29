package app.reed.ui

import androidx.compose.ui.unit.LayoutDirection
import androidx.compose.ui.platform.LocalLayoutDirection
import android.graphics.Bitmap
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.tween
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.runtime.SideEffect
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.compose.ui.window.DialogWindowProvider
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.Icon
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.drawText
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.geometry.RoundRect
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.graphics.drawscope.withTransform
import androidx.compose.ui.graphics.drawscope.clipPath
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.ClipOp
import androidx.compose.ui.graphics.PathMeasure
import androidx.compose.ui.graphics.PathOperation
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.TextRange
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.TextFieldValue
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import app.reed.data.AppData

@Composable
fun IconBtn(
    icon: String, contentDescription: String, onClick: () -> Unit, modifier: Modifier = Modifier,
    selected: Boolean = false, enabled: Boolean = true, tint: Color? = null, size: Dp = 44.dp, onLongClick: (() -> Unit)? = null,
) {
    val density = LocalDensity.current.density
    val dots = remember(density) { tone(density, 0.85f) }
    val ink = tint ?: Reed.text                     // white with a black outline, like the text
    Box(
        modifier.size(size).clip(RoundedCornerShape(12.dp))
            .then(if (!selected) Modifier else Modifier.background(Reed.ink(0.05f)).background(dots))     // selected: screentone
            .then(if (onLongClick != null) Modifier.combinedClickable(enabled = enabled, onClick = onClick, onLongClick = onLongClick)
                  else Modifier.clickable(enabled = enabled, onClick = onClick)),
        contentAlignment = Alignment.Center,
    ) {
        Icon(ReedIcons.get(icon), contentDescription, Modifier.size(size * 0.5f).outline(), tint = if (enabled) ink else ink.copy(alpha = 0.35f))
    }
}

/** A floating panel, like the overlays in desktop reed: a sheet of paper with a hand-drawn ink outline
 *  (in the reader, dark glass like desktop reed's reader bars). */
fun Modifier.panel(radius: Dp = 16.dp) = this.readerPanel(radius)

/** A dropdown menu in reed's look: a night box (dark glass, thin white edge), plain white text. */
@Composable
fun ReedMenu(expanded: Boolean, onDismissRequest: () -> Unit, content: @Composable ColumnScope.() -> Unit) =
    DropdownMenu(expanded, onDismissRequest, shape = RoundedCornerShape(10.dp), containerColor = Space.box,
        border = BorderStroke(1.2.dp, Space.edge), shadowElevation = 0.dp, tonalElevation = 0.dp) {
        // (a menu is its own window, which takes the device's direction: keep it left to right, see ReedTheme)
        CompositionLocalProvider(LocalReaderGlass provides false, LocalOutlined provides false, LocalLayoutDirection provides LayoutDirection.Ltr) { content() }
    }

/**
 * A check mark that draws itself in: [progress] goes 0 → 1 when a file is marked done (a soft disc pops,
 * a ring bursts outward, the tick is drawn), and 1 → 0 when the mark is removed (it shrinks and fades).
 */
@Composable
fun CheckMark(progress: Float, appearing: Boolean, modifier: Modifier = Modifier) {
    val ink = Reed.text                      // white with a black outline, like the text
    Canvas(modifier.size(34.dp).outline()) {
        val c = center
        val u = size.minDimension / 34f
        val tick = Path().apply { moveTo(c.x - 5.5f * u, c.y + 0.5f * u); lineTo(c.x - 1.5f * u, c.y + 4.5f * u); lineTo(c.x + 6f * u, c.y - 4.5f * u) }
        val stroke = Stroke(2.4f * u, cap = StrokeCap.Round, join = StrokeJoin.Round)
        if (appearing && progress < 1f) {
            val t = progress
            val ring = 1 - (1 - t) * (1 - t) * (1 - t)
            drawCircle(ink.copy(alpha = 0.6f * (1 - ring)), (6 + 11 * ring) * u, c, style = Stroke((0.5f + 2f * (1 - ring)) * u))
            val pop = backOut(minOf(1f, t / 0.5f))
            drawCircle(ink.copy(alpha = 0.24f * (1 - maxOf(0f, (t - 0.55f) / 0.45f))), 10 * pop * u, c)
            val drawn = PathMeasure().apply { setPath(tick, false) }
            val part = Path()
            val f = ((t - 0.06f) / 0.5f).coerceIn(0f, 1f).let { 1 - (1 - it) * (1 - it) * (1 - it) }
            drawn.getSegment(0f, drawn.length * f, part, true)
            val scale = 1 + 0.22f * (1 - minOf(1f, t / 0.7f))
            withTransform({ scale(scale, scale, c) }) { drawPath(part, ink, style = stroke) }
        } else {
            val k = if (appearing) 1f else progress
            withTransform({ scale(0.65f + 0.35f * k, 0.65f + 0.35f * k, c) }) { drawPath(tick, ink.copy(alpha = k), style = stroke) }
        }
    }
}

/** Overshoots a little and settles. */
fun backOut(t: Float, s: Float = 1.9f): Float { val u = t.coerceIn(0f, 1f) - 1; return 1 + u * u * ((s + 1) * u + s) }

private fun lerp(a: Color, b: Color, t: Float) = Color(a.red + (b.red - a.red) * t, a.green + (b.green - a.green) * t, a.blue + (b.blue - a.blue) * t)

/** First-page preview of a file (generated in the background the first time). */
@Composable
fun Thumb(path: String, modifier: Modifier = Modifier) {
    val data = AppData.get(LocalContext.current)
    var bitmap by remember(path) { mutableStateOf<Bitmap?>(null) }
    LaunchedEffect(path) { bitmap = data.thumbnail(path) { bitmap = it } }
    Box(modifier, contentAlignment = Alignment.Center) {
        val b = bitmap
        if (b != null) Image(b.asImageBitmap(), null, Modifier.clip(RoundedCornerShape(3.dp)), contentScale = ContentScale.Fit)
        else Box(Modifier.fillMaxSize(0.8f).clip(RoundedCornerShape(3.dp)).background(Color(0xFFE2DCD0)))
    }
}

@Composable
fun TextPrompt(title: String, initial: String, confirm: String, onDone_: (String?) -> Unit) {
    val onDone = once(onDone_)       // a double tap on the button must not create things twice
    var value by remember { mutableStateOf(TextFieldValue(initial, TextRange(0, initial.length))) }
    val focus = remember { FocusRequester() }
    ReedAlert(
        onDismissRequest = { onDone(null) },
        title = { Text(title, style = Reed.heading) },
        text = {
            ReedField(
                value, { value = it }, Modifier.focusRequester(focus),
                keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
                keyboardActions = KeyboardActions(onDone = { if (value.text.isNotBlank()) onDone(value.text.trim()) }),
            )
            LaunchedEffect(Unit) { focus.requestFocus() }
        },
        confirmButton = { TextButton({ if (value.text.isNotBlank()) onDone(value.text.trim()) }) { Text(confirm) } },
        dismissButton = { TextButton({ onDone(null) }) { Text("Cancel", color = Reed.dim) } },
    )
}

@Composable
fun Confirm(title: String, message: String, confirm: String, danger: Boolean = true, onDone_: (Boolean) -> Unit) {
    val onDone = once(onDone_)
    ReedAlert(
        onDismissRequest = { onDone(false) },
        title = { Text(title, style = Reed.heading) },
        text = { Text(message, style = Reed.body.copy(color = Reed.dim)) },
        confirmButton = { TextButton({ onDone(true) }) { Text(confirm, color = if (danger) Reed.danger else Reed.text) } },
        dismissButton = { TextButton({ onDone(false) }) { Text("Cancel", color = Reed.dim) } },
    )
}

/** reed's text field: a rounded box (a faint lighter patch with a thin white edge, on the night boxes). */
@Composable
fun ReedField(
    value: TextFieldValue, onChange: (TextFieldValue) -> Unit, modifier: Modifier = Modifier, placeholder: String = "",
    keyboardOptions: KeyboardOptions = KeyboardOptions.Default, keyboardActions: KeyboardActions = KeyboardActions.Default,
) = BasicTextField(value, onChange, modifier.fillMaxWidth(), singleLine = true, textStyle = Reed.body, cursorBrush = SolidColor(Reed.text),
    keyboardOptions = keyboardOptions, keyboardActions = keyboardActions,
    decorationBox = { inner ->
        Box(Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp)).background(Reed.field)
            .border(1.dp, Reed.fieldEdge, RoundedCornerShape(10.dp)).padding(horizontal = 12.dp, vertical = 12.dp)) {
            if (value.text.isEmpty() && placeholder.isNotEmpty()) Text(placeholder, style = Reed.body.copy(color = Reed.dim))
            Box(Modifier.fillMaxWidth().outline()) { inner() }
        }
    })

/**
 * reed's dialog, a night box. Drop-in for Material's AlertDialog, but the dialog window gets no system dim, blur or
 * animation: on MagicOS those made the whole library vanish into a blur for a moment (a "flash")
 * before the dialog appeared. reed draws its own backdrop instead, in the same frame.
 */
@Composable
fun ReedAlert(
    onDismissRequest: () -> Unit, confirmButton: @Composable () -> Unit, dismissButton: (@Composable () -> Unit)? = null,
    title: @Composable () -> Unit, text: @Composable () -> Unit,
) {
    Dialog(onDismissRequest, DialogProperties(usePlatformDefaultWidth = false, decorFitsSystemWindows = false)) { CompositionLocalProvider(LocalReaderGlass provides false, LocalOutlined provides false, LocalLayoutDirection provides LayoutDirection.Ltr) {
        val view = LocalView.current
        SideEffect { (view.parent as? DialogWindowProvider)?.window?.let(::plainWindow) }
        val shown = remember { Animatable(0f) }
        LaunchedEffect(Unit) { shown.animateTo(1f, tween(110)) }
        Box(Modifier.fillMaxSize().graphicsLayer { alpha = shown.value }.background(Color.Black.copy(alpha = 0.35f))
            .pointerInput(Unit) { detectTapGestures { onDismissRequest() } }.imePadding().padding(24.dp),
            contentAlignment = Alignment.Center) {
            Column(Modifier.widthIn(min = 280.dp, max = 600.dp).nightBox(18.dp)
                .pointerInput(Unit) { detectTapGestures { } }          // taps on the card don't close it
                .padding(start = 24.dp, end = 16.dp, top = 22.dp, bottom = 12.dp)) {
                title()
                Gap(14.dp)
                Box(Modifier.padding(end = 8.dp)) { text() }
                Gap(14.dp)
                Row(Modifier.align(Alignment.End), horizontalArrangement = Arrangement.spacedBy(4.dp)) { dismissButton?.invoke(); confirmButton() }
            }
        }
     } }
}

private fun plainWindow(w: android.view.Window) {
    w.setLayout(android.view.ViewGroup.LayoutParams.MATCH_PARENT, android.view.ViewGroup.LayoutParams.MATCH_PARENT)
    w.setBackgroundDrawable(android.graphics.drawable.ColorDrawable(android.graphics.Color.TRANSPARENT))
    w.clearFlags(android.view.WindowManager.LayoutParams.FLAG_DIM_BEHIND or android.view.WindowManager.LayoutParams.FLAG_BLUR_BEHIND)
    w.setDimAmount(0f)
    w.setWindowAnimations(0)
    // see-through system bars, like the screen behind (Android 14 and older painted them black behind a dialog)
    w.addFlags(android.view.WindowManager.LayoutParams.FLAG_DRAWS_SYSTEM_BAR_BACKGROUNDS)
    @Suppress("DEPRECATION") run { w.statusBarColor = android.graphics.Color.TRANSPARENT; w.navigationBarColor = android.graphics.Color.TRANSPARENT }
    if (android.os.Build.VERSION.SDK_INT >= 29) { w.isNavigationBarContrastEnforced = false; w.isStatusBarContrastEnforced = false }
    if (android.os.Build.VERSION.SDK_INT >= 31) {
        w.attributes = w.attributes.apply { blurBehindRadius = 0 }
        w.setBackgroundBlurRadius(0)
    }
}

/** Wraps a dialog's result callback so only the first call goes through. */
@Composable
fun <T> once(callback: (T) -> Unit): (T) -> Unit {
    val done = remember { java.util.concurrent.atomic.AtomicBoolean(false) }
    return { v: T -> if (done.compareAndSet(false, true)) callback(v) }
}

@Composable
fun Gap(h: Dp) = Spacer(Modifier.height(h))

/** A phone-sized screen (narrower than any tablet): bars and dialogs that would not fit stack their parts instead. */
@Composable
fun narrowScreen() = androidx.compose.ui.platform.LocalConfiguration.current.screenWidthDp < 600

/** A phone, held either way up (its short side is narrower than any tablet's): Recently opened along the bottom, the pen palette behind a button. */
@Composable
fun phoneScreen() = androidx.compose.ui.platform.LocalConfiguration.current.let { minOf(it.screenWidthDp, it.screenHeightDp) < 600 }
