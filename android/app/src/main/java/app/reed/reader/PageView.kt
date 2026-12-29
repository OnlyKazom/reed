package app.reed.reader

import android.animation.ValueAnimator
import android.annotation.SuppressLint
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BlendMode
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.ColorMatrix
import android.graphics.ColorMatrixColorFilter
import android.graphics.DashPathEffect
import android.graphics.Matrix
import android.graphics.PointF
import android.graphics.Paint
import android.graphics.Path
import android.graphics.PorterDuff
import android.graphics.PorterDuffXfermode
import android.graphics.RectF
import android.net.Uri
import android.os.Build
import android.os.SystemClock
import android.view.GestureDetector
import android.view.MotionEvent
import android.view.ScaleGestureDetector
import android.view.View
import android.view.ViewConfiguration
import android.view.animation.DecelerateInterpolator
import android.widget.OverScroller
import androidx.input.motionprediction.MotionEventPredictor
import app.reed.ink.InkDoc
import app.reed.ink.InkGeometry
import app.reed.ink.NoteFonts
import app.reed.ink.Stroke
import app.reed.ink.TextMark
import app.reed.ink.TextNote
import app.reed.ink.Tool
import app.reed.pdf.DocEngine
import app.reed.pdf.DocInfo
import app.reed.pdf.LinkInfo
import app.reed.pdf.PageText
import androidx.compose.ui.graphics.toArgb
import kotlin.math.abs
import kotlin.math.atan2
import kotlin.math.hypot
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt
import kotlin.math.sqrt

/**
 * The reading surface: pages in one continuous vertical scroll, rendered in the background by
 * [DocEngine]. Fingers scroll, fling, pinch-zoom, double-tap-zoom and long-press to select text;
 * the stylus draws, highlights or erases with pressure; a two-finger tap undoes.
 */
@SuppressLint("ViewConstructor")
class PageView(context: Context, private val engine: DocEngine) : View(context), DocEngine.Listener {

    interface Callbacks {
        fun onPage(page: Int) {}
        fun onZoom(zoom: Float, fit: String?) {}
        fun onSelection(text: String?, anchor: RectF?) {}       // screen rect of the selection; null = none
        fun onSelectionMoved(anchor: RectF) {}                   // the selection moved on screen (scrolling, zooming)
        fun onTap() {}                                           // a tap that didn't hit anything special
        fun onSearch(found: Boolean?, checked: Int, total: Int) {}   // found = null while still looking
        fun onInkChanged(canUndo: Boolean, canRedo: Boolean) {}
        fun onInkPicked(box: RectF?) {}                          // screen box of the pen ink picked up to move / delete; null = none
    }

    var callbacks: Callbacks = object : Callbacks {}

    private val density = resources.displayMetrics.density
    private val gap = 10 * density
    private val margin = 14 * density

    // ------------------------------------------------------------------ document & layout

    var path: String? = null; private set
    private var sizes: List<FloatArray> = emptyList()
    private var k = FloatArray(0)                        // per page: how much it's scaled so every page shows as wide as most are
    private var shown: List<FloatArray> = emptyList()    // page sizes in points after that scaling (what the layout works with)
    private var shownW = 1f                              // the widest and tallest of them, and whether they're all alike
    private var shownH = 1f
    private var uniform = true
    private var above = DoubleArray(0)                   // per page: the height of all the pages before it, in points
    private var rects = PageRects(0f, 0.0)
    private var contentW = 0f
    private var contentH = 0.0                           // (up and down, positions are Doubles: thousands of pages down a
    private var maxFit = Float.MAX_VALUE

    var zoom = 1f; private set
    var fit: String? = "width"; private set
    /** View pixels per point of page i. */
    private fun ps(i: Int) = zoom * k[i]
    private var offX = 0f
    private var offY = 0.0                               //  zoomed book a Float only counts in steps of 2 to 8 pixels)
    private var currentPage = -1

    val pageCount get() = sizes.size

    /** Where a page is in the content, in pixels. */
    private class PageRect(val left: Float, val top: Double, val right: Float, val bottom: Double) {
        fun height() = (bottom - top).toFloat()
        fun centerX() = (left + right) / 2
        fun centerY() = (top + bottom) / 2
        fun contains(x: Float, y: Double) = x >= left && x < right && y >= top && y < bottom
    }

    /** Every page's place at one zoom, worked out when asked for: a zoom step costs the same in a book of thousands of pages. */
    private inner class PageRects(val zoom: Float, val start: Double) {
        val size get() = shown.size
        fun isEmpty() = zoom == 0f || shown.isEmpty()
        fun isNotEmpty() = !isEmpty()
        fun top(i: Int) = start + above[i] * zoom + i * gap
        operator fun get(i: Int): PageRect {
            val w = shown[i][0] * zoom
            val y = top(i)
            return PageRect((contentW - w) / 2, y, (contentW + w) / 2, y + shown[i][1] * zoom)
        }
        fun getOrNull(i: Int) = if (isEmpty() || i !in 0 until size) null else get(i)
    }

    // ------------------------------------------------------------------ rendering state

    private class Cached(val scale: Float, val bitmap: Bitmap)
    private class Detail(val scale: Float, val clip: RectF, val bitmap: Bitmap)

    private val cache = LinkedHashMap<Int, Cached>(16, 0.75f, true)
    private var cacheBytes = 0L
    private val cacheBudget = min(Runtime.getRuntime().maxMemory() / 3, 256L * 1024 * 1024)
    private val detail = HashMap<Int, Detail>()
    private val texts = HashMap<Int, TextIndex>()
    private val links = HashMap<Int, List<LinkInfo>>()
    private var lastWant = ""
    private var lastText = ""
    private var gestureActive = false
    private val wantRunnable = Runnable { sendWants() }
    private val handler = android.os.Handler(android.os.Looper.getMainLooper())   // works even before the view is attached

    // ------------------------------------------------------------------ scrollbar
    // Hidden while you read. It fades in only while the pages move (or the controls are shown) and fades
    // out a moment after they stop. While visible, its thin strip on the right edge can be grabbed to
    // travel through the book; a small bubble then shows the page. Hidden, it takes no touches at all.

    /** Keep the scrollbar shown (the reader's controls are open). */
    var pinScrollbar = false
        set(v) { field = v; if (v) showBar() else hideBarSoon() }
    private var barAlpha = 0f
    private var barGrow = 0f                      // 0 = thin, 1 = grabbed
    private var barDragging = false
    private var barGrab = 0f                      // where on the thumb the finger holds it
    private val barAnim = android.animation.ValueAnimator().apply {
        addUpdateListener { barAlpha = it.animatedValue as Float; invalidate() }
    }
    private val growAnim = android.animation.ValueAnimator().apply {
        duration = 140; addUpdateListener { barGrow = it.animatedValue as Float; invalidate() }
    }
    private val hideBar = Runnable { if (!barDragging && !pinScrollbar) fadeBar(0f, 320) }
    private val barPaint = Paint(Paint.ANTI_ALIAS_FLAG)
    private val bubblePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.argb(235, 30, 33, 46) }
    private val bubbleText = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.rgb(238, 240, 246); textSize = android.util.TypedValue.applyDimension(android.util.TypedValue.COMPLEX_UNIT_SP, 14f, resources.displayMetrics)
        typeface = android.graphics.Typeface.create(android.graphics.Typeface.DEFAULT, android.graphics.Typeface.BOLD)
    }

    private var barTarget = 0f

    private fun fadeBar(to: Float, ms: Long) {
        if (barAnim.isRunning) { if (barTarget == to) return } else if (barAlpha == to) return   // already on its way
        barTarget = to
        barAnim.cancel(); barAnim.setFloatValues(barAlpha, to); barAnim.duration = ms; barAnim.start()
    }

    private fun showBar() {
        if (!scrollable()) return
        if (barAlpha < 1f) fadeBar(1f, 120)
        hideBarSoon()
    }

    private fun hideBarSoon() {
        handler.removeCallbacks(hideBar)
        handler.postDelayed(hideBar, BAR_LINGER_MS)
    }

    private fun scrollable() = contentH > height * 1.05f

    /** For tests: is the scrollbar showing (and so grabbable)? */
    val scrollbarShown get() = barAlpha >= 0.4f

    private fun barTrack(): Pair<Float, Float> {
        val top = (if (pinScrollbar) 86 else 18) * density
        val bottom = height - 18 * density
        return top to max(top + 1, bottom)
    }

    private fun thumbLength(trackLen: Float) = (trackLen * height / contentH).toFloat().coerceIn(44 * density, trackLen / 3)

    /** Thumb top for the current scroll position. */
    private fun thumbTop(): Float {
        val (top, bottom) = barTrack()
        val len = thumbLength(bottom - top)
        val frac = if (contentH > height) (offY / (contentH - height)).toFloat() else 0f
        return top + frac.coerceIn(0f, 1f) * (bottom - top - len)
    }

    private fun drawScrollbar(c: Canvas) {
        if (barAlpha <= 0.01f || !scrollable()) return
        val (top, bottom) = barTrack()
        val len = thumbLength(bottom - top)
        val t = thumbTop()
        val w = (3.5f + 3f * barGrow) * density
        val right = width - 5 * density
        // light grey with a faint dark rim: reads on white paper and on a black background alike;
        // the accent colour while held
        val idle = Color.argb(200, 178, 183, 196)
        val held = Color.argb(240, 138, 180, 255)
        barPaint.style = Paint.Style.FILL
        barPaint.color = blendColor(idle, held, barGrow)
        barPaint.alpha = (Color.alpha(barPaint.color) * barAlpha).toInt()
        c.drawRoundRect(right - w, t, right, t + len, w / 2, w / 2, barPaint)
        barPaint.style = Paint.Style.STROKE
        barPaint.strokeWidth = density * 0.75f
        barPaint.color = Color.argb((55 * barAlpha).toInt(), 0, 0, 0)
        c.drawRoundRect(right - w, t, right, t + len, w / 2, w / 2, barPaint)
        if (barGrow > 0.05f && sizes.isNotEmpty()) {
            val label = "${currentPage() + 1}  /  ${sizes.size}"
            val tw = bubbleText.measureText(label)
            val ph = 32 * density; val pw = tw + 26 * density
            val bx = right - w - 14 * density - pw
            val by = (t + len / 2 - ph / 2).coerceIn(top, bottom - ph)
            bubblePaint.alpha = (235 * barGrow * barAlpha).toInt()
            bubbleText.alpha = (255 * barGrow * barAlpha).toInt()
            c.drawRoundRect(bx, by, bx + pw, by + ph, ph / 2, ph / 2, bubblePaint)
            c.drawText(label, bx + 13 * density, by + ph / 2 - (bubbleText.ascent() + bubbleText.descent()) / 2, bubbleText)
        }
    }

    private fun blendColor(a: Int, b: Int, t: Float): Int = Color.argb(
        (Color.alpha(a) + (Color.alpha(b) - Color.alpha(a)) * t).toInt(), (Color.red(a) + (Color.red(b) - Color.red(a)) * t).toInt(),
        (Color.green(a) + (Color.green(b) - Color.green(a)) * t).toInt(), (Color.blue(a) + (Color.blue(b) - Color.blue(a)) * t).toInt())

    /** A press on the visible scrollbar starts dragging it. */
    private fun grabBar(e: MotionEvent): Boolean {
        if (barAlpha < 0.4f || !scrollable() || e.x < width - BAR_TOUCH_DP * density) return false
        val (top, bottom) = barTrack()
        if (e.y < top - 16 * density || e.y > bottom + 16 * density) return false
        val len = thumbLength(bottom - top)
        val t = thumbTop()
        barGrab = if (e.y in t..t + len) e.y - t else len / 2      // off the thumb: it jumps under the finger
        barDragging = true
        gestureActive = true
        scroller.forceFinished(true)
        handler.removeCallbacks(hideBar)
        fadeBar(1f, 80)
        growAnim.cancel(); growAnim.setFloatValues(barGrow, 1f); growAnim.start()
        parent?.requestDisallowInterceptTouchEvent(true)
        dragBar(e.y)
        return true
    }

    private fun dragBar(y: Float) {
        val (top, bottom) = barTrack()
        val len = thumbLength(bottom - top)
        val frac = ((y - barGrab - top) / (bottom - top - len)).coerceIn(0f, 1f)
        offY = frac * (contentH - height)
        onScrolled()
    }

    private fun releaseBar() {
        barDragging = false
        gestureActive = false
        growAnim.cancel(); growAnim.setFloatValues(barGrow, 0f); growAnim.start()
        scheduleWants()
        hideBarSoon()
    }

    // ------------------------------------------------------------------ appearance

    var night = false
        set(v) { field = v; invalidate() }

    private val bitmapPaint = Paint(Paint.FILTER_BITMAP_FLAG)
    private val nightFilter = ColorMatrixColorFilter(ColorMatrix(floatArrayOf(
        -0.753f, 0f, 0f, 0f, 222f,
        0f, -0.753f, 0f, 0f, 224f,
        0f, 0f, -0.745f, 0f, 230f,
        0f, 0f, 0f, 1f, 0f)))
    private val paperPaint = Paint()
    private val fillPaint = Paint(Paint.ANTI_ALIAS_FLAG)
    private val selectionPaint = Paint()
    private val gripPaint = Paint(Paint.ANTI_ALIAS_FLAG)
    private val inkPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.FILL }
    private val markerPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE; strokeCap = Paint.Cap.ROUND; strokeJoin = Paint.Join.ROUND
    }
    private val cursorPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE; strokeWidth = 1.5f * density }
    private val notePaint = TextNote.paint(12f)

    // ------------------------------------------------------------------ ink

    var ink: InkDoc = InkDoc(null)
        set(v) { field = v; invalidate(); notifyInk() }
    var tool = Tool.PEN
    var fingerDraws = false                 // a finger draws with the chosen tool too (a setting, for screens without a pen)
        set(v) { field = v; invalidate() }
    var penColor = Color.rgb(20, 24, 38)
    var penWidth = 1.6f                 // points
    var markerColor = Color.rgb(255, 214, 0)
    var markerWidth = 14f               // points
    /** Told about every pen stroke once it's down on the page (the handwriting → text experiment listens). */
    var onPenStroke: ((page: Int, stroke: Stroke) -> Unit)? = null
    val inking get() = inkGesture

    /** Pen ink picked up with a long press (a lasso round it, or a press right on it), to move or delete: on one page. */
    private class Picked(val page: Int, val strokes: List<Stroke>, val texts: List<TextNote>) {
        val items: Set<Any> = (strokes + texts).toHashSet()
    }
    private var picked: Picked? = null
    private var lasso: FloatArrayList? = null          // the lasso being drawn (view points)
    private var lassoPage = 0
    private var moving = false                         // fingers (or the pen) hold the picked ink: one moves it…
    private var pinching = false                       // …two pinch it bigger or smaller and twist it round
    private var dragId = -1; private var pinchId = -1  // the pointers holding it
    private var dragFrom = PointF()                    // where the moving finger took hold (page points)…
    private var dragStart = PointF()                   // …and on screen
    private var pinchA = PointF(); private var pinchB = PointF()    // where the two fingers were when the pinch began (page points)
    private var dragged = false                        // it has moved further than a jiggle
    private val base = Matrix()                        // what this hold did before a finger joined or left
    private val drag = Matrix()                        // what the whole hold does to the picked ink so far (page points)
    private val lassoPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE; strokeWidth = 1.8f * density; strokeJoin = Paint.Join.ROUND
        pathEffect = DashPathEffect(floatArrayOf(7 * density, 5 * density), 0f)
    }
    private val lassoFill = Paint(Paint.ANTI_ALIAS_FLAG)

    /** Handwriting that just turned into typed text: it fades out as the text fades in. */
    private class Morph(val page: Int, val strokes: List<Stroke>, val text: TextNote, val start: Long)
    private var morph: Morph? = null

    private var inkGesture = false
    private var inkTool = Tool.PEN
    private var inkPage = -1
    private var inkPoints = FloatArrayList()
    private var activePath: Path? = null
    private var lastPressure = -1f
    private var eraseX = 0f                 // where the eraser last wiped (view pixels)
    private var eraseY = 0f
    private var lastStylusTime = 0L
    private var hoverX = -1f
    private var hoverY = -1f
    private val predictor = runCatching { MotionEventPredictor.newInstance(this) }.getOrNull()

    // ------------------------------------------------------------------ selection & search

    private var selAnchor: Pair<Int, Int>? = null
    private var selFocus: Pair<Int, Int>? = null
    private var selecting = false
    private var selBoxes: List<Pair<Int, RectF>> = emptyList()     // the reported selection's outline on each page, in page points
    private var query = ""
    private val hits = HashMap<Int, List<RectF>>()
    private var curHit: Pair<Int, Int>? = null
    private var sid = 0
    private var searchForward = true

    init {
        engine.listener = this
        isFocusable = true
        isFocusableInTouchMode = true
    }

    // ================================================================== document

    fun open(info: DocInfo) {
        close()
        path = info.path
        sizes = info.sizes
        // a few pages wider (or narrower) than the rest — a fold-out table, a landscape figure — would otherwise set the
        // zoom for the whole book and leave every other page with empty space at its sides
        val common = (sizes.groupingBy { Math.round(it[0] * 10) }.eachCount().maxByOrNull { it.value }?.key ?: 10) / 10f
        k = FloatArray(sizes.size) { common / sizes[it][0] }
        shown = sizes.mapIndexed { i, s -> floatArrayOf(common, s[1] * k[i]) }
        shownW = common
        shownH = shown.maxOfOrNull { it[1] } ?: 1f
        uniform = shown.all { it[1] == shownH }
        above = DoubleArray(shown.size).also { a -> for (i in 1 until a.size) a[i] = a[i - 1] + shown[i - 1][1] }
        maxFit = if (info.reflowable) 1.7f * density else Float.MAX_VALUE
        fit = "width"
        relayout()
        offY = 0.0
        onScrolled()
    }

    fun close() {
        path?.let { engine.close(it) }
        path = null
        sizes = emptyList(); k = FloatArray(0); shown = emptyList(); rects = PageRects(0f, 0.0)
        cache.values.forEach { it.bitmap.recycle() }; cache.clear(); cacheBytes = 0
        detail.values.forEach { it.bitmap.recycle() }; detail.clear()
        texts.clear(); links.clear()
        lastWant = ""; lastText = ""
        selAnchor = null; selFocus = null
        clearPicked()
        clearSearch()
        currentPage = -1
        invalidate()
    }

    // ================================================================== layout

    override fun onSizeChanged(w: Int, h: Int, oldw: Int, oldh: Int) {
        val (page, frac) = position()
        val flipped = flippedPage()
        relayout()
        if (flipped != null) showPage(flipped, animate = false)      // a page shown whole with ← / → stays whole
        else setPosition(page, frac)
    }

    private fun fitZoom(mode: String): Float {
        if (sizes.isEmpty() || width == 0) return zoom
        val byWidth = (width - 2 * margin) / shownW
        return if (mode == "page") min(byWidth, (height - 2 * gap) / shownH) else byWidth
    }

    private fun minZoom() = fitZoom("page") * 0.5f
    private fun maxZoom() = fitZoom("width") * 6f

    private fun relayout() {
        if (sizes.isEmpty() || width == 0) return
        fit?.let { zoom = min(fitZoom(it), maxFit) }
        zoom = zoom.coerceIn(minZoom(), maxZoom())
        contentW = max(width.toFloat(), shownW * zoom + 2 * margin)
        // pages shorter than the view get room above/below, so the first and last can sit centred too
        rects = PageRects(zoom, max(gap, (height - shown.first()[1] * zoom) / 2).toDouble())
        contentH = rects[shown.size - 1].bottom + max(gap, (height - shown.last()[1] * zoom) / 2)
        clampOffsets()
        callbacks.onZoom(zoom, fit)
        scheduleWants()
        invalidate()
    }

    private fun clampOffsets() {
        offX = offX.coerceIn(0f, max(0f, contentW - width))
        offY = offY.coerceIn(0.0, max(0.0, contentH - height))
    }

    private fun pageAtY(y: Double): Int {
        if (rects.isEmpty()) return 0
        var lo = 0; var hi = rects.size - 1
        while (lo < hi) { val mid = (lo + hi + 1) / 2; if (rects.top(mid) <= y) lo = mid else hi = mid - 1 }
        return lo
    }

    fun position(): Pair<Int, Float> {
        if (rects.isEmpty()) return 0 to 0f
        val i = pageAtY(offY)
        return i to ((offY - rects[i].top) / rects[i].height()).toFloat()
    }

    fun setPosition(page: Int, frac: Float) {
        if (rects.isEmpty()) return
        val i = page.coerceIn(0, rects.size - 1)
        offY = if (i == 0 && frac <= 0f) 0.0 else rects[i].top + frac * rects[i].height()     // the very start shows the room above page 1
        onScrolled()
    }

    fun currentPage() = max(currentPage, 0)

    private fun onScrolled() {
        clampOffsets()
        if (rects.isNotEmpty()) {
            val p = pageAtY(offY + height * 0.3f)
            if (p != currentPage) { currentPage = p; callbacks.onPage(p) }
        }
        if (selAnchor != null && !selecting && !gripDragging) selectionBox()?.let { box ->
            // the copy bar follows the text; once the text is scrolled out of view, the selection ends (bar and all)
            if (box.bottom < 0 || box.top > height || box.right < 0 || box.left > width) clearSelection() else callbacks.onSelectionMoved(box)
        }
        if (picked != null && !moving) pickedBox()?.let { box ->
            if (box.bottom < 0 || box.top > height || box.right < 0 || box.left > width) clearPicked() else callbacks.onInkPicked(box)
        }
        scheduleWants()       // ask for newly visible pages now, not only when the next frame is drawn
        invalidate()
    }

    // ================================================================== zoom & navigation

    fun setFit(mode: String) {
        flipAnim?.cancel(); unflipAnim?.cancel()
        scroller.forceFinished(true)
        val (page, frac) = position()
        fit = mode
        relayout()
        setPosition(page, frac)
    }

    /** Zoom so the content point under (fx, fy) stays put. */
    fun zoomTo(target: Float, fx: Float = width / 2f, fy: Float = height / 2f) {
        if (rects.isEmpty()) return
        flipAnim?.cancel()
        val z = target.coerceIn(minZoom(), maxZoom())
        val cx = fx + offX; val cy = fy + offY
        val i = pageAtY(cy)
        val px = (cx - rects[i].left) / zoom; val py = ((cy - rects[i].top) / zoom).toFloat()
        fit = null
        zoom = z
        relayout()
        offX = rects[i].left + px * zoom - fx
        offY = rects[i].top + py * zoom - fy
        onScrolled()
    }

    fun zoomBy(factor: Float) = zoomTo(zoom * factor)

    private fun animateZoom(target: Float, fx: Float, fy: Float) {
        ValueAnimator.ofFloat(zoom, target).apply {
            duration = 220
            interpolator = DecelerateInterpolator()
            addUpdateListener { zoomTo(it.animatedValue as Float, fx, fy) }
            start()
        }
    }

    fun goToPage(page: Int, yPt: Float? = null, animate: Boolean = false) {
        if (rects.isEmpty()) return
        val i = page.coerceIn(0, rects.size - 1)
        val target = if (yPt == null) rects[i].top - gap / 2 else rects[i].top + yPt * ps(i) - 60 * density
        scrollTo(target, animate)
    }

    private fun scrollTo(y: Double, animate: Boolean) {
        flipAnim?.cancel()
        scroller.forceFinished(true)
        if (!animate) { offY = y; onScrolled(); return }
        scroller.startScroll(offX.roundToInt(), offY.roundToInt(), 0, (y - offY).roundToInt(), 260)
        postInvalidateOnAnimation()
    }

    // ---- ← / → on a keyboard: glide to the next / previous page, shown whole and centred

    private var flipAnim: ValueAnimator? = null
    private var flipTarget = -1                          // page the running (or last) flip goes to
    private var flipRest: DoubleArray? = null             // offX, offY, zoom where the last flip ended

    private fun pageFitZoom(i: Int): Float {
        val z = min(min((width - 2 * margin) / shown[i][0], (height - 2 * gap) / shown[i][1]), maxFit)
        return z.coerceIn(minZoom(), maxZoom())
    }

    /** The page ← / → is showing whole, if the view hasn't moved since. */
    private fun flippedPage(): Int? {
        if (flipAnim?.isRunning == true) return flipTarget
        val r = flipRest ?: return null
        return if (abs(r[0] - offX) < 0.5f && abs(r[1] - offY) < 0.5f && abs(r[2] - zoom) < 1e-4f) flipTarget else null
    }

    fun flip(step: Int) {
        if (rects.isEmpty()) return
        val base = flippedPage() ?: run {
            val cy = offY + height / 2f
            var i = pageAtY(cy)
            if (cy > rects[i].bottom && i + 1 < rects.size && cy - rects[i].bottom > rects[i + 1].top - cy) i++
            i
        }
        showPage(base + step)
    }

    /** Zoom page i to fit the view and centre it; zoom and position glide together. */
    fun showPage(page: Int, animate: Boolean = true) {
        if (rects.isEmpty()) return
        val i = page.coerceIn(0, rects.size - 1)
        flipAnim?.cancel(); unflipAnim?.cancel()
        scroller.forceFinished(true)
        val z0 = zoom
        val s0x = rects[i].left - offX; val s0y = rects[i].top - offY            // where the page is on screen now
        var z1 = pageFitZoom(i)
        if (abs(z1 - z0) < 1e-5f) z1 = z0
        fit = null; zoom = z1; relayout()                                         // work out where it ends
        val e1x = (rects[i].centerX() - width / 2f).coerceIn(0f, max(0f, contentW - width))
        val e1y = (rects[i].centerY() - height / 2f).coerceIn(0.0, max(0.0, contentH - height))
        val s1x = rects[i].left - e1x; val s1y = rects[i].top - e1y
        flipTarget = i
        fun step(t: Float) {
            val z = if (t >= 1f) z1 else z0 * Math.pow((z1 / z0).toDouble(), t.toDouble()).toFloat()
            if (z != zoom) { zoom = z; gestureActive = t < 1f; relayout() }
            offX = rects[i].left - (s0x + (s1x - s0x) * t)
            offY = rects[i].top - (s0y + (s1y - s0y) * t)
            onScrolled()
        }
        fun done() {
            if (uniform) fit = "page"
            gestureActive = false
            scheduleWants()
            flipRest = doubleArrayOf(offX.toDouble(), offY, zoom.toDouble())
        }
        if (!animate || (z1 == z0 && abs(s1x - s0x) < 1 && abs(s1y - s0y) < 1)) { step(1f); done(); return }
        step(0f)
        flipAnim = ValueAnimator.ofFloat(0f, 1f).apply {
            duration = FLIP_MS
            interpolator = DecelerateInterpolator(1.6f)
            addUpdateListener { step(it.animatedValue as Float) }
            addListener(object : android.animation.AnimatorListenerAdapter() {
                var cancelled = false                   // a touch, pinch or another flip took over
                override fun onAnimationCancel(a: android.animation.Animator) { cancelled = true; gestureActive = false }
                override fun onAnimationEnd(a: android.animation.Animator) { if (!cancelled) done() }
            })
            start()
        }
    }

    // ---- scrolling on from a page shown whole: back to filling the width

    private var unflipAnim: ValueAnimator? = null

    /** Glide back to filling the width after ← / → showed a page whole, keeping the spot under (fx, fy) in place. */
    private fun leaveFlip(fx: Float, fy: Float) {
        if (flippedPage() == null) return
        flipAnim?.cancel(); flipRest = null
        val target = min(fitZoom("width"), maxFit).coerceIn(minZoom(), maxZoom())
        if (abs(target - zoom) < 1e-4f) { fit = "width"; return }
        unflipAnim = ValueAnimator.ofFloat(zoom, target).apply {
            duration = FLIP_MS
            interpolator = DecelerateInterpolator(1.6f)
            addUpdateListener { gestureActive = it.animatedFraction < 1f; zoomTo(it.animatedValue as Float, fx, fy) }
            addListener(object : android.animation.AnimatorListenerAdapter() {
                var cancelled = false                   // a pinch, a flip or a new fit took over
                override fun onAnimationCancel(a: android.animation.Animator) { cancelled = true; gestureActive = false }
                override fun onAnimationEnd(a: android.animation.Animator) { if (!cancelled) { fit = "width"; gestureActive = false; relayout() } }
            })
            start()
        }
    }

    private fun gliding() = unflipAnim?.isRunning == true

    override fun onKeyDown(keyCode: Int, event: android.view.KeyEvent): Boolean = when (keyCode) {
        android.view.KeyEvent.KEYCODE_DPAD_RIGHT -> { flip(1); true }
        android.view.KeyEvent.KEYCODE_DPAD_LEFT -> { flip(-1); true }
        else -> super.onKeyDown(keyCode, event)
    }

    fun nextPage() = goToPage(pageAtY(offY + gap) + 1, animate = true)

    fun prevPage() {
        val i = pageAtY(offY + gap)
        goToPage(if (offY > rects[i].top - gap / 2 + 2) i else i - 1, animate = true)
    }

    // ================================================================== rendering

    private fun visiblePages(): List<Int> {
        if (rects.isEmpty()) return emptyList()
        val out = ArrayList<Int>()
        var i = pageAtY(offY)
        while (i < rects.size && rects.top(i) <= offY + height) { out += i; i++ }
        return out
    }

    private fun baseScale(i: Int): Float {
        val w = sizes[i][0]; val h = sizes[i][1]
        return round3(min(ps(i), sqrt(BASE_PIXELS / (w * h))))
    }

    private fun needsDetail(i: Int) = ps(i) > baseScale(i) + 1e-3f

    private fun fresh(i: Int) = cache[i]?.scale == baseScale(i)

    /** The part of page i that's on screen (plus a margin), in page points. */
    private fun visibleClip(i: Int, marginFrac: Float): RectF {
        val r = rects[i]
        val view = RectF(-width * marginFrac, -height * marginFrac, width * (1 + marginFrac), height * (1 + marginFrac))
        view.offset(offX - r.left, (offY - r.top).toFloat())                       // in pixels from the page's corner
        if (!view.intersect(0f, 0f, r.right - r.left, r.height())) return RectF()
        val z = ps(i)
        return RectF(view.left / z, view.top / z, view.right / z, view.bottom / z)
    }

    /** Does the sharp picture of page i cover what's on screen, and [marginFrac] of a screen round it? */
    private fun detailCovers(i: Int, marginFrac: Float): Boolean {
        val d = detail[i] ?: return false
        return d.scale == round3(ps(i)) && d.clip.contains(visibleClip(i, marginFrac))
    }

    private fun scheduleWants() {
        handler.removeCallbacks(wantRunnable)
        handler.postDelayed(wantRunnable, if (gestureActive) 120 else 0)
    }

    private fun sendWants() {
        val p = path ?: return
        val vis = visiblePages()
        val items = ArrayList<DocEngine.RenderItem>()
        vis.filter { !fresh(it) }.forEach { items += DocEngine.RenderItem(it, baseScale(it), null) }
        for (i in vis) if (needsDetail(i) && !detailCovers(i, 0.15f)) {      // (asked for before its edge comes into view)
            val c = visibleClip(i, 0.5f)
            if (c.width() > 0 && c.height() > 0) items += DocEngine.RenderItem(i, round3(ps(i)), c)
        }
        if (vis.isNotEmpty()) for (i in listOf(vis.last() + 1, vis.last() + 2, vis.first() - 1)) {
            if (i in sizes.indices && !fresh(i)) items += DocEngine.RenderItem(i, baseScale(i), null)
        }
        detail.keys.filter { it !in vis }.forEach { detail.remove(it)?.bitmap?.recycle() }
        val sig = items.joinToString { "${it.page}/${it.scale}/${it.clip}" } + " on screen " + vis.joinToString()
        if (sig != lastWant) { lastWant = sig; engine.want(p, items, vis) }
        val needText = vis.filter { it !in texts }
        val tsig = needText.joinToString()
        if (tsig != lastText) { lastText = tsig; engine.wantText(p, needText) }
    }

    override fun onRendered(path: String, page: Int, scale: Float, clip: RectF?, bitmap: Bitmap) {
        if (path != this.path || page !in sizes.indices) { bitmap.recycle(); return }
        if (clip != null) {
            if (scale != round3(ps(page))) { bitmap.recycle(); return }
            detail.put(page, Detail(scale, clip, bitmap))?.bitmap?.recycle()
        } else {
            val old = cache[page]
            if (old != null && old.scale == baseScale(page) && scale != old.scale) { bitmap.recycle(); return }
            cache.remove(page)?.let { cacheBytes -= it.bitmap.byteCount; it.bitmap.recycle() }
            cache[page] = Cached(scale, bitmap)
            cacheBytes += bitmap.byteCount
            val keep = visiblePages().toSet()
            val it = cache.entries.iterator()
            while (cacheBytes > cacheBudget && it.hasNext()) {
                val e = it.next()
                if (e.key in keep) continue
                cacheBytes -= e.value.bitmap.byteCount; e.value.bitmap.recycle(); it.remove()
            }
        }
        lastWant = ""
        scheduleWants()       // a stale-zoom result still needs replacing
        invalidate()
    }

    override fun onText(path: String, page: Int, text: PageText, links: List<LinkInfo>) {
        if (path != this.path) return
        texts[page] = TextIndex(text)
        this.links[page] = links
        lastText = ""
        invalidate()
    }

    /** Wait briefly for the pages in view, so the first frame shown is already sharp. */
    fun hasVisiblePages() = visiblePages().all { fresh(it) }

    override fun onDraw(c: Canvas) {
        drawPages(c)
        if (rects.isEmpty()) return
        if ((tool == Tool.ERASER || inkGesture && inkTool == Tool.ERASER) && hoverX >= 0) {
            cursorPaint.color = if (night) Color.WHITE else Color.DKGRAY
            c.drawCircle(hoverX, hoverY, ERASER_RADIUS_DP * density, cursorPaint)
        }
        drawPicked(c)
        drawGrips(c)
        drawScrollbar(c)
        scheduleWants()
    }

    private fun drawPages(c: Canvas) {
        c.drawColor(BACKDROP)
        if (rects.isEmpty()) return
        paperPaint.color = if (night) Color.rgb(36, 38, 46) else Color.rgb(250, 250, 248)
        bitmapPaint.colorFilter = if (night) nightFilter else null
        for (i in visiblePages()) {
            val r = pageOnScreen(i)
            val cached = cache[i]
            val d = detail[i]
            val at = round3(ps(i))
            // pictures made for this very zoom are copied pixel for pixel, on whole pixels: stretched even a little, the text goes soft
            if (cached?.scale == at || d?.scale == at) r.offsetTo(r.left.roundToInt().toFloat(), r.top.roundToInt().toFloat())
            if (!detailCovers(i, 0f)) when {                  // (else the sharp picture would hide it)
                cached == null -> c.drawRect(r, paperPaint)
                cached.scale == at -> c.drawBitmap(cached.bitmap, r.left, r.top, bitmapPaint)
                else -> c.drawBitmap(cached.bitmap, null, r, bitmapPaint)
            }
            if (d != null) {
                val z = ps(i)
                if (d.scale == at) c.drawBitmap(d.bitmap, r.left + (d.clip.left * at).toInt(), r.top + (d.clip.top * at).toInt(), bitmapPaint)
                else c.drawBitmap(d.bitmap, null, RectF(r.left + d.clip.left * z, r.top + d.clip.top * z, r.left + d.clip.right * z, r.top + d.clip.bottom * z), bitmapPaint)
            }
            c.save()
            c.clipRect(r)
            c.translate(r.left, r.top)
            c.scale(ps(i), ps(i))
            drawPageOverlays(c, i)
            c.restore()
        }
    }

    /** Selected text: a warm pencil grey (light on paper, dark on night pages), as in desktop reed. */
    private fun selectionColor(night: Boolean): Int = if (night) Color.rgb(78, 74, 68) else Color.rgb(212, 205, 192)

    private fun inkColor(color: Int): Int = if (!night) color else Color.argb(Color.alpha(color),
        (222 - 0.753f * Color.red(color)).toInt(), (224 - 0.753f * Color.green(color)).toInt(), (230 - 0.745f * Color.blue(color)).toInt())

    private fun setMarkerBlend(p: Paint) {
        if (Build.VERSION.SDK_INT >= 29) p.blendMode = if (night) BlendMode.SCREEN else BlendMode.MULTIPLY
        else p.xfermode = PorterDuffXfermode(if (night) PorterDuff.Mode.SCREEN else PorterDuff.Mode.MULTIPLY)
    }

    private fun drawPageOverlays(c: Canvas, i: Int) {
        // search hits
        hits[i]?.forEachIndexed { k, h ->
            fillPaint.color = if (curHit == (i to k)) Color.argb(150, 255, 150, 40) else Color.argb(110, 255, 210, 80)
            c.drawRect(h, fillPaint)
        }
        val ink = ink.pages[i]
        // text highlights and highlighter strokes blend like a real marker, so text stays crisp
        fillPaint.xfermode = null
        if (ink != null) {
            for (m in ink.marks) {
                fillPaint.color = inkColor(withAlpha(m.color, MARKER_ALPHA)); setMarkerBlend(fillPaint)
                m.rects.forEach { c.drawRect(it, fillPaint) }
            }
            for (s in ink.strokes) if (s.tool == Tool.HIGHLIGHTER) dragged(c, i, s) { drawStroke(c, s.tool, s.color, s.width, s.path!!) }
        }
        clearBlend(fillPaint)
        selectionRects(i)?.let { rs ->
            // a soft tint of the frame colour, multiplied into the page so black text stays black
            // (screened into night pages); one shape, so lines that touch aren't tinted twice
            val area = Path()
            rs.forEach { area.addRect(it, Path.Direction.CW) }
            selectionPaint.color = selectionColor(night)
            if (Build.VERSION.SDK_INT >= 29) selectionPaint.blendMode = if (night) BlendMode.SCREEN else BlendMode.MULTIPLY
            else selectionPaint.xfermode = PorterDuffXfermode(if (night) PorterDuff.Mode.SCREEN else PorterDuff.Mode.MULTIPLY)
            c.drawPath(area, selectionPaint)
        }
        ink?.strokes?.forEach { s -> if (s.tool == Tool.PEN) dragged(c, i, s) { drawStroke(c, s.tool, s.color, s.width, s.path!!) } }
        val m = morph?.takeIf { it.page == i }
        val t = m?.let { ((SystemClock.uptimeMillis() - it.start) / MORPH_MS.toFloat()).coerceIn(0f, 1f) }?.let { it * it * (3 - 2 * it) } ?: 1f
        m?.strokes?.forEach { s -> drawStroke(c, s.tool, s.color, s.width, s.path!!, alpha = 1 - t) }
        ink?.texts?.forEach { n -> dragged(c, i, n) { drawNote(c, n, if (n === m?.text) t else 1f) } }
        if (m != null) { if (t < 1f) postInvalidateOnAnimation() else morph = null }
        if (inkGesture && inkPage == i) activePath?.let {
            if (inkTool == Tool.HIGHLIGHTER) drawStroke(c, inkTool, markerColor, markerWidth, it)
            else if (inkTool == Tool.PEN) drawStroke(c, inkTool, penColor, penWidth, it)
        }
    }

    private fun clearBlend(p: Paint) {
        if (Build.VERSION.SDK_INT >= 29) p.blendMode = null else p.xfermode = null
    }

    private fun drawStroke(c: Canvas, tool: Tool, color: Int, width: Float, path: Path, alpha: Float = 1f) {
        if (tool == Tool.HIGHLIGHTER) {
            markerPaint.color = inkColor(withAlpha(color, MARKER_ALPHA))
            markerPaint.strokeWidth = width
            setMarkerBlend(markerPaint)
            c.drawPath(path, markerPaint)
        } else {
            inkPaint.color = inkColor(color)
            if (alpha < 1f) inkPaint.alpha = (inkPaint.alpha * alpha).roundToInt()
            c.drawPath(path, inkPaint)
        }
    }

    /** Draws an ink item where it is, or where it's being dragged to if it's picked up. */
    private inline fun dragged(c: Canvas, page: Int, item: Any, draw: () -> Unit) {
        val p = picked
        if (!moving || p == null || p.page != page || item !in p.items) return draw()
        c.save(); c.concat(drag); draw(); c.restore()
    }

    private fun drawNote(c: Canvas, n: TextNote, alpha: Float) {
        notePaint.textSize = n.size
        notePaint.typeface = NoteFonts.typeface(context.assets, n.font)
        notePaint.color = inkColor(n.color)
        if (alpha < 1f) notePaint.alpha = (notePaint.alpha * alpha).roundToInt()
        if (n.angle != 0f) { c.save(); c.rotate(n.angle, n.box.centerX(), n.box.centerY()) }
        c.drawText(n.text, n.box.left, n.box.top - notePaint.ascent(), notePaint)
        if (n.angle != 0f) c.restore()
    }

    /** Handwritten strokes give way to typed text (it fades in where they were). */
    fun replaceWithText(page: Int, strokes: List<Stroke>, text: TextNote) {
        if (!ink.toText(page, strokes, text)) return
        morph = Morph(page, strokes, text, SystemClock.uptimeMillis())
        notifyInk()
        invalidate()
    }

    // ================================================================== input

    private val scroller = OverScroller(context)
    private var flinging = false

    override fun computeScroll() {
        if (scroller.computeScrollOffset()) {
            offX = scroller.currX.toFloat(); offY = scroller.currY.toDouble()
            onScrolled()
            if (flinging) showBar()
            postInvalidateOnAnimation()
        } else flinging = false
    }

    private val gestures = GestureDetector(context, object : GestureDetector.SimpleOnGestureListener() {
        override fun onDown(e: MotionEvent): Boolean { scroller.forceFinished(true); flipAnim?.cancel(); return true }

        override fun onScroll(e1: MotionEvent?, e2: MotionEvent, dx: Float, dy: Float): Boolean {
            if (selecting) return true
            leaveFlip(e2.x, e2.y)
            offX += dx; offY += dy
            onScrolled()
            if (dy != 0f) showBar()
            return true
        }

        override fun onFling(e1: MotionEvent?, e2: MotionEvent, vx: Float, vy: Float): Boolean {
            if (selecting || gliding()) return true           // (a fling's path is worked out at one zoom)
            scroller.fling(offX.roundToInt(), offY.roundToInt(), -vx.roundToInt(), -vy.roundToInt(),
                0, max(0f, contentW - width).roundToInt(), 0, max(0.0, contentH - height).roundToInt())
            flinging = true
            postInvalidateOnAnimation()
            return true
        }

        override fun onSingleTapConfirmed(e: MotionEvent): Boolean { tapAt(e.x, e.y); return true }

        override fun onDoubleTap(e: MotionEvent): Boolean {
            val wide = fitZoom("width")
            animateZoom(if (zoom < wide * 1.5f) wide * 2.2f else wide, e.x, e.y)
            return true
        }

        override fun onLongPress(e: MotionEvent) {
            // pen ink right under the finger is picked up (even over text); text is selected; anywhere else starts a lasso
            if (pickAt(e.x, e.y)) { startDrag(e.getPointerId(0), e.x, e.y); performHapticFeedback(android.view.HapticFeedbackConstants.LONG_PRESS); return }   // same finger: drag it
            val hit = locate(e.x, e.y)
            val t = hit?.let { texts[it.first] }
            val idx = if (hit != null && t != null) t.charAt(hit.second, hit.third, 3f) else null
            if (hit == null || t == null || idx == null) { startLasso(e.x, e.y); performHapticFeedback(android.view.HapticFeedbackConstants.LONG_PRESS); return }
            val i = hit.first
            clearPicked()
            val (lo, hi) = t.wordBounds(idx)
            selAnchor = i to lo; selFocus = i to hi
            selecting = true
            performHapticFeedback(android.view.HapticFeedbackConstants.LONG_PRESS)
            invalidate()
        }
    })

    private val scaleDetector = ScaleGestureDetector(context, object : ScaleGestureDetector.SimpleOnScaleGestureListener() {
        override fun onScaleBegin(d: ScaleGestureDetector): Boolean { unflipAnim?.cancel(); gestureActive = true; twoFingerTap = false; return !selecting }
        override fun onScale(d: ScaleGestureDetector): Boolean { zoomTo(zoom * d.scaleFactor, d.focusX, d.focusY); return true }
        override fun onScaleEnd(d: ScaleGestureDetector) { gestureActive = false; scheduleWants() }
    }).apply { isQuickScaleEnabled = false }

    private var ignoreGesture = false
    private var guardX = 0f                 // where the ignored finger landed
    private var guardY = 0f
    private var twoFingerTap = false
    private var twoFingerStart = 0L
    private var twoFingerX = 0f
    private var twoFingerY = 0f

    /** A tap on the page: a link is followed, picked ink or a selection let go, else the controls show / hide. */
    private fun tapAt(sx: Float, sy: Float) {
        if (picked != null) { clearPicked(); return }
        val hit = locate(sx, sy)
        if (hit != null) {
            val (i, x, y) = hit
            links[i]?.firstOrNull { it.rect.contains(x, y) }?.let { followLink(it); return }
        }
        if (selAnchor != null) { clearSelection(); return }
        callbacks.onTap()
    }

    // With `fingerDraws`, a finger draws with the pen, highlighter or eraser (the hand tool: it scrolls). A second
    // finger turns the touch into scrolling / zooming; a quick tap that hardly moved is still a tap.
    private var fingerInk = false
    private var inkFar = false
    private var inkDownX = 0f
    private var inkDownY = 0f
    private val touchSlop = ViewConfiguration.get(context).scaledTouchSlop

    private fun isPen(e: MotionEvent, index: Int = e.actionIndex): Boolean {
        val t = e.getToolType(index)
        return t == MotionEvent.TOOL_TYPE_STYLUS || t == MotionEvent.TOOL_TYPE_ERASER
    }

    @SuppressLint("ClickableViewAccessibility")
    override fun onTouchEvent(e: MotionEvent): Boolean {
        if (rects.isEmpty()) return true
        val action = e.actionMasked
        if (isPen(e, 0)) lastStylusTime = SystemClock.uptimeMillis()

        // --- the scrollbar, while it's visible
        if (barDragging) {
            when (action) {
                MotionEvent.ACTION_MOVE -> dragBar(e.y)
                MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> releaseBar()
            }
            return true
        }
        if (action == MotionEvent.ACTION_DOWN && grabBar(e)) return true

        // --- dragging one end of the selection by its grip
        if (gripDragging) {
            when (action) {
                MotionEvent.ACTION_MOVE -> extendSelection(e.x, e.y)
                MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> {
                    if (action == MotionEvent.ACTION_UP) extendSelection(e.x, e.y)
                    gripDragging = false; reportSelection(); invalidate()
                }
            }
            return true
        }
        if (action == MotionEvent.ACTION_DOWN && selAnchor != null) {
            gripAt(e.x, e.y)?.let { startGripDrag(it, e.x, e.y); return true }
        }

        // --- the pen draws (unless the hand tool is chosen: then it behaves like a finger); on picked-up ink it moves it
        if (action == MotionEvent.ACTION_DOWN && penTool(e) != Tool.NONE &&
            (isPen(e) || fingerDraws && SystemClock.uptimeMillis() - lastStylusTime >= PALM_GUARD_MS)) {     // (right after the pen, a finger is a palm)
            if (onPicked(e.x, e.y)) startDrag(e.getPointerId(0), e.x, e.y)
            else { fingerInk = !isPen(e); inkFar = false; inkDownX = e.x; inkDownY = e.y; startInk(e) }
            return true
        }
        if (inkGesture && fingerInk && action == MotionEvent.ACTION_POINTER_DOWN) {
            // a second finger: not drawing after all, the two fingers scroll / zoom (handled below, as with the hand)
            cancelInk()
            val down = MotionEvent.obtain(e.downTime, e.eventTime, MotionEvent.ACTION_DOWN, e.getX(0), e.getY(0), 0)
            gestures.onTouchEvent(down); scaleDetector.onTouchEvent(down); down.recycle()
        } else if (inkGesture) {
            when (action) {
                MotionEvent.ACTION_MOVE -> {
                    if (hypot(e.x - inkDownX, e.y - inkDownY) > touchSlop) inkFar = true
                    continueInk(e)
                }
                MotionEvent.ACTION_UP ->
                    if (fingerInk && !inkFar && e.eventTime - e.downTime < FINGER_TAP_MS) { cancelInk(); tapAt(e.x, e.y) }
                    else { inkFar = true; finishInk(e) }
                MotionEvent.ACTION_CANCEL -> cancelInk()
            }
            return true         // fingers touching meanwhile (a resting palm) are ignored
        }

        // --- holding picked-up ink (one finger moves it, two pinch and twist it)
        if (moving) { holdPicked(e); return true }

        // --- palm rejection: a finger landing right after the pen was used is a palm, until it clearly swipes up or down
        if (action == MotionEvent.ACTION_DOWN) {
            ignoreGesture = !isPen(e) && SystemClock.uptimeMillis() - lastStylusTime < PALM_GUARD_MS
            guardX = e.x; guardY = e.y
        }
        if (ignoreGesture && action == MotionEvent.ACTION_MOVE && e.pointerCount == 1 &&
            abs(e.y - guardY) > PALM_SWIPE_DP * density && abs(e.y - guardY) > 2 * abs(e.x - guardX)) {
            // a swipe after all: it scrolls from where it landed, so nothing of it is lost
            ignoreGesture = false
            val down = MotionEvent.obtain(e).apply { setAction(MotionEvent.ACTION_DOWN); setLocation(guardX, guardY) }
            scaleDetector.onTouchEvent(down); gestures.onTouchEvent(down); down.recycle()
        }
        if (ignoreGesture) {
            if (action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_CANCEL) ignoreGesture = false
            return true
        }
        if (action == MotionEvent.ACTION_DOWN && onPicked(e.x, e.y)) { startDrag(e.getPointerId(0), e.x, e.y); return true }
        if (action == MotionEvent.ACTION_POINTER_DOWN && e.pointerCount == 2 && picked != null && lasso == null && !selecting) {
            // a second finger, anywhere: the pair now holds the picked ink (not the page: no zooming, scrolling or undo)
            val cancel = MotionEvent.obtain(e).apply { setAction(MotionEvent.ACTION_CANCEL) }
            gestures.onTouchEvent(cancel); scaleDetector.onTouchEvent(cancel); cancel.recycle()
            val first = 1 - e.actionIndex
            startDrag(e.getPointerId(first), e.getX(first), e.getY(first))
            holdPicked(e)
            return true
        }

        // --- two-finger tap = undo
        when (action) {
            MotionEvent.ACTION_POINTER_DOWN -> if (e.pointerCount == 2) {
                twoFingerTap = true; twoFingerStart = SystemClock.uptimeMillis()
                twoFingerX = (e.getX(0) + e.getX(1)) / 2; twoFingerY = (e.getY(0) + e.getY(1)) / 2
            } else twoFingerTap = false
            MotionEvent.ACTION_MOVE -> if (twoFingerTap && e.pointerCount >= 2 &&
                hypot((e.getX(0) + e.getX(1)) / 2 - twoFingerX, (e.getY(0) + e.getY(1)) / 2 - twoFingerY) > 12 * density) twoFingerTap = false
            MotionEvent.ACTION_POINTER_UP -> if (twoFingerTap && e.pointerCount == 2) {
                if (SystemClock.uptimeMillis() - twoFingerStart < 300) undo()
                twoFingerTap = false
            }
        }

        // --- the lasso, drawn after a long-press away from text
        if (lasso != null) {
            when (action) {
                MotionEvent.ACTION_MOVE -> {
                    for (h in 0 until e.historySize) { lasso?.add(e.getHistoricalX(h)); lasso?.add(e.getHistoricalY(h)) }
                    lasso?.add(e.x); lasso?.add(e.y)
                    invalidate()
                }
                MotionEvent.ACTION_UP -> finishLasso()
                MotionEvent.ACTION_CANCEL -> { lasso = null; invalidate() }
            }
            gestures.onTouchEvent(e)
            return true
        }

        // --- selection drag after a long-press
        if (selecting) {
            when (action) {
                MotionEvent.ACTION_MOVE -> extendSelection(e.x, e.y)
                MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> { selecting = false; reportSelection(); invalidate() }   // the grips show now
            }
            gestures.onTouchEvent(e)
            return true
        }

        scaleDetector.onTouchEvent(e)
        if (!scaleDetector.isInProgress) gestures.onTouchEvent(e)
        if (action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_CANCEL) scheduleWants()
        return true
    }

    override fun onHoverEvent(e: MotionEvent): Boolean {
        if (isPen(e, 0)) {
            lastStylusTime = SystemClock.uptimeMillis()
            if (tool == Tool.ERASER || e.getToolType(0) == MotionEvent.TOOL_TYPE_ERASER) {
                if (e.actionMasked == MotionEvent.ACTION_HOVER_EXIT) { hoverX = -1f } else { hoverX = e.x; hoverY = e.y }
                invalidate()
            }
            return true
        }
        return super.onHoverEvent(e)
    }

    /** Which tool the pen uses for this touch: the eraser end or the side button always erase. */
    private fun penTool(e: MotionEvent): Tool = when {
        e.getToolType(0) == MotionEvent.TOOL_TYPE_ERASER -> Tool.ERASER
        e.buttonState and MotionEvent.BUTTON_STYLUS_PRIMARY != 0 -> Tool.ERASER
        else -> tool
    }

    private fun startInk(e: MotionEvent) {
        val tool = penTool(e)
        val i = locate(e.x, e.y)?.first ?: if (tool == Tool.ERASER) pageAtY(e.y + offY) else return    // the eraser may start beside a page
        requestUnbufferedDispatch(e)            // every pen sample as it happens, not once per frame
        scroller.forceFinished(true)
        clearSelection()
        clearPicked()
        inkGesture = true
        inkTool = tool
        inkPage = i
        eraseX = e.x; eraseY = e.y
        inkPoints = FloatArrayList()
        lastPressure = -1f
        predictor?.record(e)
        addSample(e.x, e.y, e.pressure)
        updateActive()
    }

    private fun continueInk(e: MotionEvent) {
        predictor?.record(e)
        for (h in 0 until e.historySize) addSample(e.getHistoricalX(0, h), e.getHistoricalY(0, h), e.getHistoricalPressure(0, h))
        addSample(e.x, e.y, e.pressure)
        updateActive(predictor?.predict())
    }

    private fun finishInk(e: MotionEvent) {
        for (h in 0 until e.historySize) addSample(e.getHistoricalX(0, h), e.getHistoricalY(0, h), e.getHistoricalPressure(0, h))
        addSample(e.x, e.y, e.pressure)
        val points = inkPoints.toArray()
        if (inkTool == Tool.PEN || inkTool == Tool.HIGHLIGHTER) {
            if (points.isNotEmpty()) {
                val stroke = if (inkTool == Tool.PEN) Stroke(Tool.PEN, penColor, penWidth, points)
                else Stroke(Tool.HIGHLIGHTER, markerColor, markerWidth, flattenPressure(points))
                ink.addStroke(inkPage, stroke)
                notifyInk()
                if (inkTool == Tool.PEN) onPenStroke?.invoke(inkPage, stroke)
            }
        }
        cancelInk()
    }

    private fun cancelInk() {
        inkGesture = false
        activePath = null
        inkPoints = FloatArrayList()
        if (fingerInk) hoverX = -1f              // (a finger doesn't hover: the eraser's circle goes with it)
        invalidate()
    }

    private fun addSample(sx: Float, sy: Float, pressure_: Float) {
        val pressure = if (fingerInk) FINGER_PRESSURE else pressure_
        if (inkTool == Tool.ERASER) {
            if (!fingerInk || inkFar) eraseTo(sx, sy)      // (a finger that has hardly moved may still be a tap, or the first of two)
            return
        }
        val r = rects.getOrNull(inkPage) ?: return
        val x = (sx + offX - r.left) / ps(inkPage)
        val y = ((sy + offY - r.top) / ps(inkPage)).toFloat()
        // light smoothing of pressure (sensors are a little noisy); skip points that don't move
        val p = if (lastPressure < 0) pressure else lastPressure + (pressure - lastPressure) * 0.5f
        lastPressure = p
        val n = inkPoints.size
        if (n >= 3 && hypot(x - inkPoints[n - 3], y - inkPoints[n - 2]) < 0.12f) { inkPoints[n - 1] = max(inkPoints[n - 1], p); return }
        inkPoints.add(x); inkPoints.add(y); inkPoints.add(p)
    }

    /**
     * The eraser wipes the whole way from where it last was, not just at each pen sample (a quick scrub
     * samples far apart and would skip the lines in between), on every page its circle touches.
     */
    private fun eraseTo(vx: Float, vy: Float) {
        val radius = ERASER_RADIUS_DP * density
        val steps = (hypot(vx - eraseX, vy - eraseY) / (radius / 2)).toInt() + 1
        var changed = false
        for (k in 1..steps) {
            val cx = eraseX + (vx - eraseX) * k / steps + offX
            val cy = eraseY + (vy - eraseY) * k / steps + offY
            val near = pageAtY(cy)
            for (i in max(0, near - 1)..min(rects.size - 1, near + 1)) {
                val r = rects[i]
                if (cx < r.left - radius || cx > r.right + radius || cy < r.top - radius || cy > r.bottom + radius) continue
                val z = ps(i)
                if (ink.erase(i, (cx - r.left) / z, ((cy - r.top) / z).toFloat(), radius / z)) changed = true
            }
        }
        eraseX = vx; eraseY = vy
        hoverX = vx; hoverY = vy               // the circle moves with the pen while it erases
        if (changed) { notifyInk(); invalidate() }
    }

    /** Rebuild the in-progress stroke (plus a short predicted tail, which hides the pen's latency). */
    private fun updateActive(predicted: MotionEvent? = null) {
        if (inkTool == Tool.ERASER) { invalidate(); return }
        var pts = inkPoints.toArray()
        val r = rects.getOrNull(inkPage)
        if (predicted != null && r != null && pts.size >= 3) {
            val extra = FloatArrayList()
            val z = ps(inkPage)
            for (h in 0 until predicted.historySize) {
                extra.add((predicted.getHistoricalX(0, h) + offX - r.left) / z)
                extra.add(((predicted.getHistoricalY(0, h) + offY - r.top) / z).toFloat()); extra.add(pts[pts.size - 1])
            }
            extra.add((predicted.x + offX - r.left) / z); extra.add(((predicted.y + offY - r.top) / z).toFloat()); extra.add(pts[pts.size - 1])
            pts += extra.toArray()
            predicted.recycle()
        }
        activePath = if (inkTool == Tool.HIGHLIGHTER) InkGeometry.centerline(pts) else InkGeometry.outline(pts, penWidth)
        invalidate()
    }

    private fun flattenPressure(points: FloatArray) = points.copyOf().also { for (i in 2 until it.size step 3) it[i] = 1f }

    fun undo() { clearPicked(); val p = ink.undo(); if (p >= 0) { notifyInk(); invalidate() } }
    fun redo() { clearPicked(); val p = ink.redo(); if (p >= 0) { notifyInk(); invalidate() } }
    private fun notifyInk() = callbacks.onInkChanged(ink.canUndo, ink.canRedo)

    /** (page, x, y) in page points under a view point, or null outside the pages. */
    private fun locate(vx: Float, vy: Float): Triple<Int, Float, Float>? {
        if (rects.isEmpty()) return null
        val cx = vx + offX; val cy = vy + offY
        val i = pageAtY(cy)
        val r = rects[i]
        if (!r.contains(cx, cy)) return null
        return Triple(i, (cx - r.left) / ps(i), ((cy - r.top) / ps(i)).toFloat())
    }

    private fun followLink(link: LinkInfo) {
        if (link.uri != null) {
            runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(link.uri)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
        } else if (link.page >= 0) goToPage(link.page, link.y)
    }

    // ================================================================== selection

    private fun extendSelection(vx_: Float, vy_: Float) {
        if (rects.isEmpty()) return
        val vx = vx_ + if (gripDragging) gripDx else 0f
        val vy = vy_ + if (gripDragging) gripDy else 0f
        val cy = vy + offY
        val i = pageAtY(cy)
        val t = texts[i] ?: return
        val idx = t.nearest((vx + offX - rects[i].left) / ps(i), ((cy - rects[i].top) / ps(i)).toFloat()) ?: return
        if (selFocus != (i to idx)) { selFocus = i to idx; invalidate() }
    }

    private fun ordered(): Pair<Pair<Int, Int>, Pair<Int, Int>>? {
        val a = selAnchor ?: return null; val b = selFocus ?: return null
        return if (a.first < b.first || (a.first == b.first && a.second <= b.second)) a to b else b to a
    }

    private fun rangeOn(page: Int): Pair<Int, Int>? {
        val (a, b) = ordered() ?: return null
        if (page !in a.first..b.first) return null
        val t = texts[page] ?: return null
        if (t.size == 0) return null
        return (if (page == a.first) a.second else 0) to (if (page == b.first) b.second else t.size - 1)
    }

    private fun selectionRects(page: Int): List<RectF>? = rangeOn(page)?.let { (lo, hi) -> texts[page]!!.rects(lo, hi) }

    fun selectedText(): String {
        val (a, b) = ordered() ?: return ""
        return (a.first..b.first).mapNotNull { p -> rangeOn(p)?.let { (lo, hi) -> texts[p]!!.text(lo, hi) } }.joinToString("\n\n")
    }

    private fun reportSelection() {
        val (a, b) = ordered() ?: return callbacks.onSelection(null, null)
        selBoxes = (a.first..b.first).mapNotNull { p ->
            selectionRects(p)?.takeIf { it.isNotEmpty() }?.let { rs -> p to RectF(rs[0]).also { box -> rs.forEach { box.union(it) } } }
        }
        callbacks.onSelection(selectedText(), selectionBox() ?: return)
    }

    /** One box around the selected text, where it is on screen now. */
    private fun selectionBox(): RectF? {
        var box: RectF? = null
        for ((p, r) in selBoxes) {
            if (p >= rects.size) continue
            val z = ps(p)
            val s = RectF(rects[p].left + r.left * z - offX, (rects[p].top + r.top * z - offY).toFloat(),
                rects[p].left + r.right * z - offX, (rects[p].top + r.bottom * z - offY).toFloat())
            if (box == null) box = s else box.union(s)
        }
        return box
    }

    // ---- grips: a slim bar with a round knob at each end of the selection; drag one to move that end

    private class Grip(val x: Float, val top: Float, val bottom: Float, val knobY: Float, val aimX: Float, val aimY: Float)

    /** Where the grip for the start (0) or end (1) of the selection is, in view coordinates. */
    private fun grip(end: Int): Grip? {
        if (selecting && !gripDragging) return null           // not while the first long-press drag is still going
        val (a, b) = ordered() ?: return null
        val (page, idx) = if (end == 0) a else b
        val t = texts[page] ?: return null
        if (idx !in 0 until t.size || page >= rects.size) return null
        val box = t.charBox(idx)
        val r = rects[page]
        val z = ps(page)
        val x = r.left + (if (end == 0) box.left else box.right) * z - offX
        val top = (r.top + box.top * z - offY).toFloat()
        val bottom = (r.top + box.bottom * z - offY).toFloat()
        if (bottom < -40 * density || top > height + 40 * density) return null
        val knobR = GRIP_KNOB_DP * density
        return Grip(x, top, bottom, if (end == 0) top - knobR else bottom + knobR,
            r.left + box.centerX() * z - offX, (r.top + box.centerY() * z - offY).toFloat())
    }

    private fun drawGrips(c: Canvas) {
        if (selAnchor == null) return
        val knobR = GRIP_KNOB_DP * density
        val color = androidx.core.graphics.ColorUtils.blendARGB(app.reed.ui.Reed.ink.toArgb(), Color.BLACK, 0.12f)
        for (end in 0..1) {
            val g = grip(end) ?: continue
            gripPaint.style = Paint.Style.STROKE; gripPaint.strokeWidth = 2 * density; gripPaint.color = color
            c.drawLine(g.x, g.top, g.x, g.bottom, gripPaint)
            gripPaint.style = Paint.Style.FILL; gripPaint.color = Color.argb(50, 0, 0, 0)
            c.drawCircle(g.x, g.knobY + density, knobR + 1.5f * density, gripPaint)          // soft shadow
            gripPaint.color = color
            c.drawCircle(g.x, g.knobY, knobR, gripPaint)
            gripPaint.style = Paint.Style.STROKE; gripPaint.strokeWidth = 1.8f * density; gripPaint.color = Color.argb(235, 255, 255, 255)
            c.drawCircle(g.x, g.knobY, knobR, gripPaint)
        }
    }

    /** Which grip (0 start, 1 end) a touch at (x, y) lands on: the knob, generously, or the bar. */
    private fun gripAt(x: Float, y: Float): Int? {
        for (end in intArrayOf(1, 0)) {
            val g = grip(end) ?: continue
            if (hypot(x - g.x, y - g.knobY) <= GRIP_TOUCH_DP * density) return end
            if (abs(x - g.x) <= 12 * density && y in g.top..g.bottom) return end
        }
        return null
    }

    private var gripDragging = false
    private var gripDx = 0f
    private var gripDy = 0f

    /** A finger (or the pen) went down on a grip: from now on it moves that end; the other end stays. */
    private fun startGripDrag(end: Int, x: Float, y: Float) {
        val g = grip(end) ?: return
        val (a, b) = ordered() ?: return
        if (end == 0) { selAnchor = b; selFocus = a } else { selAnchor = a; selFocus = b }
        gripDx = g.aimX - x; gripDy = g.aimY - y
        gripDragging = true
        callbacks.onSelection(null, null)             // the copy bar steps aside while you drag
        invalidate()
    }

    // ---- for tests
    internal fun hasText(page: Int) = texts[page] != null
    internal fun pageOnScreen(page: Int) = rects[page].let { RectF(it.left - offX, (it.top - offY).toFloat(), it.right - offX, (it.bottom - offY).toFloat()) }
    internal fun charPoint(page: Int, idx: Int): android.graphics.PointF? {
        val t = texts[page] ?: return null
        val b = t.charBox(idx); val r = rects[page]
        return android.graphics.PointF(r.left + b.centerX() * ps(page) - offX, (r.top + b.centerY() * ps(page) - offY).toFloat())
    }
    internal fun gripKnob(end: Int): android.graphics.PointF? = grip(end)?.let { android.graphics.PointF(it.x, it.knobY) }
    internal fun pageText(page: Int): String? = texts[page]?.let { it.text(0, it.size - 1) }

    fun clearSelection() {
        if (selAnchor == null) return
        selAnchor = null; selFocus = null; selecting = false; gripDragging = false
        callbacks.onSelection(null, null)
        invalidate()
    }

    /** Turn the current selection into a text highlight. */
    fun highlightSelection(color: Int) {
        val (a, b) = ordered() ?: return
        for (p in a.first..b.first) {
            val (lo, hi) = rangeOn(p) ?: continue
            ink.addMark(p, TextMark(color, texts[p]!!.rects(lo, hi), texts[p]!!.text(lo, hi)))
        }
        notifyInk()
        clearSelection()
    }

    // ================================================================== picking up pen ink (to move or delete it)

    /** Pen strokes and typed text right under a view point: picked up. False if there's none there. */
    private fun pickAt(vx: Float, vy: Float): Boolean {
        val (i, x, y) = locate(vx, vy) ?: return false
        val page = ink.pages[i] ?: return false
        val r = PICK_DP * density / ps(i)
        val strokes = page.strokes.filter { it.tool == Tool.PEN && InkGeometry.hits(it, x, y, r) }    // (not highlighter: that's over text you may want to select)
        val texts = page.texts.filter { it.contains(x, y, r) }
        if (strokes.isEmpty() && texts.isEmpty()) return false
        pick(Picked(i, strokes, texts))
        return true
    }

    private fun startLasso(vx: Float, vy: Float) {
        clearSelection(); clearPicked()
        lassoPage = pageAtY(vy + offY)
        lasso = FloatArrayList().apply { add(vx); add(vy) }
        invalidate()
    }

    /** The lasso closes: everything it touched (on the page where it began) is picked up. */
    private fun finishLasso() {
        val pts = lasso?.toArray() ?: return
        lasso = null
        invalidate()
        val r = rects.getOrNull(lassoPage) ?: return
        var len = 0f
        for (k in 2 until pts.size step 2) len += hypot(pts[k] - pts[k - 2], pts[k + 1] - pts[k - 1])
        if (len < 24 * density) return                     // it hardly moved: nothing was drawn round
        val z = ps(lassoPage)
        val outline = FloatArray(pts.size) { k -> if (k % 2 == 0) (pts[k] + offX - r.left) / z else ((pts[k] + offY - r.top) / z).toFloat() }
        val page = ink.pages[lassoPage] ?: return
        // anything it touches: any part inside the loop, or the loop's own line running over it
        val touch = 4 * density / z
        fun onLine(hit: (Float, Float) -> Boolean) = (outline.indices step 2).any { hit(outline[it], outline[it + 1]) }
        val strokes = page.strokes.filter { s ->
            (s.points.indices step 3).any { InkGeometry.inside(outline, s.points[it], s.points[it + 1]) } ||
                onLine { x, y -> InkGeometry.hits(s, x, y, touch) }
        }
        val texts = page.texts.filter { t ->
            val b = t.bounds
            listOf(b.centerX() to b.centerY(), b.left to b.top, b.right to b.top, b.right to b.bottom, b.left to b.bottom)
                .any { (x, y) -> InkGeometry.inside(outline, x, y) } || onLine { x, y -> t.contains(x, y, touch) }
        }
        if (strokes.isNotEmpty() || texts.isNotEmpty()) pick(Picked(lassoPage, strokes, texts))
    }

    private fun pick(p: Picked) {
        clearSelection()
        picked = p; moving = false; drag.reset()
        reportPicked()
        invalidate()
    }

    private fun reportPicked() = callbacks.onInkPicked(if (moving) null else pickedBox())

    /** Is a view point on the picked ink (its box, with a little room)? */
    private fun onPicked(vx: Float, vy: Float): Boolean {
        val box = pickedBox() ?: return false
        val pad = 10 * density
        return vx in box.left - pad..box.right + pad && vy in box.top - pad..box.bottom + pad
    }

    /** The picked ink's upright box, in page points (before any drag): a new one, free to change. */
    private fun pickedContent(): RectF? {
        val p = picked ?: return null
        val all = p.strokes.map { it.bounds } + p.texts.map { it.bounds }
        return if (all.isEmpty()) null else RectF(all[0]).apply { all.forEach { union(it) } }
    }

    private fun toScreen(page: Int, x: Float, y: Float) = PointF(rects[page].left + x * ps(page) - offX, (rects[page].top + y * ps(page) - offY).toFloat())
    private fun toPage(page: Int, vx: Float, vy: Float) = PointF((vx + offX - rects[page].left) / ps(page), ((vy + offY - rects[page].top) / ps(page)).toFloat())

    /** One upright box round the picked ink, where it is on screen now (following a drag). */
    private fun pickedBox(): RectF? {
        val p = picked ?: return null
        if (p.page >= rects.size) return null
        val b = pickedContent() ?: return null
        drag.mapRect(b)
        val a = toScreen(p.page, b.left, b.top); val z = toScreen(p.page, b.right, b.bottom)
        return RectF(a.x, a.y, z.x, z.y)
    }

    /** The frame round the picked ink on screen: its corners (top-left, top-right, bottom-right, bottom-left), following a hold. */
    private fun frame(): List<PointF>? {
        val p = picked ?: return null
        if (p.page >= rects.size) return null
        val b = pickedContent() ?: return null
        val pad = 6 * density / ps(p.page)
        b.inset(-pad, -pad)
        val pts = floatArrayOf(b.left, b.top, b.right, b.top, b.right, b.bottom, b.left, b.bottom)
        drag.mapPoints(pts)
        return (0 until 4).map { toScreen(p.page, pts[2 * it], pts[2 * it + 1]) }
    }

    /** A finger (or the pen) takes hold of the picked ink, to move it (a second finger joining makes it a pinch). */
    private fun startDrag(id: Int, vx: Float, vy: Float) {
        val p = picked ?: return
        scroller.forceFinished(true)
        moving = true; pinching = false; dragged = false
        base.reset(); drag.reset()
        dragId = id; dragFrom = toPage(p.page, vx, vy); dragStart = PointF(vx, vy)
        reportPicked()                                       // the bar steps aside while it's held
    }

    private fun holdPicked(e: MotionEvent) {
        val p = picked ?: return
        when (e.actionMasked) {
            MotionEvent.ACTION_POINTER_DOWN -> if (!pinching) {
                val i = e.findPointerIndex(dragId); val j = e.actionIndex
                if (i < 0 || i == j) return
                base.set(drag)                               // whatever it's been moved by so far stays
                pinching = true; dragged = true
                pinchId = e.getPointerId(j)
                pinchA = toPage(p.page, e.getX(i), e.getY(i)); pinchB = toPage(p.page, e.getX(j), e.getY(j))
            }
            MotionEvent.ACTION_MOVE -> {
                val i = e.findPointerIndex(dragId)
                if (i < 0) return
                if (!pinching) {
                    if (!dragged && hypot(e.getX(i) - dragStart.x, e.getY(i) - dragStart.y) < ViewConfiguration.get(context).scaledTouchSlop) return
                    dragged = true
                    val at = toPage(p.page, e.getX(i), e.getY(i))
                    drag.set(base); drag.postTranslate(at.x - dragFrom.x, at.y - dragFrom.y)
                } else {
                    val j = e.findPointerIndex(pinchId)
                    if (j < 0) return
                    pinchTo(toPage(p.page, e.getX(i), e.getY(i)), toPage(p.page, e.getX(j), e.getY(j)))
                }
                invalidate()
            }
            MotionEvent.ACTION_POINTER_UP -> {
                // a finger lifts: what's been done stays, and a finger still down goes on moving it
                val gone = e.getPointerId(e.actionIndex)
                if (gone != dragId && !(pinching && gone == pinchId)) return
                val keep = (0 until e.pointerCount).firstOrNull { it != e.actionIndex && (!pinching || e.getPointerId(it) == if (gone == dragId) pinchId else dragId) }
                    ?: return
                base.set(drag); pinching = false
                dragId = e.getPointerId(keep); dragFrom = toPage(p.page, e.getX(keep), e.getY(keep))
            }
            MotionEvent.ACTION_UP -> dropPicked()
            MotionEvent.ACTION_CANCEL -> { moving = false; pinching = false; base.reset(); drag.reset(); reportPicked(); invalidate() }
        }
    }

    /** Two fingers now at a and b (page points): the picked ink grows, turns and moves with them. */
    private fun pinchTo(a: PointF, b: PointF) {
        val d0 = hypot(pinchB.x - pinchA.x, pinchB.y - pinchA.y)
        if (d0 < 1e-3f) return
        val v = FloatArray(9).also { base.getValues(it) }
        val baseScale = hypot(v[Matrix.MSCALE_X], v[Matrix.MSKEW_Y])
        val baseAngle = Math.toDegrees(atan2(v[Matrix.MSKEW_Y], v[Matrix.MSCALE_X]).toDouble()).toFloat()
        val content = pickedContent() ?: return
        val smallest = 3f / max(max(content.width(), content.height()) * baseScale, 0.1f)     // never smaller than a few points
        val k = (hypot(b.x - a.x, b.y - a.y) / d0).coerceIn(smallest, 20f / baseScale)
        var deg = Math.toDegrees((atan2(b.y - a.y, b.x - a.x) - atan2(pinchB.y - pinchA.y, pinchB.x - pinchA.x)).toDouble()).toFloat()
        val total = baseAngle + deg
        val straight = Math.round(total / 90f) * 90f
        if (abs(total - straight) < TURN_SNAP_DEG) deg += straight - total           // it settles upright or on its side
        val mx0 = (pinchA.x + pinchB.x) / 2; val my0 = (pinchA.y + pinchB.y) / 2
        drag.set(base)
        drag.postScale(k, k, mx0, my0)
        drag.postRotate(deg, mx0, my0)
        drag.postTranslate((a.x + b.x) / 2 - mx0, (a.y + b.y) / 2 - my0)
    }

    private fun dropPicked() {
        val p = picked
        moving = false; pinching = false
        if (p != null && dragged && !drag.isIdentity) {
            val (strokes, texts) = ink.transform(p.page, p.strokes, p.texts, drag)
            picked = Picked(p.page, strokes, texts)
            notifyInk()
        }
        base.reset(); drag.reset()
        reportPicked()
        invalidate()
    }

    fun deletePicked() {
        val p = picked ?: return
        ink.delete(p.page, p.strokes, p.texts)
        notifyInk()
        clearPicked()
    }

    fun clearPicked() {
        if (picked == null && lasso == null) return
        picked = null; lasso = null; moving = false; pinching = false; base.reset(); drag.reset()
        callbacks.onInkPicked(null)
        invalidate()
    }

    private fun drawPicked(c: Canvas) {
        val color = if (night) Color.rgb(232, 229, 222) else app.reed.ui.Reed.ink.toArgb()     // ink that shows on night pages too
        lasso?.let { l ->
            if (l.size < 4) return@let
            val path = Path().apply { moveTo(l[0], l[1]); for (k in 2 until l.size step 2) lineTo(l[k], l[k + 1]) }
            lassoFill.color = withAlpha(color, 34); c.drawPath(path, lassoFill)
            lassoPaint.color = color; c.drawPath(path, lassoPaint)
        }
        val f = frame() ?: return
        val path = Path().apply { moveTo(f[0].x, f[0].y); for (k in 1..3) lineTo(f[k].x, f[k].y); close() }
        lassoFill.color = withAlpha(color, 26); c.drawPath(path, lassoFill)
        lassoPaint.color = color; c.drawPath(path, lassoPaint)
    }

    // ---- for tests
    internal fun pickedOnScreen(): RectF? = pickedBox()

    // ================================================================== search

    fun hasSearch() = query.isNotEmpty()

    fun clearSearch() {
        if (query.isNotEmpty()) engine.cancelSearch()
        sid++
        query = ""; hits.clear(); curHit = null
        invalidate()
    }

    fun find(q: String, forward: Boolean = true) {
        val p = path ?: return
        if (q.isEmpty()) { clearSearch(); callbacks.onSearch(false, 0, 0); return }
        if (q != query) { clearSearch(); query = q }
        val start: Int
        val cur = curHit
        if (cur != null) {
            val k = cur.second + if (forward) 1 else -1
            if (k in hits[cur.first].orEmpty().indices) { curHit = cur.first to k; revealHit(); callbacks.onSearch(true, 0, 0); return }
            start = cur.first + if (forward) 1 else -1
        } else start = currentPage()
        sid++
        searchForward = forward
        engine.search(p, sid, q, Math.floorMod(start, sizes.size), forward)
    }

    override fun onSearch(sid: Int, page: Int, hits: List<RectF>?, checked: Int, total: Int, done: Boolean) {
        if (sid != this.sid) return
        if (!done) { callbacks.onSearch(null, checked, total); return }
        if (hits == null || page < 0) { curHit = null; invalidate(); callbacks.onSearch(false, checked, total); return }
        this.hits[page] = hits
        curHit = page to if (searchForward) 0 else hits.size - 1
        revealHit()
        callbacks.onSearch(true, checked, total)
    }

    private fun revealHit() {
        val (page, k) = curHit ?: return
        val h = hits[page]?.getOrNull(k) ?: return
        val r = rects[page]
        val top = r.top + h.top * ps(page)
        if (top < offY + 80 * density || top > offY + height - 120 * density) scrollTo(top - height / 3f, true)
        val left = r.left + h.left * ps(page)
        if (left < offX || left > offX + width - 40 * density) { offX = left - width / 3f; onScrolled() }
        invalidate()
    }

    companion object {
        const val BASE_PIXELS = 9_000_000f    // a page filling the tablet's width on its side: sharp in one go, without a second picture
        const val ERASER_RADIUS_DP = 10f
        const val MORPH_MS = 280L             // handwriting fading into typed text
        const val PALM_GUARD_MS = 150L        // a finger landing this soon after the pen (touching or hovering) is taken for a palm…
        const val PALM_SWIPE_DP = 16f         // …unless it moves this far up or down
        const val BAR_LINGER_MS = 1100L       // the scrollbar stays this long after the pages stop
        const val BAR_TOUCH_DP = 30           // width of the strip that grabs it (only while visible)
        const val MARKER_ALPHA = 110
        const val FLIP_MS = 280L              // ← / → glide to the next whole page this fast
        const val FINGER_TAP_MS = 300L        // a drawing finger down and up within this, hardly moving: a tap, not a dot
        const val FINGER_PRESSURE = 0.75f     // a finger's line: about the pen's nominal width (Ink.widthAt)
        const val GRIP_KNOB_DP = 7.5f         // the round knob at each end of selected text
        const val GRIP_TOUCH_DP = 24f         // how close a finger has to land to take hold of it
        const val PICK_DP = 10f               // how close to pen ink a long press picks it up
        const val TURN_SNAP_DEG = 4f          // picked ink turned this close to upright (or on its side) settles there
        val BACKDROP = Color.BLACK               // the pages always sit on black

        fun round3(v: Float) = (v * 1000).roundToInt() / 1000f
        fun withAlpha(color: Int, alpha: Int) = Color.argb(alpha, Color.red(color), Color.green(color), Color.blue(color))
    }
}

/** Growable float array without boxing (pen strokes have hundreds of samples). */
class FloatArrayList {
    private var data = FloatArray(96)
    var size = 0; private set
    fun add(v: Float) { if (size == data.size) data = data.copyOf(size * 2); data[size++] = v }
    operator fun get(i: Int) = data[i]
    operator fun set(i: Int, v: Float) { data[i] = v }
    fun toArray(): FloatArray = data.copyOf(size)
}
