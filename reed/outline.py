"""Every text in reed is white with a thin black outline, so it reads the same on paper, on glass and on any
background picture — nothing changes colour with what's behind it.

- text(): for what reed paints itself (file rows, folder cards, headers, tooltips…)
- Style: Qt's own widgets (labels, buttons, menus, dialogs) draw their text through it
- Field: line edits draw their text without asking the style, so the whole field is outlined as a picture
- line(): lines and marks (check marks, the column underline) in the same white-with-a-black-edge look
"""
from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (QColor, QFontMetrics, QIcon, QPainter, QPainterPath, QPainterPathStroker, QPalette, QPen, QPixmap,
                           QRegion)
from PySide6.QtWidgets import (QAbstractSpinBox, QLineEdit, QProxyStyle, QStyle, QStyleOptionMenuItem, QStyledItemDelegate,
                               QStyleOptionViewItem, QWidget)

from reed import theme

AROUND = [(dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy]     # the outline: 1 px all round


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


def text(p: QPainter, rect, flags, s: str, color=None):
    """Draw s like p.drawText(rect, flags, s), white (or color) with a thin black outline."""
    if not s:
        return
    color = QColor(color if color is not None else theme.TEXT)
    edge = QColor(theme.OUTLINE)
    edge.setAlphaF(color.alphaF())
    p.save()
    if _has_emoji(s):
        # colour emoji ignore the pen: draw it once into a picture and outline the picture's shape
        r = QRectF(rect)
        dev = p.device()
        dpr = dev.devicePixelRatioF() if dev is not None else 1.0
        pm = QPixmap(max(1, round((r.width() + 2) * dpr)), max(1, round((r.height() + 2) * dpr)))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.transparent)
        q = QPainter(pm)
        q.setRenderHints(p.renderHints())
        q.setFont(p.font())
        q.setPen(color)
        q.drawText(QRectF(1, 1, r.width(), r.height()), flags, s)
        q.end()
        sil = _silhouette(pm)
        at = r.topLeft() - QPointF(1, 1)
        p.setOpacity(p.opacity() * edge.alphaF())
        for dx, dy in AROUND:
            p.drawPixmap(at + QPointF(dx, dy), sil)
        p.drawPixmap(at, pm)
    else:
        p.setPen(edge)
        for dx, dy in AROUND:
            p.drawText(rect.translated(dx, dy), flags, s)
        p.setPen(color)
        p.drawText(rect, flags, s)
    p.restore()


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
            self._menu_item(opt, p)
            return
        if el == QStyle.CE_MenuEmptyArea:
            return
        super().drawControl(el, opt, p, w)

    def _menu_item(self, opt, p):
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
            p.fillPath(path, QColor(0, 0, 0, 46))               # hovered: a darker wash behind the white text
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
    of the picture's shape 1 px all round. (Not a QGraphicsEffect: those don't paint inside the reader's fading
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
            p.fillPath(box, theme.accent(0.09 if focus else 0.06))
            p.strokePath(box, QPen(theme.accent(0.7 if focus else 0.22), 1))
        sil = _silhouette(pm)
        for dx, dy in AROUND:
            p.drawPixmap(QPoint(dx, dy), sil)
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
