package app.reed.ui

import android.net.Uri
import android.widget.Toast
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.scrollBy
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.runtime.key
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.foundation.LocalIndication
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.tween
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.animateFloat
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.foundation.layout.widthIn
import androidx.compose.ui.graphics.graphicsLayer
import android.content.Intent
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.layout.boundsInRoot
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import app.reed.data.AppData
import app.reed.data.Formats
import app.reed.data.LibraryStore
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import java.io.File

private const val EDGE_DP = 36f           // dragging this close to an edge of the board (or a column) scrolls it…
private const val EDGE_SPEED_DP = 9f      // …this many dp per frame right at the edge (much less further in)

private sealed class LibDialog {
    object NewFolder : LibDialog()
    class Customize(val id: String) : LibDialog()
    class DeleteFolder(val id: String) : LibDialog()
    class Rename(val path: String) : LibDialog()
    class DeleteFile(val folder: String, val path: String) : LibDialog()
    class Missing(val folder: String, val path: String) : LibDialog()
    class NewGroup(val column: Int) : LibDialog()
    class RenameGroup(val column: Int, val group: Int, val title: String) : LibDialog()
    class DeleteGroup(val column: Int, val group: Int) : LibDialog()
    class RenameColumn(val column: Int, val title: String) : LibDialog()
    class DeleteColumn(val column: Int) : LibDialog()
    object Help : LibDialog()
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun LibraryScreen(data: AppData, drag: DragController, onOpen: (String) -> Unit) {
    val store = data.store
    val rev by store.revision.collectAsState()
    val recents by data.recents.collectAsState()
    val progressRev by data.progressRevision.collectAsState()
    var folderId by rememberSaveable { mutableStateOf(data.prefs.getString("open_folder", null)?.takeIf { store.folder(it) != null }) }
    var search by rememberSaveable { mutableStateOf("") }
    var dialog by remember { mutableStateOf<LibDialog?>(null) }
    var showRecents by remember { mutableStateOf(false) }
    var showPlanner by remember { mutableStateOf(false) }
    val context = LocalContext.current
    val scope = rememberCoroutineScope()

    fun toast(msg: String) = Toast.makeText(context, msg, Toast.LENGTH_SHORT).show()
    fun openFolder(id: String?) { folderId = id; search = ""; data.prefs.edit().putString("open_folder", id).apply() }

    val pickFiles = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris: List<Uri> ->
        val id = folderId ?: return@rememberLauncherForActivityResult
        if (uris.isNotEmpty()) scope.launch {
            val n = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { data.importInto(id, uris) }
            if (n < uris.size) toast("${uris.size - n} file(s) skipped — not a supported type")
        }
    }
    val pickTree = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { uri: Uri? ->
        if (uri != null) scope.launch {
            val id = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { data.importTree(uri) }
            if (id != null) openFolder(id)
        }
    }
    val pickOne = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri: Uri? ->
        if (uri != null) scope.launch {
            val path = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { data.openFromOtherApp(uri) }
            if (path != null) onOpen(path) else toast("That file type isn't supported")
        }
    }

    BackHandler(enabled = folderId != null || search.isNotEmpty()) { if (search.isNotEmpty()) search = "" else openFolder(null) }
    LaunchedEffect(Unit) { store.sync() }

    val folder = store.folder(folderId).also { rev.hashCode(); progressRev.hashCode() }
    if (folderId != null && folder == null) folderId = null

    BoxWithConstraints(Modifier.fillMaxSize()) {
        val wide = maxWidth >= 760.dp
        Row(Modifier.fillMaxSize().windowInsetsPadding(WindowInsets.safeDrawing).padding(start = 8.dp, end = 12.dp, top = 12.dp, bottom = 8.dp)) {
            Column(Modifier.weight(1f).fillMaxHeight()) {
                Header(folder, search, { search = it }, wide,
                    onBack = { openFolder(null) },
                    onNewFolder = { dialog = LibDialog.NewFolder },
                    onImportFolder = { pickTree.launch(null) },
                    onAddFiles = { pickFiles.launch(Formats.MIME_TYPES) },
                    onNewGroup = { dialog = LibDialog.NewGroup(0) },
                    onNewColumn = { folder?.let { store.addColumn(it.id) } },
                    onCustomize = { folder?.let { dialog = LibDialog.Customize(it.id) } },
                    onHelp = { dialog = LibDialog.Help },
                    onRecents = { showRecents = true }, onPlanner = { showPlanner = true }, data = data)
                Gap(10.dp)
                if (folder == null && search.isBlank()) SafeHomeCard(data)
                when {
                    folder != null -> Board(data, folder, drag, onOpen, { dialog = it })
                    search.isNotBlank() -> SearchResults(data, search, onOpen, { openFolder(it) })
                    else -> Home(data, drag, onOpenFolder = { openFolder(it) }, onDialog = { dialog = it })
                }
            }
            if (wide) {
                Spacer(Modifier.width(12.dp))
                // the right side: deadlines / this folder's to-dos above, recently opened below
                Column(Modifier.width(310.dp).fillMaxHeight()) {
                    PlannerPanel(data, folder?.id, Modifier.weight(1f).fillMaxWidth())
                    Spacer(Modifier.height(12.dp))
                    RecentPanel(data, recents, drag, onOpen, { pickOne.launch(Formats.MIME_TYPES) }, Modifier.weight(1f).fillMaxWidth())
                }
            }
        }
        if (!wide && showPlanner) {
            ModalBottomSheet(onDismissRequest = { showPlanner = false }, containerColor = Reed.menu) {
                PlannerPanel(data, folder?.id, Modifier.fillMaxWidth().height(560.dp).padding(horizontal = 12.dp))
            }
        }
        if (!wide && showRecents) {
            ModalBottomSheet(onDismissRequest = { showRecents = false }, containerColor = Reed.menu) {
                RecentPanel(data, recents, drag, { showRecents = false; onOpen(it) }, { pickOne.launch(Formats.MIME_TYPES) },
                    Modifier.fillMaxWidth().height(520.dp).padding(horizontal = 12.dp))
            }
        }
    }

    // changes made here go to the computer a few seconds later
    val firstRev = remember { rev }
    val firstProgress = remember { progressRev }
    val planRev = data.planner.revision
    val firstPlan = remember { planRev }
    LaunchedEffect(rev, progressRev, planRev) {
        if (rev != firstRev || progressRev != firstProgress || planRev != firstPlan) data.sync.libraryChanged()   // (deadlines and to-dos too)
    }
    data.sync.question?.let { SyncQuestion(it) }

    // moving the library to Documents/reed
    data.moving?.let { (done, all) ->
        ReedAlert(onDismissRequest = {}, confirmButton = {}, title = { Text("Keeping your library safe", style = Reed.heading) }, text = {
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text("Moving your files, notes and reading positions to Documents/reed… $done of $all", style = Reed.body)
                androidx.compose.material3.LinearProgressIndicator({ if (all == 0) 1f else done / all.toFloat() }, Modifier.fillMaxWidth(),
                    color = Reed.secondary, trackColor = Reed.secondary(0.2f))
            }
        })
    }
    data.moveError?.let { msg -> Confirm("Library not moved", msg, "OK", danger = false) { data.moveError = null } }

    // home: drops go into folder cards or reorder folders; inside a folder the Board installs its own handler
    if (folder == null) HomeDropHandling(data, drag)

    when (val d = dialog) {
        null -> {}
        LibDialog.NewFolder -> FolderDialog("New folder", "", Reed.folderColors[store.folders.size % Reed.folderColors.size], "") { r ->
            dialog = null; r?.let { store.addFolder(it.first, it.second, it.third) }
        }
        is LibDialog.Customize -> store.folder(d.id)?.let { f ->
            FolderDialog("Customize folder", f.name, f.color, f.emoji) { r -> dialog = null; r?.let { store.updateFolder(f.id, it.first, it.second, it.third) } }
        }
        is LibDialog.DeleteFolder -> store.folder(d.id)?.let { f ->
            val n = store.files(f).size
            Confirm("Delete folder", "Delete “${f.name}”" + (if (n > 0) " and its $n file${if (n == 1) "" else "s"}?" else "?") +
                "\n\nThis can't be undone.", "Delete") { ok -> dialog = null; if (ok) { store.deleteFolder(f.id); data.planner.forgetFolder(f.id); if (folderId == f.id) openFolder(null) } }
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
        is LibDialog.NewGroup -> TextPrompt("New group", "", "Create") { t -> dialog = null; if (t != null && folder != null) store.addGroup(folder.id, d.column, t) }
        is LibDialog.RenameGroup -> TextPrompt("Rename group", d.title, "Rename") { t -> dialog = null; if (t != null && folder != null) store.renameGroup(folder.id, d.column, d.group, t) }
        is LibDialog.DeleteGroup -> folder?.columns?.getOrNull(d.column)?.groups?.getOrNull(d.group)?.let { g ->
            Confirm("Delete group", "Delete the group “${g.title}”" + (if (g.items.isNotEmpty()) " and its ${g.items.size} file${if (g.items.size == 1) "" else "s"}?" else "?"), "Delete") { ok ->
                dialog = null; if (ok) store.deleteGroup(folder.id, d.column, d.group)
            }
        }
        is LibDialog.RenameColumn -> TextPrompt("Rename column", d.title, "Rename") { t -> dialog = null; if (t != null && folder != null) store.renameColumn(folder.id, d.column, t) }
        is LibDialog.DeleteColumn -> folder?.columns?.getOrNull(d.column)?.let { c ->
            val n = c.groups.sumOf { it.items.size }
            Confirm("Delete column", "Delete “${c.title.ifEmpty { "Column ${d.column + 1}" }}”" + (if (n > 0) " and its $n file${if (n == 1) "" else "s"}?" else "?"), "Delete") { ok ->
                dialog = null; if (ok) store.deleteColumn(folder.id, d.column)
            }
        }
        LibDialog.Help -> HelpDialog { dialog = null }
    }
}

// ====================================================================== header

@Composable
private fun Header(
    folder: LibraryStore.Folder?, search: String, onSearch: (String) -> Unit, wide: Boolean,
    onBack: () -> Unit, onNewFolder: () -> Unit, onImportFolder: () -> Unit, onAddFiles: () -> Unit,
    onNewGroup: () -> Unit, onNewColumn: () -> Unit, onCustomize: () -> Unit, onHelp: () -> Unit, onRecents: () -> Unit, onPlanner: () -> Unit,
    data: AppData,
) {
    var settings by remember { mutableStateOf(false) }
    var customColour by remember { mutableStateOf(false) }
    if (customColour) CustomColourDialog(data) { customColour = false }
    var syncDialog by remember { mutableStateOf(false) }
    if (syncDialog) SyncDialog(data) { syncDialog = false }
    Row(Modifier.fillMaxWidth().height(56.dp), verticalAlignment = Alignment.CenterVertically) {
        if (folder != null) {
            IconBtn("back", "All folders", onBack)
            if (folder.emoji.isNotEmpty()) Text(folder.emoji, fontSize = 26.sp, modifier = Modifier.padding(start = 4.dp, end = 6.dp))
            Text(folder.name, style = Reed.title, maxLines = 1, overflow = TextOverflow.Ellipsis,
                modifier = Modifier.weight(1f, fill = false).clickable(onClick = onCustomize).padding(start = if (folder.emoji.isEmpty()) 6.dp else 0.dp))
            Spacer(Modifier.weight(1f))
            if (wide) {
                IconBtn("file", "Add files", onAddFiles)
                IconBtn("group-plus", "New group", onNewGroup)
                IconBtn("columns", "New column", onNewColumn)
                IconBtn("edit", "Customize folder", onCustomize)
            } else {
                // phones: keep the folder name readable, folder actions go in one menu
                var more by remember { mutableStateOf(false) }
                Box {
                    IconBtn("more", "Folder actions", { more = true })
                    ReedMenu(more, { more = false }) {
                        DropdownMenuItem({ Text("Add files…", color = Reed.text) }, { more = false; onAddFiles() })
                        DropdownMenuItem({ Text("New group…", color = Reed.text) }, { more = false; onNewGroup() })
                        DropdownMenuItem({ Text("New column", color = Reed.text) }, { more = false; onNewColumn() })
                        DropdownMenuItem({ Text("Customize folder…", color = Reed.text) }, { more = false; onCustomize() })
                    }
                }
            }
        } else {
            Text("Library", style = Reed.title, modifier = Modifier.padding(start = 16.dp))
            Spacer(Modifier.weight(1f))
            SearchField(search, onSearch, Modifier.width(if (wide) 280.dp else 180.dp))
            Spacer(Modifier.width(6.dp))
            IconBtn("folder-plus", "New folder", onNewFolder)
            IconBtn("import", "Import a folder", onImportFolder)
        }
        if (data.sync.paired) SyncButton(data) { syncDialog = true }      // tap: sync now · hold: the sync window
        if (!wide) IconBtn("checklist", if (folder == null) "Deadlines" else "To-do", onPlanner)
        if (!wide) IconBtn("clock", "Recently opened", onRecents)
        Box {
            IconBtn("sliders", "Settings", { settings = true })
            ReedMenu(settings, { settings = false }) {
                SettingSwitch("Transparent background", data, "transparent", true)
                SettingSwitch("Animate opening files", data, "animations", true)
                HorizontalDivider(color = Reed.secondary(0.45f))
                Text("Frame colour", style = Reed.small, modifier = Modifier.padding(start = 16.dp, top = 10.dp, bottom = 6.dp))
                FrameColourPicker(data, onCustom = { settings = false; customColour = true })
                HorizontalDivider(color = Reed.secondary(0.45f), modifier = Modifier.padding(top = 8.dp))
                DropdownMenuItem({ Text("Sync with computer…", color = Reed.text) }, { settings = false; syncDialog = true })
                DropdownMenuItem({ Text("Gestures & pen", color = Reed.text) }, { settings = false; onHelp() })
            }
        }
    }
}

// ====================================================================== syncing with the computer

/** In the header once paired: shows the sync state and turns while syncing; a tap syncs now (saying how it went), holding it opens the sync window. */
@Composable
private fun SyncButton(data: AppData, onLongClick: () -> Unit) {
    val s = data.sync
    val context = LocalContext.current
    var tapped by remember { mutableStateOf(false) }
    LaunchedEffect(s.state) {
        if (!tapped || s.state == app.reed.sync.SyncManager.State.SYNCING) return@LaunchedEffect
        tapped = false
        val ok = s.state == app.reed.sync.SyncManager.State.OK
        Toast.makeText(context, if (ok) "Synced" else s.message.ifEmpty { "Couldn't sync" }, if (ok) Toast.LENGTH_SHORT else Toast.LENGTH_LONG).show()
    }
    val spin by androidx.compose.animation.core.rememberInfiniteTransition(label = "sync").animateFloat(0f, 360f,
        androidx.compose.animation.core.infiniteRepeatable(androidx.compose.animation.core.tween(1100, easing = androidx.compose.animation.core.LinearEasing)), label = "spin")
    val tint = when (s.state) {
        app.reed.sync.SyncManager.State.SYNCING -> Reed.secondary
        app.reed.sync.SyncManager.State.ERROR -> Reed.danger
        else -> Reed.dim
    }
    IconBtn("sync", s.message.ifEmpty { "Sync" }, {
        if (s.state != app.reed.sync.SyncManager.State.SYNCING) { tapped = true; s.syncNow() }
    }, tint = tint, onLongClick = onLongClick,
        modifier = Modifier.graphicsLayer { rotationZ = if (s.state == app.reed.sync.SyncManager.State.SYNCING) spin else 0f })
}

private fun ago(t: Long): String {
    if (t == 0L) return "not yet"
    val m = (System.currentTimeMillis() - t) / 60000
    return when { m < 1 -> "just now"; m < 60 -> "$m min ago"; m < 48 * 60 -> "${m / 60} h ago"; else -> "${m / 1440} days ago" }
}

/** Pair with reed on the computer (it shows a code), or see how syncing is going. */
@Composable
private fun SyncDialog(data: AppData, onClose: () -> Unit) {
    val s = data.sync
    var found by remember { mutableStateOf<List<app.reed.sync.SyncManager.Found>?>(null) }
    var pick by remember { mutableStateOf<app.reed.sync.SyncManager.Found?>(null) }
    var manual by remember { mutableStateOf(false) }
    var address by remember { mutableStateOf("") }
    var code by remember { mutableStateOf("") }
    var error by remember { mutableStateOf<String?>(null) }
    var pairing by remember { mutableStateOf(false) }
    var askUnpair by remember { mutableStateOf(false) }
    LaunchedEffect(s.paired) { if (!s.paired) s.discover { found = it } }
    ReedAlert(onDismissRequest = onClose,
        confirmButton = {
            if (s.paired) androidx.compose.material3.TextButton({ s.syncNow() }, enabled = s.state != app.reed.sync.SyncManager.State.SYNCING) {
                Text("Sync now", color = Reed.text) }
            else if (pick != null || manual) androidx.compose.material3.TextButton({
                val target = pick ?: app.reed.sync.SyncManager.Found(address.trim(), address.trim(), app.reed.sync.SYNC_PORT)
                pairing = true; error = null
                s.pair(target.host, target.port, code) { e -> pairing = false; error = e }
            }, enabled = code.count(Char::isDigit) == 6 && !pairing && (pick != null || address.isNotBlank())) {
                Text(if (pairing) "Pairing…" else "Pair", color = if (code.count(Char::isDigit) == 6 && !pairing) Reed.text else Reed.dim) }
        },
        dismissButton = {
            Row {
                if (s.paired) androidx.compose.material3.TextButton({ askUnpair = true }) { Text("Unpair", color = Reed.dim) }
                androidx.compose.material3.TextButton(onClose) { Text("Close", color = Reed.dim) }
            }
        },
        title = { Text("Sync with computer", style = Reed.heading) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp), modifier = Modifier.widthIn(max = 460.dp)) {
                if (s.paired) {
                    Text("Paired with ${s.computerName ?: "your computer"}. Books, folders and groups, reading positions and check marks " +
                         "sync by themselves whenever both are on the same Wi-Fi. Pen notes and highlights stay on this tablet.", style = Reed.body)
                    Text(when (s.state) {
                        app.reed.sync.SyncManager.State.SYNCING -> "Syncing…"
                        else -> (s.message.ifEmpty { "Waiting for the next sync" }) + " · last synced ${ago(s.lastSync)}"
                    }, style = Reed.small.copy(color = if (s.state == app.reed.sync.SyncManager.State.ERROR) Reed.danger else Reed.dim))
                } else {
                    Text("On the computer, open reed → Settings → Sync with a tablet. It shows a code; pick the computer here and type it.", style = Reed.body)
                    val list = found
                    when {
                        list == null -> Text("Looking for computers on your Wi-Fi…", style = Reed.small)
                        list.isEmpty() && !manual -> Text("No computer found. Is it on, on the same Wi-Fi, with reed's sync helper installed?", style = Reed.small)
                    }
                    list.orEmpty().forEach { f ->
                        Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp))
                            .background(if (pick == f) Reed.secondary(0.3f) else Reed.secondary(0.08f))
                            .clickable { pick = f; manual = false }.padding(horizontal = 14.dp, vertical = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                            Icon(ReedIcons.get("sync"), null, Modifier.size(18.dp), tint = Reed.secondary)
                            Spacer(Modifier.width(10.dp))
                            Text(f.name, style = Reed.body, modifier = Modifier.weight(1f))
                            Text(f.host, style = Reed.small)
                        }
                    }
                    if (!manual) Text("Type its address instead", style = Reed.small.copy(color = Reed.secondary),
                        modifier = Modifier.clip(RoundedCornerShape(6.dp)).clickable { manual = true; pick = null }.padding(4.dp))
                    else LabeledField("Computer's address (e.g. 192.168.10.115)", address, { address = it }, KeyboardType.Uri)
                    if (pick != null || manual) LabeledField("Code shown on the computer", code, { code = it.filter(Char::isDigit).take(6) }, KeyboardType.Number)
                    error?.let { Text(it, style = Reed.small.copy(color = Reed.danger)) }
                }
            }
        })
    if (askUnpair) Confirm("Unpair", "Stop syncing with ${s.computerName ?: "the computer"}? Nothing is deleted on either side.", "Unpair", danger = false) { ok ->
        askUnpair = false; if (ok) s.unpair()
    }
}

@Composable
private fun LabeledField(label: String, value: String, onChange: (String) -> Unit, type: KeyboardType) {
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Text(label, style = Reed.small)
        BasicTextField(value, onChange, singleLine = true, textStyle = Reed.heading, cursorBrush = SolidColor(Reed.secondary),
            keyboardOptions = KeyboardOptions(keyboardType = type),
            modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp)).background(Color(0x14FFFFFF))
                .border(1.dp, Reed.secondary(0.5f), RoundedCornerShape(10.dp)).padding(horizontal = 12.dp, vertical = 10.dp))
    }
}

/** The computer would delete a lot at once (maybe a library failed to load): ask before anything goes. */
@Composable
private fun SyncQuestion(q: app.reed.sync.SyncManager.Question) {
    val lines = buildList {
        if (q.deleteComputer.isNotEmpty()) add("On the computer: " + q.deleteComputer.take(8).joinToString(", ") + if (q.deleteComputer.size > 8) " … (${q.deleteComputer.size} in all)" else "")
        if (q.deleteTablet.isNotEmpty()) add("On this tablet: " + q.deleteTablet.take(8).joinToString(", ") + if (q.deleteTablet.size > 8) " … (${q.deleteTablet.size} in all)" else "")
    }
    ReedAlert(onDismissRequest = {},
        confirmButton = { androidx.compose.material3.TextButton({ q.answer(false) }) { Text("Keep them all", color = Reed.text) } },
        dismissButton = { androidx.compose.material3.TextButton({ q.answer(true) }) { Text("Delete them", color = Reed.danger) } },
        title = { Text("Delete these books?", style = Reed.heading) },
        text = { Text("This sync would delete a lot of books at once:\n\n" + lines.joinToString("\n\n") +
            "\n\nIf you didn't delete them on purpose, keep them all — they'll be on both again.", style = Reed.body) })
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
    Row(Modifier.fillMaxWidth().padding(horizontal = 8.dp).padding(bottom = 10.dp).panel(RoundedCornerShape(14.dp))
        .padding(start = 16.dp, end = 6.dp, top = 10.dp, bottom = 10.dp), verticalAlignment = Alignment.CenterVertically) {
        Icon(ReedIcons.get("shield"), null, Modifier.size(24.dp), tint = Reed.secondary)
        Spacer(Modifier.width(14.dp))
        Column(Modifier.weight(1f)) {
            Text(if (locked) "reed can't reach your library" else "Keep your library safe", style = Reed.body.copy(fontWeight = FontWeight.SemiBold))
            Text(if (locked) "It's in Documents/reed. Allow “All files access” for reed to open it again."
                 else "It lives inside reed's app storage, so uninstalling reed would delete it — with your pen notes and reading positions. " +
                      "Move it to Documents/reed (reed needs “All files access” for that).", style = Reed.small)
        }
        Spacer(Modifier.width(10.dp))
        Box(Modifier.clip(RoundedCornerShape(10.dp)).background(Reed.secondary(0.35f)).clickable {
            if (locked) allowAccess()
            else { data.askedForSafeHome(); if (data.canUseSafeHome()) data.moveToSafeHome() else allowAccess() }
        }.padding(horizontal = 14.dp, vertical = 9.dp)) {
            Text(if (locked) "Allow access" else "Keep it safe", style = Reed.body)
        }
        if (!locked) IconBtn("close", "Not now", { hidden = true }, size = 36.dp, tint = Reed.dim)
    }
}

/** Round swatches for the frame colour; the last one (a little colour wheel) opens a chooser for any colour. */
@Composable
private fun FrameColourPicker(data: AppData, onCustom: () -> Unit) {
    val presets = Reed.frameColors.map { Color(it.second) }
    val custom = Reed.secondary !in presets
    Row(Modifier.padding(horizontal = 12.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        presets.forEachIndexed { i, c ->
            Swatch(SolidColor(c), chosen = c == Reed.secondary, label = Reed.frameColors[i].first) { setFrameColour(data, c) }
        }
        Swatch(if (custom) SolidColor(Reed.secondary) else Brush.sweepGradient(presets + presets.first()), chosen = custom,
            label = "Choose any colour", plus = !custom, onClick = onCustom)
    }
}

@Composable
private fun Swatch(fill: Brush, chosen: Boolean, label: String, plus: Boolean = false, onClick: () -> Unit) {
    Box(Modifier.size(34.dp).clip(CircleShape).clickable(onClickLabel = label, onClick = onClick)
        .then(if (chosen) Modifier.border(2.dp, Reed.text, CircleShape).padding(5.dp) else Modifier.padding(2.dp))
        .clip(CircleShape).background(fill), contentAlignment = Alignment.Center) {
        if (plus) Text("+", style = Reed.heading.copy(color = Color(0xD9281E18)))
    }
}

fun setFrameColour(data: AppData, c: Color) {
    Reed.secondary = c
    data.prefs.edit().putInt("secondary", c.toArgb()).apply()
}

/** Pick any colour: a hue strip and a lightness strip, with a live preview. */
@Composable
private fun CustomColourDialog(data: AppData, onClose: () -> Unit) {
    val start = remember { Reed.secondary }
    val hsl = remember { FloatArray(3).also { androidx.core.graphics.ColorUtils.colorToHSL(start.toArgb(), it) } }
    var hue by remember { mutableFloatStateOf(hsl[0]) }
    var light by remember { mutableFloatStateOf(hsl[2].coerceIn(0.35f, 0.85f)) }
    val pick = Color.hsl(hue, 0.75f, light)
    ReedAlert(onDismissRequest = onClose,
        confirmButton = { androidx.compose.material3.TextButton({ setFrameColour(data, pick); onClose() }) { Text("Use this colour", color = Reed.text) } },
        dismissButton = { androidx.compose.material3.TextButton(onClose) { Text("Cancel", color = Reed.dim) } },
        title = { Text("Frame colour", style = Reed.heading) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
                Box(Modifier.fillMaxWidth().height(44.dp).clip(RoundedCornerShape(12.dp)).background(pick.copy(alpha = 0.18f))
                    .border(2.dp, pick, RoundedCornerShape(12.dp)))
                ColourStrip(Brush.horizontalGradient((0..6).map { Color.hsl(it * 60f % 360f, 0.75f, 0.62f) }), hue / 360f) { hue = it * 359.9f }
                ColourStrip(Brush.horizontalGradient(listOf(Color.hsl(hue, 0.75f, 0.35f), Color.hsl(hue, 0.75f, 0.85f))),
                    (light - 0.35f) / 0.5f) { light = 0.35f + it * 0.5f }
            }
        })
}

/** A colour strip you tap or drag along; value is 0..1. */
@Composable
private fun ColourStrip(fill: Brush, value: Float, onValue: (Float) -> Unit) {
    BoxWithConstraints(Modifier.fillMaxWidth().height(30.dp).clip(RoundedCornerShape(15.dp)).background(fill)
        .pointerInput(Unit) {
            detectTapGestures { onValue((it.x / size.width).coerceIn(0f, 1f)) }
        }
        .pointerInput(Unit) {
            detectHorizontalDragGestures { change, _ -> onValue((change.position.x / size.width).coerceIn(0f, 1f)) }
        }) {
        val x = (maxWidth - 26.dp) * value.coerceIn(0f, 1f)
        Box(Modifier.padding(start = x, top = 2.dp).size(26.dp).border(3.dp, Color.White, CircleShape))
    }
}

@Composable
private fun SettingSwitch(label: String, data: AppData, key: String, def: Boolean) {
    var on by remember { mutableStateOf(data.bool(key, def)) }
    DropdownMenuItem(
        { Row(verticalAlignment = Alignment.CenterVertically) {
            Text(label, color = Reed.text, modifier = Modifier.width(210.dp))
            Switch(on, null, colors = SwitchDefaults.colors(checkedTrackColor = Reed.accent))
        } },
        { on = !on; data.setBool(key, on) },
    )
}

@Composable
fun SearchField(value: String, onChange: (String) -> Unit, modifier: Modifier = Modifier, placeholder: String = "Search your library…") {
    Row(modifier.height(42.dp).clip(RoundedCornerShape(12.dp)).background(Color(0x10FFFFFF)).border(1.dp, Reed.border, RoundedCornerShape(12.dp))
        .padding(horizontal = 10.dp), verticalAlignment = Alignment.CenterVertically) {
        Icon(ReedIcons.get("search"), null, Modifier.size(18.dp), tint = Reed.dim)
        Spacer(Modifier.width(8.dp))
        Box(Modifier.weight(1f)) {
            if (value.isEmpty()) Text(placeholder, style = Reed.body.copy(color = Reed.dim), maxLines = 1)
            BasicTextField(value, onChange, singleLine = true, textStyle = Reed.body, cursorBrush = SolidColor(Reed.accent), modifier = Modifier.fillMaxWidth())
        }
        if (value.isNotEmpty()) IconBtn("close", "Clear", { onChange("") }, size = 30.dp, tint = Reed.dim)
    }
}

// ====================================================================== home: folder cards

@Composable
private fun Home(data: AppData, drag: DragController, onOpenFolder: (String) -> Unit, onDialog: (LibDialog) -> Unit) {
    val store = data.store
    val cardRects = remember { mutableStateMapOf<String, Rect>() }
    HomeCardRects.rects = cardRects
    if (store.folders.isEmpty()) {
        Column(Modifier.fillMaxWidth().padding(top = 80.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            FolderArt(Reed.accent, "📚", Modifier.size(150.dp, 120.dp))
            Gap(14.dp)
            Text("No folders yet", style = Reed.heading)
            Text("Create one, import a folder of PDFs or e-books, or open a file from the panel.", style = Reed.small)
            Gap(16.dp)
            Box(Modifier.clip(RoundedCornerShape(12.dp)).background(Reed.accent.copy(alpha = 0.25f)).clickable { onDialog(LibDialog.NewFolder) }
                .padding(horizontal = 18.dp, vertical = 10.dp)) { Text("New folder", style = Reed.body) }
        }
        return
    }
    // while something is dragged, a second finger scrolls the folders
    val grid = androidx.compose.foundation.lazy.grid.rememberLazyGridState()
    val scope = rememberCoroutineScope()
    val fling = androidx.compose.foundation.gestures.ScrollableDefaults.flingBehavior()
    var gliding by remember { mutableStateOf<kotlinx.coroutines.Job?>(null) }
    DisposableEffect(Unit) {
        drag.onScroll = { _, d -> gliding?.cancel(); grid.dispatchRawDelta(-d.y) }
        drag.onFling = { _, v -> if (v.y != 0f) gliding = scope.launch { grid.scroll { with(fling) { performFling(-v.y) } } } }
        onDispose { drag.onScroll = null; drag.onFling = null }
    }
    LazyVerticalGrid(GridCells.Adaptive(176.dp), Modifier.fillMaxSize(), state = grid, contentPadding = androidx.compose.foundation.layout.PaddingValues(8.dp),
        horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        items(store.folders, key = { it.id }) { f ->
            val target = drag.highlight == f.id
            var menu by remember { mutableStateOf(false) }
            val press = remember { MutableInteractionSource() }
            val pressed by press.collectIsPressedAsState()
            // the folder opens while you press it (a sheet pops up with a little bounce)
            val open by animateFloatAsState(if (pressed || target) 1f else 0f,
                spring(dampingRatio = 0.42f, stiffness = 380f), label = "open")
            Box(Modifier.height(206.dp).clip(RoundedCornerShape(18.dp))
                .background(if (target) Reed.accent.copy(alpha = 0.3f) else Color.Transparent)
                .trackBounds(cardRects, f.id)
                .dragSource(drag) { DragItem.Folder(f.id, f.name) }
                .clickable(press, LocalIndication.current) { onOpenFolder(f.id) }) {
                Column(Modifier.fillMaxSize().padding(10.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                    FolderArt(hexColor(f.color), f.emoji, Modifier.fillMaxWidth().height(130.dp), open = open)
                    Gap(8.dp)
                    Text(f.name, style = Reed.body, maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.padding(horizontal = 26.dp))
                    val n = store.files(f).size
                    Text(if (target) "Drop to add" else "$n file${if (n == 1) "" else "s"}", style = Reed.small)
                }
                // options sit beside the name, not floating over the folder art
                Box(Modifier.align(Alignment.BottomEnd).padding(bottom = 18.dp)) {
                    IconBtn("more", "Folder options", { menu = true }, size = 36.dp, tint = Reed.dim)
                    ReedMenu(menu, { menu = false }) {
                        DropdownMenuItem({ Text("Open", color = Reed.text) }, { menu = false; onOpenFolder(f.id) })
                        DropdownMenuItem({ Text("Customize…", color = Reed.text) }, { menu = false; onDialog(LibDialog.Customize(f.id)) })
                        DropdownMenuItem({ Text("Delete folder…", color = Reed.danger) }, { menu = false; onDialog(LibDialog.DeleteFolder(f.id)) })
                    }
                }
            }
        }
        item {
            Box(Modifier.height(206.dp).clip(RoundedCornerShape(18.dp)).clickable { onDialog(LibDialog.NewFolder) }, contentAlignment = Alignment.Center) {
                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    Box(Modifier.size(120.dp, 110.dp).border(1.5.dp, Color(0x40FFFFFF), RoundedCornerShape(16.dp)), contentAlignment = Alignment.Center) {
                        Text("+", fontSize = 34.sp, color = Reed.dim)
                    }
                    Gap(10.dp)
                    Text("New folder", style = Reed.small)
                }
            }
        }
    }
}

private object HomeCardRects { var rects: Map<String, Rect> = emptyMap() }

@Composable
private fun HomeDropHandling(data: AppData, drag: DragController) {
    val store = data.store
    fun cardAt(p: Offset) = HomeCardRects.rects.entries.firstOrNull { it.value.contains(p) && store.folder(it.key) != null }?.key
    LaunchedEffect(Unit) {
        snapshotFlow { Triple(drag.item, drag.pos, HomeCardRects.rects.toMap()) }.collect { (item, p) ->     // (cards move when scrolled)
            when (item) {
                is DragItem.File -> { drag.highlight = cardAt(p); drag.indicator = null }
                is DragItem.Folder -> {
                    drag.highlight = null
                    val card = HomeCardRects.rects.entries.filter { store.folder(it.key) != null }.minByOrNull { (it.value.center - p).getDistance() }?.value
                    drag.indicator = card?.let { c -> if (p.x < c.center.x) Rect(c.left - 6, c.top + 12, c.left - 2, c.bottom - 12) else Rect(c.right + 2, c.top + 12, c.right + 6, c.bottom - 12) }
                }
                else -> { drag.highlight = null; drag.indicator = null }
            }
        }
    }
    DisposableEffect(Unit) {
        drag.onDrop = { item, p ->
            when (item) {
                is DragItem.File -> cardAt(p)?.let { store.placeFiles(it, listOf(item.path)) }
                is DragItem.Folder -> {
                    val entry = HomeCardRects.rects.entries.filter { store.folder(it.key) != null }.minByOrNull { (it.value.center - p).getDistance() }
                    if (entry != null) {
                        val idx = store.folders.indexOfFirst { it.id == entry.key } + if (p.x > entry.value.center.x) 1 else 0
                        store.moveFolder(item.id, idx)
                    }
                }
                else -> {}
            }
        }
        onDispose { }
    }
}

// ====================================================================== inside a folder: the board

private class BoardGeometry {
    val columns = mutableMapOf<Int, Rect>()
    val groups = mutableMapOf<Pair<Int, Int>, Rect>()
    val rows = mutableMapOf<Triple<Int, Int, Int>, Rect>()
    val lists = mutableMapOf<Int, LazyListState>()
    var viewport = Rect.Zero
}

private sealed class Target {
    class File(val column: Int, val group: Int, val index: Int) : Target()
    class Group(val column: Int, val index: Int) : Target()
    class Column(val index: Int) : Target()
}

@Composable
private fun Board(data: AppData, folder: LibraryStore.Folder, drag: DragController, onOpen: (String) -> Unit, onDialog: (LibDialog) -> Unit) {
    val store = data.store
    val geo = remember(folder.id) { BoardGeometry() }
    val hs = rememberScrollState()
    val color = hexColor(folder.color)
    val multi = folder.columns.size > 1

    fun target(item: DragItem, p: Offset): Pair<Target, Rect>? {
        if (geo.columns.isEmpty()) return null
        if (item is DragItem.Column) {
            val cols = geo.columns.entries.sortedBy { it.key }
            val index = cols.count { it.value.center.x < p.x }
            val x = if (index < cols.size) cols[index].value.left - 8 else cols.last().value.right + 4
            return Target.Column(index) to Rect(x, cols.minOf { it.value.top }, x + 4, cols.maxOf { it.value.bottom })
        }
        val (ci, crect) = geo.columns.entries.minByOrNull { e ->
            if (p.x in e.value.left..e.value.right) 0f else minOf(kotlin.math.abs(p.x - e.value.left), kotlin.math.abs(p.x - e.value.right))
        }!!.toPair()
        val col = folder.columns.getOrNull(ci) ?: return null
        if (item is DragItem.Group) {
            val gr = (col.groups.indices).mapNotNull { gi -> geo.groups[ci to gi]?.let { gi to it } }     // the ones on screen
            val index = gr.firstOrNull { it.second.center.y >= p.y }?.first ?: ((gr.lastOrNull()?.first ?: -1) + 1)
            val y = gr.getOrNull(index)?.second?.top ?: gr.lastOrNull()?.second?.bottom ?: crect.top + 60
            return Target.Group(ci, index) to Rect(crect.left + 12, y - 2, crect.right - 12, y + 2)
        }
        // a file: the group under the finger (its title and its files, or the nearest one), then the slot between its files
        val spans = col.groups.indices.mapNotNull { g ->
            val parts = listOfNotNull(geo.groups[ci to g]) + col.groups[g].items.indices.mapNotNull { geo.rows[Triple(ci, g, it)] }
            if (parts.isEmpty()) null else Triple(g, parts.minOf { it.top }, parts.maxOf { it.bottom })
        }
        val gi = spans.minByOrNull { (_, top, bottom) -> maxOf(top - p.y, p.y - bottom, 0f) }?.first ?: (col.groups.size - 1)
        val rows = col.groups[gi].items.indices.mapNotNull { k -> geo.rows[Triple(ci, gi, k)]?.let { k to it } }
        val index = if (rows.isEmpty()) col.groups[gi].items.size else rows.count { it.second.center.y < p.y } + rows.first().first
        val y = rows.firstOrNull { it.first == index }?.second?.top ?: rows.lastOrNull()?.second?.bottom ?: geo.groups[ci to gi]?.center?.y ?: (crect.top + 80)
        return Target.File(ci, gi, index) to Rect(crect.left + 12, y - 2, crect.right - 12, y + 2)
    }

    LaunchedEffect(folder.id) {
        snapshotFlow { drag.item to drag.pos }.collect { (item, p) -> drag.indicator = item?.let { target(it, p)?.second } }
    }
    // auto-scroll when dragging near an edge: slowly at first, faster the closer you get, so aiming at a spot
    // near the edge (the first groups at a column's top) doesn't race the column away
    val density = LocalDensity.current.density
    fun edgeSpeed(inside: Float): Float {          // inside: how far the finger is from the edge, into the view (px)
        val zone = EDGE_DP * density
        return if (inside >= zone) 0f else ((zone - inside) / zone).coerceAtMost(1f).let { it * it } * EDGE_SPEED_DP * density
    }
    LaunchedEffect(folder.id, drag.item) {
        while (drag.item != null) {
            val p = drag.pos
            val vp = geo.viewport
            if (vp != Rect.Zero) {
                val dx = edgeSpeed(vp.right - p.x) - edgeSpeed(p.x - vp.left)
                if (dx != 0f) hs.scrollBy(dx)
            }
            geo.columns.entries.firstOrNull { p.x in it.value.left..it.value.right }?.let { (ci, r) ->
                val list = geo.lists[ci]
                val dy = edgeSpeed(r.bottom - p.y) - edgeSpeed(p.y - r.top)
                if (list != null && dy != 0f) list.scrollBy(dy)
            }
            drag.item?.let { drag.indicator = target(it, drag.pos)?.second }     // the board may have moved under a still finger
            delay(16)
        }
    }
    // a second finger scrolls the column under it up and down, or the board sideways
    val scope = rememberCoroutineScope()
    val fling = androidx.compose.foundation.gestures.ScrollableDefaults.flingBehavior()
    var gliding by remember { mutableStateOf<kotlinx.coroutines.Job?>(null) }
    fun scrollable(at: Offset, sideways: Boolean): androidx.compose.foundation.gestures.ScrollableState? = when {
        !geo.viewport.contains(at) -> null
        sideways -> hs
        else -> geo.columns.entries.firstOrNull { at.x in it.value.left..it.value.right }?.let { geo.lists[it.key] }
    }
    DisposableEffect(folder.id) {
        drag.onDrop = { item, p ->
            val t = target(item, p)?.first
            when {
                t is Target.Column && item is DragItem.Column -> store.moveColumn(folder.id, item.column, t.index)
                t is Target.Group && item is DragItem.Group -> store.moveGroup(folder.id, item.column, item.group, t.column, t.index)
                t is Target.File && item is DragItem.File -> store.placeFiles(folder.id, listOf(item.path), t.column, t.group, t.index)
                else -> {}
            }
        }
        drag.onScroll = { at, d -> gliding?.cancel(); scrollable(at, d.x != 0f)?.dispatchRawDelta(-(d.x + d.y)) }
        drag.onFling = { at, v ->
            scrollable(at, v.x != 0f)?.let { s -> gliding = scope.launch { s.scroll { with(fling) { performFling(-(v.x + v.y)) } } } }
        }
        onDispose { drag.onScroll = null; drag.onFling = null }
    }

    val knownColumns = remember(folder.id) { folder.columns.map { it.id }.toMutableSet() }
    BoxWithConstraints(Modifier.fillMaxSize().onGloballyPositioned { geo.viewport = it.boundsInRoot() }) {
        val n = folder.columns.size
        val colWidth = if (n == 1) maxWidth else maxOf(300.dp, (maxWidth - 12.dp * (n - 1)) / n)
        Row(Modifier.fillMaxSize().horizontalScroll(hs), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            folder.columns.forEachIndexed { ci, col -> key(col.id) {
                val list = rememberLazyListState()
                geo.lists[ci] = list
                // a column that wasn't there a moment ago fades and glides in (moving pixels only: smooth)
                val appear = remember { Animatable(if (col.id in knownColumns) 1f else 0f) }
                LaunchedEffect(Unit) { knownColumns += col.id; appear.animateTo(1f, tween(340, easing = FastOutSlowInEasing)) }
                Column(Modifier.width(colWidth).fillMaxHeight()
                    .graphicsLayer { alpha = appear.value; translationX = (1 - appear.value) * 40.dp.toPx() }
                    .clip(RoundedCornerShape(16.dp)).background(Reed.card)
                    .border(2.dp, Reed.frame, RoundedCornerShape(16.dp)).trackBounds(geo.columns, ci).padding(8.dp)) {
                    if (multi || col.title.isNotEmpty()) ColumnHeader(store, folder, ci, col, drag, onDialog)
                    LazyColumn(Modifier.weight(1f), state = list) {
                        col.groups.forEachIndexed { gi, g ->
                            val headed = g.title.isNotEmpty() || g.items.isEmpty()
                            item(key = "g-${g.id}") {
                                DisposableEffect(ci, gi) { onDispose { geo.groups.remove(ci to gi) } }     // scrolled away: not a drop target
                                Column(Modifier.animateItem(fadeInSpec = tween(280), fadeOutSpec = tween(160)).trackBounds(geo.groups, ci to gi)
                                    .then(if (headed) Modifier.groupCard(top = true, bottom = g.items.isEmpty()) else Modifier)) {
                                    if (g.title.isNotEmpty()) GroupHeader(data, store, folder, ci, gi, g, color, drag, onDialog)
                                    if (g.items.isEmpty()) Hint(if (col.groups.size == 1) "Long-press a file and drop it here" else "Empty group — drop files here")
                                }
                            }
                            items(g.items.size, key = { k -> "r-${g.id}-${g.items[k]}" }) { k ->
                                val path = g.items[k]
                                val key = Triple(ci, gi, k)
                                DisposableEffect(key, path) { onDispose { geo.rows.remove(key) } }
                                FileRow(data, folder, ci, gi, k, path, drag, onOpen, onDialog,
                                    Modifier.animateItem(fadeInSpec = tween(280), fadeOutSpec = tween(160))
                                        .groupCard(top = k == 0 && !headed, bottom = k == g.items.size - 1).trackBounds(geo.rows, key))
                            }
                            item(key = "gap-${g.id}") { Box(Modifier.animateItem()) { Gap(6.dp) } }
                        }
                        item(key = "add-$ci") {
                            Text("+  New group", style = Reed.small, modifier = Modifier.animateItem().clip(RoundedCornerShape(8.dp))
                                .clickable { onDialog(LibDialog.NewGroup(ci)) }.padding(horizontal = 10.dp, vertical = 10.dp))
                        }
                    }
                }
            } }
        }
    }
}

/** One slice of a group's card: the first slice has the top corners rounded, the last one the bottom corners. */
private fun Modifier.groupCard(top: Boolean, bottom: Boolean): Modifier {
    val r = 12.dp
    val shape = RoundedCornerShape(topStart = if (top) r else 0.dp, topEnd = if (top) r else 0.dp,
        bottomStart = if (bottom) r else 0.dp, bottomEnd = if (bottom) r else 0.dp)
    return this.background(Reed.groupCard, shape).padding(horizontal = 4.dp)
}

@Composable
private fun ColumnHeader(store: LibraryStore, folder: LibraryStore.Folder, ci: Int, col: LibraryStore.Column, drag: DragController, onDialog: (LibDialog) -> Unit) {
    var menu by remember { mutableStateOf(false) }
    Row(Modifier.fillMaxWidth().height(44.dp).dragSource(drag) { DragItem.Column(ci, col.title.ifEmpty { "Column ${ci + 1}" }) }
        .clickable { onDialog(LibDialog.RenameColumn(ci, col.title)) }.padding(start = 8.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(col.title.ifEmpty { "Column ${ci + 1}" }, style = Reed.heading.copy(color = if (col.title.isEmpty()) Reed.secondary(0.7f) else Reed.secondary), modifier = Modifier.weight(1f))
        Box {
            IconBtn("more", "Column options", { menu = true }, size = 36.dp, tint = Reed.dim)
            ReedMenu(menu, { menu = false }) {
                DropdownMenuItem({ Text("Rename…", color = Reed.text) }, { menu = false; onDialog(LibDialog.RenameColumn(ci, col.title)) })
                DropdownMenuItem({ Text("New group…", color = Reed.text) }, { menu = false; onDialog(LibDialog.NewGroup(ci)) })
                DropdownMenuItem({ Text("Remove column (keep its files)", color = Reed.text) }, { menu = false; store.deleteColumn(folder.id, ci, keepFiles = true) })
                DropdownMenuItem({ Text("Delete column and its files…", color = Reed.danger) }, { menu = false; onDialog(LibDialog.DeleteColumn(ci)) })
            }
        }
    }
    HorizontalDivider(color = Reed.secondary(0.6f), modifier = Modifier.padding(horizontal = 8.dp, vertical = 2.dp))
}

@Composable
private fun GroupHeader(data: AppData, store: LibraryStore, folder: LibraryStore.Folder, ci: Int, gi: Int, g: LibraryStore.Group, color: Color, drag: DragController, onDialog: (LibDialog) -> Unit) {
    var menu by remember { mutableStateOf(false) }
    val done = g.items.count { data.isDone(it) }
    // the name takes the room; the count and ⋮ sit at the right edge, in line with the files' ⋮
    Row(Modifier.fillMaxWidth().height(42.dp).dragSource(drag) { DragItem.Group(ci, gi, g.title) }
        .clickable { onDialog(LibDialog.RenameGroup(ci, gi, g.title)) }.padding(start = 10.dp, end = 2.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(g.title, style = Reed.body.copy(fontWeight = FontWeight.Bold, color = mix(Reed.secondary, Color.White, 0.12f)), maxLines = 1,
            overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f))
        Text(if (done > 0) "$done/${g.items.size}" else "${g.items.size}", style = Reed.small, modifier = Modifier.padding(start = 8.dp))
        Box {
            IconBtn("more", "Group options", { menu = true }, size = 34.dp, tint = Reed.dim)
            ReedMenu(menu, { menu = false }) {
                DropdownMenuItem({ Text("Rename…", color = Reed.text) }, { menu = false; onDialog(LibDialog.RenameGroup(ci, gi, g.title)) })
                DropdownMenuItem({ Text("Sort A → Z", color = Reed.text) }, {
                    menu = false; g.items.sortBy { Formats.naturalKey(Formats.displayName(it)) }; store.save()
                })
                DropdownMenuItem({ Text("Ungroup (keep its files)", color = Reed.text) }, { menu = false; store.deleteGroup(folder.id, ci, gi, keepFiles = true) })
                DropdownMenuItem({ Text("Delete group and its files…", color = Reed.danger) }, { menu = false; onDialog(LibDialog.DeleteGroup(ci, gi)) })
            }
        }
    }
    GroupProgress(done, g.items.size)
}

@Composable
private fun FileRow(
    data: AppData, folder: LibraryStore.Folder, ci: Int, gi: Int, k: Int, path: String, drag: DragController,
    onOpen: (String) -> Unit, onDialog: (LibDialog) -> Unit, modifier: Modifier,
) {
    val missing = !File(path).exists()
    val done = data.isDone(path)
    var menu by remember { mutableStateOf(false) }
    Row(modifier.fillMaxWidth().height(60.dp).clip(RoundedCornerShape(10.dp))
        .dragSource(drag) { DragItem.File(path, folder.id, Formats.displayName(path)) }
        .clickable { if (missing) onDialog(LibDialog.Missing(folder.id, path)) else onOpen(path) }
        .padding(end = 2.dp), verticalAlignment = Alignment.CenterVertically) {
        Text("${k + 1}", style = Reed.small, modifier = Modifier.width(30.dp), textAlign = androidx.compose.ui.text.style.TextAlign.End)
        Spacer(Modifier.width(10.dp))
        Thumb(path, Modifier.size(34.dp, 46.dp))
        Spacer(Modifier.width(12.dp))
        Text(Formats.displayName(path), style = Reed.body.copy(color = if (missing) Reed.dim else Reed.text,
            textDecoration = if (missing) TextDecoration.LineThrough else null), maxLines = 2, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f))
        DoneMark(done) { data.setDone(path, false) }
        Box {
            IconBtn("more", "File options", { menu = true }, size = 34.dp, tint = Reed.dim)
            ReedMenu(menu, { menu = false }) {
                DropdownMenuItem({ Text("Open", color = Reed.text) }, { menu = false; onOpen(path) })
                DropdownMenuItem({ Text(if (done) "Remove check mark" else "Mark as done", color = Reed.text) }, { menu = false; data.setDone(path, !done) })
                DropdownMenuItem({ Text("Rename…", color = Reed.text) }, { menu = false; onDialog(LibDialog.Rename(path)) })
                folder.columns.forEachIndexed { c, col -> col.groups.forEachIndexed { g, grp ->
                    if ((c to g) != (ci to gi)) DropdownMenuItem({ Text("Move to " + (if (folder.columns.size > 1) "${col.title.ifEmpty { "Column ${c + 1}" }} › " else "") + grp.title.ifEmpty { "(untitled)" }, color = Reed.text) },
                        { menu = false; data.store.placeFiles(folder.id, listOf(path), c, g) })
                } }
                DropdownMenuItem({ Text("Delete file…", color = Reed.danger) }, { menu = false; onDialog(LibDialog.DeleteFile(folder.id, path)) })
            }
        }
    }
}

// ====================================================================== search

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
    LazyColumn(Modifier.fillMaxSize().padding(horizontal = 8.dp)) {
        if (folders.isEmpty() && files.isEmpty()) item { Text("Nothing in your library matches “$query”.", style = Reed.small, modifier = Modifier.padding(30.dp)) }
        if (folders.isNotEmpty()) item { Text("Folders", style = Reed.small, modifier = Modifier.padding(10.dp)) }
        items(folders, key = { "f" + it.id }) { f ->
            Row(Modifier.fillMaxWidth().height(62.dp).clip(RoundedCornerShape(10.dp)).clickable { onOpenFolder(f.id) }, verticalAlignment = Alignment.CenterVertically) {
                FolderArt(hexColor(f.color), "", Modifier.size(52.dp, 46.dp))
                Spacer(Modifier.width(12.dp))
                Column { Text(f.name, style = Reed.body); Text("${store.files(f).size} files", style = Reed.small) }
            }
        }
        if (files.isNotEmpty()) item { Text("Files", style = Reed.small, modifier = Modifier.padding(10.dp)) }
        items(files.take(200), key = { "p" + it.first }) { (p, where) ->
            Row(Modifier.fillMaxWidth().height(62.dp).clip(RoundedCornerShape(10.dp)).clickable { onOpen(p) }, verticalAlignment = Alignment.CenterVertically) {
                Thumb(p, Modifier.padding(start = 10.dp).size(34.dp, 46.dp))
                Spacer(Modifier.width(14.dp))
                Column { Text(Formats.displayName(p), style = Reed.body, maxLines = 1, overflow = TextOverflow.Ellipsis); Text(where, style = Reed.small, maxLines = 1) }
            }
        }
    }
}

// ====================================================================== recently opened

@Composable
private fun RecentPanel(data: AppData, recents: List<String>, drag: DragController, onOpen: (String) -> Unit, onOpenFile: () -> Unit, modifier: Modifier) {
    val store = data.store
    val list = recents.filter { File(it).exists() }
    val where = HashMap<String, MutableList<String>>()
    for (f in store.folders) for (p in store.files(f)) where.getOrPut(p) { mutableListOf() } += f.name
    var renaming by remember { mutableStateOf<String?>(null) }
    var clearing by remember { mutableStateOf(false) }
    Column(modifier.clip(RoundedCornerShape(18.dp)).background(Reed.card).border(2.dp, Reed.frame, RoundedCornerShape(18.dp)).padding(12.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("Recently opened", style = Reed.heading.copy(color = Reed.secondary), modifier = Modifier.weight(1f))
            if (list.isNotEmpty()) Text("Clear", style = Reed.small, modifier = Modifier.clip(RoundedCornerShape(8.dp))
                .clickable { clearing = true }.padding(horizontal = 10.dp, vertical = 6.dp))
        }
        Text("Long-press and drag a file onto a folder", style = Reed.small)
        Gap(8.dp)
        if (list.isEmpty()) Box(Modifier.weight(1f).fillMaxWidth(), contentAlignment = Alignment.Center) { Text("Files you open will show up here.", style = Reed.small) }
        else LazyColumn(Modifier.weight(1f)) {
            items(list, key = { it }) { p ->
                var menu by remember { mutableStateOf(false) }
                val done = data.isDone(p)
                Row(Modifier.fillMaxWidth().height(64.dp).clip(RoundedCornerShape(10.dp))
                    .dragSource(drag) { DragItem.File(p, null, Formats.displayName(p)) }
                    .clickable { onOpen(p) }, verticalAlignment = Alignment.CenterVertically) {
                    Thumb(p, Modifier.padding(start = 6.dp).size(36.dp, 48.dp))
                    Spacer(Modifier.width(10.dp))
                    Column(Modifier.weight(1f)) {
                        Text(Formats.displayName(p), style = Reed.body, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        Text(where[p]?.joinToString(" · ") ?: "not in a folder", style = Reed.small, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    }
                    DoneMark(done) { data.setDone(p, false) }
                    Box {
                        IconBtn("more", "Options", { menu = true }, size = 34.dp, tint = Reed.dim)
                        ReedMenu(menu, { menu = false }) {
                            DropdownMenuItem({ Text("Open", color = Reed.text) }, { menu = false; onOpen(p) })
                            DropdownMenuItem({ Text(if (done) "Remove check mark" else "Mark as done", color = Reed.text) }, { menu = false; data.setDone(p, !done) })
                            store.folders.forEach { f ->
                                DropdownMenuItem({ Text("Add to ${f.emoji} ${f.name}".replace("  ", " "), color = Reed.text) }, { menu = false; store.placeFiles(f.id, listOf(p)) })
                            }
                            DropdownMenuItem({ Text("Rename…", color = Reed.text) }, { menu = false; renaming = p })
                            DropdownMenuItem({ Text("Remove from recent", color = Reed.text) }, { menu = false; data.forgetRecent(p) })
                        }
                    }
                }
            }
        }
        Gap(8.dp)
        Row(Modifier.fillMaxWidth().height(44.dp).clip(RoundedCornerShape(12.dp)).background(Color(0x12FFFFFF)).clickable(onClick = onOpenFile),
            horizontalArrangement = Arrangement.Center, verticalAlignment = Alignment.CenterVertically) {
            Icon(ReedIcons.get("file"), null, Modifier.size(18.dp), tint = Reed.text)
            Spacer(Modifier.width(8.dp)); Text("Open a file…", style = Reed.body)
        }
    }
    if (clearing) Confirm("Clear recently opened", "Clear the list of recently opened files?\n\nThe files themselves aren't deleted.", "Clear", danger = false) { ok ->
        clearing = false; if (ok) data.clearRecents()
    }
    renaming?.let { p -> TextPrompt("Rename file", Formats.displayName(p), "Rename") { name -> renaming = null; if (name != null) data.renameFile(p, name) } }
}

// ====================================================================== help

@Composable
private fun HelpDialog(onClose: () -> Unit) {
    val rows = listOf(
        "Pen" to "Draws, highlights or erases (pick the tool from the reader's controls)",
        "Pen eraser end / side button" to "Erases, whatever tool is picked",
        "Hand tool" to "The pen scrolls and selects like a finger",
        "Tap the page" to "Show or hide the reader's controls",
        "Finger" to "Scroll · pinch to zoom · double-tap to zoom",
        "Long-press text" to "Select it, then copy or highlight",
        "Sync button (library)" to "Tap to sync with the computer now · hold it for the sync settings",
        "Long-press elsewhere" to "Draw a loop touching pen ink to pick it up (or long-press right on it): drag it, pinch and twist it with two fingers, or delete it",
        "Two-finger tap" to "Undo the last ink",
        "Back" to "Close a panel → hide controls → back to the library",
        "Library: long-press & drag" to "Move files, groups, columns and folders",
    )
    ReedAlert(
        onDismissRequest = onClose, containerColor = Reed.panelSolid,
        title = { Text("Gestures & pen", style = Reed.heading) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                rows.forEach { (a, b) -> Row { Text(a, style = Reed.body.copy(fontWeight = FontWeight.SemiBold), modifier = Modifier.width(210.dp)); Text(b, style = Reed.small) } }
            }
        },
        confirmButton = { androidx.compose.material3.TextButton(onClose) { Text("Got it", color = Reed.accent) } },
    )
}

/**
 * Under a group's name, across the group: how much of it is marked done. It opens out with the first finished
 * file and fills smoothly; once everything is done it shines a little brighter.
 */
@Composable
private fun GroupProgress(done: Int, total: Int) {
    val shown by animateFloatAsState(if (done > 0) 1f else 0f, tween(320, easing = FastOutSlowInEasing), label = "bar")
    val fill by animateFloatAsState(if (total == 0) 0f else done / total.toFloat(), tween(700, easing = FastOutSlowInEasing), label = "fill")
    if (shown <= 0.01f) return
    val shape = RoundedCornerShape(4.dp)
    val end = if (fill >= 0.999f) mix(Reed.secondary, Color.White, 0.3f) else mix(Reed.secondary, Color.White, 0.1f)
    Box(Modifier.fillMaxWidth().height(18.dp * shown).padding(start = 10.dp, end = 12.dp, bottom = 10.dp)
        .graphicsLayer { alpha = shown }.clip(shape).background(Reed.secondary(0.2f))) {
        Box(Modifier.fillMaxHeight().fillMaxWidth(fill.coerceIn(0f, 1f)).clip(shape)
            .background(Brush.horizontalGradient(listOf(mix(Reed.secondary, Color.Black, 0.12f), end))))
    }
}

/** The check mark on a file marked done; tapping it takes the mark off. */

@Composable
private fun DoneMark(done: Boolean, onClear: () -> Unit) {
    // drawn in when a file is marked done, fading out when the mark is removed (not when the row first shows)
    val tick = remember { Animatable(if (done) 1f else 0f) }
    LaunchedEffect(done) { tick.animateTo(if (done) 1f else 0f, tween(if (done) 620 else 260, easing = LinearEasing)) }
    if (!done && tick.value == 0f) return
    Box(Modifier.size(34.dp).clip(CircleShape).clickable(enabled = done, onClick = onClear)
        .semantics { contentDescription = "Done — tap to remove the check mark" }, contentAlignment = Alignment.Center) {
        CheckMark(tick.value, appearing = done)
    }
}
