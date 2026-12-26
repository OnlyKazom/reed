package app.reed.ui

import android.content.Intent
import android.net.Uri
import android.widget.Toast
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.FastOutLinearInEasing
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.LinearOutSlowInEasing
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.layout.BoxScope
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.runtime.withFrameNanos
import androidx.compose.runtime.withFrameMillis
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.graphics.drawscope.translate
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import app.reed.data.AppData
import app.reed.data.Formats
import app.reed.data.LibraryStore
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.launch
import java.io.File
import kotlin.math.roundToInt
import kotlin.math.sin

/*
 * The library (as desktop reed's library screen): the star map fills it (StarMap.kt), with only a few things
 * floating on top — the sync star (top right), an arrow on the right edge that brings Recently opened, and the
 * search field while searching. Everything else is in menus: hold empty space (Add star, import, search,
 * open a file, sync, settings), a star (and let go), a group or a file; a box's ⋮ button.
 */

sealed class LibDialog {
    class AddStar(val at: Offset?) : LibDialog()
    class AddColumn(val folder: String) : LibDialog()
    class RenameStar(val folder: String) : LibDialog()
    class Colour(val folder: String) : LibDialog()
    class Icon(val folder: String) : LibDialog()
    class DeleteFolder(val id: String) : LibDialog()
    class Rename(val path: String) : LibDialog()
    class DeleteFile(val folder: String, val path: String) : LibDialog()
    class Missing(val folder: String, val path: String) : LibDialog()
    class NewGroup(val folder: String, val column: Int) : LibDialog()
    class RenameGroup(val folder: String, val column: Int, val group: Int, val title: String) : LibDialog()
    class DeleteGroup(val folder: String, val column: Int, val group: Int) : LibDialog()
    class RenameColumn(val folder: String, val column: Int, val title: String) : LibDialog()
    class DeleteColumn(val folder: String, val column: Int) : LibDialog()
    object Help : LibDialog()
    object Sync : LibDialog()
    object ClearRecents : LibDialog()
}

/** A line in a hold-menu ("-": a divider). [checked]: shown with a tick (on) or without (off). */
class MenuItem(val label: String, val danger: Boolean = false, val checked: Boolean? = null, val action: () -> Unit = {})

/** What the map, its boxes and the side list need from the library screen. */
class Lib(
    val data: AppData, val drag: DragController, val map: MapState,
    val open: (String) -> Unit, val dialog: (LibDialog) -> Unit, val menu: (Offset, List<MenuItem>) -> Unit,
    val addFiles: (String) -> Unit, val importFolder: () -> Unit, val openFile: () -> Unit, val search: () -> Unit,
) {
    val geo = BoxGeometry()
    private val store get() = data.store

    /** Hold empty space. */
    fun mapMenu(at: Offset) = menu(at, listOf(
        MenuItem("Add star") { dialog(LibDialog.AddStar(map.toMap(at))) },
        MenuItem("Import a folder…") { importFolder() },
        MenuItem("-"),
        MenuItem("Search…") { search() },
        MenuItem("Open a file…") { openFile() },
        MenuItem("-"),
        MenuItem("Sync…") { dialog(LibDialog.Sync) },
        MenuItem("Animate opening and closing", checked = data.bool("animations", true)) {
            data.setBool("animations", !data.bool("animations", true)); map.animate = data.bool("animations", true)
        },
        MenuItem("Gestures & pen") { dialog(LibDialog.Help) },
    ))

    /** Hold a star and let go without moving it. */
    fun starMenu(fid: String, at: Offset) = menu(at, listOf(
        MenuItem(if (fid in map.opened) "Hide its columns" else "Show its columns") { map.toggle(fid) },
        MenuItem("Add column…") { dialog(LibDialog.AddColumn(fid)) },
        MenuItem("Rename…") { dialog(LibDialog.RenameStar(fid)) },
        MenuItem("Icon…") { dialog(LibDialog.Icon(fid)) },
        MenuItem("Colour…") { dialog(LibDialog.Colour(fid)) },
        MenuItem("Add files…") { addFiles(fid) },
        MenuItem("-"),
        MenuItem("Delete star…", danger = true) { dialog(LibDialog.DeleteFolder(fid)) },
    ))

    /** A box's ⋮ button. */
    fun columnMenu(f: LibraryStore.Folder, ci: Int, at: Offset) = menu(at, listOf(
        MenuItem("New group") { dialog(LibDialog.NewGroup(f.id, ci)) },
        MenuItem("Rename…") { dialog(LibDialog.RenameColumn(f.id, ci, f.columns.getOrNull(ci)?.title ?: "")) },
        MenuItem("-"),
        MenuItem("Remove column (keep its files)") { store.deleteColumn(f.id, ci, keepFiles = true) },
        MenuItem("Delete column and its files…", danger = true) { dialog(LibDialog.DeleteColumn(f.id, ci)) },
    ))

    /** Hold a group's name (and let go). */
    fun groupMenu(f: LibraryStore.Folder, ci: Int, gi: Int, at: Offset) {
        val g = f.columns.getOrNull(ci)?.groups?.getOrNull(gi) ?: return
        menu(at, listOf(
            MenuItem("Rename…") { dialog(LibDialog.RenameGroup(f.id, ci, gi, g.title)) },
            MenuItem("Sort A → Z") { g.items.sortBy { Formats.naturalKey(Formats.displayName(it)) }; store.save() },
            MenuItem("-"),
            MenuItem("Ungroup (keep its files)") { store.deleteGroup(f.id, ci, gi, keepFiles = true) },
            MenuItem("Delete group and its files…", danger = true) { dialog(LibDialog.DeleteGroup(f.id, ci, gi)) },
        ))
    }

    /** Hold a file in a box (and let go). */
    fun fileMenu(f: LibraryStore.Folder, ci: Int, gi: Int, path: String, at: Offset) {
        val done = data.isDone(path)
        val moves = f.columns.flatMapIndexed { c, col -> col.groups.mapIndexedNotNull { g, grp ->
            if (c == ci && g == gi) null
            else MenuItem((if (f.columns.size > 1) "${col.title.ifEmpty { "Column ${c + 1}" }} › " else "") + grp.title.ifEmpty { "(untitled)" }) {
                store.placeFiles(f.id, listOf(path), c, g)
            }
        } }
        menu(at, listOfNotNull(
            MenuItem("Open") { open(path) },
            MenuItem("Rename file…") { dialog(LibDialog.Rename(path)) },
            MenuItem(if (done) "Remove check mark" else "Mark as done") { data.setDone(path, !done) },
            if (moves.isEmpty()) null else MenuItem("Move to group…") { menu(at, moves) },
            MenuItem("-"),
            MenuItem("Delete file…", danger = true) { dialog(LibDialog.DeleteFile(f.id, path)) },
        ))
    }

    /** Hold a file in Recently opened (and let go). */
    fun recentMenu(path: String, at: Offset) {
        val done = data.isDone(path)
        val folders = store.folders.map { f -> MenuItem(f.name) { store.placeFiles(f.id, listOf(path)) } }
        menu(at, listOfNotNull(
            MenuItem("Open") { open(path) },
            MenuItem("Rename file…") { dialog(LibDialog.Rename(path)) },
            MenuItem(if (done) "Remove check mark" else "Mark as done") { data.setDone(path, !done) },
            if (folders.isEmpty()) null else MenuItem("Add to a star…") { menu(at, folders) },
            MenuItem("Remove from recent") { data.forgetRecent(path) },
        ))
    }

    /** Show a folder: its star open and in view (search results). */
    fun openFolder(fid: String) {
        if (store.folder(fid) == null) return
        map.centerOn(fid)
        map.open(fid)
    }
}

@Composable
fun LibraryScreen(data: AppData, drag: DragController, onOpen: (String) -> Unit) = CompositionLocalProvider(LocalOutlined provides false) {
    val store = data.store
    val rev by store.revision.collectAsState()
    val recents by data.recents.collectAsState()
    val progressRev by data.progressRevision.collectAsState()
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var dialog by remember { mutableStateOf<LibDialog?>(null) }
    var menu by remember { mutableStateOf<Pair<Offset, List<MenuItem>>?>(null) }
    var searching by rememberSaveable { mutableStateOf(false) }
    var query by rememberSaveable { mutableStateOf("") }
    var filesFor by remember { mutableStateOf<String?>(null) }
    val map = remember { MapState(data.prefs, store, scope).also { it.animate = data.bool("animations", true) } }

    fun toast(msg: String) = Toast.makeText(context, msg, Toast.LENGTH_SHORT).show()

    val pickFiles = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris: List<Uri> ->
        val id = filesFor ?: return@rememberLauncherForActivityResult
        if (uris.isNotEmpty()) scope.launch {
            val n = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { data.importInto(id, uris) }
            if (n < uris.size) toast("${uris.size - n} file(s) skipped — not a supported type")
        }
    }
    var lib: Lib? = null
    val pickTree = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { uri: Uri? ->
        if (uri != null) scope.launch {
            val id = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { data.importTree(uri) }
            if (id != null) { map.refresh(); lib?.openFolder(id) }
        }
    }
    val pickOne = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri: Uri? ->
        if (uri != null) scope.launch {
            val path = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { data.openFromOtherApp(uri) }
            if (path != null) onOpen(path) else toast("That file type isn't supported")
        }
    }
    lib = remember {
        Lib(data, drag, map, onOpen, { dialog = it }, { at, items -> menu = at to items },
            addFiles = { filesFor = it; pickFiles.launch(Formats.MIME_TYPES) }, importFolder = { pickTree.launch(null) },
            openFile = { pickOne.launch(Formats.MIME_TYPES) }, search = { searching = true })
    }
    val l = lib!!

    BackHandler(enabled = searching) { searching = false; query = "" }
    LaunchedEffect(Unit) { store.sync() }
    LaunchedEffect(rev) { map.refresh() }
    val placesRev by data.placesRevision.collectAsState()
    LaunchedEffect(placesRev) { if (placesRev > 0) map.reloadPlaces() }               // a sync moved stars or boxes
    DisposableEffect(map) { map.onPlacesChanged = { data.sync.libraryChanged() }; onDispose { map.onPlacesChanged = {} } }
    rev.hashCode(); progressRev.hashCode()                 // (redraw on library changes and check marks)

    var pinned by remember { mutableStateOf(data.bool("recent_pinned", false)) }
    val density = LocalDensity.current.density
    BoxWithConstraints(Modifier.fillMaxSize()) {
        val narrow = narrowScreen()
        val panelW = 330.dp
        map.rightInset = if (pinned && !narrow) panelW.value * density else 0f      // (a phone's Recently opened is along the bottom)
        if (searching && query.isNotBlank()) SearchResults(data, query, onOpen) { searching = false; query = ""; l.openFolder(it) }
        else StarMap(l)
        if (store.folders.isEmpty() && !searching)
            Text("Hold anywhere on the sky to add a star", style = Reed.small, modifier = Modifier.align(Alignment.Center).offset(y = 60.dp))

        Column(Modifier.align(Alignment.TopCenter).windowInsetsPadding(WindowInsets.safeDrawing)
            .padding(top = if (narrowScreen()) 64.dp else 14.dp),         // a phone: below the sync star, which it would cover
            horizontalAlignment = Alignment.CenterHorizontally) {
            SafeHomeCard(data)
            if (searching) SearchField(query, { query = it }, Modifier.widthIn(max = 420.dp).fillMaxWidth().padding(horizontal = 14.dp), onClose = { searching = false; query = "" })
        }
        Box(Modifier.align(Alignment.TopEnd).windowInsetsPadding(WindowInsets.safeDrawing).padding(end = 10.dp)) {
            SyncStar(data) { dialog = LibDialog.Sync }
        }
        if (narrow) RecentStrip(l, recents, pinned) { pinned = it; data.setBool("recent_pinned", it) }
        else RecentSide(l, recents, pinned, panelW, maxWidth, maxHeight) { pinned = it; data.setBool("recent_pinned", it) }

        menu?.let { (at, items) ->
            Box(Modifier.offset { IntOffset(at.x.roundToInt(), at.y.roundToInt()) }) {
                ReedMenu(true, { menu = null }) {
                    for (item in items) {
                        if (item.label == "-") HorizontalDivider(color = Color.White.copy(alpha = 0.2f), modifier = Modifier.padding(horizontal = 10.dp, vertical = 4.dp))
                        else DropdownMenuItem({ Text(item.label, color = if (item.danger) Reed.danger else Reed.text) }, { menu = null; item.action() },
                            trailingIcon = item.checked?.let { on -> { if (on) Icon(ReedIcons.get("check"), null, Modifier.size(18.dp), tint = Reed.text) } })
                    }
                }
            }
        }
    }

    // changes made here go to the home server a few seconds later
    val firstRev = remember { rev }
    val firstProgress = remember { progressRev }
    LaunchedEffect(rev, progressRev) {
        if (rev != firstRev || progressRev != firstProgress) data.sync.libraryChanged()
    }
    data.sync.question?.let { SyncQuestion(it) }

    // moving the library to Documents/reed
    data.moving?.let { (done, all) ->
        ReedAlert(onDismissRequest = {}, confirmButton = {}, title = { Text("Keeping your library safe", style = Reed.heading) }, text = {
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text("Moving your files, notes and reading positions to Documents/reed… $done of $all", style = Reed.body)
                androidx.compose.material3.LinearProgressIndicator({ if (all == 0) 1f else done / all.toFloat() }, Modifier.fillMaxWidth(),
                    color = Reed.text, trackColor = Color.White.copy(alpha = 0.2f))
            }
        })
    }
    data.moveError?.let { msg -> Confirm("Library not moved", msg, "OK", danger = false) { data.moveError = null } }

    fun folderOf(id: String) = store.folder(id)
    when (val d = dialog) {
        null -> {}
        is LibDialog.AddStar -> TextPrompt("Add star", "", "Add") { name ->
            dialog = null
            if (name != null) {
                val f = store.addFolder(name, Reed.folderColors[store.folders.size % Reed.folderColors.size], "")
                map.addStar(f.id, d.at)
            }
        }
        is LibDialog.AddColumn -> TextPrompt("Add column", "", "Add") { t -> dialog = null; if (t != null) { store.addColumn(d.folder, t); map.open(d.folder) } }
        is LibDialog.RenameStar -> folderOf(d.folder)?.let { f ->
            TextPrompt("Rename star", f.name, "Rename") { n -> dialog = null; if (n != null && n != f.name) store.updateFolder(f.id, n, f.color, f.emoji) }
        }
        is LibDialog.Colour -> folderOf(d.folder)?.let { f ->
            ColourDialog(f.color, map.icons[f.id]) { c -> dialog = null; if (c != null) store.updateFolder(f.id, f.name, c, f.emoji) }
        }
        is LibDialog.Icon -> folderOf(d.folder)?.let { f ->
            IconDialog(map.icons[f.id] ?: "", hexColor(f.color)) { name -> dialog = null; if (name != null) map.setIcon(f.id, name) }
        }
        is LibDialog.DeleteFolder -> folderOf(d.id)?.let { f ->
            val n = store.files(f).size
            Confirm("Delete star", "Delete “${f.name}”" + (if (n > 0) " and its $n file${if (n == 1) "" else "s"}?" else "?") +
                "\n\nThis can't be undone.", "Delete") { ok -> dialog = null; if (ok) store.deleteFolder(f.id) }
        }
        is LibDialog.Rename -> TextPrompt("Rename file", Formats.displayName(d.path), "Rename") { name ->
            dialog = null
            if (name != null && data.renameFile(d.path, name) == null) toast("Couldn't rename — a file with that name may already exist")
        }
        is LibDialog.DeleteFile -> Confirm("Delete file", "Delete “${Formats.displayName(d.path)}”?\n\nThis can't be undone.", "Delete") { ok ->
            dialog = null; if (ok) store.deleteFile(d.folder, d.path)
        }
        is LibDialog.Missing -> Confirm("File not found", "“${Formats.displayName(d.path)}” isn't there any more. Remove it from this folder?", "Remove") { ok ->
            dialog = null; if (ok) store.forgetFile(d.folder, d.path)
        }
        is LibDialog.NewGroup -> TextPrompt("New group", "", "Create") { t -> dialog = null; if (t != null) store.addGroup(d.folder, d.column, t) }
        is LibDialog.RenameGroup -> TextPrompt("Rename group", d.title, "Rename") { t -> dialog = null; if (t != null) store.renameGroup(d.folder, d.column, d.group, t) }
        is LibDialog.DeleteGroup -> folderOf(d.folder)?.columns?.getOrNull(d.column)?.groups?.getOrNull(d.group)?.let { g ->
            Confirm("Delete group", "Delete the group “${g.title}”" + (if (g.items.isNotEmpty()) " and its ${g.items.size} file${if (g.items.size == 1) "" else "s"}?" else "?"), "Delete") { ok ->
                dialog = null; if (ok) store.deleteGroup(d.folder, d.column, d.group)
            }
        }
        is LibDialog.RenameColumn -> TextPrompt("Rename column", d.title, "Rename") { t -> dialog = null; if (t != null) store.renameColumn(d.folder, d.column, t) }
        is LibDialog.DeleteColumn -> folderOf(d.folder)?.columns?.getOrNull(d.column)?.let { c ->
            val n = c.groups.sumOf { it.items.size }
            Confirm("Delete column", "Delete “${c.title.ifEmpty { "Column ${d.column + 1}" }}”" + (if (n > 0) " and its $n file${if (n == 1) "" else "s"}?" else "?"), "Delete") { ok ->
                dialog = null; if (ok) store.deleteColumn(d.folder, d.column)
            }
        }
        LibDialog.Help -> HelpDialog { dialog = null }
        LibDialog.Sync -> SyncDialog(data) { dialog = null }
        LibDialog.ClearRecents -> Confirm("Clear recently opened", "Clear the list of recently opened files?\n\nThe files themselves aren't deleted.", "Clear", danger = false) { ok ->
            dialog = null; if (ok) data.clearRecents()
        }
    }
}

// ====================================================================== star colour and icon

/** A star's colour: one of reed's, or any other (hue and brightness). */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ColourDialog(color: String, icon: String?, onDone_: (String?) -> Unit) {
    val onDone = once(onDone_)
    var c by remember { mutableStateOf(color) }
    val hsv = remember { FloatArray(3).also { android.graphics.Color.colorToHSV(android.graphics.Color.parseColor(color), it) } }
    var hue by remember { mutableFloatStateOf(hsv[0]) }
    var light by remember { mutableFloatStateOf(hsv[2]) }
    fun custom() { c = String.format("#%06x", android.graphics.Color.HSVToColor(floatArrayOf(hue, 0.55f, light)) and 0xFFFFFF) }
    ReedAlert(onDismissRequest = { onDone(null) },
        title = { Text("Star colour", style = Reed.heading) },
        text = {
            val narrow = narrowScreen()     // a phone: the star above the colours instead of beside them
            @Composable fun Both(content: @Composable () -> Unit) =
                if (narrow) Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(8.dp)) { content() }
                else Row(horizontalArrangement = Arrangement.spacedBy(18.dp), verticalAlignment = Alignment.CenterVertically) { content() }
            Both {
                MiniStar(hexColor(c), icon, Modifier.size(if (narrow) 90.dp else 110.dp))
                Column(if (narrow) Modifier.fillMaxWidth() else Modifier.width(300.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Reed.folderColors.forEach { hex ->
                            Box(Modifier.size(32.dp).clip(CircleShape).border(if (hex == c) 2.dp else 0.dp, Reed.text, CircleShape).padding(4.dp)
                                .clip(CircleShape).background(hexColor(hex)).clickable { c = hex })
                        }
                    }
                    Text("Other colour", style = Reed.small)
                    fun tone(h: Float, v: Float) = Color(android.graphics.Color.HSVToColor(floatArrayOf(h, 0.55f, v)))
                    ColourBar(hue, 0f..359f, (0..6).map { tone(it * 60f, light) }) { hue = it; custom() }
                    ColourBar(light, 0.35f..1f, listOf(tone(hue, 0.35f), tone(hue, 1f))) { light = it; custom() }
                }
            }
        },
        confirmButton = { TextButton({ onDone(c) }) { Text("Done") } },
        dismissButton = { TextButton({ onDone(null) }) { Text("Cancel", color = Reed.dim) } })
}

/** A slider whose track shows the colours it picks from (hue round the wheel, or dark → bright). */
@Composable
private fun ColourBar(value: Float, range: ClosedFloatingPointRange<Float>, colors: List<Color>, onChange: (Float) -> Unit) {
    Box(contentAlignment = Alignment.Center) {
        Box(Modifier.fillMaxWidth().padding(horizontal = 2.dp).height(12.dp)       // (the handle travels to 2 dp from each end).clip(RoundedCornerShape(6.dp))
            .background(Brush.horizontalGradient(colors)))
        Slider(value, onChange, valueRange = range, colors = SliderDefaults.colors(thumbColor = Reed.text,
            activeTrackColor = Color.Transparent, inactiveTrackColor = Color.Transparent))
    }
}

/** The icon a star wears in its middle (or none). */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun IconDialog(current: String, color: Color, onDone_: (String?) -> Unit) {
    val onDone = once(onDone_)
    ReedAlert(onDismissRequest = { onDone(null) },
        title = { Text("Icon for this star", style = Reed.heading) },
        text = {
            FlowRow(Modifier.width(350.dp), horizontalArrangement = Arrangement.spacedBy(4.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                (listOf("") + StarIcons.all.keys).forEach { name ->
                    Box(Modifier.size(46.dp).clip(RoundedCornerShape(10.dp))
                        .background(if (name == current) Color.White.copy(alpha = 0.16f) else Color.Transparent)
                        .clickable { onDone(name) }.semantics { contentDescription = StarIcons.all[name]?.label ?: "No icon" },
                        contentAlignment = Alignment.Center) {
                        val v = StarIcons.get(name)
                        if (v != null) Icon(v, null, Modifier.size(28.dp), tint = Reed.text) else Text("—", style = Reed.body.copy(color = Reed.dim))
                    }
                }
            }
        },
        confirmButton = { TextButton({ onDone(null) }) { Text("Cancel", color = Reed.dim) } })
}

// ====================================================================== the sync star

/**
 * The sync star, top right. A tap syncs now (or, when not logged in yet, opens the Sync window) and turns it once
 * all the way round; holding it opens the Sync window (a thin ring fills round it while it's held). It turns while a
 * sync runs and comes to rest on a quarter turn; red when one failed.
 */
@Composable
private fun SyncStar(data: AppData, onSettings: () -> Unit) {
    val s = data.sync
    val context = LocalContext.current
    var tapped by remember { mutableStateOf(false) }
    LaunchedEffect(s.state) {
        if (!tapped || s.state == app.reed.sync.SyncManager.State.SYNCING) return@LaunchedEffect
        tapped = false
        val ok = s.state == app.reed.sync.SyncManager.State.OK
        Toast.makeText(context, if (ok) "Synced" else s.message.ifEmpty { "Couldn't sync" }, if (ok) Toast.LENGTH_SHORT else Toast.LENGTH_LONG).show()
    }
    val syncing = s.state == app.reed.sync.SyncManager.State.SYNCING
    var angle by remember { mutableFloatStateOf(0f) }
    var whirl by remember { mutableStateOf<Pair<Long, Float>?>(null) }        // (when, from what angle) while a tap's full turn runs
    var heldSince by remember { mutableStateOf<Long?>(null) }
    var now by remember { mutableStateOf(0L) }
    LaunchedEffect(syncing, whirl, heldSince) {
        while (true) {
            withFrameMillis { }
            val t = android.os.SystemClock.uptimeMillis()
            now = t
            val w = whirl
            if (w != null) {                                   // a tap: one full turn, slowing to the end
                val k = ((t - w.first) / 1000f).coerceIn(0f, 1f)
                angle = w.second + 360f * (1 - (1 - k) * (1 - k) * (1 - k))
                if (k >= 1f) { whirl = null; continue }
            } else {
                val rest = angle % 90f                         // (a quarter turn on, the star looks just the same)
                if (!syncing && rest == 0f) { angle = 0f; if (heldSince == null) break }
                else angle += if (syncing) 2.2f else minOf(2.2f, 90f - rest)
            }
        }
    }
    val danger = Reed.danger
    Canvas(Modifier.size(64.dp).semantics { contentDescription = "Sync" }.pointerInput(s.loggedIn) {
        detectTapGestures(
            onPress = { heldSince = android.os.SystemClock.uptimeMillis(); tryAwaitRelease(); heldSince = null },
            onLongPress = { heldSince = null; onSettings() },
        ) {
            if (!s.loggedIn) onSettings()
            else { whirl = android.os.SystemClock.uptimeMillis() to angle; if (!syncing) { tapped = true; s.syncNow() } }
        }
    }) {
        val color = if (s.state == app.reed.sync.SyncManager.State.ERROR) danger else Color(200, 220, 255)
        val lit = if (syncing) 0.5f + 0.5f * sin(Math.toRadians(angle * 2.0)).toFloat() else if (heldSince != null) 1f else 0f
        val r = 8.5.dp.toPx()
        val c = center
        drawCircle(androidx.compose.ui.graphics.Brush.radialGradient(0f to color.copy(alpha = 0.5f + 0.3f * lit),
            0.4f to color.copy(alpha = 0.1f + 0.08f * lit), 1f to color.copy(alpha = 0f), center = c, radius = r * 3.6f), r * 3.6f, c)
        rotate(angle, c) {
            translate(c.x, c.y) {
                drawPath(sparkle(r), androidx.compose.ui.graphics.Brush.radialGradient(0f to Color.White, 0.3f to lighter(color, 1.15f),
                    1f to color.copy(alpha = 0f), center = Offset.Zero, radius = r * 2.6f))
            }
        }
        drawCircle(Color.White, r * 0.45f, c)
        heldSince?.let { t0 ->                                   // held: a thin ring fills round it; full = the Sync window
            val k = ((now - t0) / 500f).coerceIn(0f, 1f)
            if (k > 0.15f) drawArc(Color.White.copy(alpha = 0.86f), -90f, 360f * (k - 0.15f) / 0.85f, false,
                topLeft = c - Offset(r * 3.2f, r * 3.2f), size = androidx.compose.ui.geometry.Size(r * 6.4f, r * 6.4f),
                style = Stroke(1.6.dp.toPx(), cap = StrokeCap.Round))
        }
    }
}

// ====================================================================== syncing (through the home server)

private fun ago(t: Long): String {
    if (t == 0L) return "not yet"
    val m = (System.currentTimeMillis() - t) / 60000
    return when { m < 1 -> "just now"; m < 60 -> "$m min ago"; m < 48 * 60 -> "${m / 60} h ago"; else -> "${m / 1440} days ago" }
}

/** Log in to reed's sync server on the home network (the first device creates the account), or see how syncing is going. */
@Composable
private fun SyncDialog(data: AppData, onClose: () -> Unit) {
    val s = data.sync
    var found by remember { mutableStateOf<List<app.reed.sync.SyncManager.Found>?>(null) }
    var pick by remember { mutableStateOf<app.reed.sync.SyncManager.Found?>(null) }
    var manual by remember { mutableStateOf(false) }
    var address by remember { mutableStateOf("") }
    var name by remember { mutableStateOf("") }
    var password by remember { mutableStateOf("") }
    var again by remember { mutableStateOf("") }
    var error by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    var askLogout by remember { mutableStateOf(false) }
    LaunchedEffect(s.loggedIn) { if (!s.loggedIn) s.discover { found = it; if (pick == null) pick = it.firstOrNull() } }
    val creating = pick?.account == false
    val ready = pick != null && name.isNotBlank() && password.isNotEmpty() && !busy
    ReedAlert(onDismissRequest = onClose,
        confirmButton = {
            if (s.loggedIn) TextButton({ s.syncNow() }, enabled = s.state != app.reed.sync.SyncManager.State.SYNCING) {
                Text("Sync now", color = Reed.text) }
            else if (manual && pick == null) TextButton({
                busy = true; error = null
                s.probe(address) { f -> busy = false; if (f == null) error = "No reed server answers at ${address.trim()}." else pick = f }
            }, enabled = address.isNotBlank() && !busy) { Text("Connect", color = if (address.isNotBlank()) Reed.text else Reed.dim) }
            else if (pick != null) TextButton({
                if (creating && password != again) { error = "The two passwords aren't the same."; return@TextButton }
                busy = true; error = null
                s.login(pick!!, name, password) { e -> busy = false; error = e }
            }, enabled = ready) {
                Text(if (busy) "Logging in…" else if (creating) "Create account" else "Log in", color = if (ready) Reed.text else Reed.dim) }
        },
        dismissButton = {
            Row {
                if (s.loggedIn) TextButton({ askLogout = true }) { Text("Log out", color = Reed.dim) }
                TextButton(onClose) { Text("Close", color = Reed.dim) }
            }
        },
        title = { Text("Sync", style = Reed.heading) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp), modifier = Modifier.widthIn(max = 460.dp)) {
                if (s.loggedIn) {
                    Text("Logged in to ${s.serverName ?: "your home server"} as ${s.user ?: "you"}. Books, folders and groups, reading positions, " +
                         "and check marks sync through it by themselves — your computer gets them even when this tablet is off. " +
                         "Pen notes and highlights stay on this tablet.", style = Reed.body)
                    Text(when (s.state) {
                        app.reed.sync.SyncManager.State.SYNCING -> "Syncing…"
                        else -> (s.message.ifEmpty { "Waiting for the next sync" }) + " · last synced ${ago(s.lastSync)}"
                    }, style = Reed.small.copy(color = if (s.state == app.reed.sync.SyncManager.State.ERROR) Reed.danger else Reed.dim))
                } else {
                    val p = pick
                    when {
                        p != null -> Text("Server: ${p.name} (${p.host}). " + if (p.account) "Log in with your name and password."
                            else "It has no account yet — choose a name and a password. You'll log in with them on your other devices.", style = Reed.body)
                        found == null && !manual -> Text("Looking for your home server on this Wi-Fi…", style = Reed.small)
                        !manual -> Text("No server found. Is it on, and is this tablet on the home Wi-Fi?", style = Reed.small)
                    }
                    if (p == null && !manual) Text("Type its address instead", style = Reed.small.copy(color = Reed.text, textDecoration = TextDecoration.Underline),
                        modifier = Modifier.clip(RoundedCornerShape(6.dp)).clickable { manual = true }.padding(4.dp))
                    if (p == null && manual) LabeledField("Server's address (e.g. 192.168.10.69)", address, { address = it }, KeyboardType.Uri)
                    if (p != null) {
                        LabeledField("Name", name, { name = it }, KeyboardType.Text)
                        LabeledField("Password", password, { password = it }, KeyboardType.Password, secret = true)
                        if (creating) LabeledField("Password again", again, { again = it }, KeyboardType.Password, secret = true)
                    }
                    error?.let { Text(it, style = Reed.small.copy(color = Reed.danger)) }
                }
            }
        })
    if (askLogout) Confirm("Log out", "Stop syncing with ${s.serverName ?: "the server"}? Nothing is deleted here or on the server.", "Log out", danger = false) { ok ->
        askLogout = false; if (ok) s.logout()
    }
}

@Composable
private fun LabeledField(label: String, value: String, onChange: (String) -> Unit, type: KeyboardType, secret: Boolean = false) {
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Text(label, style = Reed.small)
        BasicTextField(value, onChange, singleLine = true, textStyle = Reed.heading, cursorBrush = SolidColor(Reed.text),
            keyboardOptions = KeyboardOptions(keyboardType = type),
            visualTransformation = if (secret) androidx.compose.ui.text.input.PasswordVisualTransformation() else androidx.compose.ui.text.input.VisualTransformation.None,
            modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp)).background(Reed.field)
                .border(1.dp, Reed.fieldEdge, RoundedCornerShape(10.dp)).padding(horizontal = 12.dp, vertical = 10.dp))
    }
}

/** The sync would delete a lot at once (maybe a library failed to load): ask before anything goes. */
@Composable
private fun SyncQuestion(q: app.reed.sync.SyncManager.Question) {
    val lines = buildList {
        if (q.deleteHere.isNotEmpty()) add("On this tablet: " + q.deleteHere.take(8).joinToString(", ") + if (q.deleteHere.size > 8) " … (${q.deleteHere.size} in all)" else "")
        if (q.deleteServer.isNotEmpty()) add("On the server and your other devices: " + q.deleteServer.take(8).joinToString(", ") + if (q.deleteServer.size > 8) " … (${q.deleteServer.size} in all)" else "")
    }
    ReedAlert(onDismissRequest = {},
        confirmButton = { TextButton({ q.answer(false) }) { Text("Keep them all", color = Reed.text) } },
        dismissButton = { TextButton({ q.answer(true) }) { Text("Delete them", color = Reed.danger) } },
        title = { Text("Delete these books?", style = Reed.heading) },
        text = { Text("This sync would delete a lot of books at once:\n\n" + lines.joinToString("\n\n") +
            "\n\nIf you didn't delete them on purpose, keep them all — they'll be everywhere again.", style = Reed.body) })
}

/**
 * The library starts inside reed's app storage, which Android deletes when reed is uninstalled.
 * This card offers to keep it in Documents/reed instead (it needs "All files access"), and asks for
 * that access again if it's ever taken away.
 */
@Composable
private fun SafeHomeCard(data: AppData) {
    if (android.os.Build.VERSION.SDK_INT < 30 || data.home == AppData.Home.SAFE) return
    var hidden by rememberSaveable { mutableStateOf(false) }
    if (hidden && data.home == AppData.Home.APP) return
    val context = LocalContext.current
    fun allowAccess() {
        val pkg = Uri.parse("package:${context.packageName}")
        runCatching { context.startActivity(Intent(android.provider.Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION, pkg)) }
            .recoverCatching { context.startActivity(Intent(android.provider.Settings.ACTION_MANAGE_ALL_FILES_ACCESS_PERMISSION)) }
    }
    val locked = data.home == AppData.Home.LOCKED
    @Composable fun Words(modifier: Modifier) = Column(modifier) {
        Text(if (locked) "reed can't reach your library" else "Keep your library safe", style = Reed.body.copy(fontWeight = FontWeight.SemiBold))
        Text(if (locked) "It's in Documents/reed. Allow “All files access” for reed to open it again."
             else "It lives inside reed's app storage, so uninstalling reed would delete it — with your pen notes and reading positions. " +
                  "Move it to Documents/reed (reed needs “All files access” for that).", style = Reed.small)
    }
    @Composable fun Buttons() {
        Box(Modifier.clip(RoundedCornerShape(10.dp)).background(Color.White.copy(alpha = 0.14f)).clickable {
            if (locked) allowAccess()
            else { data.askedForSafeHome(); if (data.canUseSafeHome()) data.moveToSafeHome() else allowAccess() }
        }.padding(horizontal = 14.dp, vertical = 9.dp)) {
            Text(if (locked) "Allow access" else "Keep it safe", style = Reed.body)
        }
        if (!locked) IconBtn("close", "Not now", { hidden = true }, size = 36.dp, tint = Reed.dim)
    }
    val box = Modifier.widthIn(max = 640.dp).padding(horizontal = 8.dp).padding(bottom = 10.dp).nightBox(14.dp)
    if (narrowScreen()) Column(box.padding(start = 16.dp, end = 6.dp, top = 12.dp, bottom = 8.dp)) {     // a phone: the buttons under the words
        Row {
            Icon(ReedIcons.get("shield"), null, Modifier.padding(top = 2.dp).size(24.dp), tint = Reed.text)
            Spacer(Modifier.width(14.dp))
            Words(Modifier.weight(1f).padding(end = 10.dp))
        }
        Gap(8.dp)
        Row(Modifier.align(Alignment.End), verticalAlignment = Alignment.CenterVertically) { Buttons() }
    }
    else Row(box.padding(start = 16.dp, end = 6.dp, top = 10.dp, bottom = 10.dp), verticalAlignment = Alignment.CenterVertically) {
        Icon(ReedIcons.get("shield"), null, Modifier.size(24.dp), tint = Reed.text)
        Spacer(Modifier.width(14.dp))
        Words(Modifier.weight(1f))
        Spacer(Modifier.width(10.dp))
        Buttons()
    }
}

// ====================================================================== search

@Composable
fun SearchField(value: String, onChange: (String) -> Unit, modifier: Modifier = Modifier, placeholder: String = "Search your library…", onClose: (() -> Unit)? = null) {
    val focus = remember { FocusRequester() }
    if (onClose != null) LaunchedEffect(Unit) { focus.requestFocus() }
    Row(modifier.height(44.dp).clip(RoundedCornerShape(12.dp)).background(Space.box).background(Reed.field)
        .border(1.dp, Reed.fieldEdge, RoundedCornerShape(12.dp)).padding(horizontal = 10.dp), verticalAlignment = Alignment.CenterVertically) {
        Icon(ReedIcons.get("search"), null, Modifier.size(18.dp), tint = Reed.dim)
        Spacer(Modifier.width(8.dp))
        Box(Modifier.weight(1f)) {
            if (value.isEmpty()) Text(placeholder, style = Reed.body.copy(color = Reed.dim), maxLines = 1)
            BasicTextField(value, onChange, singleLine = true, textStyle = Reed.body, cursorBrush = SolidColor(Reed.text),
                modifier = Modifier.fillMaxWidth().focusRequester(focus))
        }
        if (value.isNotEmpty() || onClose != null) IconBtn("close", "Close", { if (onClose != null) onClose() else onChange("") }, size = 30.dp, tint = Reed.dim)
    }
}

@Composable
private fun SearchResults(data: AppData, query: String, onOpen: (String) -> Unit, onOpenFolder: (String) -> Unit) {
    val store = data.store
    val words = query.lowercase().split(Regex("\\s+")).filter { it.isNotEmpty() }
    fun match(s: String) = words.all { it in s.lowercase() }
    val folders = store.folders.filter { match(it.name) }
    val files = ArrayList<Pair<String, String>>()
    val seen = HashSet<String>()
    for (f in store.folders) for (c in f.columns) for (g in c.groups) for (p in g.items) {
        if (match(Formats.displayName(p))) {
            files += p to listOfNotNull(f.name, c.title.takeIf { f.columns.size > 1 && it.isNotEmpty() }, g.title.ifEmpty { null }).joinToString(" › ")
            seen += p
        }
    }
    data.recents().filter { it !in seen && match(Formats.displayName(it)) }.forEach { files += it to "Recently opened" }
    Box(Modifier.fillMaxSize().windowInsetsPadding(WindowInsets.safeDrawing).padding(top = 72.dp, bottom = 16.dp), contentAlignment = Alignment.TopCenter) {
        LazyColumn(Modifier.padding(horizontal = 10.dp).widthIn(max = 600.dp).fillMaxWidth().nightBox(14.dp).padding(8.dp)) {
            if (folders.isEmpty() && files.isEmpty()) item { Text("Nothing in your library matches “$query”.", style = Reed.small, modifier = Modifier.padding(30.dp)) }
            if (folders.isNotEmpty()) item { Text("Stars", style = Reed.small, modifier = Modifier.padding(10.dp)) }
            items(folders, key = { "f" + it.id }) { f ->
                Row(Modifier.fillMaxWidth().height(62.dp).clip(RoundedCornerShape(10.dp)).clickable { onOpenFolder(f.id) }, verticalAlignment = Alignment.CenterVertically) {
                    MiniStar(hexColor(f.color), null, Modifier.size(52.dp))
                    Spacer(Modifier.width(12.dp))
                    Column {
                        Text(f.name, style = Reed.body)
                        Text("${store.files(f).size} files", style = Reed.small)
                    }
                }
            }
            if (files.isNotEmpty()) item { Text("Files", style = Reed.small, modifier = Modifier.padding(10.dp)) }
            items(files.take(200), key = { "p" + it.first }) { (p, where) ->
                Row(Modifier.fillMaxWidth().height(62.dp).clip(RoundedCornerShape(10.dp)).clickable { onOpen(p) }, verticalAlignment = Alignment.CenterVertically) {
                    Thumb(p, Modifier.padding(start = 10.dp).size(34.dp, 46.dp))
                    Spacer(Modifier.width(14.dp))
                    Column {
                        Text(Formats.displayName(p), style = Reed.body, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        Text(where, style = Reed.small, maxLines = 1)
                    }
                }
            }
        }
    }
}

// ====================================================================== recently opened

/** Recently opened coming and going: the panel springs in, and its files follow one after another. */
private class RecentMotion(open: Boolean) {
    val shown = Animatable(if (open) 1f else 0f)                    // (read it only while placing or drawing: the panel needn't be rebuilt per frame)
    val visible by derivedStateOf { shown.value > 0f }
    private val files = Animatable(if (open) 1f else 0f)            // the time that has passed for the files, 0..1

    suspend fun run(open: Boolean, animate: Boolean) = coroutineScope {
        val to = if (open) 1f else 0f
        when {
            !animate -> { shown.snapTo(to); files.snapTo(to) }
            open -> {
                if (shown.value == 0f) {                             // built out of sight first (~60 ms on the phone), then it moves
                    files.snapTo(0f); shown.snapTo(0.001f)
                    repeat(3) { withFrameNanos { } }
                }
                if (files.value < 1f) launch { files.animateTo(1f, tween(FILES_MS, easing = LinearEasing)) }
                shown.animateTo(1f, spring(dampingRatio = 0.72f, stiffness = 320f))
            }
            else -> shown.animateTo(0f, tween(200, easing = FastOutLinearInEasing))
        }
    }

    /** The file in place [i] flies in from [dx], [dy] away, growing and fading in (files further down than fit come with the last). */
    fun Modifier.arriving(i: Int, dx: Dp = 0.dp, dy: Dp = 0.dp): Modifier = graphicsLayer {
        val p = LinearOutSlowInEasing.transform(((files.value * FILES_MS - i.coerceAtMost(LAST) * STEP_MS) / FILE_MS).coerceIn(0f, 1f))
        alpha = p
        translationX = (1 - p) * dx.toPx(); translationY = (1 - p) * dy.toPx()
        scaleX = 0.8f + 0.2f * p; scaleY = scaleX
    }

    private companion object { const val STEP_MS = 45; const val FILE_MS = 340; const val LAST = 10; const val FILES_MS = LAST * STEP_MS + FILE_MS }
}

/** The arrow on the right edge, and Recently opened sliding in beside it (tap the arrow: it stays, remembered; tap again: it goes). */
@Composable
private fun RecentSide(lib: Lib, recents: List<String>, pinned: Boolean, panelW: androidx.compose.ui.unit.Dp,
                       maxW: androidx.compose.ui.unit.Dp, maxH: androidx.compose.ui.unit.Dp, onPin: (Boolean) -> Unit) {
    val motion = remember { RecentMotion(pinned) }
    val shown = motion.shown
    LaunchedEffect(pinned) { motion.run(pinned, lib.map.animate) }
    val edgeW = 26.dp
    if (motion.visible) {
        val tall = maxOf(150.dp, maxH - 76.dp - 14.dp)
        Box(Modifier.offset { IntOffset((maxW - edgeW - panelW * shown.value).roundToPx(), 76.dp.roundToPx()) }.width(panelW).height(tall)) {
            RecentPanel(lib, recents, motion, Modifier.fillMaxSize())
        }
    }
    Canvas(Modifier.offset(x = maxW - edgeW, y = (maxH - 96.dp) / 2).size(edgeW, 96.dp)
        .semantics { contentDescription = "Recently opened" }
        .pointerInput(pinned) { detectTapGestures { onPin(!pinned) } }) {
        val cx = size.width / 2; val cy = size.height / 2; val d = 5.dp.toPx()
        val k = (shown.value * 2 - 1).coerceIn(-1f, 1f)              // ‹ while it's away (it comes from here), › while it's in, turning as it moves
        val path = Path().apply { moveTo(cx - k * d / 2, cy - d * 1.6f); lineTo(cx + k * d / 2, cy); lineTo(cx - k * d / 2, cy + d * 1.6f) }
        drawPath(path, Color.White, style = Stroke(1.8.dp.toPx(), cap = StrokeCap.Round, join = StrokeJoin.Round))
    }
}

@Composable
private fun RecentPanel(lib: Lib, recents: List<String>, motion: RecentMotion, modifier: Modifier) {
    val data = lib.data
    val store = data.store
    val list = recents.filter { File(it).exists() }
    val where = HashMap<String, MutableList<String>>()
    for (f in store.folders) for (p in store.files(f)) where.getOrPut(p) { mutableListOf() } += f.name
    Column(modifier.clip(RoundedCornerShape(14.dp)).background(Space.night)     // solid: the boxes behind mustn't show through
        .nightBox(14.dp).padding(start = 10.dp, end = 10.dp, top = 14.dp, bottom = 10.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("Recently opened", style = Reed.heading, modifier = Modifier.weight(1f))
            if (list.isNotEmpty()) Text("Clear", style = Reed.small, modifier = Modifier.clip(RoundedCornerShape(8.dp))
                .clickable { lib.dialog(LibDialog.ClearRecents) }.padding(horizontal = 10.dp, vertical = 6.dp))
        }
        Text("Long-press a file and drag it onto a star to file it", style = Reed.small)
        Gap(8.dp)
        if (list.isEmpty()) Box(Modifier.weight(1f).fillMaxWidth(), contentAlignment = Alignment.Center) { Text("Files you open will show up here.", style = Reed.small) }
        else LazyColumn(Modifier.weight(1f)) {
            itemsIndexed(list, key = { _, p -> p }) { i, p ->
                Row(with(motion) { Modifier.arriving(i, dx = 70.dp) }.fillMaxWidth().height(60.dp).clip(RoundedCornerShape(10.dp))
                    .dragSource(lib.drag, onHold = { lib.recentMenu(p, lib.drag.pos) }) { DragItem.File(p, null, Formats.displayName(p)) }
                    .clickable { lib.open(p) }, verticalAlignment = Alignment.CenterVertically) {
                    Thumb(p, Modifier.padding(start = 6.dp).size(34.dp, 46.dp))
                    Spacer(Modifier.width(10.dp))
                    Column(Modifier.weight(1f)) {
                        Text(Formats.displayName(p), style = Reed.body, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        Text(where[p]?.joinToString(" · ") ?: "not in a folder", style = Reed.small, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    }
                    if (data.isDone(p)) CheckMark(1f, appearing = false, modifier = Modifier.size(26.dp))
                }
            }
        }
        Gap(8.dp)
        Row(Modifier.fillMaxWidth().height(44.dp).clip(RoundedCornerShape(12.dp)).background(Reed.field).clickable { lib.openFile() },
            horizontalArrangement = Arrangement.Center, verticalAlignment = Alignment.CenterVertically) {
            Icon(ReedIcons.get("file"), null, Modifier.size(18.dp), tint = Reed.text)
            Spacer(Modifier.width(8.dp)); Text("Open a file…", style = Reed.body)
        }
    }
}

/**
 * A phone: Recently opened is a short strip of covers along the bottom (swipe through them; hold one to drag it onto
 * a star), brought up and put away by the small arrow at the bottom (remembered, like the tablet's).
 */
@Composable
private fun BoxScope.RecentStrip(lib: Lib, recents: List<String>, pinned: Boolean, onPin: (Boolean) -> Unit) {
    val motion = remember { RecentMotion(pinned) }
    val shown = motion.shown
    LaunchedEffect(pinned) { motion.run(pinned, lib.map.animate) }
    val arrowH = 30.dp
    val data = lib.data
    val list = recents.filter { File(it).exists() }
    if (motion.visible) Column(Modifier.align(Alignment.BottomCenter).windowInsetsPadding(WindowInsets.safeDrawing)
        .padding(start = 10.dp, end = 10.dp, bottom = arrowH).fillMaxWidth()
        .graphicsLayer { translationY = (1 - shown.value) * (size.height + arrowH.toPx() * 3) }
        .clip(RoundedCornerShape(14.dp)).background(Space.night)              // solid: the boxes behind mustn't show through
        .nightBox(14.dp).padding(start = 12.dp, end = 4.dp, top = 4.dp, bottom = 10.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("Recently opened", style = Reed.heading, modifier = Modifier.weight(1f))
            if (list.isNotEmpty()) Text("Clear", style = Reed.small, modifier = Modifier.clip(RoundedCornerShape(8.dp))
                .clickable { lib.dialog(LibDialog.ClearRecents) }.padding(horizontal = 10.dp, vertical = 10.dp))
            Box(Modifier.size(40.dp).clip(RoundedCornerShape(10.dp)).clickable { lib.openFile() }.semantics { contentDescription = "Open a file" },
                contentAlignment = Alignment.Center) { Icon(ReedIcons.get("file"), null, Modifier.size(20.dp), tint = Reed.text) }
        }
        if (list.isEmpty()) Text("Files you open will show up here.", style = Reed.small, modifier = Modifier.padding(vertical = 16.dp))
        else LazyRow(contentPadding = PaddingValues(end = 8.dp)) {
            itemsIndexed(list, key = { _, p -> p }) { i, p ->
                Column(with(motion) { Modifier.arriving(i, dy = 50.dp) }.width(76.dp).clip(RoundedCornerShape(10.dp))
                    .dragSource(lib.drag, onHold = { lib.recentMenu(p, lib.drag.pos) }) { DragItem.File(p, null, Formats.displayName(p)) }
                    .clickable { lib.open(p) }.padding(4.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                    Box {
                        Thumb(p, Modifier.size(56.dp, 76.dp))
                        if (data.isDone(p)) CheckMark(1f, appearing = false, modifier = Modifier.align(Alignment.BottomEnd).size(24.dp))
                    }
                    Spacer(Modifier.height(4.dp))
                    Text(Formats.displayName(p), style = Reed.small.copy(color = Reed.text, fontSize = 12.sp, lineHeight = 15.sp),
                        maxLines = 2, overflow = TextOverflow.Ellipsis, textAlign = TextAlign.Center, modifier = Modifier.height(30.dp))
                }
            }
        }
    }
    Canvas(Modifier.align(Alignment.BottomCenter).windowInsetsPadding(WindowInsets.safeDrawing).size(96.dp, arrowH)
        .semantics { contentDescription = "Recently opened" }
        .pointerInput(pinned) { detectTapGestures { onPin(!pinned) } }) {
        val cx = size.width / 2; val cy = size.height / 2; val d = 5.dp.toPx()
        val k = (1 - shown.value * 2).coerceIn(-1f, 1f)              // ˄ while it's away (it comes up from here), ˅ while it's up, turning as it moves
        val path = Path().apply { moveTo(cx - d * 1.6f, cy + k * d / 2); lineTo(cx, cy - k * d / 2); lineTo(cx + d * 1.6f, cy + k * d / 2) }
        drawPath(path, Color.White, style = Stroke(1.8.dp.toPx(), cap = StrokeCap.Round, join = StrokeJoin.Round))
    }
}

// ====================================================================== help

@Composable
private fun HelpDialog(onClose: () -> Unit) {
    val rows = listOf(
        "Library: tap a star" to "Show or hide its columns, as boxes around it",
        "Drag a star or the sky" to "Move the star (its boxes come along) or the whole map · pinch to zoom",
        "Hold a star" to "Drag it to move it · let go without moving for its menu: add a column, rename, icon, colour, add files, delete",
        "Hold the sky" to "Its menu: add a star, import, search, settings",
        "A box's name" to "Drag (or hold and drag) to move the box · double-tap to rename · ⋮ for its menu",
        "Long-press & drag" to "Move files and groups, into another box or onto a star · a file can also be dropped into another app (split screen or floating window)",
        "Long-press & let go" to "The file's or group's menu",
        "Tap a file's right end" to "Mark it as done (tap again to remove the check mark)",
        "Sync star (top right)" to "Tap to sync now · hold it for the sync settings",
        "Arrow on the right edge" to "Recently opened (tap again to hide it)",
        "Pen" to "Draws, highlights or erases (pick the tool from the reader's controls)",
        "Pen eraser end / side button" to "Erases, whatever tool is picked",
        "Hand tool" to "The pen scrolls and selects like a finger",
        "Tap the page" to "Show or hide the reader's controls",
        "Finger" to "Scroll · pinch to zoom · double-tap to zoom",
        "Long-press text" to "Select it, then copy or highlight",
        "Long-press elsewhere" to "Draw a loop touching pen ink to pick it up (or long-press right on it): drag it, pinch and twist it with two fingers, or delete it",
        "Two-finger tap" to "Undo the last ink",
        "Back" to "Close a panel → hide controls → back to the library",
    )
    val narrow = narrowScreen()     // a phone: each gesture above what it does
    ReedAlert(
        onDismissRequest = onClose,
        title = { Text("Gestures & pen", style = Reed.heading) },
        text = {
            LazyColumn(Modifier.heightIn(max = 520.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                items(rows) { (a, b) ->
                    if (narrow) Column { Text(a, style = Reed.body.copy(fontWeight = FontWeight.SemiBold)); Text(b, style = Reed.small) }
                    else Row { Text(a, style = Reed.body.copy(fontWeight = FontWeight.SemiBold), modifier = Modifier.width(210.dp)); Text(b, style = Reed.small) }
                }
            }
        },
        confirmButton = { TextButton(onClose) { Text("Got it") } },
    )
}
