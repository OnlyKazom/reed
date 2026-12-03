package app.reed.ui

import androidx.compose.material3.LocalTextStyle
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawWithCache
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.graphics.BlendMode
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ColorFilter
import androidx.compose.ui.graphics.Paint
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
 * Every text in reed is white with a thin black outline, so it reads the same on paper, on glass and on any
 * background picture: nothing changes colour with what's behind it (as desktop reed's reed/outline.py).
 * Icons, check marks and lines get the same black edge.
 */

/** How thick the black outline is. */
val OUTLINE = 0.75.dp

private val AROUND = listOf(-1 to -1, 0 to -1, 1 to -1, -1 to 0, 1 to 0, -1 to 1, 0 to 1, 1 to 1)

/** Draws what's inside with a thin black outline round its shape (a black copy of it all round, under it). */
fun Modifier.outline(width: Dp = OUTLINE): Modifier = this.drawWithCache {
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

/** reed's Text: Material's, white (or [color]) with the black outline. Used everywhere instead of Material's own. */
@Composable
fun Text(
    text: String, modifier: Modifier = Modifier, color: Color = Color.Unspecified, fontSize: TextUnit = TextUnit.Unspecified,
    fontWeight: FontWeight? = null, fontFamily: FontFamily? = null, textAlign: TextAlign? = null,
    overflow: TextOverflow = TextOverflow.Clip, maxLines: Int = Int.MAX_VALUE, style: TextStyle = LocalTextStyle.current,
) = androidx.compose.material3.Text(
    text, modifier.outline(), color = color.takeOrElse { style.color.takeOrElse { Reed.text } }, fontSize = fontSize,
    fontWeight = fontWeight, fontFamily = fontFamily, textAlign = textAlign, overflow = overflow, maxLines = maxLines, style = style,
)
