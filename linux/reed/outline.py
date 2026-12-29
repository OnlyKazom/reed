"""Every text in reed is white. In the "night" look (see is_night: the library, the reader, menus and dialogs —
all of reed now) it's plain white on dark boxes, glass and sky; anywhere else it gets a thin black outline.

- text(): for what reed paints itself (file rows, folder cards, headers, tooltips…)
- Style: Qt's own widgets (labels, buttons, menus, dialogs) draw their text through it
- Field: line edits draw their text without asking the style, so the whole field is outlined as a picture
- line(): lines and marks (check marks, the column underline) in the same white-with-a-black-edge look
"""
import math
from functools import lru_cache

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (QColor, QFontMetrics, QFontMetricsF, QIcon, QPainter, QPainterPath, QPainterPathStroker, QPalette, QPen, QPixmap,
                           QRegion)
from PySide6.QtWidgets import (QAbstractSpinBox, QDialog, QLineEdit, QProxyStyle, QStyle, QStyleOptionMenuItem, QStyledItemDelegate,
                               QStyleOptionViewItem, QWidget)

from reed import theme

EDGE = 1.1                       # how far (px) the black outline reaches outside the letters
# 16 steps round a circle, for outlining a picture's shape (emoji, a field's text): the copies add up to a round edge
AROUND = [(math.cos(k * math.pi / 8), math.sin(k * math.pi / 8)) for k in range(16)]


def _has_emoji(s: str) -> bool:
    return any(ord(c) >= 0x1F000 or 0x2600 <= ord(c) < 0x27C0 for c in s)


def _silhouette(pm: QPixmap) -> QPixmap:
    """pm's shape in black."""
    out = QPixmap(pm)
    q = QPainter(out)
    q.setCompositionMode(QPainter.CompositionMode_SourceIn)
    q.fillRect(out.rect(), theme.OUTLINE)
    q.end()
    return out


def _around(p: QPainter, at: QPointF, sil: QPixmap):
    """Black copies of a shape round a circle EDGE px wide (smoothly placed between pixels): its outline."""
    p.save()
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    for dx, dy in AROUND:
        p.drawPixmap(at + QPointF(dx * EDGE, dy * EDGE), sil)
    p.restore()


def _right_to_left(s: str) -> bool:
    """Arabic or Hebrew in it: Qt orders mixed text in its own way, so its outline is taken from a picture of it."""
    return any(0x0590 <= ord(c) <= 0x08FF or 0xFB1D <= ord(c) <= 0xFEFF for c in s)


def _plain(s: str, flags) -> str:
    """s as it shows: '&' marks a shortcut letter in buttons and menus ('&&' is a real '&')."""
    if int(flags) & (int(Qt.TextShowMnemonic) | int(Qt.TextHideMnemonic)):
        return s.replace("&&", "\0").replace("&", "").replace("\0", "&")
    return s


def text(p: QPainter, rect, flags, s: str, color=None):
    """Draw s like p.drawText(rect, flags, s), white (or color) with a thin black outline traced round each letter
    (a rounded stroke under the text, so it's smooth at any size)."""
    if not s:
        return
    color = QColor(color if color is not None else theme.TEXT)
    dev = p.device()
    if isinstance(dev, QWidget) and is_night(dev):        # on the night sky / a night box: plain text, no outline
        p.save()
        p.setPen(color)
        p.drawText(QRectF(rect), flags, s)
        p.restore()
        return
    edge = QColor(theme.OUTLINE)
    edge.setAlphaF(color.alphaF())
    p.save()
    r = QRectF(rect)
    if not _has_emoji(s) and not _right_to_left(s) and "\n" not in s and not int(flags) & int(Qt.TextWordWrap):
        # one line: the letters' own outline, where Qt puts the text (baseline on a whole pixel, as Qt draws it)
        p.setPen(color)                    # (with no pen, as after painting a hover highlight, Qt says the text goes nowhere)
        box = p.boundingRect(r, int(flags), s)
        fm = QFontMetricsF(p.font())
        at = QPointF(round(box.left()), round(box.top() + fm.ascent()))      # where the baseline starts
        tf = p.transform()
        dev = p.device()
        dpr = dev.devicePixelRatioF() if dev is not None else 1.0
        if tf.isScaling() or tf.isRotating() or (tf.dx() * dpr) % 1 or (tf.dy() * dpr) % 1:
            path = QPainterPath()           # scaled or between pixels: trace it right here
            path.addText(at, p.font(), _plain(s, flags))
            p.setRenderHint(QPainter.Antialiasing)
            p.strokePath(path, QPen(edge, 2 * EDGE, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawText(rect, flags, s)
        else:                               # the usual case: a ready-made picture of it (tracing letters is slow)
            pm, offset = _word(p.font().key(), p.font(), s, int(flags) & MNEMONIC, color.rgba(), dpr)
            p.drawPixmap(at + offset, pm)
    else:
        # several lines, Arabic, or colour emoji (they ignore the pen): draw it once into a picture and outline its shape
        dev = p.device()
        dpr = dev.devicePixelRatioF() if dev is not None else 1.0
        pad = 2
        pm = QPixmap(max(1, round((r.width() + 2 * pad) * dpr)), max(1, round((r.height() + 2 * pad) * dpr)))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.transparent)
        q = QPainter(pm)
        q.setRenderHints(p.renderHints())
        q.setFont(p.font())
        q.setPen(color)
        q.drawText(QRectF(pad, pad, r.width(), r.height()), flags, s)
        q.end()
        at = r.topLeft() - QPointF(pad, pad)
        p.setOpacity(p.opacity() * edge.alphaF())
        _around(p, at, _silhouette(pm))
        p.drawPixmap(at, pm)
    p.restore()


MNEMONIC = int(Qt.TextShowMnemonic) | int(Qt.TextHideMnemonic)


@lru_cache(maxsize=2000)
def _word(font_key, font, s, mnemonic, rgba, dpr):
    """A picture of one line of outlined text (and where its top left goes, from the start of its baseline).
    Cached: the same names, titles and labels are painted over and over (and on every frame of an animation)."""
    color = QColor.fromRgba(rgba)
    edge = QColor(theme.OUTLINE)
    edge.setAlphaF(color.alphaF())
    path = QPainterPath()
    path.addText(QPointF(0, 0), font, _plain(s, mnemonic))
    fm = QFontMetricsF(font)
    box = path.boundingRect().united(QRectF(0, -fm.ascent(), fm.horizontalAdvance(s), fm.height()))
    box = box.adjusted(-EDGE - 2, -EDGE - 2, EDGE + 2, EDGE + 2)
    left, top = math.floor(box.left()), math.floor(box.top())
    pm = QPixmap(max(1, math.ceil((box.right() - left) * dpr)), max(1, math.ceil((box.bottom() - top) * dpr)))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    q = QPainter(pm)
    q.translate(-left, -top)
    q.setRenderHint(QPainter.Antialiasing)
    q.strokePath(path, QPen(edge, 2 * EDGE, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    q.setFont(font)
    q.setPen(color)
    q.drawText(QRectF(0, -fm.ascent(), box.right() + 100, fm.height() + 4), Qt.AlignLeft | Qt.AlignTop | mnemonic, s)
    q.end()
    return pm, QPointF(left, top)


def line(p: QPainter, path: QPainterPath, width: float, color=None, dash=None):
    """Stroke path white (or color), width px wide, with a thin black edge — like the text."""
    stroker = QPainterPathStroker()
    stroker.setWidth(width)
    stroker.setCapStyle(Qt.RoundCap)
    stroker.setJoinStyle(Qt.RoundJoin)
    if dash:
        stroker.setDashPattern(dash)
    shape = stroker.createStroke(path)
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.strokePath(shape, QPen(theme.OUTLINE, 1.6))
    p.fillPath(shape, QColor(color if color is not None else theme.TEXT))
    p.restore()


# ---------------------------------------------------------------------- Qt's own widgets

def is_night(w) -> bool:
    """Is w in the library's night look (inside something marked "night", or a dialog), not on the reader's paper?"""
    while w is not None:
        if w.property("night") or isinstance(w, QDialog):
            return True
        w = w.parentWidget()
    return False


class Style(QProxyStyle):
    """Fusion, with outlined text in labels, buttons and menus (menus are drawn here entirely: Qt draws their
    text without going through drawItemText)."""

    def drawItemText(self, p, rect, flags, pal, enabled, s, role=QPalette.NoRole):
        color = pal.brush(role).color() if role != QPalette.NoRole else p.pen().color()
        text(p, rect, flags, s, color)

    def polish(self, arg):
        if isinstance(arg, QLineEdit):
            global FIELD
            FIELD = FIELD or Field()
            arg.removeEventFilter(FIELD)               # (polished again when the stylesheet changes: once is enough)
            arg.installEventFilter(FIELD)
        return super().polish(arg)

    def drawPrimitive(self, el, opt, p, w=None):
        if el == QStyle.PE_FrameMenu:
            return
        if el == QStyle.PE_PanelMenu:
            if w is None or not w.property("reedMenu"):          # (reed's own menus paint themselves: frames.Menu)
                p.fillRect(opt.rect, theme.SHEET)
                p.setPen(theme.accent(0.22))
                p.drawRect(opt.rect.adjusted(0, 0, -1, -1))
            return
        super().drawPrimitive(el, opt, p, w)

    def sizeFromContents(self, ct, opt, size, w=None):
        if ct == QStyle.CT_MenuItem:
            if opt.menuItemType == QStyleOptionMenuItem.Separator:
                return QSize(size.width(), 11)
            extra = 12 + 22
            if opt.menuHasCheckableItems:
                extra += 22
            if opt.maxIconWidth:
                extra += opt.maxIconWidth + 6
            if "\t" in opt.text:
                extra += 28
            if opt.menuItemType == QStyleOptionMenuItem.SubMenu:
                extra += 12
            return QSize(size.width() + extra, max(size.height(), opt.fontMetrics.height()) + 12)
        return super().sizeFromContents(ct, opt, size, w)

    def drawControl(self, el, opt, p, w=None):
        if el == QStyle.CE_MenuItem:
            self._menu_item(opt, p, is_night(w))
            return
        if el == QStyle.CE_MenuEmptyArea:
            return
        super().drawControl(el, opt, p, w)

    def _menu_item(self, opt, p, night=False):
        r = QRectF(opt.rect)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        if opt.menuItemType == QStyleOptionMenuItem.Separator:
            y = round(r.center().y())
            p.fillRect(QRectF(r.left() + 8, y - 1, r.width() - 16, 3), QColor(0, 0, 0, 110))
            p.fillRect(QRectF(r.left() + 9, y, r.width() - 18, 1), QColor(255, 255, 255, 230))
            p.restore()
            return
        enabled = bool(opt.state & QStyle.State_Enabled)
        if enabled and opt.state & QStyle.State_Selected:
            path = QPainterPath()
            path.addRoundedRect(r, 6, 6)
            # hovered: a lighter wash on reed's night menus, a darker one on Qt's own paper ones
            p.fillPath(path, QColor(255, 255, 255, 26) if night else QColor(0, 0, 0, 46))
        left = r.left() + 12
        if opt.menuHasCheckableItems:
            if opt.checked:
                c = QPointF(left + 7, r.center().y())
                tick = QPainterPath(QPointF(c.x() - 5, c.y()))
                tick.lineTo(c.x() - 1.5, c.y() + 3.5)
                tick.lineTo(c.x() + 5, c.y() - 4)
                line(p, tick, 2.0)
            left += 22
        if opt.maxIconWidth:
            if not opt.icon.isNull():
                pm = opt.icon.pixmap(16, 16, QIcon.Normal if enabled else QIcon.Disabled)
                p.drawPixmap(QPointF(left, r.center().y() - 8), pm)
            left += opt.maxIconWidth + 6
        right = r.right() - (24 if opt.menuItemType == QStyleOptionMenuItem.SubMenu else 12)
        label, _, shortcut = opt.text.partition("\t")
        color = theme.TEXT if enabled else theme.TEXT_DIM
        p.setFont(opt.font)
        flags = Qt.AlignVCenter | Qt.TextHideMnemonic | Qt.TextSingleLine
        box = QRectF(left, r.top(), right - left, r.height())
        text(p, box, flags | Qt.AlignLeft, label, color)
        if shortcut:
            text(p, box, flags | Qt.AlignRight, shortcut, theme.TEXT_DIM)
        if opt.menuItemType == QStyleOptionMenuItem.SubMenu:
            text(p, QRectF(r.right() - 22, r.top(), 14, r.height()), Qt.AlignCenter, "›", color)
        p.restore()


class Field(QObject):
    """Line edits draw their text without asking the style, so their paint events come here: the field is drawn
    into a picture (just its text — the stylesheet leaves out its box), then painted on its box with a black copy
    of the picture's shape all round. (Not a QGraphicsEffect: those don't paint inside the reader's fading
    bars, which have one already.)"""

    def __init__(self):
        super().__init__()
        self._inside = set()

    def eventFilter(self, e, event):
        if event.type() != QEvent.Paint or id(e) in self._inside:
            return False
        p = QPainter(e)                    # (before render(): opened after it, it would paint nowhere)
        p.setRenderHint(QPainter.Antialiasing)
        dpr = e.devicePixelRatioF()
        pm = QPixmap(max(1, round(e.width() * dpr)), max(1, round(e.height() * dpr)))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.transparent)
        self._inside.add(id(e))
        try:
            e.render(pm, QPoint(), QRegion(), QWidget.RenderFlags(0))   # (its own paint event, let through)
        finally:
            self._inside.discard(id(e))
        if not isinstance(e.parentWidget(), QAbstractSpinBox):     # (a spin box draws its own box)
            box = QPainterPath()
            box.addRoundedRect(QRectF(e.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 9, 9)
            focus = e.hasFocus()
            if is_night(e):                                        # on the night sky / in a night box
                p.fillPath(box, QColor(0, 0, 0, 150 if focus else 120))
                p.strokePath(box, QPen(QColor(255, 255, 255, 170 if focus else 70), 1))
            else:
                p.fillPath(box, theme.accent(0.09 if focus else 0.06))
                p.strokePath(box, QPen(theme.accent(0.7 if focus else 0.22), 1))
        if not is_night(e):                                        # (night text has no outline)
            _around(p, QPointF(), _silhouette(pm))
        p.drawPixmap(QPoint(), pm)
        p.end()
        return True


FIELD = None


class Items(QStyledItemDelegate):
    """List and tree rows (the contents) with outlined text."""

    def paint(self, p, option, index):
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        s, opt.text = opt.text, ""
        style = opt.widget.style()
        style.drawControl(QStyle.CE_ItemViewItem, opt, p, opt.widget)
        r = QRectF(style.subElementRect(QStyle.SE_ItemViewItemText, opt, opt.widget)).adjusted(3, 0, -3, 0)
        p.save()
        p.setFont(opt.font)
        s = QFontMetrics(opt.font).elidedText(s, opt.textElideMode, int(r.width()))
        text(p, r, opt.displayAlignment | Qt.AlignVCenter | Qt.TextSingleLine, s, opt.palette.color(QPalette.Text))
        p.restore()
