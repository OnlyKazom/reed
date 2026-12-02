"""Inside a folder: columns → groups → numbered files, all rearrangeable by drag and drop."""
import json
import os

from PySide6.QtCore import (QEasingCurve, QEvent, QMimeData, QObject, QPoint, QPointF, QRect, QRectF, Qt, QTimer,
                            QUrl, QVariantAnimation, Signal)
from PySide6.QtGui import (QColor, QDesktopServices, QDrag, QFont, QFontMetrics, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap)
from PySide6.QtWidgets import (QApplication, QFrame, QGraphicsOpacityEffect, QHBoxLayout, QInputDialog, QLabel, QMessageBox,
                               QPushButton, QScrollArea, QVBoxLayout, QWidget)

from reed import anim, frames, theme
from reed.formats import display_name, is_supported
from reed.frames import Menu
from reed.thumbs import paint_thumb

MIME = "application/x-reed-item"
ROW_H = 46
MIN_COL_W = 300       # a column sharing the space never gets narrower than this
MIN_RESIZE_W = 220    # …and one you resize yourself can go down to this
MAX_COL_W = 1400
HEADER_H = 32
EDGE = 36             # dragging this close to an edge of the board's view scrolls it…
EDGE_SPEED = 9        # …this many px per frame right at the edge (much less further in)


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
    -> a callable or None (Board, HomeGrid). The host is whoever started it (it has _dragging / _deferred)."""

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
        QApplication.instance().installEventFilter(self)
        QApplication.setOverrideCursor(Qt.ClosedHandCursor)
        self.ghost.show()
        self._move(self.local)

    def eventFilter(self, obj, event):
        t = event.type()
        if obj is self.source and t == QEvent.MouseMove:
            self._move(self.source.mapTo(self.win, event.position().toPoint()))
            return True
        if obj is self.source and t == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton:
            self._drop()
            return True
        if obj is self.source and t == QEvent.Hide:               # its board was rebuilt under it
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


CHECK_W = 34          # the check-mark spot at the right end of a file row


def _tick(p, c, fraction=1.0, scale=1.0, alpha=1.0, color=None):
    pts = [(c.x() - 5.5, c.y() + 0.5), (c.x() - 1.5, c.y() + 4.5), (c.x() + 6, c.y() - 4.5)]
    part = anim.polyline_part(pts, fraction)
    if len(part) < 2:
        return
    color = QColor(color or theme.ACCENT)
    color.setAlphaF(alpha)
    p.save()
    p.translate(c)
    p.scale(scale, scale)
    p.translate(-c)
    p.setPen(QPen(color, 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(Qt.NoBrush)
    path = QPainterPath(QPointF(*part[0]))
    for pt in part[1:]:
        path.lineTo(*pt)
    p.drawPath(path)
    p.restore()


def _alpha(color, alpha):
    c = QColor(color or theme.ACCENT)
    c.setAlphaF(alpha)
    return c


def paint_check(p: QPainter, r: QRectF, done: bool, hover: bool, path: str = None, color: QColor = None) -> bool:
    """A small check mark for files marked done; on hover an empty ring shows where to click to mark one.
    Just ticked, it draws itself in with a little pop and a ring bursting outward; unticked, it fades.
    Returns True while it's animating (the caller repaints)."""
    c = r.center()
    prog = anim.check_progress(path) if path else None
    if prog and prog[1] and done:
        t = prog[0]
        ring = anim.out_cubic(t)
        p.setPen(QPen(_alpha(color, 0.6 * (1 - ring)), 0.5 + 2.0 * (1 - ring)))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(c, 6 + 11 * ring, 6 + 11 * ring)
        pop = anim.out_back(min(1.0, t / 0.5))
        p.setPen(Qt.NoPen)
        p.setBrush(_alpha(color, 0.24 * (1 - max(0.0, (t - 0.55) / 0.45))))
        p.drawEllipse(c, 10 * pop, 10 * pop)
        _tick(p, c, anim.out_cubic((t - 0.06) / 0.5), 1 + 0.22 * (1 - anim.out_cubic(t / 0.7)), color=color)
        return True
    if prog and not prog[1] and not done:
        t = prog[0]
        _tick(p, c, 1.0, 1 - 0.35 * anim.out_cubic(t), 1 - anim.out_cubic(t), color=color)
        return True
    if done:
        _tick(p, c, color=color)
    elif hover:
        p.setPen(QPen(_alpha(color, 0.7), 1.3))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(c, 7, 7)
    return False


class FileRow(_Draggable):
    def __init__(self, board, path, number, ci, gi):
        super().__init__(board)
        self.path, self.number, self.ci, self.gi = path, number, ci, gi
        self.missing = not os.path.exists(path)
        self.done = board.is_done(path)
        self.setFixedHeight(ROW_H)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(path + ("\n(file not found)" if self.missing else ""))

    def payload(self):
        return {"kind": "file", "folder": self.board.fid, "path": self.path}

    def mousePressEvent(self, event):
        self._press_x = event.position().x()
        super().mousePressEvent(event)

    def clicked(self):
        if getattr(self, "_press_x", 0) >= self.width() - CHECK_W - 6:
            self.board.doneToggled.emit(self.path)        # the check-mark spot
        else:
            self.board.open_file(self.path)

    def contextMenuEvent(self, event):
        self.board.file_menu(self, event.globalPos())

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        if self.underMouse():
            p.setPen(Qt.NoPen)
            p.setBrush(theme.ink(self, 0.09))
            p.drawRoundedRect(r.adjusted(0, 1, 0, -1), 8, 8)
        fm = QFontMetrics(self.font())
        p.setPen(theme.dim(self))
        num_w = 26
        p.drawText(QRectF(0, 0, num_w, r.height()), Qt.AlignRight | Qt.AlignVCenter, f"{self.number}")
        paint_thumb(p, QRectF(num_w + 10, 4, 28, r.height() - 8), self.board.thumbs.get(self.path))
        right = r.width() - CHECK_W - 6
        if paint_check(p, QRectF(right, 0, CHECK_W, r.height()), self.done, self.underMouse(), self.path, theme.ink(self)):
            QTimer.singleShot(16, self.update)
        right -= 4
        x = num_w + 10 + 28 + 12
        font = QFont(self.font())
        font.setStrikeOut(self.missing)
        p.setFont(font)
        p.setPen(theme.dim(self) if self.missing else theme.text(self))
        name = fm.elidedText(display_name(self.path), Qt.ElideRight, int(right - x))
        p.drawText(QRectF(x, 0, right - x, r.height()), Qt.AlignLeft | Qt.AlignVCenter, name)


class GroupHeader(_Draggable):
    BAR_H = 8           # the done bar under the name, across the group
    BAR_ROOM = 14       # the room it takes (bar + gap below)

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
        h = HEADER_H + round(self.BAR_ROOM * max(0.0, min(1.0, self._vis)))
        if h != self.height():
            self.setFixedHeight(h)

    def payload(self):
        return {"kind": "group", "folder": self.board.fid, "ci": self.ci, "gi": self.gi}

    def mouseDoubleClickEvent(self, event):
        self.board.rename_group(self.ci, self.gi)

    def contextMenuEvent(self, event):
        self.board.group_menu(self.ci, self.gi, event.globalPos())

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        if self.underMouse():
            p.setPen(Qt.NoPen)
            p.setBrush(theme.ink(self, 0.07))
            p.drawRoundedRect(r, 8, 8)
        font = QFont(self.font())
        font.setBold(True)
        font.setPointSizeF(font.pointSizeF() * 1.08)
        p.setFont(font)
        p.setPen(theme.ink(self))
        fm = QFontMetrics(font)
        top = QRectF(0, 0, r.width(), HEADER_H)          # the name and the count; the bar goes below
        title = fm.elidedText(self.title, Qt.ElideRight, int(r.width() - 70))
        p.drawText(top.adjusted(10, 0, 0, 0), Qt.AlignLeft | Qt.AlignVCenter, title)
        if self._vis > 0.01:
            p.setOpacity(min(1.0, self._vis))
            track = QRectF(10, HEADER_H, r.width() - 20, self.BAR_H)
            p.setPen(Qt.NoPen)
            p.setBrush(theme.ink(self, 0.14))
            p.drawRoundedRect(track, 4, 4)
            if self._fill > 0.001:
                fill = QRectF(track.left(), track.top(), max(float(self.BAR_H), track.width() * min(1.0, self._fill)), track.height())
                grad = QLinearGradient(fill.topLeft(), fill.topRight())
                grad.setColorAt(0, theme.ink(self, 0.55))
                grad.setColorAt(1, theme.ink(self, 0.9 if self._fill >= 0.999 else 0.7))   # darker ink once all done
                p.setBrush(grad)
                p.drawRoundedRect(fill, 4, 4)
            p.setOpacity(1.0)
        p.setFont(self.font())
        p.setPen(theme.dim(self))
        p.drawText(top.adjusted(0, 0, -10, 0), Qt.AlignRight | Qt.AlignVCenter,
                   f"{self.done}/{self.count}" if self.done else str(self.count))


class ColumnHeader(_Draggable):
    def __init__(self, board, ci, title):
        super().__init__(board)
        self.ci, self.title = ci, title
        self.setFixedHeight(HEADER_H + 4)
        self.setCursor(Qt.OpenHandCursor)
        self.setToolTip("Drag to move this column · double-click to rename")

    def payload(self):
        return {"kind": "column", "folder": self.board.fid, "ci": self.ci}

    def mouseDoubleClickEvent(self, event):
        self.board.rename_column(self.ci)

    def contextMenuEvent(self, event):
        self.board.column_menu(self.ci, event.globalPos())

    def paintEvent(self, event):
        p = QPainter(self)
        r = QRectF(self.rect()).adjusted(10, 0, -10, 0)
        font = QFont(self.font())
        font.setPointSizeF(font.pointSizeF() * 1.2)
        font.setWeight(QFont.DemiBold)
        p.setFont(font)
        p.setPen(theme.ink(self) if self.title else theme.ink(self, 0.7))
        p.drawText(r, Qt.AlignLeft | Qt.AlignVCenter, self.title or f"Column {self.ci + 1}")
        p.setPen(theme.ink(self, 0.6))
        p.drawLine(int(r.left()), self.height() - 1, int(r.right()), self.height() - 1)


class EmptyHint(QWidget):
    def __init__(self, text):
        super().__init__()
        self.text = text
        self.setFixedHeight(ROW_H + 10)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(4, 4, -4, -4)
        pen = p.pen()
        pen.setColor(theme.ink(self, 0.45))
        pen.setStyle(Qt.DashLine)
        p.setPen(pen)
        p.drawRoundedRect(r, 8, 8)
        p.setPen(theme.dim(self))
        p.drawText(r, Qt.AlignCenter, self.text)


def anim_enabled(widget) -> bool:
    """Respect the 'Animate…' setting (Settings menu), when the window has one."""
    s = getattr(widget.window(), "settings", None)
    return True if s is None else s.value("animations", True, type=bool)


class _Crossfade(QWidget):
    """A picture of the board laid over it while columns or groups come or go: the old picture fades into
    the new one, and whatever is new glides into place (a column from the right, a group from above)."""

    def __init__(self, parent, old):
        super().__init__(parent)
        self.old, self.new, self.focus, self.t = old, None, [], 0.0
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setGeometry(parent.rect())
        self.show()
        self.raise_()

    def run(self, new, focus, done):
        self.new, self.focus = new, focus
        self.mix = QPixmap(new.size())
        self.mix.setDevicePixelRatio(new.devicePixelRatio())
        a = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=320)
        a.setEasingCurve(QEasingCurve.OutCubic)
        a.valueChanged.connect(self._step)
        a.finished.connect(done)
        a.start()

    def _step(self, v):
        self.t = v
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        if self.new is None:
            p.drawPixmap(0, 0, self.old)
            return
        t = self.t
        # quick handover (little time with both pictures showing), the two weighed against each other so that
        # whatever looks the same in both stays exactly as it is instead of dimming on the way
        s = min(1.0, t * 1.7)
        self.mix.fill(Qt.transparent)
        m = QPainter(self.mix)
        m.drawPixmap(0, 0, self.old)
        m.setCompositionMode(QPainter.CompositionMode_Source)     # with an opacity: old × (1 − s) + new × s
        m.setOpacity(s)
        m.drawPixmap(0, 0, self.new)
        m.end()
        p.drawPixmap(0, 0, self.mix)
        for r, picture, kind in self.focus:
            p.setOpacity(min(1.0, t * 1.2))
            if kind == "col":
                p.drawPixmap(r.topLeft() + QPoint(round(36 * (1 - t)), 0), picture)
            else:                                       # out from under what's above it, not over it
                p.setClipRect(r)
                p.drawPixmap(r.topLeft() - QPoint(0, round(14 * (1 - t))), picture)
                p.setClipping(False)


class GroupWidget(QWidget):
    def __init__(self, board, ci, gi, group, color, only_group):
        super().__init__()
        self.ci, self.gi = ci, gi
        self.rows = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 6)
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
            self.hint = EmptyHint("Drop files here" if only_group else "Empty group — drop files here")
            lay.addWidget(self.hint)

    def paintEvent(self, event):
        frames.paint(self, "group")


class ColumnGrip(QWidget):
    """The strip along a column's right edge: drag to resize the column, double-click to reset it."""

    def __init__(self, column, board):
        super().__init__(column)
        self.column, self.board = column, board
        self._start = None
        self.setCursor(Qt.SizeHorCursor)
        self.setAttribute(Qt.WA_Hover)
        self.setToolTip("Drag to resize this column · double-click to make it fit again")

    def place(self):
        c = self.column
        self.setGeometry(c.width() - 9, 16, 9, max(c.height() - 32, 10))
        self.raise_()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._start = (event.globalPosition().x(), self.column.width())

    def mouseMoveEvent(self, event):
        if self._start is not None:
            self.board.resize_column(self.column, round(self._start[1] + event.globalPosition().x() - self._start[0]))

    def mouseReleaseEvent(self, event):
        if self._start is not None:
            self._start = None
            self.board.resize_column(self.column, self.column.width(), done=True)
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
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(theme.ink(self, 0.9 if self._start is not None else 0.6))
        h = min(56.0, self.height())
        p.drawRoundedRect(QRectF(self.width() / 2 - 2, (self.height() - h) / 2, 4, h), 2, 2)


class ColumnWidget(QFrame):
    def __init__(self, board, ci, column, color, show_header, width):
        super().__init__()
        self.ci = ci
        self.col_id = column.get("id")
        self.setFixedWidth(width)
        self.grip = ColumnGrip(self, board)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(2)
        if show_header:
            lay.addWidget(ColumnHeader(board, ci, column["title"]))
            lay.addSpacing(4)
        self.groups = []
        only = len(column["groups"]) == 1
        for gi, group in enumerate(column["groups"]):
            g = GroupWidget(board, ci, gi, group, color, only)
            self.groups.append(g)
            lay.addWidget(g)
        add = QPushButton("+  New group", objectName="ghost")
        add.setCursor(Qt.PointingHandCursor)
        add.setFocusPolicy(Qt.NoFocus)
        add.clicked.connect(lambda: board.new_group(ci))
        lay.addWidget(add, 0, Qt.AlignLeft)
        lay.addStretch(1)      # the column runs full height; the empty part is still a drop zone

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.grip.place()

    def paintEvent(self, event):
        frames.paint(self, "column")


class Board(QWidget):
    """The folder's content. Lives inside a QScrollArea (both directions)."""
    openRequested = Signal(str)
    renameRequested = Signal(str)
    doneToggled = Signal(str)
    deleted = Signal()           # something was moved to the trash (lets the view report failures)

    def __init__(self, store, is_done, scroll: QScrollArea, thumbs):
        super().__init__()
        self.store, self.is_done, self.scroll, self.thumbs = store, is_done, scroll, thumbs
        thumbs.ready.connect(self._thumb_ready)
        scroll.viewport().installEventFilter(self)
        self.setCursor(Qt.OpenHandCursor)      # blank space can be grabbed to pan
        self._pan = None
        self.fid = None
        self.columns = []
        self.setAcceptDrops(True)
        self._dragging = False
        self._deferred = None
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(28, 6, 28, 28)
        self._layout.setSpacing(14)
        self.indicator = QFrame(self, objectName="dropIndicator")
        self.indicator.hide()
        self._autoscroll = QTimer(self, interval=16)
        self._autoscroll.timeout.connect(self._do_autoscroll)
        self._scroll_v = QPointF()      # px per frame while a drag is held near an edge
        self._drag_at = None            # (payload, pointer in viewport coordinates) of the drag going on

    # ------------------------------------------------------------------ building

    def set_folder(self, fid):
        self.fid = fid
        self.rebuild()

    def rebuild(self):
        folder_now = self.store.folder(self.fid) if self.fid else None
        fade = self._start_crossfade(folder_now)
        while self._layout.count():
            item = self._layout.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()
        self.columns = []
        folder = self.store.folder(self.fid) if self.fid else None
        if folder is None:
            return
        cols = folder["columns"]
        multi = len(cols) > 1
        widths = self._column_widths(cols)
        for ci, col in enumerate(cols):
            w = ColumnWidget(self, ci, col, folder["color"], multi or bool(col["title"]), widths[ci])
            w.col_id = col["id"]
            self.columns.append(w)
            self._layout.addWidget(w)
        self._layout.addStretch(1)
        self.indicator.raise_()
        self.thumbs.request(self.store.files(folder))
        known = getattr(self, "_known", None)
        self._known = (self.fid, {c["id"] for c in cols}, {g["id"] for c in cols for g in c["groups"]})
        if fade is not None:
            # once the new layout is in place: the picture of it, and what's new in it
            new_cols = [w for w, c in zip(self.columns, cols) if c["id"] not in known[1]]
            new_groups = [gw for w, c in zip(self.columns, cols) if w not in new_cols
                          for gw, g in zip(w.groups, c["groups"]) if g["id"] not in known[2]]
            QTimer.singleShot(0, lambda: self._finish_crossfade(fade, new_cols, new_groups))

    # ------------------------------------------------------------------ columns / groups appearing

    def _start_crossfade(self, folder):
        """When columns or groups come or go, cover the board with a picture of how it looked, so the change
        can be shown as a quick fade (two still pictures: smooth, unlike re-laying out the board each frame)."""
        known = getattr(self, "_known", None)
        if folder is None or not known or known[0] != self.fid or not self.isVisible() or not anim_enabled(self):
            return None
        cols = {c["id"] for c in folder["columns"]}
        groups = {g["id"] for c in folder["columns"] for g in c["groups"]}
        if cols == known[1] and not (groups - known[2]):
            return None
        vp = self.scroll.viewport()
        old = self.grab(QRect(-self.x(), -self.y(), vp.width(), vp.height()))
        cover = _Crossfade(vp, old)
        self._hidden = QGraphicsOpacityEffect(self)
        self._hidden.setOpacity(0.0)                     # the real board stays out of sight meanwhile
        self.setGraphicsEffect(self._hidden)
        return cover

    def _finish_crossfade(self, cover, new_cols, new_groups):
        vp = self.scroll.viewport()
        self.setGraphicsEffect(None)
        coming = [(w, "col") for w in new_cols] + [(w, "group") for w in new_groups]
        for w, _ in coming:                    # the new picture without them (the column they glide in over)…
            gone = QGraphicsOpacityEffect(w)
            gone.setOpacity(0.0)
            w.setGraphicsEffect(gone)
        new = self.grab(QRect(-self.x(), -self.y(), vp.width(), vp.height()))
        focus = []
        for w, kind in coming:                 # …and a picture of each on its own (on nothing: grab() would fill it in)
            w.setGraphicsEffect(None)
            picture = QPixmap(w.size() * new.devicePixelRatio())
            picture.setDevicePixelRatio(new.devicePixelRatio())
            picture.fill(Qt.transparent)
            w.render(picture, renderFlags=QWidget.RenderFlag.DrawChildren)
            focus.append((QRect(w.mapTo(vp, QPoint(0, 0)), w.size()), picture, kind))
        hidden = QGraphicsOpacityEffect(self)
        hidden.setOpacity(0.0)
        self.setGraphicsEffect(hidden)

        def done():
            self.setGraphicsEffect(None)
            cover.hide()                       # now, or the board and the picture of it show together for a frame
            cover.deleteLater()
        cover.run(new, focus, done)

    # ------------------------------------------------------------------ column widths

    def _custom_width(self, col_id):
        """A width you gave this column by dragging its edge (remembered on this computer), or None."""
        s = getattr(self, "settings", None)
        w = s.value(f"column_width/{col_id}") if s is not None and col_id else None
        return int(w) if w else None

    def _column_widths(self, cols):
        """Columns you resized keep their width; the others share what's left of the visible width
        (scrolling sideways only when they'd get too narrow)."""
        n = len(cols)
        m = self._layout.contentsMargins()
        avail = self.scroll.viewport().width() - m.left() - m.right() - self._layout.spacing() * (n - 1)
        custom = [self._custom_width(c["id"]) for c in cols]
        autos = custom.count(None)
        share = max(MIN_COL_W, (avail - sum(w for w in custom if w)) // autos) if autos else 0
        return [w if w else share for w in custom]

    def relayout_columns(self):
        folder = self.store.folder(self.fid) if self.fid else None
        if folder is None or len(folder["columns"]) != len(self.columns):
            return
        for col, w in zip(self.columns, self._column_widths(folder["columns"])):
            col.setFixedWidth(w)

    def resize_column(self, col, width, done=False):
        """Dragging a column's right edge."""
        width = max(MIN_RESIZE_W, min(MAX_COL_W, width))
        col.setFixedWidth(width)
        if done and getattr(self, "settings", None) is not None:
            self.settings.setValue(f"column_width/{col.col_id}", width)
            self.relayout_columns()                       # the others share what's left

    def reset_column(self, col):
        """Double-click on the edge: back to sharing the space with the others."""
        if getattr(self, "settings", None) is not None:
            self.settings.remove(f"column_width/{col.col_id}")
        self.relayout_columns()

    def eventFilter(self, obj, event):
        if obj is self.scroll.viewport() and event.type() == QEvent.Resize and self.columns:
            self.relayout_columns()
        return super().eventFilter(obj, event)

    def _thumb_ready(self, path):
        for col in self.columns:
            for g in col.groups:
                for row in g.rows:
                    if row.path == path:
                        row.update()

    # ------------------------------------------------------------------ panning on blank space

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._pan = (event.globalPosition(), self.scroll.horizontalScrollBar().value(),
                         self.scroll.verticalScrollBar().value())
            self.setCursor(Qt.ClosedHandCursor)
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._pan is not None:
            start, h, v = self._pan
            d = event.globalPosition() - start
            self.scroll.horizontalScrollBar().setValue(round(h - d.x()))
            self.scroll.verticalScrollBar().setValue(round(v - d.y()))

    def mouseReleaseEvent(self, event):
        if self._pan is not None and event.button() == Qt.LeftButton:
            self._pan = None
            self.setCursor(Qt.OpenHandCursor)

    # ------------------------------------------------------------------ actions

    def open_file(self, path):
        if os.path.exists(path):
            self.openRequested.emit(path)
            return
        if QMessageBox.question(self, "File not found",
                                f"“{display_name(path)}” isn't at\n{path}\nany more.\n\nRemove it from this folder?") \
                == QMessageBox.Yes:
            self.store.remove_file(self.fid, path)

    def _ask(self, title, label, text=""):
        value, ok = QInputDialog.getText(self, title, label, text=text)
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

    def new_column(self):
        self.store.add_column(self.fid)
        QTimer.singleShot(50, lambda: self.scroll.horizontalScrollBar().setValue(
            self.scroll.horizontalScrollBar().maximum()))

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
        return QMessageBox.question(self, title, msg) == QMessageBox.Yes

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
        menu = Menu(self)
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
        menu = Menu(self)
        menu.addAction("Rename…", lambda: self.rename_group(ci, gi))
        menu.addAction("Sort A → Z", lambda: self.sort_group(ci, gi))
        menu.addSeparator()
        menu.addAction("Ungroup (keep its files)", lambda: self.store.delete_group(self.fid, ci, gi, keep_files=True))
        menu.addAction("Delete group and its files…", lambda: self.delete_group(ci, gi))
        menu.exec(pos)

    def column_menu(self, ci, pos):
        menu = Menu(self)
        menu.addAction("Rename…", lambda: self.rename_column(ci))
        menu.addAction("New group", lambda: self.new_group(ci))
        menu.addSeparator()
        menu.addAction("Remove column (keep its files)",
                       lambda: self.store.delete_column(self.fid, ci, keep_files=True))
        menu.addAction("Delete column and its files…", lambda: self.delete_column(ci))
        menu.exec(pos)

    def contextMenuEvent(self, event):
        menu = Menu(self)
        menu.addAction("New group", lambda: self.new_group(self._column_at(self.mapFromGlobal(event.globalPos()))))
        menu.addAction("New column", self.new_column)
        menu.exec(event.globalPos())

    # ------------------------------------------------------------------ drag & drop

    def start_drag(self, widget, payload, hotspot):
        InAppDrag(self, widget, payload, hotspot, Qt.MoveAction)

    def _rect_in_board(self, w: QWidget) -> QRect:
        return QRect(w.mapTo(self, QPoint(0, 0)), w.size())

    def _column_at(self, pos: QPoint) -> int:
        if not self.columns:
            return 0
        best, best_d = 0, None
        for ci, col in enumerate(self.columns):
            r = self._rect_in_board(col)
            d = 0 if r.left() <= pos.x() <= r.right() else min(abs(pos.x() - r.left()), abs(pos.x() - r.right()))
            if best_d is None or d < best_d:
                best, best_d = ci, d
        return best

    def _target(self, payload, pos: QPoint):
        """Where a drop at pos would land, plus the indicator rectangle to show."""
        kind = payload.get("kind")
        if kind == "column":
            rects = [self._rect_in_board(c) for c in self.columns]
            index = sum(1 for r in rects if r.center().x() < pos.x())
            x = rects[index].left() - 9 if index < len(rects) else rects[-1].right() + 6
            top, bottom = min(r.top() for r in rects), max(r.bottom() for r in rects)
            return ("column", index), QRect(x, top, 3, bottom - top)
        ci = self._column_at(pos)
        col = self.columns[ci]
        crect = self._rect_in_board(col)
        if kind == "group":
            grects = [self._rect_in_board(g) for g in col.groups]
            index = sum(1 for r in grects if r.center().y() < pos.y())
            y = grects[index].top() - 2 if index < len(grects) else grects[-1].bottom() + 1
            return ("group", ci, index), QRect(crect.left() + 10, y, crect.width() - 20, 3)
        if kind in ("file", "files"):
            groups = col.groups
            gi = len(groups) - 1
            for i, g in enumerate(groups):
                if pos.y() <= self._rect_in_board(g).bottom():
                    gi = i
                    break
            g = groups[gi]
            rrects = [self._rect_in_board(r) for r in g.rows]
            index = sum(1 for r in rrects if r.center().y() < pos.y())
            if rrects:
                y = rrects[index].top() - 1 if index < len(rrects) else rrects[-1].bottom()
            else:
                y = self._rect_in_board(g.hint).center().y() if g.hint else self._rect_in_board(g).bottom()
            return ("file", ci, gi, index), QRect(crect.left() + 10, y - 1, crect.width() - 20, 3)
        return None, None

    def _accepts(self, payload):
        if payload is None or self.fid is None:
            return False
        if payload["kind"] in ("group", "column"):
            return payload.get("folder") == self.fid
        return payload["kind"] in ("file", "files")

    def dragEnterEvent(self, event):
        payload = read_mime(event.mimeData())
        if self._accepts(payload):
            event.acceptProposedAction()
        else:
            event.ignore()

    def drag_over(self, payload, pos: QPoint) -> bool:
        """Show where a drop at pos would land (False: it can't land here)."""
        target, rect = self._target(payload, pos) if self._accepts(payload) else (None, None)
        if target is None:
            self.drag_off()
            return False
        self.indicator.setGeometry(rect)
        self.indicator.show()
        self.indicator.raise_()
        # near an edge of the visible area the board scrolls: slowly at first, faster the closer you get,
        # so aiming at a spot near the edge doesn't race the board away (and the wheel scrolls too)
        vp = self.scroll.viewport()
        p = self.mapTo(vp, pos)              # (the board is inside the view: map up to it)
        self._drag_at = (payload, p)

        def speed(inside):        # inside: distance from the edge into the view
            return 0.0 if inside >= EDGE else min(1.0, (EDGE - inside) / EDGE) ** 2 * EDGE_SPEED

        self._scroll_v = QPointF(speed(vp.width() - p.x()) - speed(p.x()), speed(vp.height() - p.y()) - speed(p.y()))
        if not self._scroll_v.isNull() and not self._autoscroll.isActive():
            self._autoscroll.start()
        return True

    def _do_autoscroll(self):
        if self._scroll_v.isNull() or self._drag_at is None:
            self._autoscroll.stop()
            return
        h, v = self.scroll.horizontalScrollBar(), self.scroll.verticalScrollBar()
        before = (h.value(), v.value())
        h.setValue(h.value() + round(self._scroll_v.x()))
        v.setValue(v.value() + round(self._scroll_v.y()))
        if (h.value(), v.value()) != before:          # the marker keeps up with what's under the pointer now
            payload, p = self._drag_at
            self.drag_over(payload, self.mapFrom(self.scroll.viewport(), p))

    def drag_off(self):
        self.indicator.hide()
        self._autoscroll.stop()
        self._scroll_v = QPointF()
        self._drag_at = None

    def drop_action(self, payload, pos: QPoint):
        """What a drop at pos does, as a callable to run once the drag is over (None: nothing lands)."""
        target, _ = self._target(payload, pos) if self._accepts(payload) else (None, None)
        self.drag_off()
        if target is None:
            return None
        fid = self.fid
        if target[0] == "column":
            return lambda: self.store.move_column(fid, payload["ci"], target[1])
        if target[0] == "group":
            return lambda: self.store.move_group(fid, payload["ci"], payload["gi"], target[1], target[2])
        paths = payload["paths"] if payload["kind"] == "files" else [payload["path"]]
        return lambda: self.store.place_files(fid, paths, target[1], target[2], target[3])

    # system drags: files from a file manager, or our own items brought back from outside the window

    def dragMoveEvent(self, event):
        payload = read_mime(event.mimeData())
        if not self.drag_over(payload, event.position().toPoint()):
            event.ignore()
            return
        event.setDropAction(Qt.MoveAction if payload.get("folder") == self.fid else Qt.CopyAction)
        event.accept()

    def dragLeaveEvent(self, event):
        self.drag_off()

    def dropEvent(self, event):
        payload = read_mime(event.mimeData())
        action = self.drop_action(payload, event.position().toPoint())
        if action is None:
            event.ignore()
            return
        event.setDropAction(Qt.MoveAction if payload.get("folder") == self.fid else Qt.CopyAction)
        event.accept()
        if self._dragging:
            self._deferred = action
        else:
            QTimer.singleShot(0, action)
