package app.reed.ui

import android.app.Activity
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.graphics.RectF
import android.widget.Toast
import androidx.activity.compose.BackHandler
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.scaleIn
import androidx.compose.animation.scaleOut
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.slideOutHorizontally
import androidx.compose.animation.slideInHorizontally
import androidx.compose.animation.slideInVertically
import androidx.compose.animation.slideOutVertically
import androidx.compose.animation.core.spring
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.ui.unit.Dp
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.combinedClickable
import androidx.compose.ui.graphics.Brush
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.animation.core.tween
import androidx.compose.animation.core.animateDpAsState
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.boundsInRoot
import androidx.compose.ui.layout.layout
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.compose.runtime.CompositionLocalProvider
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import app.reed.data.AppData
import app.reed.data.Formats
import app.reed.ink.Handwriting     // handwriting → text (experimental)
import app.reed.ink.MlKitRecognizer     // handwriting → text (experimental)
import app.reed.ink.NoteFonts
import app.reed.ink.Tool
import app.reed.pdf.DocEngine
import app.reed.pdf.DocInfo
import app.reed.pdf.TocEntry
import app.reed.reader.PageView
import app.reed.reader.Translate
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.widthIn
import androidx.compose.runtime.rememberCoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlin.math.roundToInt

@Composable
fun ReaderScreen(data: AppData, path: String, onBack: () -> Unit) {
    val context = LocalContext.current
    val view = remember { PageView(context, data.engine) }
    var info by remember { mutableStateOf<DocInfo?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var needPassword by remember { mutableStateOf(false) }
    var opening by remember { mutableStateOf(false) }

    var ui by remember { mutableStateOf(false) }
    var tocOpen by remember { mutableStateOf(false) }
    var searchOpen by remember { mutableStateOf(false) }
    var query by remember { mutableStateOf("") }
    var searchStatus by remember { mutableStateOf("") }
    var selText by remember { mutableStateOf<String?>(null) }
    var selBox by remember { mutableStateOf(RectF()) }          // where the selected text is on screen; follows it as the pages move
    var inkPicked by remember { mutableStateOf(false) }         // pen ink picked up (long press) to move or delete
    var trans by remember { mutableStateOf<Translation?>(null) }   // the translation box, over the selected text
    var transJob by remember { mutableStateOf<Job?>(null) }
    val scope = rememberCoroutineScope()
    var inkBox by remember { mutableStateOf(RectF()) }
    var page by remember { mutableIntStateOf(0) }
    var zoom by remember { mutableFloatStateOf(1f) }
    var canUndo by remember { mutableStateOf(false) }
    var canRedo by remember { mutableStateOf(false) }
    var night by remember { mutableStateOf(data.bool("night", false)) }
    var tool by remember { mutableStateOf(runCatching { Tool.valueOf(data.prefs.getString("tool", "PEN")!!) }.getOrDefault(Tool.PEN)) }
    var penColor by remember { mutableIntStateOf(data.int("pen_color", Reed.penColors[0])) }
    var penWidth by remember { mutableFloatStateOf(data.float("pen_width", Reed.penWidths[1])) }
    var markerColor by remember { mutableIntStateOf(data.int("marker_color", Reed.markerColors[0])) }
    var markerWidth by remember { mutableFloatStateOf(data.float("marker_width", Reed.markerWidths[1])) }
    var handText by remember { mutableStateOf(data.bool("hand_text", false)) }     // handwriting → text (experimental)
    var handFont by remember { mutableStateOf(data.prefs.getString("hand_font", "") ?: "") }     // handwriting → text (experimental)
    val popups = remember { HashMap<String, Rect>() }
    var pressClosedPanel by remember { mutableStateOf(false) }     // the last press only closed the contents / search
    var tocWidth by remember { mutableFloatStateOf(data.float("toc_width", 340f)) }
    val screenW = androidx.compose.ui.platform.LocalConfiguration.current.screenWidthDp.toFloat()
    val narrow = narrowScreen()                     // a phone upright: the toolbar is two rows, so what sits below it starts lower
    val phone = phoneScreen()
    val below = if (narrow) 56.dp else 0.dp
    var penTools by remember { mutableStateOf(data.bool("pen_tools", false)) }     // a phone: the pen palette only when switched on (toolbar's pen button)

    fun save() {
        val p = view.path ?: return
        val (pg, frac) = view.position()
        data.savePosition(path, AppData.Position(pg, frac, view.zoom, view.fit), view.pageCount)
        runCatching { view.ink.save() }
    }

    // ---- open the document
    fun open(password: String?) {
        opening = true
        data.engine.open(path, password) { result ->
            opening = false
            result.onSuccess { doc ->
                info = doc
                view.open(doc)
                val pos = data.position(path)
                view.setFit(Formats.defaultFit(path))       // books always open filling the width (whatever zoom you left)
                pos?.let { view.setPosition(it.page, it.frac) }
                data.addRecent(path)
                view.requestFocus()                 // so a keyboard's ← / → reach the pages
            }.onFailure { e ->
                if (e is DocEngine.PasswordRequired) needPassword = true else error = "Couldn't open ${Formats.displayName(path)}:\n${e.message}"
            }
        }
    }
    LaunchedEffect(path) {
        view.ink = withContext(Dispatchers.IO) { data.loadInk(path) }
        open(null)
    }

    // ---- wire the page view to this screen
    LaunchedEffect(Unit) {
        view.callbacks = object : PageView.Callbacks {
            override fun onPage(page_: Int) { page = page_ }
            override fun onZoom(zoom_: Float, fit_: String?) { zoom = zoom_ }
            override fun onSelection(text: String?, anchor: RectF?) { selText = if (anchor != null) text else null; anchor?.let { selBox = it } }
            override fun onSelectionMoved(anchor: RectF) { selBox = anchor }
            override fun onInkPicked(box: RectF?) { inkPicked = box != null; box?.let { inkBox = it } }
            override fun onTap() { if (!pressClosedPanel) ui = !ui }      // a tap on the page shows / hides the controls
            override fun onSearch(found: Boolean?, checked: Int, total: Int) {
                searchStatus = when (found) { null -> "Searching… ${100 * checked / maxOf(total, 1)}%"; true -> ""; false -> "No matches" }
            }
            override fun onInkChanged(canUndo_: Boolean, canRedo_: Boolean) { canUndo = canUndo_; canRedo = canRedo_ }
        }
    }
    LaunchedEffect(night) { view.night = night }
    LaunchedEffect(Unit) { Translate.prepareOffline() }      // the offline translator, downloaded once on Wi-Fi
    LaunchedEffect(selText) { if (selText == null) { transJob?.cancel(); trans = null } }   // no selection, no translation
    LaunchedEffect(ui) { view.pinScrollbar = ui }          // the scrollbar stays up while the controls are open
    // a finger draws only if that's switched on (library menu); on a phone only while the pen palette is, so it can always be stopped
    LaunchedEffect(penTools, phone) { view.fingerDraws = data.bool("finger_draws", false) && (!phone || penTools) }
    LaunchedEffect(tool, penColor, penWidth, markerColor, markerWidth) {
        view.tool = tool; view.penColor = penColor; view.penWidth = penWidth; view.markerColor = markerColor; view.markerWidth = markerWidth
        data.prefs.edit().putString("tool", tool.name).putInt("pen_color", penColor).putFloat("pen_width", penWidth)
            .putInt("marker_color", markerColor).putFloat("marker_width", markerWidth).apply()
    }

    // ---- handwriting → text (experimental): see Handwriting.kt
    DisposableEffect(handText) {
        data.setBool("hand_text", handText)
        if (!handText) return@DisposableEffect onDispose {}
        val ml = MlKitRecognizer()
        val hw = Handwriting(view, ml) { handFont }
        ml.prepare(downloading = { Toast.makeText(context, "Downloading handwriting recognition (English + Arabic, about 40 MB)…", Toast.LENGTH_LONG).show() }) { ok ->
            if (!ok) { Toast.makeText(context, "Couldn't download handwriting recognition — check the internet", Toast.LENGTH_LONG).show(); handText = false }
        }
        onDispose { hw.detach(); ml.close() }
    }

    // ---- no syncing while a book is open (it could move the book); a sync follows once it's closed
    DisposableEffect(Unit) {
        data.sync.reading = true
        onDispose { data.sync.reading = false; data.sync.syncSoon(1000) }
    }

    // ---- full screen while reading; save when the app goes to the background or the screen closes
    val hostView = LocalView.current
    val controller = remember { (hostView.context as? Activity)?.window?.let { WindowCompat.getInsetsController(it, hostView) } }
    DisposableEffect(Unit) {
        controller?.systemBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
        controller?.hide(WindowInsetsCompat.Type.systemBars())
        onDispose {
            save()
            view.close()
            controller?.show(WindowInsetsCompat.Type.systemBars())
        }
    }
    // the navigation bar (its handle: long-press for Circle to Search) comes and goes with the controls
    LaunchedEffect(ui) {
        if (ui) controller?.show(WindowInsetsCompat.Type.navigationBars()) else controller?.hide(WindowInsetsCompat.Type.navigationBars())
    }
    val lifecycle = LocalLifecycleOwner.current
    DisposableEffect(lifecycle) {
        val obs = LifecycleEventObserver { _, e -> if (e == Lifecycle.Event.ON_STOP) save() }
        lifecycle.lifecycle.addObserver(obs)
        onDispose { lifecycle.lifecycle.removeObserver(obs) }
    }

    // ---- back peels one layer at a time
    BackHandler {
        when {
            trans != null -> { transJob?.cancel(); trans = null }
            searchOpen -> { searchOpen = false; view.clearSearch() }
            tocOpen -> tocOpen = false
            selText != null -> view.clearSelection()
            inkPicked -> view.clearPicked()
            view.hasSearch() -> view.clearSearch()
            ui -> ui = false
            else -> onBack()
        }
    }

    Box(Modifier.fillMaxSize()
        // a press anywhere outside the contents or search panel closes it (the press still goes through)
        .pointerInput(Unit) {
            awaitPointerEventScope {
                while (true) {
                    val e = awaitPointerEvent(PointerEventPass.Initial)
                    val down = e.changes.firstOrNull { it.pressed && !it.previousPressed } ?: continue
                    val p = down.position
                    val closeToc = tocOpen && popups.filterKeys { it.startsWith("toc") }.values.none { it.contains(p) }
                    val closeSearch = searchOpen && popups.filterKeys { it.startsWith("search") }.values.none { it.contains(p) }
                    if (closeToc) tocOpen = false
                    if (closeSearch) searchOpen = false
                    pressClosedPanel = closeToc || closeSearch            // so that tap doesn't also show / hide the controls
                }
            }
        }) { CompositionLocalProvider(LocalReaderGlass provides true) {
        AndroidView({ view }, Modifier.fillMaxSize())

        // nothing else shows while reading; a tap on the page brings the controls in: the toolbar glides
        // down from the top, the ink palette in from the right
        AnimatedVisibility(ui,
            enter = fadeIn(tween(220)) + slideInVertically(spring(dampingRatio = 0.8f, stiffness = 380f)) { -it * 3 / 2 },
            exit = fadeOut(tween(180)) + slideOutVertically(tween(220, easing = FastOutSlowInEasing)) { -it * 3 / 2 },
            modifier = Modifier.padding(start = 14.dp, end = 14.dp, top = 12.dp)) {
            Toolbar(
                title = info?.title?.ifEmpty { null } ?: Formats.displayName(path), page = page, pages = info?.sizes?.size ?: 0,
                night = night, hasToc = !info?.toc.isNullOrEmpty(), tocOpen = tocOpen,
                onBack = onBack, onPage = { view.goToPage(it) },
                onZoomOut = { view.zoomBy(1 / 1.2f) }, onZoomIn = { view.zoomBy(1.2f) },
                onToc = { tocOpen = !tocOpen }, onSearch = { searchOpen = true }, onShare = { share(context, path) },
                onNight = { night = !night; data.setBool("night", night) },
                popups = popups, twoRows = narrow,
                penTools = penTools, onPenTools = if (phone) ({ penTools = !penTools; data.setBool("pen_tools", penTools) }) else null,
            )
        }

        AnimatedVisibility(ui && (!phone || penTools),
            enter = fadeIn(tween(220)) + slideInHorizontally(spring(dampingRatio = 0.8f, stiffness = 380f)) { it * 3 / 2 },
            exit = fadeOut(tween(180)) + slideOutHorizontally(tween(220, easing = FastOutSlowInEasing)) { it * 3 / 2 },
            modifier = Modifier.align(Alignment.TopEnd).padding(top = 84.dp + below, end = 18.dp, bottom = 14.dp)) {
            InkPalette(tool, { tool = it }, penColor, { penColor = it }, penWidth, { penWidth = it }, markerColor, { markerColor = it },
                markerWidth, { markerWidth = it }, canUndo, canRedo, { view.undo() }, { view.redo() },
                handText, { handText = !handText },     // handwriting → text (experimental)
                handFont, { handFont = it; data.prefs.edit().putString("hand_font", it).apply() })
        }


        // the contents glide in from the left
        AnimatedVisibility(tocOpen,
            enter = fadeIn(tween(200)) + slideInHorizontally(tween(220, easing = FastOutSlowInEasing)) { -it / 5 },
            exit = fadeOut(tween(140)) + slideOutHorizontally(tween(160)) { -it / 6 },
            modifier = Modifier.padding(start = 14.dp, top = 74.dp + below, bottom = 14.dp)) {
            Contents(info?.toc.orEmpty(), page, Modifier.onGloballyPositioned { popups["toc-panel"] = it.boundsInRoot() },
                width = minOf(tocWidth, screenW - 28f).dp, onWidth = { w, done ->
                    tocWidth = w.value.coerceIn(240f, maxOf(260f, screenW * 0.8f))
                    if (done) data.prefs.edit().putFloat("toc_width", tocWidth).apply()
                }) { entry ->
                if (entry.page >= 0) view.goToPage(entry.page, entry.y)      // to the heading itself
                tocOpen = false
            }
        }

        if (searchOpen) SearchBar(query, { query = it; searchStatus = "" }, searchStatus,
            onFind = { fwd -> if (query.isNotBlank()) { searchStatus = "Searching…"; view.find(query.trim(), fwd) } },
            onClose = { searchOpen = false; view.clearSearch() }, wide = narrow,
            modifier = (if (narrow) Modifier.align(Alignment.BottomCenter).imePadding().padding(14.dp)     // a phone: along the bottom, full width
                        else Modifier.align(Alignment.TopEnd).padding(top = if (ui) 76.dp else 14.dp, end = if (ui) 84.dp else 14.dp))   // beside the ink palette
                .onGloballyPositioned { popups["search-bar"] = it.boundsInRoot() })

        SelectionBar(selText != null && trans == null, { selBox }, top = if (ui) 80.dp + below else 8.dp, onCopy = {
            selText?.let { text ->
                (context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager).setPrimaryClip(ClipData.newPlainText("reed", text))
                Toast.makeText(context, "Copied", Toast.LENGTH_SHORT).show()
                view.clearSelection()
            }
        }, onHighlight = { c -> view.highlightSelection(c) }, onSearch = {
            selText?.let { text -> query = text.lines().first().take(60); searchOpen = true; view.clearSelection(); view.find(query) }
        }, onTranslate = {
            selText?.let { raw ->
                val text = Translate.clean(raw)
                trans = Translation(text)
                transJob?.cancel()
                transJob = scope.launch {
                    val t = try { Translation(text, result = Translate.engine(text)) } catch (e: Exception) {
                        if (e is kotlinx.coroutines.CancellationException) throw e
                        Translation(text, error = e.message ?: "Couldn't translate")
                    }
                    if (trans?.text == text) trans = t
                }
            }
        }, onWeb = {
            selText?.let { text ->
                runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, Translate.searchUri(Translate.clean(text)))) }
                    .onFailure { Toast.makeText(context, "No browser to search with", Toast.LENGTH_SHORT).show() }
            }
        })

        // the translation: a tap anywhere else (finger or pen) only closes it
        if (trans != null) Box(Modifier.fillMaxSize().pointerInput(Unit) {
            awaitEachGesture { awaitFirstDown(requireUnconsumed = false).consume(); transJob?.cancel(); trans = null }
        })
        val screenH = androidx.compose.ui.platform.LocalConfiguration.current.screenHeightDp
        FloatingBar(trans != null, { selBox }, top = 8.dp) {
            trans?.let { TranslationCard(it, maxWidth = minOf(460f, screenW - 16f).dp, maxHeight = (screenH * 0.55f).dp) }
        }

        // picked-up pen ink: drag it to move it (two fingers pinch and twist it), or delete it from here
        FloatingBar(inkPicked, { inkBox }, top = if (ui) 80.dp + below else 8.dp) {
            Row(Modifier.height(56.dp).panel(28.dp).padding(horizontal = 10.dp), verticalAlignment = Alignment.CenterVertically) {
                IconBtn("trash", "Delete", { view.deletePicked() })
            }
        }

        if (opening) Box(Modifier.align(Alignment.Center).panel().padding(horizontal = 22.dp, vertical = 16.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                CircularProgressIndicator(Modifier.size(20.dp).outline(), color = Reed.text, strokeWidth = 2.dp)
                Spacer(Modifier.width(12.dp)); Text("Opening…", style = Reed.body)
            }
        }
        error?.let { msg ->
            Confirm("Can't open file", msg, "Back", danger = false) { onBack() }
        }
        if (needPassword) TextPrompt("Password required", "", "Open") { pw -> needPassword = false; if (pw == null) onBack() else open(pw) }
    }}
}

// ====================================================================== pieces

/** Send the book to another app (the system's share sheet); pen notes and highlights stay in reed. */
private fun share(context: Context, path: String) {
    val uri = runCatching { sharedUri(context, path) }
        .getOrElse { Toast.makeText(context, "This file can't be shared", Toast.LENGTH_SHORT).show(); return }
    val send = Intent(Intent.ACTION_SEND).setType(Formats.mimeType(path))
        .putExtra(Intent.EXTRA_STREAM, uri).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    send.clipData = ClipData.newRawUri(Formats.displayName(path), uri)          // lets the chosen app read it
    context.startActivity(Intent.createChooser(send, Formats.displayName(path)))
}

@Composable
private fun Toolbar(
    title: String, page: Int, pages: Int, night: Boolean, hasToc: Boolean, tocOpen: Boolean,
    onBack: () -> Unit, onPage: (Int) -> Unit, onZoomOut: () -> Unit, onZoomIn: () -> Unit,
    onToc: () -> Unit, onSearch: () -> Unit, onShare: () -> Unit, onNight: () -> Unit, popups: HashMap<String, Rect>,
    twoRows: Boolean = false,       // a phone: back, title and page on top, the buttons in a row under them
    penTools: Boolean = false, onPenTools: (() -> Unit)? = null,     // a phone: shows / hides the pen palette
) {
    var pageText by remember(page) { mutableStateOf("${page + 1}") }
    @Composable fun RowScope.TitleAndPage() {
        IconBtn("back", "Back to library", onBack)
        Box(Modifier.weight(1f).padding(horizontal = 8.dp)) { Text(title, style = Reed.body, maxLines = 1, overflow = TextOverflow.Ellipsis) }
        Row(verticalAlignment = Alignment.CenterVertically) {
            BasicTextField(pageText, { pageText = it.filter(Char::isDigit).take(5) }, singleLine = true,
                textStyle = TextStyle(color = Reed.text, textAlign = TextAlign.Center), cursorBrush = SolidColor(Reed.text),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number, imeAction = ImeAction.Go),
                keyboardActions = KeyboardActions(onGo = { pageText.toIntOrNull()?.let { onPage(it - 1) } }),
                modifier = Modifier.width(56.dp).clip(RoundedCornerShape(8.dp)).background(Reed.ink(0.07f)).padding(vertical = 8.dp).outline())
            Text(" / $pages", style = Reed.small, modifier = Modifier.padding(end = 8.dp))
        }
    }
    @Composable fun RowScope.Buttons(gap: Boolean) {
        IconBtn("zoom-out", "Zoom out", onZoomOut)
        IconBtn("zoom-in", "Zoom in", onZoomIn)
        if (gap) Spacer(Modifier.width(6.dp))
        IconBtn("toc", "Contents", onToc, selected = tocOpen, enabled = hasToc, modifier = Modifier.onGloballyPositioned { popups["toc-button"] = it.boundsInRoot() })
        IconBtn("search", "Find", onSearch, modifier = Modifier.onGloballyPositioned { popups["search-button"] = it.boundsInRoot() })
        IconBtn("share", "Share", onShare)
        IconBtn("moon", "Night pages", onNight, selected = night)
        if (onPenTools != null) IconBtn("pen", "Pen tools", onPenTools, selected = penTools)
    }
    if (twoRows) Column(Modifier.fillMaxWidth().panel().padding(horizontal = 6.dp, vertical = 4.dp)) {
        Row(Modifier.fillMaxWidth().height(52.dp), verticalAlignment = Alignment.CenterVertically) { TitleAndPage() }
        Row(Modifier.fillMaxWidth().height(52.dp), verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceEvenly) { Buttons(gap = false) }
    }
    else Row(Modifier.fillMaxWidth().height(56.dp).panel().padding(horizontal = 6.dp), verticalAlignment = Alignment.CenterVertically) {
        TitleAndPage()
        Buttons(gap = true)
    }
}

@Composable
private fun InkPalette(
    tool: Tool, onTool: (Tool) -> Unit, penColor: Int, onPenColor: (Int) -> Unit, penWidth: Float, onPenWidth: (Float) -> Unit,
    markerColor: Int, onMarkerColor: (Int) -> Unit, markerWidth: Float, onMarkerWidth: (Float) -> Unit,
    canUndo: Boolean, canRedo: Boolean, onUndo: () -> Unit, onRedo: () -> Unit,
    handText: Boolean, onHandText: () -> Unit, handFont: String, onHandFont: (String) -> Unit,     // handwriting → text (experimental)
) {
    @Composable fun Divider() = Box(Modifier.padding(vertical = 6.dp).width(24.dp).height(1.dp).background(Reed.border))
    // a slim column down the right edge (it scrolls if the screen is too short for it)
    Column(Modifier.width(54.dp).panel(27.dp).verticalScroll(rememberScrollState()).padding(vertical = 8.dp),
        horizontalAlignment = Alignment.CenterHorizontally) {
        IconBtn("hand", "Hand: the pen scrolls", { onTool(Tool.NONE) }, selected = tool == Tool.NONE, size = 38.dp)
        IconBtn("pen", "Pen", { onTool(Tool.PEN) }, selected = tool == Tool.PEN, size = 38.dp)
        IconBtn("highlighter", "Highlighter", { onTool(Tool.HIGHLIGHTER) }, selected = tool == Tool.HIGHLIGHTER, size = 38.dp)
        IconBtn("eraser", "Eraser", { onTool(Tool.ERASER) }, selected = tool == Tool.ERASER, size = 38.dp)
        if (tool == Tool.PEN || tool == Tool.HIGHLIGHTER) {
            Divider()
            val pen = tool == Tool.PEN
            val colors = if (pen) Reed.penColors else Reed.markerColors
            val current = if (pen) penColor else markerColor
            // a tray of inks: each colour is a little pen tip pointing at the page; the chosen one slides out of the tray
            colors.forEach { c -> InkTip(Color(c), c == current, chisel = !pen) { if (pen) onPenColor(c) else onMarkerColor(c) } }
            Divider()
            val widths = if (pen) Reed.penWidths else Reed.markerWidths
            val w = if (pen) penWidth else markerWidth
            widths.forEachIndexed { i, wv ->
                Box(Modifier.size(30.dp).clip(CircleShape).background(if (wv == w) Reed.accent.copy(alpha = 0.24f) else Color.Transparent)
                    .clickable { if (pen) onPenWidth(wv) else onMarkerWidth(wv) }, contentAlignment = Alignment.Center) {
                    Box(Modifier.outline()) { Box(Modifier.size((3 + i * 3).dp).clip(CircleShape).background(if (wv == w) Reed.text else Reed.dim)) }
                }
            }
        }
        Divider()
        Box {     // handwriting → text (experimental): a tap switches it on / off, holding it opens its fonts
            var fonts by remember { mutableStateOf(false) }
            IconBtn("text", "Handwriting → text (experimental)", onHandText, selected = handText, size = 38.dp, onLongClick = { fonts = true })
            FontMenu(fonts, { fonts = false }, handFont) { onHandFont(it); fonts = false }
        }
        IconBtn("undo", "Undo", onUndo, enabled = canUndo, size = 38.dp)
        IconBtn("redo", "Redo", onRedo, enabled = canRedo, size = 38.dp)
    }
}

/** Handwriting → text (experimental): the fonts its typed text can come in, each shown in itself, English and Arabic. */
@Composable
private fun FontMenu(expanded: Boolean, onDismiss: () -> Unit, current: String, onPick: (String) -> Unit) {
    val assets = LocalContext.current.assets
    ReedMenu(expanded, onDismiss) {
        Text("Font for typed text", style = Reed.small, modifier = Modifier.padding(start = 16.dp, end = 16.dp, top = 6.dp, bottom = 2.dp))
        NoteFonts.all.forEach { f ->
            val family = remember(f.id) { FontFamily(androidx.compose.ui.text.font.Typeface(NoteFonts.typeface(assets, f.id))) }
            DropdownMenuItem(
                text = {
                    Column {
                        Text(f.name, style = Reed.small)
                        Text("Hello  مرحبا", fontFamily = family, fontSize = 22.sp, color = Reed.text)
                    }
                },
                onClick = { onPick(f.id) },
                trailingIcon = if (f.id == current) ({ Icon(ReedIcons.get("check"), "Chosen", Modifier.size(20.dp).outline(), tint = Reed.text) }) else null,
            )
        }
    }
}

/** One ink in the palette: a slim tip pointing left (rounded for the pen, chiselled for the highlighter) that slides out when chosen. */
@Composable
private fun InkTip(color: Color, chosen: Boolean, chisel: Boolean, onClick: () -> Unit) {
    val length by animateDpAsState(if (chosen) 30.dp else 19.dp, tween(160), label = "tip")
    val shape = if (chisel) RoundedCornerShape(topStart = 7.dp, bottomStart = 2.dp, topEnd = 3.dp, bottomEnd = 3.dp)
                else RoundedCornerShape(topStart = 6.dp, bottomStart = 6.dp, topEnd = 3.dp, bottomEnd = 3.dp)
    Box(Modifier.fillMaxWidth().height(24.dp).clickable(interactionSource = remember { MutableInteractionSource() }, indication = null, onClick = onClick)
        .padding(end = 9.dp), contentAlignment = Alignment.CenterEnd) {
        Box(Modifier.width(length).height(if (chisel) 14.dp else 11.dp).clip(shape)
            .background(Brush.verticalGradient(listOf(color, lerp(color, Color.Black, 0.22f))))
            .border(1.dp, Reed.ink(if (chosen) 0.7f else 0.2f), shape))
    }
}

private fun lerp(a: Color, b: Color, t: Float) = Color(a.red + (b.red - a.red) * t, a.green + (b.green - a.green) * t, a.blue + (b.blue - a.blue) * t)

@Composable
internal fun Contents(toc: List<TocEntry>, page: Int, modifier: Modifier, width: Dp = 340.dp, onWidth: ((Dp, Boolean) -> Unit)? = null,
                      onPick: (TocEntry) -> Unit) {
    // everything starts folded; the way to where you are (main chapter → … → sub-chapter) is marked
    val parent = remember(toc) { tocParents(toc) }
    val hasKids = remember(toc) { BooleanArray(toc.size) { it + 1 < toc.size && toc[it + 1].level > toc[it].level } }
    val current = toc.indexOfLast { it.page in 0..page }
    val path = remember(toc, current) { buildSet { var p = current; while (p >= 0) { add(p); p = parent[p] } } }
    val open = remember(toc) { mutableStateListOf<Int>() }
    fun toggle(i: Int) { if (i in open) open.remove(i) else open.add(i) }
    val visible = toc.indices.filter { i -> var p = parent[i]; var ok = true; while (p >= 0 && ok) { ok = p in open; p = parent[p] }; ok }
    val main = path.lastOrNull { parent[it] < 0 } ?: -1
    val list = rememberLazyListState(initialFirstVisibleItemIndex = (visible.indexOf(main) - 3).coerceAtLeast(0))
    val d = LocalDensity.current
    Box(modifier.width(width).fillMaxHeight().panel()) {
        Column(Modifier.fillMaxSize().padding(vertical = 12.dp)) {
            Text("Contents", style = Reed.small, modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp))
            LazyColumn(state = list, modifier = Modifier.padding(end = 10.dp)) {
                items(visible, key = { it }) { i ->
                    val e = toc[i]
                    val marked = i in path
                    val weight = if (marked) FontWeight.Bold else FontWeight.Normal
                    // tap (anywhere on the row, the arrow too): go there · long-press: open / fold its sub-chapters
                    Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp))
                        .combinedClickable(onClick = { onPick(e) }, onLongClick = if (hasKids[i]) ({ toggle(i) }) else null)
                        .padding(start = (4 + 18 * (e.level - 1)).dp, end = 8.dp),
                        verticalAlignment = Alignment.CenterVertically) {
                        Box(Modifier.size(40.dp), contentAlignment = Alignment.Center) {
                            if (hasKids[i]) Icon(ReedIcons.get(if (i in open) "down" else "right"), if (i in open) "Fold" else "Unfold",
                                Modifier.size(20.dp).outline(), tint = if (marked) Reed.text else Reed.dim)
                        }
                        Text(e.title.ifBlank { "—" }, style = Reed.body.copy(fontWeight = weight), maxLines = 2,
                            overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f).padding(vertical = 10.dp))
                        if (e.page >= 0) Text("${e.page + 1}", style = Reed.small.copy(color = if (marked) Reed.text else Reed.dim, fontWeight = weight),
                            modifier = Modifier.padding(start = 8.dp))
                    }
                }
            }
        }
        // the right edge: drag it to make the panel wider or narrower
        if (onWidth != null) Box(Modifier.align(Alignment.CenterEnd).width(22.dp).fillMaxHeight()
            .pointerInput(Unit) {
                var w = 0f
                detectHorizontalDragGestures(
                    onDragStart = { w = with(d) { width.toPx() } },
                    onDragEnd = { onWidth(with(d) { w.toDp() }, true) },
                ) { change, dx -> change.consume(); w += dx; onWidth(with(d) { w.toDp() }, false) }
            }, contentAlignment = Alignment.Center) {
            Box(Modifier.width(4.dp).height(48.dp).clip(RoundedCornerShape(2.dp)).background(Reed.ink(0.7f)))
        }
    }
}

/** Index of each entry's parent chapter in the flat contents list (-1 for top-level ones). */
internal fun tocParents(toc: List<TocEntry>): IntArray {
    val out = IntArray(toc.size) { -1 }
    val stack = ArrayList<Int>()
    toc.forEachIndexed { i, e ->
        while (stack.isNotEmpty() && toc[stack.last()].level >= e.level) stack.removeAt(stack.size - 1)
        out[i] = stack.lastOrNull() ?: -1
        stack += i
    }
    return out
}

@Composable
private fun SearchBar(query: String, onQuery: (String) -> Unit, status: String, onFind: (Boolean) -> Unit, onClose: () -> Unit, modifier: Modifier,
                      wide: Boolean = false) {     // wide: fills the screen's width (a phone), the field taking what the buttons leave
    val focus = remember { FocusRequester() }
    val keyboard = androidx.compose.ui.platform.LocalSoftwareKeyboardController.current
    Row((if (wide) modifier.fillMaxWidth() else modifier).height(56.dp).panel().padding(horizontal = 8.dp), verticalAlignment = Alignment.CenterVertically) {
        Row(if (wide) Modifier.weight(1f) else Modifier, verticalAlignment = Alignment.CenterVertically) {
            BasicTextField(query, onQuery, singleLine = true, textStyle = Reed.body, cursorBrush = SolidColor(Reed.text),
                keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search), keyboardActions = KeyboardActions(onSearch = { onFind(true); keyboard?.hide() }),   // the keyboard would cover the result
                decorationBox = { inner -> Box((if (wide) Modifier.fillMaxWidth() else Modifier.width(240.dp)).padding(horizontal = 8.dp)) { if (query.isEmpty()) Text("Find in document", style = Reed.body.copy(color = Reed.dim)); Box(Modifier.outline()) { inner() } } },
                modifier = (if (wide) Modifier.weight(1f) else Modifier).focusRequester(focus))
            if (status.isNotEmpty()) Text(status, style = Reed.small, modifier = Modifier.padding(horizontal = 6.dp))
        }
        IconBtn("up", "Previous", { onFind(false) })
        IconBtn("down", "Next", { onFind(true) })
        IconBtn("close", "Close", onClose)
    }
    LaunchedEffect(Unit) { focus.requestFocus() }
}

/**
 * Copy / highlight / find / translate / search Google for the selected text. It sits just above the text (below it when there's no room, never
 * above [top]) and moves with it while the pages scroll or zoom (scrolled out of view, the selection ends).
 */
@Composable
private fun SelectionBar(shown: Boolean, anchor: () -> RectF, top: Dp, onCopy: () -> Unit, onHighlight: (Int) -> Unit, onSearch: () -> Unit,
                         onTranslate: () -> Unit, onWeb: () -> Unit) {
    FloatingBar(shown, anchor, top) {
        Row(Modifier.height(56.dp).panel(28.dp).padding(horizontal = 10.dp),
            verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(2.dp)) {
            IconBtn("copy", "Copy", onCopy)
            Reed.markerColors.take(4).forEach { c ->
                Box(Modifier.size(36.dp).clip(CircleShape).clickable { onHighlight(c) }.padding(6.dp).clip(CircleShape).background(Color(c)))
            }
            IconBtn("search", "Find this", onSearch)
            IconBtn("translate", "Translate", onTranslate)
            IconBtn("globe", "Search Google", onWeb)
        }
    }
}

/** Selected text being translated: waiting (no result, no error yet), translated, or failed. */
private data class Translation(val text: String, val result: Translate.Result? = null, val error: String? = null)

/** The translation box (= desktop's): the text, its Arabic translation large, a word's other meanings and definitions. */
@Composable
private fun TranslationCard(t: Translation, maxWidth: Dp, maxHeight: Dp) {
    Column(Modifier.widthIn(max = maxWidth).heightIn(max = maxHeight).panel(20.dp).verticalScroll(rememberScrollState())
        .padding(horizontal = 18.dp, vertical = 14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text(if (t.text.length <= 160) t.text else t.text.take(157) + "…", style = Reed.small)
        val r = t.result
        when {
            t.error != null -> Text(t.error, style = Reed.body)
            r == null -> Text("Translating…", style = Reed.small)
            else -> {
                Text(r.translation, Modifier.fillMaxWidth(), textAlign = TextAlign.Start,     // Arabic: on the right
                    style = Reed.body.copy(fontSize = 21.sp, textDirection = androidx.compose.ui.text.style.TextDirection.Content))
                r.meanings.forEach { (pos, words) ->
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text(pos, style = Reed.small); Text(words.joinToString("، "), style = Reed.body)
                    }
                }
                if (r.definitions.isNotEmpty()) Text("Definitions", Modifier.padding(top = 4.dp), style = Reed.small)
                r.definitions.forEach { (pos, gloss) ->
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text(pos, style = Reed.small); Text(gloss, style = Reed.body)
                    }
                }
                if (r.offline) Text("Offline: translation only, no meanings or definitions", style = Reed.small)
            }
        }
    }
}

/** A small bar floating just above something on the page (below it if there's no room), following it as the pages move. */
@Composable
private fun FloatingBar(shown: Boolean, anchor: () -> RectF, top: Dp, content: @Composable () -> Unit) {
    Box(Modifier.fillMaxSize()) {
        AnimatedVisibility(shown, enter = fadeIn(tween(150)) + scaleIn(tween(180), initialScale = 0.9f),
            exit = fadeOut(tween(120)) + scaleOut(tween(120), targetScale = 0.94f),
            modifier = Modifier.layout { m, c ->
                val bar = m.measure(c.copy(minWidth = 0, minHeight = 0))
                layout(bar.width, bar.height) {
                    val a = anchor()           // read while placing: following it only moves the bar, nothing is rebuilt
                    val edge = 8.dp.roundToPx(); val gap = 24.dp.roundToPx(); val minY = top.roundToPx()   // gap: room for the grips' knobs
                    val x = (a.centerX() - bar.width / 2f).roundToInt().coerceIn(edge, maxOf(edge, c.maxWidth - bar.width - edge))
                    val above = a.top.roundToInt() - gap - bar.height
                    val y = (if (above >= minY) above else a.bottom.roundToInt() + gap).coerceIn(minY, maxOf(minY, c.maxHeight - bar.height - edge))
                    bar.place(x, y)
                }
            }) { content() }
    }
}

