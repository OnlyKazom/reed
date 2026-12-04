package app.reed.ui

import android.content.SharedPreferences
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.tween
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.unit.IntSize
import app.reed.data.LibraryStore
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.atan2
import kotlin.math.cos
import kotlin.math.hypot
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sin

/*
 * The library as a star map (as desktop reed's reed/starmap.py): a bright centre point, every folder a star joined
 * to it by a softly curved line. Tapping a star opens it: its columns come out of it as boxes (Boxes.kt), and go
 * back in when it's tapped again.
 *
 * Map units are dp, with the centre point at (0, 0); on screen a point is origin + p × zoom × density. Where each
 * star and box sits (you drag them anywhere), which stars are open, their icons, and how the map is panned and
 * zoomed are kept in this tablet's settings ("map_…"), not synced: each device lays out its own sky.
 * Nothing overlaps: what you put somewhere finds the nearest free spot, a box that grew pushes others aside.
 */

const val MIN_ZOOM = 0.35f
const val MAX_ZOOM = 2.5f
const val RING = 330f                 // how far from the centre stars without a place of their own are put
const val STAR = 15f                  // a star's size (dp at zoom 1): its middle disc (icon) is 1.3 times that across…
const val RAYS = STAR * 1.3f          // …its rays reach 2.6 times this
const val HIT = 38f                   // how close (dp at zoom 1) counts as touching a star
const val LABEL_GAP = 46f             // from a star's centre down to the top of its name
const val LABEL_SP = 17f              // its name's size at zoom 1
const val BOX_FROM_STAR = 80f         // from a star to its first box
const val BOX_GAP = 24f               // between boxes in a row
const val BOX_RISE = 30f              // a box's top sits this far above its star
const val BOX_W = 240f                // a box (a column) is this wide
const val OPEN_MS = 720
const val CLOSE_MS = 480
// opening, as parts of the way (closing runs it backwards): the line grows out to the box, then runs round its
// outline both ways, then what's in it fades in
val GROW = 0f to 0.34f
val TRACE = 0.28f to 0.74f
val FILL = 0.66f to 1f
const val GAP = 22f                   // kept clear between stars (with their names) and boxes
const val SETTLE_MS = 220             // something that had to make room glides to its new place

/** How far along (0…1, eased) a part of the opening is when the whole is [e] along. */
fun part(e: Float, span: Pair<Float, Float>): Float {
    val t = ((e - span.first) / (span.second - span.first)).coerceIn(0f, 1f)
    return 1 - (1 - t) * (1 - t) * (1 - t)
}

/** Something on the map that takes room: the centre point, a star (with its name) or a box (by column id). */
data class Thing(val kind: Char, val key: String) {
    companion object { val CENTRE = Thing('c', "") }
}

class MapState(private val prefs: SharedPreferences, private val store: LibraryStore, private val scope: CoroutineScope) {
    var size by mutableStateOf(IntSize.Zero)        // the map on screen, px
    var density = 1f
    var pan by mutableStateOf(Offset.Zero)          // px
    var zoom by mutableFloatStateOf(1f)
    var rightInset = 0f                              // px on the right covered by the pinned Recently opened list
    val pos = mutableStateMapOf<String, Offset>()   // folder id → its place on the map
    val opened = mutableStateMapOf<String, Boolean>()     // the stars meant to be open (keys; remembered)
    val openness = mutableStateMapOf<String, Float>()     // folder id → 0…1: how far its boxes are out (open or closing)
    val offsets = mutableStateMapOf<String, Offset>()     // column id → its box's top left, from its star
    val sizes = mutableStateMapOf<String, Size>()         // column id → its box's size, once laid out
    val icons = mutableStateMapOf<String, String>()       // folder id → its icon's name
    val glow = mutableStateMapOf<String, Float>()         // folder id → 0…1: how lit up it is (pressed / dropped on)
    var pressed by mutableStateOf<String?>(null); private set
    var dropTarget by mutableStateOf<String?>(null); private set
    var animate = true
    /** How wide (dp, at zoom 1) a star's name is: set by the map, which measures text. */
    var labelSize: (String) -> Size = { Size(it.length * 9f, 24f) }
    private val anims = HashMap<String, Job>()
    private val animating = mutableStateMapOf<String, Boolean>()     // stars opening or closing right now
    private var settle: Pair<Job, Map<Thing, Pair<Offset, Offset>>>? = null
    private var glowJob: Job? = null
    /** Called when a star or box moved or an icon changed here (the sync sends it along). */
    var onPlacesChanged: () -> Unit = {}

    init {
        prefs.getString("map_view", null)?.split(",")?.mapNotNull { it.toFloatOrNull() }?.takeIf { it.size == 3 }?.let { (x, y, z) ->
            pan = Offset(x, y); zoom = z.coerceIn(MIN_ZOOM, MAX_ZOOM)
        }
        val wasOpen = prefs.getString("map_open", "").orEmpty().split(",").filter { it.isNotEmpty() }
        refresh()
        for (fid in wasOpen) if (store.folder(fid) != null) open(fid, animated = false)
    }

    // ------------------------------------------------------------------ places

    private fun saveView() = prefs.edit().putString("map_view", "${pan.x},${pan.y},$zoom").apply()
    private var viewSaver: Job? = null
    fun saveViewSoon() { viewSaver?.cancel(); viewSaver = scope.launch { kotlinx.coroutines.delay(400); saveView() } }

    /** Notes when [key] ("star_<id>", "box_<id>", "icon_<id>") changed here: a sync keeps the newest (Sync.kt). */
    private fun stamp(e: SharedPreferences.Editor, key: String): SharedPreferences.Editor = e.putLong("map_t_$key", System.currentTimeMillis())

    private fun place(fid: String, at: Offset) {
        pos[fid] = at
        stamp(prefs.edit().putString("map_star_$fid", "${at.x},${at.y}"), "star_$fid").apply()
        onPlacesChanged()
    }

    private fun saveBox(colId: String) {
        val o = offsets[colId] ?: return
        stamp(prefs.edit().putString("map_box_$colId", "${o.x},${o.y}"), "box_$colId").apply()
        onPlacesChanged()
    }

    /** A sync brought places and icons from the other device: stars and boxes go where it says. */
    fun reloadPlaces() {
        fun xy(key: String) = prefs.getString(key, null)?.split(",")?.mapNotNull { it.toFloatOrNull() }?.takeIf { it.size == 2 }?.let { Offset(it[0], it[1]) }
        finishSettle()
        for (fid in pos.keys.toList()) xy("map_star_$fid")?.let { if ((it - pos[fid]!!).getDistance() > 0.1f) pos[fid] = it }
        for (c in offsets.keys.toList()) xy("map_box_$c")?.let { if ((it - offsets[c]!!).getDistance() > 0.1f) offsets[c] = it }
        for (f in store.folders) {
            val icon = prefs.getString("map_icon_${f.id}", null)
            if (icon == null) icons.remove(f.id) else if (icons[f.id] != icon) icons[f.id] = icon
        }
    }

    private fun saveOpen() = prefs.edit().putString("map_open", opened.keys.sorted().joinToString(",")).apply()

    /** The library changed: pick up new stars (each gets a free place), forget deleted ones and their boxes. */
    fun refresh() {
        val ids = store.folders.map { it.id }.toSet()
        val e = prefs.edit()
        for (fid in pos.keys.toList()) if (fid !in ids) {
            pos.remove(fid); icons.remove(fid); opened.remove(fid); openness.remove(fid); anims.remove(fid)?.cancel(); animating.remove(fid)
            e.remove("map_star_$fid").remove("map_icon_$fid").remove("map_t_star_$fid").remove("map_t_icon_$fid")
        }
        val columns = store.folders.flatMap { f -> f.columns.map { it.id } }.toSet()
        for (c in offsets.keys.toList()) if (c !in columns) { offsets.remove(c); sizes.remove(c); e.remove("map_box_$c").remove("map_t_box_$c") }
        e.apply()
        for (f in store.folders) {
            if (f.id in pos) continue
            val saved = prefs.getString("map_star_${f.id}", null)?.split(",")?.mapNotNull { it.toFloatOrNull() }
            if (saved != null && saved.size == 2) pos[f.id] = Offset(saved[0], saved[1]) else place(f.id, freeSpot())
            prefs.getString("map_icon_${f.id}", null)?.let { icons[f.id] = it }
        }
        apply(clearSpot(store.folders.map { Thing('s', it.id) }))       // (none on top of another)
        for (fid in openness.keys) placeNewBoxes(fid)
        saveOpen()
    }

    /** A place round the centre as far as possible from the other stars (the first ring that has room). */
    fun freeSpot(): Offset {
        val taken = pos.values.toList()
        var best = Offset(0f, -RING); var bestD = -1f
        for (ring in listOf(RING, RING * 1.5f, RING * 2)) {
            for (k in 0 until 24) {
                val a = -PI / 2 + k * 2 * PI / 24
                val p = Offset((cos(a) * ring).toFloat(), (sin(a) * ring).toFloat())
                val d = taken.minOfOrNull { (p - it).getDistance() } ?: 1e9f
                if (d > bestD + 1) { best = p; bestD = d }
            }
            if (bestD > 230) break
        }
        return best
    }

    fun setIcon(fid: String, name: String) {
        if (name.isEmpty()) { icons.remove(fid); stamp(prefs.edit().remove("map_icon_$fid"), "icon_$fid").apply() }
        else { icons[fid] = name; stamp(prefs.edit().putString("map_icon_$fid", name), "icon_$fid").apply() }
        onPlacesChanged()
    }

    /** A new star at [at] (map units; null: wherever there's room), not on top of anything. */
    fun addStar(fid: String, at: Offset?) {
        place(fid, at ?: freeSpot())
        apply(clearSpot(listOf(Thing('s', fid))))
    }

    // ------------------------------------------------------------------ opening a star: its boxes

    fun toggle(fid: String) = if (fid in opened) close(fid) else open(fid)

    fun open(fid: String, animated: Boolean = true) {
        if (fid in opened || store.folder(fid) == null) return
        opened[fid] = true
        saveOpen()
        if (fid !in openness) openness[fid] = 0f
        placeNewBoxes(fid)
        apply(clearSpot(boxesOf(fid).filter { it.key in sizes }))       // its boxes find room among what's there
        animateTo(fid, 1f, animated)
    }

    fun close(fid: String, animated: Boolean = true) {
        if (fid !in opened) return
        opened.remove(fid)
        saveOpen()
        animateTo(fid, 0f, animated)
    }

    private fun animateTo(fid: String, to: Float, animated: Boolean) {
        anims.remove(fid)?.cancel()
        animating.remove(fid)
        val from = openness[fid] ?: 0f
        if (!animated || !animate || from == to) { done(fid, to); return }
        animating[fid] = true
        anims[fid] = scope.launch {
            val a = Animatable(from)
            val ms = ((if (to > 0) OPEN_MS else CLOSE_MS) * abs(to - from)).toInt().coerceAtLeast(1)
            a.animateTo(to, tween(ms, easing = LinearEasing)) { openness[fid] = value }        // (each part eases on its own: part())
            anims.remove(fid)
            animating.remove(fid)
            done(fid, to)
        }
    }

    private fun done(fid: String, to: Float) {
        if (to == 0f && fid !in opened) openness.remove(fid) else openness[fid] = to
    }

    /** Are [fid]'s boxes all the way out and still (so they can be used)? */
    fun live(fid: String) = fid in opened && fid !in animating && openness[fid] == 1f

    /** The stars whose boxes are on the map (open, or on their way in or out). */
    val shown: Set<String> get() = openness.keys

    /** Boxes without a place yet: where they were last time, or in a row going out from the star, away from the centre. */
    private fun placeNewBoxes(fid: String) {
        val f = store.folder(fid) ?: return
        val star = pos[fid] ?: Offset.Zero
        val right = star.x >= 0
        var x = if (right) BOX_FROM_STAR else -BOX_FROM_STAR
        for (c in f.columns) {
            val w = sizes[c.id]?.width ?: BOX_W
            if (c.id !in offsets) {
                val saved = prefs.getString("map_box_${c.id}", null)?.split(",")?.mapNotNull { it.toFloatOrNull() }
                offsets[c.id] = if (saved != null && saved.size == 2) Offset(saved[0], saved[1]) else Offset(if (right) x else x - w, -BOX_RISE)
            }
            x = if (right) x + w + BOX_GAP else x - w - BOX_GAP
        }
    }

    private fun boxesOf(fid: String) = store.folder(fid)?.columns?.map { Thing('b', it.id) }.orEmpty()

    /** A box was laid out at [size] (dp): the first time it finds room among what's there; later, if it grew or
     *  shrank, it pushes what it now covers aside. */
    fun boxMeasured(colId: String, size: Size) {
        val before = sizes[colId]
        if (before == size) return
        sizes[colId] = size
        if (colId !in columns()) return
        if (before == null) apply(clearSpot(listOf(Thing('b', colId))))
        else settleMoves(makeRoom(listOf(Thing('b', colId))))
    }

    // ------------------------------------------------------------------ map ↔ screen

    val scale get() = zoom * density
    val origin get() = Offset(size.width / 2f, size.height / 2f) + pan
    fun toScreen(p: Offset) = origin + p * scale
    fun toMap(p: Offset) = (p - origin) / scale

    fun starAt(p: Offset): String? {
        var best: String? = null
        var bestD = HIT * max(zoom, 0.7f) * density
        for ((fid, at) in pos) {
            val c = toScreen(at)
            val d = (p - c).getDistance()
            if (d < bestD || (best == null && labelRect(fid)?.contains(p) == true)) { best = fid; bestD = min(d, bestD) }
        }
        return best
    }

    /** A star's name on screen. */
    fun labelRect(fid: String): Rect? {
        val f = store.folder(fid) ?: return null
        val c = toScreen(pos[fid] ?: return null)
        val s = labelSize(f.name) * scale
        return Rect(c.x - s.width / 2, c.y + LABEL_GAP * scale, c.x + s.width / 2, c.y + LABEL_GAP * scale + s.height)
    }

    /** The box (column id) at screen point [p], topmost first. */
    fun boxAt(p: Offset): String? {
        for (fid in shown.reversed()) {
            val f = store.folder(fid) ?: continue
            for (c in f.columns.reversed()) if (boxRect(fid, c.id)?.contains(p) == true) return c.id
        }
        return null
    }

    /** Where a box is on screen. */
    fun boxRect(fid: String, colId: String): Rect? {
        val at = pos[fid] ?: return null
        val off = offsets[colId] ?: return null
        val s = sizes[colId] ?: return null
        return Rect(toScreen(at + off), s * scale)
    }

    fun folderOf(colId: String): LibraryStore.Folder? = store.folders.firstOrNull { f -> f.columns.any { it.id == colId } }

    fun zoomAround(z: Float, at: Offset) {
        var zoom2 = z.coerceIn(MIN_ZOOM, MAX_ZOOM)
        if (abs(zoom2 - 1f) < 0.03f) zoom2 = 1f                 // (100 % exactly: the sharpest)
        val under = toMap(at)
        zoom = zoom2
        pan += at - toScreen(under)
        saveViewSoon()
    }

    /** Bring a star (and the start of its boxes) into view. */
    fun centerOn(fid: String) {
        val at = pos[fid] ?: return
        val want = Offset((size.width - rightInset) * (if (at.x >= 0) 0.25f else 0.75f), size.height * 0.3f)
        pan += want - toScreen(at)
        saveView()
    }

    // ------------------------------------------------------------------ moving stars and boxes

    fun moveStar(fid: String, to: Offset) { pos[fid] = to }

    fun starDropped(fid: String) {
        place(fid, pos[fid] ?: return)
        val cols = columns()
        val own = cols.filter { (_, f) -> f == fid }.keys.map { Thing('b', it) }
        val rect = rectOf(Thing('s', fid), cols)
        val others = things(cols).filter { it != Thing('s', fid) && it !in own }.map { rectOf(it, cols) }
        val d = nearestFree(rect, others) - rect.topLeft
        val moves = LinkedHashMap<Thing, Offset>()
        if (d != Offset.Zero) { pos[fid] = pos[fid]!! + d; moves[Thing('s', fid)] = d }        // (its boxes come along this time)
        moves.putAll(clearSpot(own))
        settleMoves(moves, carries = fid)
    }

    /** Dragging a box by its name ([d]: px on screen). */
    fun moveBox(colId: String, d: Offset) { offsets[colId] = (offsets[colId] ?: return) + d / scale }

    fun boxDropped(colId: String) {
        saveBox(colId)
        settleMoves(clearSpot(listOf(Thing('b', colId))))
    }

    // ------------------------------------------------------------------ keeping things apart
    // Stars (with their names), open boxes and the centre point never overlap. Rects in map units.

    /** Column id → its star, for the open stars' boxes that have a place and a size (closing ones are on their way out). */
    private fun columns(): Map<String, String> = buildMap {
        for (fid in opened.keys) store.folder(fid)?.columns?.forEach { c -> if (c.id in offsets && c.id in sizes) put(c.id, fid) }
    }

    /** What a star takes up on the map: its rays and its name under them. */
    private fun starBody(fid: String): Rect {
        val c = pos[fid] ?: Offset.Zero
        val r = RAYS * 2.6f
        val label = labelSize(store.folder(fid)?.name ?: "")
        val w = max(2 * r, label.width + 8)
        return Rect(c.x - w / 2, c.y - r, c.x + w / 2, c.y + LABEL_GAP + label.height + 4)
    }

    private fun rectOf(t: Thing, cols: Map<String, String>): Rect = when (t.kind) {
        's' -> starBody(t.key)
        'b' -> Rect((pos[cols[t.key]] ?: Offset.Zero) + (offsets[t.key] ?: Offset.Zero), sizes[t.key] ?: Size.Zero)
        else -> Rect(-14f, -14f, 14f, 14f)
    }

    private fun things(cols: Map<String, String>): List<Thing> =
        listOf(Thing.CENTRE) + pos.keys.filter { store.folder(it) != null }.map { Thing('s', it) } + cols.keys.map { Thing('b', it) }

    private fun move(t: Thing, d: Offset, cols: Map<String, String>) {
        when (t.kind) {
            'b' -> offsets[t.key] = (offsets[t.key] ?: Offset.Zero) + d
            's' -> {                                    // a star alone: its open boxes stay where they are
                pos[t.key] = (pos[t.key] ?: Offset.Zero) + d
                for ((c, f) in cols) if (f == t.key) offsets[c] = (offsets[c] ?: Offset.Zero) - d
            }
        }
    }

    /** Each of [movers] (in turn) goes to the nearest spot clear of everything else. Returns {thing: how far}. */
    private fun clearSpot(movers: List<Thing>): Map<Thing, Offset> {
        val cols = columns()
        val moves = LinkedHashMap<Thing, Offset>()
        for (t in movers) {
            if (t.kind == 'b' && t.key !in cols) continue
            val rect = rectOf(t, cols)
            val others = things(cols).filter { it != t }.map { rectOf(it, cols) }
            val d = nearestFree(rect, others) - rect.topLeft
            if (d != Offset.Zero) { move(t, d, cols); moves[t] = (moves[t] ?: Offset.Zero) + d }
        }
        return moves
    }

    /** What [fixed] things now cover moves aside, each to its nearest free spot. */
    private fun makeRoom(fixed: List<Thing>): Map<Thing, Offset> {
        val cols = columns()
        val moves = LinkedHashMap<Thing, Offset>()
        for (f in fixed) {
            if (f.kind == 'b' && f.key !in cols) continue
            val area = rectOf(f, cols).inflate(GAP - 1)
            for (t in things(cols)) {
                if (t == f || t in fixed || t.kind == 'c' || !area.overlaps(rectOf(t, cols))) continue
                for (d in clearSpot(listOf(t)).values) moves[t] = (moves[t] ?: Offset.Zero) + d
            }
        }
        return moves
    }

    /** Moves already made: remember them (no animation). */
    private fun apply(moves: Map<Thing, Offset>) {
        for (t in moves.keys) when (t.kind) {
            's' -> place(t.key, pos[t.key] ?: continue)
            'b' -> saveBox(t.key)
        }
        // (a star that moved alone changed its boxes' offsets too)
        for (t in moves.keys) if (t.kind == 's') columns().filterValues { it == t.key }.keys.forEach { saveBox(it) }
    }

    /** Things already moved ([moves]): show them gliding there from where they were. */
    private fun settleMoves(moves: Map<Thing, Offset>, carries: String? = null) {
        if (moves.isEmpty()) return
        finishSettle()
        apply(moves)
        if (!animate) return
        val cols = columns()
        val start = LinkedHashMap<Thing, Pair<Offset, Offset>>()
        for ((t, d) in moves) {
            if (t.kind == 's') {
                val now = pos[t.key] ?: continue
                start[t] = (now - d) to now
                if (t.key != carries) for ((c, f) in cols) if (f == t.key && Thing('b', c) !in moves) {
                    val o = offsets[c] ?: continue
                    start[Thing('b', c)] = (o + d) to o
                }
            } else if (t.kind == 'b') {
                val o = offsets[t.key] ?: continue
                start[t] = (o - d) to o
            }
        }
        val job = scope.launch {
            val a = Animatable(0f)
            step(start, 0f)
            a.animateTo(1f, tween(SETTLE_MS, easing = FastOutSlowInEasing)) { step(start, value) }
            settle = null
        }
        settle = job to start
    }

    private fun step(start: Map<Thing, Pair<Offset, Offset>>, t: Float) {
        for ((thing, ab) in start) {
            val v = ab.first + (ab.second - ab.first) * t
            if (thing.kind == 's') pos[thing.key] = v else offsets[thing.key] = v
        }
    }

    fun finishSettle() {
        val s = settle ?: return
        settle = null
        s.first.cancel()
        step(s.second, 1f)
    }

    // ------------------------------------------------------------------ lit up (pressed, or something dropped on it)

    fun press(fid: String?) { pressed = fid; stepGlow() }
    fun dropOn(fid: String?) { if (fid != dropTarget) { dropTarget = fid; stepGlow() } }

    private fun stepGlow() {
        if (glowJob?.isActive == true) return
        glowJob = scope.launch {
            while (true) {
                kotlinx.coroutines.delay(16)
                var busy = false
                for (fid in (glow.keys + listOfNotNull(pressed, dropTarget)).toSet()) {
                    val want = if (fid == pressed || fid == dropTarget) 1f else 0f
                    val v0 = glow[fid] ?: 0f
                    val v = if (want > v0) min(want, v0 + 0.1f) else max(want, v0 - 0.1f)
                    if (v == 0f) glow.remove(fid) else glow[fid] = v
                    busy = busy || v != want
                }
                if (!busy) break
            }
        }
    }

    companion object {
        /** The top left nearest [rect]'s own where it overlaps none of [others] (GAP clear of each). */
        fun nearestFree(rect: Rect, others: List<Rect>): Offset {
            val w = rect.width; val h = rect.height
            val obs = others.map { Rect(it.left - GAP, it.top - GAP, it.right + GAP, it.bottom + GAP) }
            fun free(x: Float, y: Float) = obs.all { x >= it.right || x + w <= it.left || y >= it.bottom || y + h <= it.top }
            val x0 = rect.left; val y0 = rect.top
            if (free(x0, y0)) return Offset(x0, y0)
            val xs = (listOf(x0) + obs.map { it.right } + obs.map { it.left - w }).toSet()
            val ys = (listOf(y0) + obs.map { it.bottom } + obs.map { it.top - h }).toSet()
            return xs.flatMap { x -> ys.map { y -> Triple((x - x0) * (x - x0) + (y - y0) * (y - y0), x, y) } }
                .sortedBy { it.first }.firstOrNull { free(it.second, it.third) }?.let { Offset(it.second, it.third) } ?: Offset(x0, y0)
        }

        /** How far (and which way) the line from the centre to a star bows: away from the star nearest to it round the
         *  centre, the more the closer that one is, so the lines fan apart. */
        fun bend(fid: String, pos: Map<String, Offset>): Float {
            val me = pos[fid] ?: return 0f
            if (me == Offset.Zero) return 0f
            val mine = atan2(me.y, me.x)
            var nearest: Pair<Float, String>? = null
            for ((other, at) in pos) if (other != fid && at != Offset.Zero) {
                var d = atan2(at.y, at.x) - mine
                while (d > PI) d -= (2 * PI).toFloat()
                while (d < -PI) d += (2 * PI).toFloat()
                if (nearest == null || abs(d) < abs(nearest.first)) nearest = d to other
            }
            val (d, other) = nearest ?: return 0.08f
            val away = if (d > 0 || (d == 0f && fid < other)) -1f else 1f
            return away * (0.04f + 0.14f * max(0f, 1 - abs(d) / (PI.toFloat() / 2)))
        }

        /** Where a star's line meets its box [r], and which way that side faces: the side facing the star, at a spot
         *  between its middle and the point nearest the star (kept off the rounded corners). */
        fun anchor(r: Rect, star: Offset, inset: Float): Pair<Offset, Offset> {
            val c = r.center
            val d = star - c
            fun spot(lo: Float, hi: Float, at: Float, mid: Float): Float {
                val a = lo + inset; val b = hi - inset
                return if (a >= b) mid else mid + (at.coerceIn(a, b) - mid) * 0.6f
            }
            return if (abs(d.x) * r.height >= abs(d.y) * r.width) {
                val side = if (d.x < 0) -1f else 1f
                Offset(if (side > 0) r.right else r.left, spot(r.top, r.bottom, star.y, c.y)) to Offset(side, 0f)
            } else {
                val side = if (d.y < 0) -1f else 1f
                Offset(spot(r.left, r.right, star.x, c.x), if (side > 0) r.bottom else r.top) to Offset(0f, side)
            }
        }
    }
}
