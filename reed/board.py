"""A folder's columns as boxes on the star map (reed.starmap): each box holds the column's groups and numbered
files, all rearrangeable by drag and drop. FolderBoxes looks after one open star's boxes."""
import json
import os

from PySide6.QtCore import (QEvent, QMimeData, QObject, QPoint, QPointF, QRect, QRectF, Qt, QTimer,
                            QUrl, QVariantAnimation, Signal)
from PySide6.QtGui import (QColor, QDesktopServices, QDrag, QFont, QFontMetrics, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap)
from PySide6.QtWidgets import (QApplication, QFrame, QInputDialog, QLabel, QMessageBox,
                               QSpacerItem, QVBoxLayout, QWidget)

from reed import anim, outline, theme
from reed.formats import display_name, is_supported
from reed.frames import Menu, paint_box
from reed.thumbs import paint_thumb

MIME = "application/x-reed-item"
ROW_H = 30            # boxes are compact (small next to the stars): zoom in to read them bigger
BOX_W = 240           # a column's box is this wide, unless you dragged its right edge…
MIN_BOX_W = 160       # …which can make it this narrow…
MAX_BOX_W = 640       # …or this wide
HEADER_H = 24
FONT_SCALE = 0.86     # text in the boxes, against the app's usual size
ROW_CHECK_W = 26      # the check-mark spot at the right end of a file row in a box
HOVER = QColor(255, 255, 255, 20)      # what's under the pointer, on the dark boxes
# Sizes here are a box's own (at 100 %). Boxes are made at the map's zoom (FolderBoxes.scale): their widgets are
# that much bigger or smaller (fit()) and paint through a painter scaled to match (_scaled), so they work at any zoom.


def _scaled(w: QWidget, s: float):
    """A painter for w working in the box's own sizes, and w's rectangle in them."""
    p = QPainter(w)
    p.scale(s, s)
    return p, QRectF(0, 0, w.width() / s, w.height() / s)


def make_mime(payload: dict) -> QMimeData:
    md = QMimeData()
    md.setData(MIME, json.dumps(payload).encode())
    if payload.get("kind") == "file":
        md.setUrls([QUrl.fromLocalFile(payload["path"])])
    return md


def read_mime(md: QMimeData):
    """Drag payload: our own items, or files dropped from a file manager as {"kind": "files"}."""
    if md.hasFormat(MIME):
        try:
            return json.loads(bytes(md.data(MIME)).decode())
        except ValueError:
            return None
    if md.hasUrls():
        paths = [u.toLocalFile() for u in md.urls() if u.isLocalFile() and is_supported(u.toLocalFile())]
        if paths:
            return {"kind": "files", "paths": paths}
    return None


def drag_pixmap(widget: QWidget) -> QPixmap:
    src = widget.grab()
    pm = QPixmap(src.size())
    pm.setDevicePixelRatio(src.devicePixelRatio())
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setOpacity(0.85)
    p.drawPixmap(0, 0, src)
    p.end()
    return pm


class InAppDrag(QObject):
    """A drag that stays inside reed's window: a picture of the item follows the pointer, and the mouse wheel
    keeps scrolling (during a system drag Wayland sends no wheel events at all). Leaving the window turns it
    into a system drag, so things can still be dropped into other apps.

    Drop targets are widgets with drag_over(payload, pos) -> bool, drag_off() and drop_action(payload, pos)
    -> a callable or None (ColumnWidget, StarMap). The host is whoever started it (it has _dragging / _deferred).
    InAppDrag.current is the drag going on (the map moves when you hold it near an edge, then asks it again)."""
    current = None

    def __init__(self, host, widget, payload, hotspot, actions):
        super().__init__(host)
        self.host, self.source, self.payload, self.hotspot, self.actions = host, widget, payload, hotspot, actions
        self.win = widget.window()
        self.pixmap = drag_pixmap(widget)
        self.ghost = QLabel(self.win)
        self.ghost.setPixmap(self.pixmap)
        self.ghost.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.ghost.adjustSize()
        self.target = None
        self.local = widget.mapTo(self.win, hotspot)          # the pointer, in window coordinates
        self._refresh = QTimer(self, singleShot=True, interval=0)
        self._refresh.timeout.connect(lambda: self._move(self.local))
        host._dragging, host._deferred = True, None
        InAppDrag.current = self
        QApplication.instance().installEventFilter(self)
        QApplication.setOverrideCursor(Qt.ClosedHandCursor)
        self.ghost.show()
        self._move(self.local)

    def eventFilter(self, obj, event):
        t = event.type()
        if t == QEvent.MouseMove and not event.buttons() & Qt.LeftButton:
            self._end()                     # the button came up without reed being told: don't stick to the pointer
            return False
        if t == QEvent.ContextMenu:         # (a menu would take the release, and the drag would never end)
            return True
        if obj is self.source and t == QEvent.MouseMove:
            self._move(self.source.mapTo(self.win, event.position().toPoint()))
            return True
        if obj is self.source and t == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton:
            self._drop()
            return True
        if obj is self.source and t == QEvent.Hide:               # its box was rebuilt under it
            self._end()
        elif t == QEvent.Wheel:
            self._refresh.start()           # once the view has scrolled: what's under the pointer now
        elif t == QEvent.KeyPress and event.key() == Qt.Key_Escape:
            self._end()
            return True
        return False

    def _target_at(self, local):
        w = self.win.childAt(local)
        while w is not None and not hasattr(w, "drag_over"):
            w = w.parentWidget()
        return w

    def _move(self, local):
        self.local = local
        if not self.win.rect().contains(local):
            self._to_system_drag()
            return
        self.ghost.move(local - self.hotspot)
        self.ghost.raise_()
        target = self._target_at(local)
        if target is not self.target and self.target is not None:
            self.target.drag_off()
        self.target = target
        if target is not None:
            target.drag_over(self.payload, target.mapFrom(self.win, local))

    def _drop(self):
        target = self._target_at(self.local)
        action = target.drop_action(self.payload, target.mapFrom(self.win, self.local)) if target else None
        self._end()
        if action is not None:
            QTimer.singleShot(0, action)          # after this mouse event: the store change rebuilds the board

    def _end(self):
        if self.ghost is None:
            return
        if InAppDrag.current is self:
            InAppDrag.current = None
        QApplication.instance().removeEventFilter(self)
        QApplication.restoreOverrideCursor()
        self.ghost.hide()
        self.ghost.deleteLater()
        self.ghost = None
        if self.target is not None:
            self.target.drag_off()
        self.host._dragging = False
        self.deleteLater()

    def _to_system_drag(self):
        self._end()
        drag = QDrag(self.host)
        drag.setMimeData(make_mime(self.payload))
        drag.setPixmap(self.pixmap)
        drag.setHotSpot(self.hotspot)
        self.host._dragging = True
        drag.exec(self.actions)
        self.host._dragging = False
        # our own moves are applied only now that the drag is over: the store update rebuilds the board,
        # which must not happen while the dragged widget is still in use
        if self.host._deferred:
            action, self.host._deferred = self.host._deferred, None
            action()


class _Draggable(QWidget):
    """Starts a drag after the pointer moves a little; a plain click calls clicked()."""

    def __init__(self, board, parent=None):
        super().__init__(parent)
        self.board = board
        self._press = None
        self.setMouseTracking(True)
        self.setAttribute(Qt.WA_Hover)

    def payload(self):
        return None

    def clicked(self):
        pass

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._press = event.position().toPoint()

    def mouseMoveEvent(self, event):
        if self._press is not None and event.buttons() & Qt.LeftButton and \
                (event.position().toPoint() - self._press).manhattanLength() >= QApplication.startDragDistance():
            press, self._press = self._press, None
            payload = self.payload()
            if payload:
                self.board.start_drag(self, payload, press)

    def mouseReleaseEvent(self, event):
        if self._press is not None and event.button() == Qt.LeftButton:
            self._press = None
            self.clicked()

    def enterEvent(self, event):
        self.update()

    def leaveEvent(self, event):
        self.update()


CHECK_W = 34          # the check-mark spot at the right end of a row in the Recently opened list


def _tick(p, c, fraction=1.0, scale=1.0, alpha=1.0):
    pts = [(c.x() - 5.5, c.y() + 0.5), (c.x() - 1.5, c.y() + 4.5), (c.x() + 6, c.y() - 4.5)]
    part = anim.polyline_part(pts, fraction)
    if len(part) < 2:
        return
    p.save()
    p.translate(c)
    p.scale(scale, scale)
    p.translate(-c)
    p.setOpacity(p.opacity() * alpha)
    path = QPainterPath(QPointF(*part[0]))
    for pt in part[1:]:
        path.lineTo(*pt)
    outline.line(p, path, 2.2)
    p.restore()


def _ring(p, c, radius, width, alpha):
    path = QPainterPath()
    path.addEllipse(c, radius, radius)
    p.save()
    p.setOpacity(p.opacity() * alpha)
    outline.line(p, path, width)
    p.restore()


def paint_check(p: QPainter, r: QRectF, done: bool, hover: bool, path: str = None) -> bool:
    """A small check mark for files marked done; on hover an empty ring shows where to click to mark one.
    Just ticked, it draws itself in with a little pop and a ring bursting outward; unticked, it fades.
    Returns True while it's animating (the caller repaints)."""
    c = r.center()
    prog = anim.check_progress(path) if path else None
    if prog and prog[1] and done:
        t = prog[0]
        ring = anim.out_cubic(t)
        _ring(p, c, 6 + 11 * ring, 0.5 + 2.0 * (1 - ring), 0.6 * (1 - ring))
        pop = anim.out_back(min(1.0, t / 0.5))
        p.setPen(Qt.NoPen)
        p.setBrush(theme.accent_white(0.24 * (1 - max(0.0, (t - 0.55) / 0.45))))
        p.drawEllipse(c, 10 * pop, 10 * pop)
        _tick(p, c, anim.out_cubic((t - 0.06) / 0.5), 1 + 0.22 * (1 - anim.out_cubic(t / 0.7)))
        return True
    if prog and not prog[1] and not done:
        t = prog[0]
        _tick(p, c, 1.0, 1 - 0.35 * anim.out_cubic(t), 1 - anim.out_cubic(t))
        return True
    if done:
        _tick(p, c)
    elif hover:
        _ring(p, c, 7, 1.3, 0.8)
    return False


class FileRow(_Draggable):
    def __init__(self, board, path, number, ci, gi):
        super().__init__(board)
        self.path, self.number, self.ci, self.gi = path, number, ci, gi
        self.missing = not os.path.exists(path)
        self.done = board.is_done(path)
        self.fit()
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(path + ("\n(file not found)" if self.missing else ""))

    def fit(self):
        self.setFixedHeight(round(ROW_H * self.board.scale))

    def payload(self):
        return {"kind": "file", "folder": self.board.fid, "path": self.path}

    def mousePressEvent(self, event):
        self._press_x = event.position().x()
        super().mousePressEvent(event)

    def clicked(self):
        if getattr(self, "_press_x", 0) >= self.width() - (ROW_CHECK_W + 4) * self.board.scale:
            self.board.doneToggled.emit(self.path)        # the check-mark spot
        else:
            self.board.open_file(self.path)

    def contextMenuEvent(self, event):
        self.board.file_menu(self, event.globalPos())

    def paintEvent(self, event):
        p, r = _scaled(self, self.board.scale)
        p.setRenderHint(QPainter.Antialiasing)
        if self.underMouse():
            p.setPen(Qt.NoPen)
            p.setBrush(HOVER)
            p.drawRoundedRect(r.adjusted(0, 1, 0, -1), 8, 8)
        fm = QFontMetrics(self.font())
        num_w = 20
        outline.text(p, QRectF(0, 0, num_w, r.height()), Qt.AlignRight | Qt.AlignVCenter, f"{self.number}", theme.TEXT_DIM)
        paint_thumb(p, QRectF(num_w + 8, 3, 16, r.height() - 6), self.board.thumbs.get(self.path))
        right = r.width() - ROW_CHECK_W - 4
        if paint_check(p, QRectF(right, 0, ROW_CHECK_W, r.height()), self.done, self.underMouse(), self.path):
            QTimer.singleShot(16, self.update)
        right -= 4
        x = num_w + 8 + 16 + 8
        font = QFont(self.font())
        font.setStrikeOut(self.missing)
        p.setFont(font)
        name = fm.elidedText(display_name(self.path), Qt.ElideRight, int(right - x))
        outline.text(p, QRectF(x, 0, right - x, r.height()), Qt.AlignLeft | Qt.AlignVCenter, name,
                     theme.TEXT_DIM if self.missing else theme.TEXT)


class GroupHeader(_Draggable):
    BAR_H = 5           # the done bar under the name, across the group
    BAR_ROOM = 9        # the room it takes (bar + gap below)

    def __init__(self, board, ci, gi, title, count, color, done=0, gid=None):
        super().__init__(board)
        self.ci, self.gi, self.title, self.count, self.color = ci, gi, title, count, color
        self.done, self.gid = done, gid
        self.setCursor(Qt.OpenHandCursor)
        self.setToolTip("Drag to move this group · double-click to rename")
        # the progress bar under the name: how much of the group is marked done. The header opens out to make
        # room for it with the first finished file, then it fills smoothly; where it was is remembered across
        # the board's rebuilds (anim.bars).
        target = (done / count if count else 0.0, 1.0 if done else 0.0)
        start = anim.bars.get(gid, (0.0, 0.0))
        self._fill, self._vis = start
        self._fit_height()
        if start != target:
            a = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=760)
            a.valueChanged.connect(lambda v, s=start, e=target: self._bar_step(v, s, e))
            a.start()
        else:
            anim.bars[gid] = target

    def _bar_step(self, v, start, end):
        (f0, v0), (f1, v1) = start, end
        if v1 > v0:                       # appearing: open out, then fill
            vis, fill = anim.out_cubic(v / 0.4), anim.out_cubic((v - 0.22) / 0.78)
        elif v1 < v0:                     # all unticked: empty, then slide out
            fill, vis = anim.out_cubic(v / 0.6), anim.out_cubic((v - 0.45) / 0.55)
        else:
            vis, fill = 1.0, anim.out_cubic(v)
        self._vis = anim.lerp(v0, v1, vis)
        self._fill = anim.lerp(f0, f1, fill)
        anim.bars[self.gid] = (self._fill, self._vis) if v < 1 else end
        self._fit_height()
        self.update()

    def _fit_height(self):
        h = round((HEADER_H + self.BAR_ROOM * max(0.0, min(1.0, self._vis))) * self.board.scale)
        if h != self.height():
            self.setFixedHeight(h)

    fit = _fit_height

    def payload(self):
        return {"kind": "group", "folder": self.board.fid, "ci": self.ci, "gi": self.gi}

    def mouseDoubleClickEvent(self, event):
        self.board.rename_group(self.ci, self.gi)

    def contextMenuEvent(self, event):
        self.board.group_menu(self.ci, self.gi, event.globalPos())

    def paintEvent(self, event):
        p, r = _scaled(self, self.board.scale)
        p.setRenderHint(QPainter.Antialiasing)
        if self.underMouse():
            p.setPen(Qt.NoPen)
            p.setBrush(HOVER)
            p.drawRoundedRect(r, 8, 8)
        font = QFont(self.font())
        font.setBold(True)
        font.setPointSizeF(font.pointSizeF() * 1.08)
        p.setFont(font)
        fm = QFontMetrics(font)
        top = QRectF(0, 0, r.width(), HEADER_H)          # the name and the count; the bar goes below
        title = fm.elidedText(self.title, Qt.ElideRight, int(r.width() - 50))
        outline.text(p, top.adjusted(8, 0, 0, 0), Qt.AlignLeft | Qt.AlignVCenter, title)
        if self._vis > 0.01:
            p.setOpacity(min(1.0, self._vis))
            track = QRectF(8, HEADER_H - 2, r.width() - 16, self.BAR_H)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 56))                  # the track: a faint dark groove
            p.drawRoundedRect(track, 2.5, 2.5)
            if self._fill > 0.001:                           # what's done: white, edged in black like the text
                fill = QRectF(track.left(), track.top(), max(float(self.BAR_H), track.width() * min(1.0, self._fill)), track.height())
                grad = QLinearGradient(fill.topLeft(), fill.topRight())
                grad.setColorAt(0, QColor(255, 255, 255, 190))
                grad.setColorAt(1, QColor(255, 255, 255, 255 if self._fill >= 0.999 else 225))   # brighter once all done
                p.setPen(QPen(theme.OUTLINE, 1))
                p.setBrush(grad)
                p.drawRoundedRect(fill.adjusted(0.5, 0.5, -0.5, -0.5), 2.2, 2.2)
            p.setOpacity(1.0)
        p.setFont(self.font())
        outline.text(p, top.adjusted(0, 0, -8, 0), Qt.AlignRight | Qt.AlignVCenter,
                     f"{self.done}/{self.count}" if self.done else str(self.count), theme.TEXT_DIM)


class ColumnHeader(QWidget):
    """A box's name. Drag it to move the box around the map; double-click to rename."""

    def __init__(self, board, ci, title):
        super().__init__()
        self.board, self.ci, self.title = board, ci, title
        self._grab = None
        self._moving = False
        self.fit()
        self.setCursor(Qt.OpenHandCursor)
        self.setToolTip("Drag to move this box · double-click to rename")

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._grab, self._moving = event.globalPosition(), False

    def mouseMoveEvent(self, event):
        if self._grab is None or not event.buttons() & Qt.LeftButton:
            return
        d = event.globalPosition() - self._grab
        if not self._moving and d.manhattanLength() < QApplication.startDragDistance():
            return
        if not self._moving:
            self._moving = True
            self.setCursor(Qt.ClosedHandCursor)
        self._grab = event.globalPosition()
        self.board.map.move_box(self.parentWidget(), d)

    def mouseReleaseEvent(self, event):
        if self._grab is not None and event.button() == Qt.LeftButton:
            if self._moving:
                self.board.map.box_dropped(self.parentWidget())
                self.setCursor(Qt.OpenHandCursor)
            self._grab, self._moving = None, False

    def fit(self):
        self.setFixedHeight(round((HEADER_H + 4) * self.board.scale))

    def mouseDoubleClickEvent(self, event):
        self.board.rename_column(self.ci)

    def contextMenuEvent(self, event):
        self.board.column_menu(self.ci, event.globalPos())

    def paintEvent(self, event):
        p, whole = _scaled(self, self.board.scale)
        r = whole.adjusted(10, 0, -10, 0)
        font = QFont(self.font())
        font.setPointSizeF(font.pointSizeF() * 1.12)
        font.setWeight(QFont.DemiBold)
        p.setFont(font)
        outline.text(p, r, Qt.AlignLeft | Qt.AlignVCenter, self.title or f"Column {self.ci + 1}",
                     theme.TEXT if self.title else theme.TEXT_DIM)
        under = QPainterPath(QPointF(r.left(), whole.height() - 2))
        under.lineTo(r.right(), whole.height() - 2)
        outline.line(p, under, 1.0)


class EmptyHint(QWidget):
    def __init__(self, board, text):
        super().__init__()
        self.board, self.text = board, text
        self.fit()

    def fit(self):
        self.setFixedHeight(round((ROW_H + 8) * self.board.scale))

    def paintEvent(self, event):
        p, r = _scaled(self, self.board.scale)
        p.setRenderHint(QPainter.Antialiasing)
        r = r.adjusted(4, 4, -4, -4)
        box = QPainterPath()
        box.addRoundedRect(r, 8, 8)
        p.setOpacity(0.7)
        outline.line(p, box, 1.0, dash=[4, 3])
        p.setOpacity(1.0)
        outline.text(p, r, Qt.AlignCenter, self.text, theme.TEXT_DIM)


class GroupWidget(QWidget):
    def __init__(self, board, ci, gi, group, color, only_group):
        super().__init__()
        self.board, self.ci, self.gi = board, ci, gi
        self.rows = []
        lay = QVBoxLayout(self)
        lay.setSpacing(0)
        self.header = None
        if group["title"]:
            done = sum(1 for p in group["items"] if board.is_done(p))
            self.header = GroupHeader(board, ci, gi, group["title"], len(group["items"]), color, done, group.get("id"))
            lay.addWidget(self.header)
        for n, path in enumerate(group["items"], 1):
            row = FileRow(board, path, n, ci, gi)
            self.rows.append(row)
            lay.addWidget(row)
        self.hint = None
        if not group["items"]:
            self.hint = EmptyHint(board, "Drop files here" if only_group else "Empty group — drop files here")
            lay.addWidget(self.hint)
        self.fit()

    def fit(self):
        s = self.board.scale
        self.layout().setContentsMargins(round(3 * s), round(2 * s), round(3 * s), round(4 * s))
        for w in [self.header, self.hint] + self.rows:
            if w is not None:
                w.fit()

    def paintEvent(self, event):
        p, r = _scaled(self, self.board.scale)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 9))            # a group: a faint lighter patch in its box
        p.drawRoundedRect(r.adjusted(2, 1, -2, -1), 9, 9)


class ColumnGrip(QWidget):
    """The strip along a box's right edge: drag to make the box wider or narrower, double-click to reset it."""

    def __init__(self, column, board):
        super().__init__(column)
        self.column, self.board = column, board
        self._start = None
        self.setCursor(Qt.SizeHorCursor)
        self.setAttribute(Qt.WA_Hover)
        self.setToolTip("Drag to resize this box · double-click to make it fit again")

    def place(self):
        c, s = self.column, self.board.scale
        self.setGeometry(c.width() - round(9 * s), round(16 * s), round(9 * s), max(c.height() - round(32 * s), 10))
        self.raise_()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._start = (event.globalPosition().x(), self.column.base_w)

    def mouseMoveEvent(self, event):
        if self._start is not None:
            d = (event.globalPosition().x() - self._start[0]) / self.board.scale
            self.board.resize_column(self.column, round(self._start[1] + d))

    def mouseReleaseEvent(self, event):
        if self._start is not None:
            self._start = None
            self.board.resize_column(self.column, self.column.base_w, done=True)
            self.update()

    def mouseDoubleClickEvent(self, event):
        self._start = None
        self.board.reset_column(self.column)

    def event(self, event):
        if event.type() in (QEvent.HoverEnter, QEvent.HoverLeave):
            self.update()
        return super().event(event)

    def paintEvent(self, event):
        if not (self.underMouse() or self._start is not None):
            return
        p, r = _scaled(self, self.board.scale)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 230 if self._start is not None else 150))
        h = min(56.0, r.height())
        p.drawRoundedRect(QRectF(r.width() / 2 - 2, (r.height() - h) / 2, 4, h), 2, 2)


class AddGroup(QWidget):
    """“+  New group” at the bottom of a box."""
    TEXT = "+  New group"

    def __init__(self, board, ci):
        super().__init__()
        self.board, self.ci = board, ci
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover)

    def fit(self):
        fm, s = QFontMetrics(self.font()), self.board.scale
        self.setFixedSize(round((fm.horizontalAdvance(self.TEXT) + 20) * s), round((fm.height() + 12) * s))

    def event(self, event):
        if event.type() in (QEvent.HoverEnter, QEvent.HoverLeave):
            self.update()
        return super().event(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.board.new_group(self.ci)

    def paintEvent(self, event):
        p, r = _scaled(self, self.board.scale)
        p.setRenderHint(QPainter.Antialiasing)
        hover = self.underMouse()
        if hover:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 26))
            p.drawRoundedRect(r, 8, 8)
        outline.text(p, r, Qt.AlignCenter, self.TEXT, theme.TEXT if hover else theme.TEXT_DIM)


class ColumnWidget(QFrame):
    """One column of a folder: a box on the star map with the column's name, its groups and numbered files.
    Its height follows what's in it; it's a drop target for files and for groups of the same folder."""

    def __init__(self, board, ci, column, color, width, parent):
        super().__init__(parent)
        self.board, self.ci, self.col_id = board, ci, column["id"]
        small = QFont(self.font())                        # (before what's in it is made: they all take it on)
        small.setPointSizeF(small.pointSizeF() * FONT_SCALE)
        self.setFont(small)
        self.base_w = width                               # its width at 100 %
        self.grip = ColumnGrip(self, board)
        lay = QVBoxLayout(self)
        self.header = ColumnHeader(board, ci, column["title"])
        lay.addWidget(self.header)
        self._gap = QSpacerItem(0, 2)
        lay.addSpacerItem(self._gap)
        self.groups = []
        only = len(column["groups"]) == 1
        for gi, group in enumerate(column["groups"]):
            g = GroupWidget(board, ci, gi, group, color, only)
            self.groups.append(g)
            lay.addWidget(g)
        self.add = AddGroup(board, ci)
        lay.addWidget(self.add, 0, Qt.AlignLeft)
        self.indicator = QFrame(self, objectName="boxIndicator")
        self.indicator.hide()
        self.fit()

    def fit(self):
        """Sizes for the board's scale (the map's zoom)."""
        s = self.board.scale
        self.setFixedWidth(round(self.base_w * s))
        lay = self.layout()
        lay.setContentsMargins(round(8 * s), round(6 * s), round(8 * s), round(8 * s))
        lay.setSpacing(round(s))
        self._gap.changeSize(0, round(2 * s))
        for w in [self.header, self.add] + self.groups:
            w.fit()
        lay.invalidate()
        lay.activate()
        self.adjustSize()
        self.grip.place()

    def event(self, event):
        done = super().event(event)
        if event.type() == QEvent.LayoutRequest:     # what's in it changed (a group's done bar came): fit it
            before = self.size()
            self.adjustSize()
            if self.size() != before:
                self.board.map.box_resized(self)
            self.board.map.update()
        return done

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.grip.place()

    def contextMenuEvent(self, event):
        self.board.column_menu(self.ci, event.globalPos())

    def paintEvent(self, event):
        paint_box(*_scaled(self, self.board.scale))

    # drop target (InAppDrag, and system drags through the map)
    def drag_over(self, payload, pos) -> bool:
        return self.board.drag_over(self, payload, pos)

    def drag_off(self):
        self.board.drag_off(self)

    def drop_action(self, payload, pos):
        return self.board.drop_action(self, payload, pos)


class FolderBoxes(QObject):
    """One open star's boxes (a box per column), and what you can do in them: opening files, menus, renaming,
    deleting, resizing, drag and drop. The boxes live on the map; the map places, shows and animates them."""
    openRequested = Signal(str)
    renameRequested = Signal(str)
    doneToggled = Signal(str)
    deleted = Signal()           # something was moved to the trash (lets the view report failures)

    def __init__(self, starmap, fid, is_done, thumbs, settings):
        super().__init__(starmap)
        self.map, self.store, self.fid = starmap, starmap.store, fid
        self.is_done, self.thumbs, self.settings = is_done, thumbs, settings
        self.columns = []
        self.scale = 1.0                 # how big the boxes are made: the map's zoom when they were last fitted
        self._dragging = False
        self._deferred = None
        thumbs.ready.connect(self._thumb_ready)

    def set_scale(self, s):
        self.scale = s
        for col in self.columns:
            col.fit()

    # ------------------------------------------------------------------ building

    def rebuild(self):
        self.clear()
        folder = self.store.folder(self.fid)
        if folder is None:
            return
        for ci, col in enumerate(folder["columns"]):
            w = ColumnWidget(self, ci, col, folder["color"], self.width_of(col["id"]), self.map)
            w.hide()                              # the map shows it once it's in place
            self.columns.append(w)
        self.thumbs.request(self.store.files(folder))

    def clear(self):
        for w in self.columns:
            w.hide()
            w.deleteLater()
        self.columns = []

    def _thumb_ready(self, path):
        for col in self.columns:
            for g in col.groups:
                for row in g.rows:
                    if row.path == path:
                        row.update()

    # ------------------------------------------------------------------ box widths

    def width_of(self, col_id) -> int:
        """A width you gave this box by dragging its edge (remembered on this computer), or the usual one."""
        w = self.settings.value(f"box_width/{col_id}") if col_id else None
        return int(w) if w else BOX_W

    def resize_column(self, col, width, done=False):
        """width: at 100 %."""
        col.base_w = max(MIN_BOX_W, min(MAX_BOX_W, width))
        col.setFixedWidth(round(col.base_w * self.scale))
        self.map.update()
        if done:
            self.settings.setValue(f"box_width/{col.col_id}", col.base_w)
            self.map.box_resized(col)

    def reset_column(self, col):
        self.settings.remove(f"box_width/{col.col_id}")
        col.base_w = BOX_W
        col.setFixedWidth(round(BOX_W * self.scale))
        self.map.update()
        self.map.box_resized(col)

    # ------------------------------------------------------------------ actions

    def open_file(self, path):
        if os.path.exists(path):
            self.openRequested.emit(path)
            return
        if QMessageBox.question(self.map, "File not found",
                                f"“{display_name(path)}” isn't at\n{path}\nany more.\n\nRemove it from this folder?") \
                == QMessageBox.Yes:
            self.store.remove_file(self.fid, path)

    def _ask(self, title, label, text=""):
        value, ok = QInputDialog.getText(self.map, title, label, text=text)
        return value.strip() if ok else None

    def new_group(self, ci=0):
        title = self._ask("New group", "Group name:")
        if title:
            self.store.add_group(self.fid, ci, title)

    def rename_group(self, ci, gi):
        group = self.store.folder(self.fid)["columns"][ci]["groups"][gi]
        title = self._ask("Rename group", "Group name:", group["title"])
        if title is not None:
            self.store.rename_group(self.fid, ci, gi, title)

    def rename_column(self, ci):
        col = self.store.folder(self.fid)["columns"][ci]
        title = self._ask("Rename column", "Column name:", col["title"])
        if title is not None:
            self.store.rename_column(self.fid, ci, title)

    def sort_group(self, ci, gi):
        folder = self.store.folder(self.fid)
        items = folder["columns"][ci]["groups"][gi]["items"]
        items.sort(key=lambda p: display_name(p).lower())
        self.store.save()

    # ------------------------------------------------------------------ deleting (files go to the trash)

    def _confirm_delete(self, title, what, paths):
        n = len(paths)
        if n == 0:
            return True
        files = f"“{display_name(paths[0])}”" if n == 1 else f"its {n} files"
        msg = f"{what}\n\nThis moves {files} to the trash." if what else f"Move {files} to the trash?"
        return QMessageBox.question(self.map, title, msg) == QMessageBox.Yes

    def delete_file(self, path):
        if self._confirm_delete("Delete file", "", [path]):
            self.store.delete_file(self.fid, path)
            self.deleted.emit()

    def delete_group(self, ci, gi):
        group = self.store.folder(self.fid)["columns"][ci]["groups"][gi]
        if self._confirm_delete("Delete group", f"Delete the group “{group['title']}”?", group["items"]):
            self.store.delete_group(self.fid, ci, gi)
            self.deleted.emit()

    def delete_column(self, ci):
        col = self.store.folder(self.fid)["columns"][ci]
        items = [p for g in col["groups"] for p in g["items"]]
        name = col["title"] or f"Column {ci + 1}"
        if self._confirm_delete("Delete column", f"Delete the column “{name}”?", items):
            self.store.delete_column(self.fid, ci)
            self.deleted.emit()

    def file_menu(self, row: FileRow, pos):
        folder = self.store.folder(self.fid)
        menu = Menu(self.map)
        menu.addAction("Open", lambda: self.open_file(row.path))
        rename = menu.addAction("Rename file…", lambda: self.renameRequested.emit(row.path))
        rename.setEnabled(not row.missing)
        menu.addAction("Remove check mark" if row.done else "Mark as done", lambda: self.doneToggled.emit(row.path))
        move = menu.addMenu("Move to group")
        for ci, col in enumerate(folder["columns"]):
            for gi, group in enumerate(col["groups"]):
                label = group["title"] or "(untitled)"
                if len(folder["columns"]) > 1:
                    label = f"{col['title'] or f'Column {ci + 1}'}  ›  {label}"
                a = move.addAction(label, lambda ci=ci, gi=gi: self.store.place_files(self.fid, [row.path], ci, gi))
                a.setEnabled((ci, gi) != (row.ci, row.gi))
        menu.addAction("Show in file manager", lambda: QDesktopServices.openUrl(
            QUrl.fromLocalFile(os.path.dirname(row.path))))
        menu.addSeparator()
        menu.addAction("Delete file…", lambda: self.delete_file(row.path))
        menu.exec(pos)

    def group_menu(self, ci, gi, pos):
        menu = Menu(self.map)
        menu.addAction("Rename…", lambda: self.rename_group(ci, gi))
        menu.addAction("Sort A → Z", lambda: self.sort_group(ci, gi))
        menu.addSeparator()
        menu.addAction("Ungroup (keep its files)", lambda: self.store.delete_group(self.fid, ci, gi, keep_files=True))
        menu.addAction("Delete group and its files…", lambda: self.delete_group(ci, gi))
        menu.exec(pos)

    def column_menu(self, ci, pos):
        menu = Menu(self.map)
        menu.addAction("New group", lambda: self.new_group(ci))
        menu.addAction("Rename…", lambda: self.rename_column(ci))
        menu.addSeparator()
        menu.addAction("Remove column (keep its files)",
                       lambda: self.store.delete_column(self.fid, ci, keep_files=True))
        menu.addAction("Delete column and its files…", lambda: self.delete_column(ci))
        menu.exec(pos)

    # ------------------------------------------------------------------ drag & drop

    def start_drag(self, widget, payload, hotspot):
        InAppDrag(self, widget, payload, hotspot, Qt.MoveAction)

    @staticmethod
    def _rect_in(col, w: QWidget) -> QRect:
        return QRect(w.mapTo(col, QPoint(0, 0)), w.size())

    def _target(self, col, payload, pos: QPoint):
        """Where a drop at pos (in col) would land, plus the indicator rectangle to show (in col)."""
        kind = payload.get("kind")
        width, s = col.width(), self.scale
        m, t, top = round(12 * s), max(2, round(3 * s)), round((HEADER_H + 14) * s)     # (the indicator)
        if kind == "group":
            if payload.get("folder") != self.fid:
                return None, None
            grects = [self._rect_in(col, g) for g in col.groups]
            index = sum(1 for r in grects if r.center().y() < pos.y())
            if grects:
                y = grects[index].top() - 2 if index < len(grects) else grects[-1].bottom() + 1
            else:
                y = top
            return ("group", col.ci, index), QRect(m, y, width - 2 * m, t)
        if kind in ("file", "files") and col.groups:
            groups = col.groups
            gi = len(groups) - 1
            for i, g in enumerate(groups):
                if pos.y() <= self._rect_in(col, g).bottom():
                    gi = i
                    break
            g = groups[gi]
            rrects = [self._rect_in(col, r) for r in g.rows]
            index = sum(1 for r in rrects if r.center().y() < pos.y())
            if rrects:
                y = rrects[index].top() - 1 if index < len(rrects) else rrects[-1].bottom()
            else:
                y = self._rect_in(col, g.hint).center().y() if g.hint else self._rect_in(col, g).bottom()
            return ("file", col.ci, gi, index), QRect(m, y - t // 2, width - 2 * m, t)
        if kind in ("file", "files"):                      # a column with no group yet: its first one
            return ("file", col.ci, 0, 0), QRect(m, top, width - 2 * m, t)
        return None, None

    def drag_over(self, col, payload, pos: QPoint) -> bool:
        target, rect = self._target(col, payload, pos) if payload else (None, None)
        if target is None:
            self.drag_off(col)
            return False
        col.indicator.setGeometry(rect)
        col.indicator.show()
        col.indicator.raise_()
        self.map.edge_pan(col.mapTo(self.map, pos))       # near the map's edge: the map moves along
        return True

    def drag_off(self, col):
        col.indicator.hide()
        self.map.edge_pan(None)

    def drop_action(self, col, payload, pos: QPoint):
        """What a drop at pos does, as a callable to run once the drag is over (None: nothing lands)."""
        target, _ = self._target(col, payload, pos) if payload else (None, None)
        self.drag_off(col)
        if target is None:
            return None
        fid = self.fid
        if target[0] == "group":
            return lambda: self.store.move_group(fid, payload["ci"], payload["gi"], target[1], target[2])
        paths = payload["paths"] if payload["kind"] == "files" else [payload["path"]]
        return lambda: self.store.place_files(fid, paths, target[1], target[2], target[3])
