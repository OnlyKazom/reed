"""reed.outline: white text with its black outline in the right place (no library, settings or files involved)."""
import os
import sys
import unittest

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import QApplication

from reed import outline, theme

app = QApplication.instance() or QApplication([])
theme.apply(app)


def dark_columns(pm):
    """The x positions where the outline (near-black pixels) shows."""
    img = pm.toImage()
    return {x for x in range(img.width()) for y in range(img.height()) if img.pixelColor(x, y).lightness() < 40}


class OutlineTest(unittest.TestCase):
    def draw(self, before):
        pm = QPixmap(300, 46)
        pm.fill(theme.PAPER)
        p = QPainter(pm)
        before(p)
        outline.text(p, QRectF(150, 0, 140, 46), Qt.AlignLeft | Qt.AlignVCenter, "growth")
        p.end()
        return dark_columns(pm)

    def test_the_outline_goes_round_the_text_even_after_a_highlight_with_no_pen(self):
        def hover(p):                       # a file row's hover highlight: no pen, a wash
            p.setPen(Qt.NoPen)
            p.setBrush(theme.accent(0.09))
            p.drawRoundedRect(QRectF(0, 0, 300, 46), 8, 8)
        plain = self.draw(lambda p: None)
        hovered = self.draw(hover)
        self.assertTrue(plain and min(plain) >= 147, "the outline is round the text, not elsewhere")
        self.assertEqual(plain, hovered, "…and stays there on hover")


if __name__ == "__main__":
    unittest.main()
