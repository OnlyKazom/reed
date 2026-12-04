package app.reed.ui

import androidx.compose.foundation.layout.Box
import androidx.compose.material3.LocalTextStyle
import androidx.compose.runtime.Composable
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.ui.composed
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawWithCache
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.graphics.BlendMode
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ColorFilter
import androidx.compose.ui.graphics.Paint
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.graphics.drawscope.drawIntoCanvas
import androidx.compose.ui.graphics.drawscope.translate
import androidx.compose.ui.graphics.takeOrElse
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp

/*
 * Text in reed is white. In the reader it has a thin black outline, so it reads the same over any page (the user
 * likes the outlines there on the tablet); icons, check marks and lines get the same black edge. The library, menus
 * and dialogs are night boxes on the night sky, so their text is plain white: they set [LocalOutlined] to false.
 */

/** Whether text, icons and lines here get the thin black outline (the reader: yes; the night look: no). */
val LocalOutlined = compositionLocalOf { true }

/** How thick the black outline is. */
val OUTLINE = 0.75.dp

// 16 steps round a circle: the copies add up to a round, even edge (8 steps on a square made blocky corners)
private val AROUND = (0 until 16).map { k -> val a = k * Math.PI / 8; Math.cos(a).toFloat() to Math.sin(a).toFloat() }

/** Draws what's inside (icons, lines, a field's text) with a thin black outline round its shape: black copies of it
 *  all round, under it. Text itself uses [Text], which traces the letters' own outline instead. */
fun Modifier.outline(width: Dp = OUTLINE): Modifier = this.composed { if (LocalOutlined.current) Modifier.outlined(width) else Modifier }

private fun Modifier.outlined(width: Dp): Modifier = this.drawWithCache {
    val w = width.toPx()
    val black = Paint().apply { colorFilter = ColorFilter.tint(Color.Black, BlendMode.SrcIn) }
    onDrawWithContent {
        drawIntoCanvas { canvas ->
            canvas.saveLayer(Rect(-2 * w, -2 * w, size.width + 2 * w, size.height + 2 * w), black)
            for ((dx, dy) in AROUND) translate(dx * w, dy * w) { this@onDrawWithContent.drawContent() }
            canvas.restore()
        }
        drawContent()
    }
}

/** reed's Text: Material's, white (or [color]), with a smooth black outline traced round each letter (drawn first, the
 *  white text over it, so the outline shows [OUTLINE] wide outside the letters). Used everywhere instead of Material's own. */
@Composable
fun Text(
    text: String, modifier: Modifier = Modifier, color: Color = Color.Unspecified, fontSize: TextUnit = TextUnit.Unspecified,
    fontWeight: FontWeight? = null, fontFamily: FontFamily? = null, textAlign: TextAlign? = null,
    overflow: TextOverflow = TextOverflow.Clip, maxLines: Int = Int.MAX_VALUE, style: TextStyle = LocalTextStyle.current,
) {
    val fill = color.takeOrElse { style.color.takeOrElse { Reed.text } }
    if (!LocalOutlined.current) {
        androidx.compose.material3.Text(text, modifier, color = fill, fontSize = fontSize, fontWeight = fontWeight, fontFamily = fontFamily,
            textAlign = textAlign, overflow = overflow, maxLines = maxLines, style = style)
        return
    }
    val edge = Stroke(with(LocalDensity.current) { (OUTLINE * 2).toPx() }, join = StrokeJoin.Round, cap = StrokeCap.Round)
    // (both get the same room: a width given to the text, with textAlign, lays them out alike)
    Box(modifier, propagateMinConstraints = true) {
        androidx.compose.material3.Text(text, Modifier.clearAndSetSemantics {}, color = Color.Black.copy(alpha = fill.alpha), fontSize = fontSize, fontWeight = fontWeight,
            fontFamily = fontFamily, textAlign = textAlign, overflow = overflow, maxLines = maxLines, style = style.copy(drawStyle = edge))
        androidx.compose.material3.Text(text, color = fill, fontSize = fontSize, fontWeight = fontWeight, fontFamily = fontFamily,
            textAlign = textAlign, overflow = overflow, maxLines = maxLines, style = style)
    }
}
