"""The library as a star map: a bright centre point, and every folder a star joined to it by a softly curved line.

Map coordinates have the centre point at (0, 0). Where each star sits (you drag them anywhere), and how the map
is panned and zoomed, are remembered in this computer's settings ("map/…"), not synced: the tablet lays out its
own sky. Everything is painted here in screen pixels (positions and sizes times the zoom), so text stays sharp
and its outline keeps coming from outline.text's ready-made pictures.

Clicking a star opens it: its columns come out of it as boxes (reed.board.ColumnWidget, real widgets) and go back
in when it's clicked again. Each box's place is kept as an offset from its star ("map/boxes/<column id>"), so a
star carries its boxes along. Boxes are only real, working widgets at 100 % zoom and at rest; while they fly out
or in, or the map is zoomed, the map paints pictures of them instead (smooth, and scaled like everything else);
a click on such a picture zooms back to 100 % right there. Widgets not in use are parked far off the map, not
hidden, so they stay laid out and ready.
"""
import json
import math

from PySide6.QtCore import QEasingCurve, QPoint, QPointF, QRectF, QSize, QSizeF, Qt, QTimer, QUrl, QVariantAnimation
from PySide6.QtGui import QColor, QDesktopServices, QFont, QFontMetricsF, QIcon, QPainter, QPainterPath, QPen, QPixmap, \
    QRadialGradient
from PySide6.QtWidgets import QApplication, QColorDialog, QInputDialog, QWidget

from reed import outline, theme
from reed.board import ColumnWidget, FolderBoxes, InAppDrag, read_mime
from reed.frames import Menu
from reed.reader import is_done
from reed.store import FOLDER_COLORS

MIN_ZOOM, MAX_ZOOM = 0.35, 2.5
RING = 260                    # how far from the centre stars without a place of their own are put
STAR = 7.0                    # a star's core radius (px at zoom 1)
HIT = 22.0                    # how close (px at zoom 1) counts as pointing at a star
LABEL_GAP = 20.0              # from a star's centre down to the top of its name
HOVER_MS = 160
BOX_FROM_STAR = 56            # from a star to its first box (px at zoom 1)
BOX_GAP = 28                  # between boxes in a row
BOX_RISE = 30                 # a box's top sits this far above its star
OPEN_MS, CLOSE_MS = 380, 260
PARK = QPoint(-40000, -40000)  # where box widgets wait while the map shows pictures of them
EDGE = 36                     # holding a dragged file this close to the map's edge moves the map…
EDGE_SPEED = 9                # …this many px per frame right at the edge (much less further in)


def _sparkle(r: float) -> QPainterPath:
    """A four-pointed star of light (long thin rays across, short ones on the diagonals), centred on 0, 0."""
    path = QPainterPath()
    pts = []
    for k in range(8):
        a = k * math.pi / 4
        reach = r * (2.6 if k % 2 == 0 else 1.25)
        pts.append(QPointF(math.cos(a) * reach, math.sin(a) * reach))
        b = a + math.pi / 8
        pts.append(QPointF(math.cos(b) * r * 0.28, math.sin(b) * r * 0.28))
    path.moveTo(pts[0])
    for pt in pts[1:]:
        path.lineTo(pt)
    path.closeSubpath()
    return path


def _swatch_icon(color: str) -> QIcon:
    pm = QPixmap(32, 32)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor(0, 0, 0), 1))
    p.setBrush(QColor(color))
    p.drawEllipse(QRectF(2, 2, 12, 12))
    p.end()
    return QIcon(pm)


class StarMap(QWidget):
    def __init__(self, view):
        super().__init__()
        self.view = view                    # the LibraryView: store, settings, dialogs
        self.store, self.settings = view.store, view.settings
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.pos_of = {}                    # folder id → QPointF on the map
        self.pan, self.zoom = self._load_view()
        self.hover = None                   # folder id under the pointer
        self.drop_target = None             # folder id something is being dropped on
        self.glow = {}                      # folder id → 0…1: how lit up it is (hover / drop)
        self._press = None                  # (where, star id or None, its place or the pan then)
        self._moved = False
        self._glow_timer = QTimer(self, interval=16)
        self._glow_timer.timeout.connect(self._step_glow)
        self._save_view_timer = QTimer(self, singleShot=True, interval=400)
        self._save_view_timer.timeout.connect(self._save_view)
        self.boards = {}                    # folder id → FolderBoxes, for every star that's open (or closing)
        self.opened = set()                 # the stars meant to be open (remembered: "map/open")
        self.openness = {}                  # folder id → 0…1: how far its boxes are out
        self._anims = {}                    # folder id → the animation opening / closing it
        self.offsets = {}                   # column id → its box's top left, from its star (map units)
        self.pictures = {}                  # column id → (picture of its box, at what scale)
        self._sig = {}                      # folder id → what its boxes show (rebuilt only when that changes)
        self._sys_box = None                # the box a file from another app is being dragged over
        self._edge_v = QPointF()
        self._edge_timer = QTimer(self, interval=16)
        self._edge_timer.timeout.connect(self._edge_step)
        self._zoom_anim = None
        self._pan_anim = None
        self._regrab = QTimer(self, singleShot=True, interval=200)      # pictures again, sharp for this zoom
        self._regrab.timeout.connect(self._regrab_pictures)
        view.thumbs.ready.connect(lambda _: self._regrab.start() if self._showing_pictures() else None)
        was_open = str(self.settings.value("map/open", "") or "").split(",")    # (refresh saves what's open now)
        self.refresh()
        for fid in was_open:
            if fid and self.store.folder(fid) is not None:
                self.open_star(fid, animate=False)

    # ------------------------------------------------------------------ places

    def _load_view(self):
        try:
            x, y, z = (float(v) for v in str(self.settings.value("map/view", "")).split(","))
            return QPointF(x, y), min(MAX_ZOOM, max(MIN_ZOOM, z))
        except ValueError:
            return QPointF(0, 0), 1.0

    def _save_view(self):
        self.settings.setValue("map/view", f"{self.pan.x():.1f},{self.pan.y():.1f},{self.zoom:.4f}")

    def refresh(self):
        """The library changed: pick up new stars (each gets a free place), forget deleted ones."""
        folders = self.store.folders
        ids = {f["id"] for f in folders}
        for fid in list(self.pos_of):
            if fid not in ids:
                del self.pos_of[fid]
                self.settings.remove(f"map/stars/{fid}")
        for f in folders:
            if f["id"] in self.pos_of:
                continue
            try:
                x, y = (float(v) for v in str(self.settings.value(f"map/stars/{f['id']}", "")).split(","))
                self.pos_of[f["id"]] = QPointF(x, y)
            except ValueError:
                self.place(f["id"], self.free_spot())
        if self.hover not in ids:
            self.hover = None
        self._refresh_boxes()
        self.update()

    def place(self, fid, at: QPointF):
        self.pos_of[fid] = QPointF(at)
        self.settings.setValue(f"map/stars/{fid}", f"{at.x():.1f},{at.y():.1f}")

    def free_spot(self) -> QPointF:
        """A place round the centre as far as possible from the other stars (the first ring that has room)."""
        taken = list(self.pos_of.values())
        best, best_d = QPointF(0, -RING), -1.0
        for ring in (RING, RING * 1.5, RING * 2):
            for k in range(24):
                a = -math.pi / 2 + k * 2 * math.pi / 24
                pt = QPointF(math.cos(a) * ring, math.sin(a) * ring)
                d = min((math.hypot(pt.x() - q.x(), pt.y() - q.y()) for q in taken), default=1e9)
                if d > best_d + 1:
                    best, best_d = pt, d
            if best_d > 170:
                break
        return best

    # ------------------------------------------------------------------ opening a star: its boxes

    def _anim_on(self) -> bool:
        return self.settings.value("animations", True, type=bool) and self.isVisible()

    def _save_open(self):
        self.settings.setValue("map/open", ",".join(sorted(self.opened)))

    def toggle(self, fid):
        if fid in self.opened:
            self.close_star(fid)
        else:
            self.open_star(fid)

    def open_star(self, fid, animate=True):
        if fid in self.opened or self.store.folder(fid) is None:
            return
        self.opened.add(fid)
        self._save_open()
        if fid not in self.boards:
            b = FolderBoxes(self, fid, lambda p: is_done(self.settings, p), self.view.thumbs, self.settings)
            b.openRequested.connect(self.view.openRequested)
            b.renameRequested.connect(self.view.rename_file)
            b.doneToggled.connect(self.view.toggle_done)
            b.deleted.connect(self.view._report_trash_failures)
            self.boards[fid] = b
            self._build(fid)
        self._animate(fid, 1.0, animate)
        if animate:
            self._glide_into_view(fid)

    def close_star(self, fid, animate=True):
        if fid not in self.opened:
            return
        self.opened.discard(fid)
        self._save_open()
        self._animate(fid, 0.0, animate)

    def _build(self, fid):
        """(Re)make a star's boxes, parked until the map shows them."""
        b = self.boards[fid]
        before = {c.col_id for c in b.columns}
        b.rebuild()
        for col in b.columns:
            col.move(PARK)
            col.show()
            self.pictures.pop(col.col_id, None)
        for gone in before - {c.col_id for c in b.columns}:
            self.offsets.pop(gone, None)
            self.settings.remove(f"map/boxes/{gone}")
        self._sig[fid] = self._signature(fid)
        self._place_new_boxes(fid)

    def _signature(self, fid):
        folder = self.store.folder(fid)
        done = "".join("1" if is_done(self.settings, p) else "0" for p in self.store.files(folder))
        return json.dumps(folder, sort_keys=True) + done

    def _refresh_boxes(self):
        if any(b._dragging for b in self.boards.values()):
            QTimer.singleShot(250, self._refresh_boxes)     # never rebuild a box something is being dragged from
            return
        for fid in list(self.boards):
            if self.store.folder(fid) is None:              # deleted (here or on the tablet)
                self.opened.discard(fid)
                self._drop_board(fid)
            elif self._signature(fid) != self._sig.get(fid):
                self._build(fid)
        self._save_open()
        self._sync_widgets()

    def _drop_board(self, fid):
        b = self.boards.pop(fid, None)
        if b is not None:
            for col in b.columns:
                self.pictures.pop(col.col_id, None)
            b.clear()
            b.deleteLater()
        a = self._anims.pop(fid, None)
        if a is not None:
            a.stop()
        self.openness.pop(fid, None)
        self._sig.pop(fid, None)

    def _place_new_boxes(self, fid):
        """Boxes without a place yet: in a row going out from the star, away from the centre point."""
        star = self.pos_of.get(fid, QPointF())
        right = star.x() >= 0
        x = BOX_FROM_STAR if right else -BOX_FROM_STAR
        for col in self.boards[fid].columns:
            w = col.width()
            if col.col_id not in self.offsets:
                try:
                    dx, dy = (float(v) for v in str(self.settings.value(f"map/boxes/{col.col_id}", "")).split(","))
                    self.offsets[col.col_id] = QPointF(dx, dy)
                except ValueError:
                    self.offsets[col.col_id] = QPointF(x if right else x - w, -BOX_RISE)
            x = x + w + BOX_GAP if right else x - w - BOX_GAP

    def _animate(self, fid, to, animate):
        old = self._anims.pop(fid, None)
        if old is not None:
            old.stop()
        start = self.openness.get(fid, 0.0)
        if not animate or not self._anim_on() or start == to:
            self.openness[fid] = to
            self._anim_done(fid)
            return
        a = QVariantAnimation(self, startValue=start, endValue=to, duration=OPEN_MS if to else CLOSE_MS)
        a.setEasingCurve(QEasingCurve.OutCubic if to else QEasingCurve.InOutCubic)
        a.valueChanged.connect(lambda v, fid=fid: self._set_openness(fid, v))
        a.finished.connect(lambda fid=fid: self._anim_done(fid))
        self._anims[fid] = a
        self._sync_widgets()                              # pictures of the boxes fly, not the widgets
        a.start()

    def _set_openness(self, fid, v):
        self.openness[fid] = v
        self.update()

    def _anim_done(self, fid):
        self._anims.pop(fid, None)
        if fid not in self.opened:
            self._drop_board(fid)
        self._sync_widgets()

    def live(self, fid) -> bool:
        """Are fid's boxes the real widgets right now (fully out, not moving, at 100 %)?"""
        return fid in self.opened and fid not in self._anims and self.openness.get(fid) == 1.0 and self.zoom == 1.0

    def _showing_pictures(self) -> bool:
        return any(not self.live(fid) for fid in self.boards)

    def box_topleft(self, col) -> QPointF:
        return self.to_screen(self.pos_of[col.board.fid] + self.offsets[col.col_id])

    def _sync_widgets(self):
        """Put each box's widget in its place (live) or park it and keep a picture of it (not live)."""
        for fid, b in self.boards.items():
            on = self.live(fid)
            for col in b.columns:
                if on:
                    col.move(self.box_topleft(col).toPoint())
                    col.raise_()
                else:
                    if col.pos() != PARK or col.col_id not in self.pictures:
                        self._picture(col)
                    col.move(PARK)
        self.update()

    def _place_live(self, fid=None):
        for f, b in self.boards.items():
            if (fid is None or f == fid) and self.live(f):
                for col in b.columns:
                    col.move(self.box_topleft(col).toPoint())

    def _picture(self, col, scale=1.0):
        """A picture of a box (scale > 1: sharper, for zooming in)."""
        col.adjustSize()
        dpr = self.devicePixelRatioF() * scale
        pm = QPixmap(QSize(math.ceil(col.width() * dpr), math.ceil(col.height() * dpr)))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.transparent)
        col.render(pm, QPoint(), renderFlags=QWidget.RenderFlag.DrawChildren)
        self.pictures[col.col_id] = (pm, scale)

    def _regrab_pictures(self):
        scale = min(MAX_ZOOM, max(1.0, round(self.zoom * 4) / 4))
        for fid, b in self.boards.items():
            if not self.live(fid):
                for col in b.columns:
                    self._picture(col, scale)
        self.update()

    def box_rect(self, col) -> QRectF:
        """Where a box shows on screen now: flying out of its star (or back in) as its star opens (or closes)."""
        fid = col.board.fid
        star = self.to_screen(self.pos_of[fid])
        final = QRectF(self.box_topleft(col), QSizeF(col.size()) * self.zoom)
        e = self.openness.get(fid, 0.0)
        if e >= 1.0:
            return final
        s = 0.3 + 0.7 * e
        c = star + (final.center() - star) * e
        size = final.size() * s
        return QRectF(c.x() - size.width() / 2, c.y() - size.height() / 2, size.width(), size.height())

    def box_at(self, pt: QPointF):
        """The box (live or a picture) at screen point pt, topmost first."""
        w = self.childAt(pt.toPoint())
        while w is not None and w is not self and not isinstance(w, ColumnWidget):
            w = w.parentWidget()
        if isinstance(w, ColumnWidget):
            return w
        for b in reversed(list(self.boards.values())):
            if not self.live(b.fid):
                for col in reversed(b.columns):
                    if self.box_rect(col).contains(pt):
                        return col
        return None

    def move_box(self, col, d: QPointF):
        """Dragging a box by its name."""
        self.offsets[col.col_id] = self.offsets[col.col_id] + d / self.zoom
        col.move(self.box_topleft(col).toPoint())
        self.update()

    def box_dropped(self, col):
        off = self.offsets[col.col_id]
        self.settings.setValue(f"map/boxes/{col.col_id}", f"{off.x():.1f},{off.y():.1f}")

    def _glide_into_view(self, fid):
        """Slide the map so a star's boxes are on screen (the star itself never leaves it)."""
        star = self.to_screen(self.pos_of[fid])
        r = QRectF(star, QSizeF(1, 1))
        for col in self.boards[fid].columns:
            r = r.united(QRectF(self.box_topleft(col), QSizeF(col.size()) * self.zoom))
        m, w, h = 40, self.width(), self.height()

        def shift(lo, hi, size, at):
            d = size - m - hi if hi > size - m else 0.0
            if lo + d < m:
                d = m - lo                                  # too big to fit: show its start
            return max(m - at, min(size - m - at, d))       # ...but keep the star on screen

        d = QPointF(shift(r.left(), r.right(), w, star.x()) if star.x() >= self.origin().x()
                    else -shift(w - r.right(), w - r.left(), w, w - star.x()),
                    shift(r.top(), r.bottom(), h, star.y()))
        if d.manhattanLength() < 2:
            return
        self._stop_pan_glide()
        a = QVariantAnimation(self, startValue=QPointF(self.pan), endValue=self.pan + d, duration=OPEN_MS)
        a.setEasingCurve(QEasingCurve.OutCubic)
        a.valueChanged.connect(self._glide_step)
        a.finished.connect(self._save_view)
        self._pan_anim = a
        a.start()

    def _glide_step(self, pan):
        self.pan = QPointF(pan)
        self._place_live()
        self.update()

    def _stop_pan_glide(self):
        if self._pan_anim is not None:
            self._pan_anim.stop()
            self._pan_anim = None

    def center_on(self, fid):
        """Bring a star (and the start of its boxes) into view."""
        self._stop_pan_glide()
        at = self.pos_of.get(fid)
        if at is not None:
            want = QPointF(self.width() * (0.25 if at.x() >= 0 else 0.75), self.height() * 0.3)
            self.pan += want - self.to_screen(at)
            self._place_live()
            self._save_view()
            self.update()

    # ------------------------------------------------------------------ map ↔ screen

    def origin(self) -> QPointF:
        """Where the centre point is on screen."""
        return QPointF(self.width() / 2, self.height() / 2) + self.pan

    def to_screen(self, pt: QPointF) -> QPointF:
        return self.origin() + pt * self.zoom

    def to_map(self, pt: QPointF) -> QPointF:
        return (QPointF(pt) - self.origin()) / self.zoom

    def label_rect(self, fid) -> QRectF:
        folder = self.store.folder(fid)
        c = self.to_screen(self.pos_of[fid])
        fm = QFontMetricsF(self.label_font())
        w = fm.horizontalAdvance(folder["name"]) + 8
        return QRectF(c.x() - w / 2, c.y() + LABEL_GAP * self.zoom, w, fm.height() + 4)

    def label_font(self) -> QFont:
        f = QFont(self.font())
        f.setPointSizeF(max(6.0, f.pointSizeF() * 1.15 * self.zoom))
        return f

    def star_at(self, pt: QPointF):
        """The folder id of the star (or its name) at screen point pt, nearest first."""
        best, best_d = None, HIT * max(self.zoom, 0.7)
        for fid, at in self.pos_of.items():
            c = self.to_screen(at)
            d = math.hypot(pt.x() - c.x(), pt.y() - c.y())
            if d < best_d or (best is None and self.label_rect(fid).contains(pt)):
                best, best_d = fid, min(d, best_d)
        return best

    # ------------------------------------------------------------------ painting

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        o, z = self.origin(), self.zoom
        line = QPen(QColor(255, 255, 255, 105), max(0.8, 1.4 * min(z, 1.2)), Qt.SolidLine, Qt.RoundCap)
        p.setPen(line)
        p.setBrush(Qt.NoBrush)
        for fid, at in self.pos_of.items():
            p.drawPath(self._curve(o, self.to_screen(at)))
        for fid, b in self.boards.items():                  # from an open star to each of its boxes
            star = self.to_screen(self.pos_of[fid])
            p.setOpacity(min(1.0, self.openness.get(fid, 0.0) * 1.5))
            for col in b.columns:
                r = self.box_rect(col)
                k = r.height() / max(1, col.height())
                end = QPointF(r.left() if r.center().x() >= star.x() else r.right(), r.top() + 20 * k)
                p.drawPath(self._curve(star, end))
        p.setOpacity(1.0)
        self._paint_centre(p, o, z)
        for fid, at in self.pos_of.items():
            folder = self.store.folder(fid)
            if folder is not None:
                self._paint_star(p, self.to_screen(at), folder, z * (1 + 0.25 * self.glow.get(fid, 0.0)),
                                 self.glow.get(fid, 0.0))
        p.setFont(self.label_font())
        for fid in self.pos_of:
            folder = self.store.folder(fid)
            if folder is not None:
                lit = self.glow.get(fid, 0.0)
                color = theme.TEXT if lit > 0.5 else QColor(236, 236, 240)
                outline.text(p, self.label_rect(fid), Qt.AlignHCenter | Qt.AlignTop, folder["name"], color)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        for fid, b in self.boards.items():                  # boxes that aren't live widgets right now
            if self.live(fid):
                continue
            p.setOpacity(min(1.0, self.openness.get(fid, 0.0) * 1.4))
            for col in b.columns:
                picture = self.pictures.get(col.col_id)
                if picture is not None:
                    p.drawPixmap(self.box_rect(col), picture[0], QRectF(picture[0].rect()))
        p.setOpacity(1.0)

    @staticmethod
    def _curve(a: QPointF, b: QPointF) -> QPainterPath:
        """From a to b, bowed a little to one side (always the same side, so the map turns like a spiral)."""
        d = b - a
        length = math.hypot(d.x(), d.y()) or 1.0
        bend = QPointF(-d.y(), d.x()) / length * length * 0.12
        path = QPainterPath(a)
        path.quadTo((a + b) / 2 + bend, b)
        return path

    @staticmethod
    def _paint_centre(p, o, z):
        p.setPen(Qt.NoPen)
        halo = QRadialGradient(o, 22 * z)
        halo.setColorAt(0, QColor(255, 255, 255, 90))
        halo.setColorAt(1, QColor(255, 255, 255, 0))
        p.setBrush(halo)
        p.drawEllipse(o, 22 * z, 22 * z)
        p.setBrush(QColor(255, 255, 255))
        p.drawEllipse(o, 5 * z, 5 * z)

    @staticmethod
    def _paint_star(p, c: QPointF, folder, z: float, lit: float):
        color = QColor(folder["color"])
        p.save()
        p.translate(c)
        p.setPen(Qt.NoPen)
        glow = QRadialGradient(QPointF(0, 0), STAR * 5 * z)          # the light around it, in its colour
        g = QColor(color)
        g.setAlphaF(0.42 + 0.25 * lit)
        glow.setColorAt(0, g)
        g.setAlphaF(0.12 + 0.08 * lit)
        glow.setColorAt(0.35, g)
        g.setAlphaF(0)
        glow.setColorAt(1, g)
        p.setBrush(glow)
        p.drawEllipse(QPointF(0, 0), STAR * 5 * z, STAR * 5 * z)
        rays = QRadialGradient(QPointF(0, 0), STAR * 2.6 * z)         # rays: white in the middle, its colour outward
        rays.setColorAt(0, QColor(255, 255, 255))
        rays.setColorAt(0.3, color.lighter(130))
        c2 = QColor(color)
        c2.setAlphaF(0.0)
        rays.setColorAt(1, c2)
        p.setBrush(rays)
        p.drawPath(_sparkle(STAR * z))
        p.setBrush(QColor(255, 255, 255))
        p.drawEllipse(QPointF(0, 0), STAR * 0.45 * z, STAR * 0.45 * z)
        p.restore()

    # ------------------------------------------------------------------ hover glow

    def _set_hover(self, fid):
        if fid != self.hover:
            self.hover = fid
            self.setCursor(Qt.PointingHandCursor if fid else Qt.ArrowCursor)
            self._glow_timer.start()

    def _step_glow(self):
        step = self._glow_timer.interval() / HOVER_MS
        busy = False
        for fid in set(self.glow) | {self.hover, self.drop_target} - {None}:
            want = 1.0 if fid in (self.hover, self.drop_target) else 0.0
            v = self.glow.get(fid, 0.0)
            v = min(want, v + step) if want > v else max(want, v - step)
            if v == 0.0:
                self.glow.pop(fid, None)
            else:
                self.glow[fid] = v
            busy = busy or v != want
        if not busy:
            self._glow_timer.stop()
        self.update()

    # ------------------------------------------------------------------ mouse

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return super().mousePressEvent(event)
        self._stop_pan_glide()
        pt = event.position()
        box = self.box_at(pt)
        fid = None if box is not None else self.star_at(pt)    # (a box over a star: the box)
        self._press = (pt, fid, QPointF(self.pos_of[fid]) if fid else QPointF(self.pan), box)
        self._moved = False

    def mouseMoveEvent(self, event):
        pt = event.position()
        if self._press is None:
            self._set_hover(None if self.box_at(pt) is not None else self.star_at(pt))
            return
        start, fid, was, _ = self._press
        d = pt - start
        if not self._moved and math.hypot(d.x(), d.y()) < QApplication.startDragDistance():
            return
        if not self._moved:
            self._moved = True
            self.setCursor(Qt.ClosedHandCursor)
        if fid:                                        # carrying a star (and its boxes)
            self.pos_of[fid] = was + d / self.zoom
            self._place_live(fid)
        else:                                          # moving the whole map
            self.pan = was + d
            self._place_live()
        self.update()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton or self._press is None:
            return super().mouseReleaseEvent(event)
        pt, fid, _, box = self._press
        self._press = None
        if self._moved:
            if fid:
                self.place(fid, self.pos_of[fid])
            else:
                self._save_view()
            self.setCursor(Qt.ArrowCursor)
            self._set_hover(self.star_at(event.position()))
        elif fid:
            self.toggle(fid)
        elif box is not None and not self.live(box.board.fid):    # a picture of a box: back to 100 % there
            self.zoom_to(1.0, pt)

    def leaveEvent(self, event):
        if self._press is None:
            self._set_hover(None)

    def wheelEvent(self, event):
        self._stop_pan_glide()
        at = event.position()
        if self.box_at(at) is not None and not event.modifiers() & Qt.ControlModifier:
            # over a box the wheel moves the map up and down (boxes can be long); elsewhere it zooms
            d = event.pixelDelta() if not event.pixelDelta().isNull() else event.angleDelta() / 120 * 60
            self.pan += QPointF(d.x(), d.y())
            self._place_live()
            self._save_view_timer.start()
            self.update()
            return
        steps = event.angleDelta().y() / 120 or event.pixelDelta().y() / 40
        if steps:
            self._zoom_around(self.zoom * 1.15 ** steps, at)

    def _zoom_around(self, zoom, at: QPointF):
        """Zoom to zoom, keeping the point under at where it is."""
        zoom = min(MAX_ZOOM, max(MIN_ZOOM, zoom))
        if abs(zoom - 1.0) < 0.03:
            zoom = 1.0                                  # (back at 100 %: the boxes work again)
        was_live = self.zoom == 1.0
        under = self.to_map(at)
        self.zoom = zoom
        self.pan += at - self.to_screen(under)
        if was_live != (zoom == 1.0):
            self._sync_widgets()
        else:
            self._place_live()
        if zoom > 1.0:
            self._regrab.start()
        self._save_view_timer.start()
        self.update()

    def zoom_to(self, zoom, at: QPointF):
        """Glide to a zoom, round the point at."""
        if self._zoom_anim is not None:
            self._zoom_anim.stop()
        a = QVariantAnimation(self, startValue=self.zoom, endValue=float(zoom), duration=280)
        a.setEasingCurve(QEasingCurve.OutCubic)
        a.valueChanged.connect(lambda z: self._zoom_around(z, at))
        self._zoom_anim = a
        a.start()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place_live()

    # ------------------------------------------------------------------ menus

    def contextMenuEvent(self, event):
        pt = QPointF(event.pos())
        fid = self.star_at(pt)
        menu = Menu(self)
        if fid is None:
            at = self.to_map(pt)
            menu.addAction("Add star", lambda: self.add_star(at))
            menu.addAction("Import a folder from disk…", self.view.import_folder)
        else:
            folder = self.store.folder(fid)
            menu.addAction("Hide its columns" if fid in self.opened else "Show its columns", lambda: self.toggle(fid))
            menu.addAction("Add column…", lambda: self.add_column(fid))
            menu.addAction("Rename…", lambda: self.rename(fid))
            colors = menu.addMenu("Colour")
            for c in FOLDER_COLORS:
                colors.addAction(_swatch_icon(c), "", lambda c=c: self.store.update_folder(fid, color=c))
            colors.addAction("Other colour…", lambda: self.pick_colour(fid))
            menu.addAction("Add files…", lambda: self.view.add_files(fid))
            menu.addAction("Show in file manager", lambda: QDesktopServices.openUrl(
                QUrl.fromLocalFile(self.store.folder_dir(folder))))
            menu.addSeparator()
            menu.addAction("Delete star…", lambda: self.view.delete_folder(fid))
        menu.exec(event.globalPos())

    def _ask(self, title, label, text=""):
        value, ok = QInputDialog.getText(self, title, label, text=text)
        return value.strip() if ok else None

    def add_star(self, at: QPointF = None):
        """A new folder, as a star at `at` on the map (or wherever there's room)."""
        name = self._ask("Add star", "Name:")
        if not name:
            return
        color = FOLDER_COLORS[len(self.store.folders) % len(FOLDER_COLORS)]
        spot = at if at is not None else self.free_spot()
        fid = self.store.add_folder(name, color)["id"]
        self.place(fid, spot)
        self.refresh()

    def add_column(self, fid):
        title = self._ask("Add column", "Column name:")
        if title is not None:
            self.store.add_column(fid, title)
            self.open_star(fid)

    def rename(self, fid):
        folder = self.store.folder(fid)
        name = self._ask("Rename", "Name:", folder["name"])
        if name and name != folder["name"]:
            self.store.update_folder(fid, name=name)

    def pick_colour(self, fid):
        color = QColorDialog.getColor(QColor(self.store.folder(fid)["color"]), self, "Star colour")
        if color.isValid():
            self.store.update_folder(fid, color=color.name())

    # ------------------------------------------------------------------ dropping files onto a star

    def _set_drop_target(self, fid):
        if fid != self.drop_target:
            self.drop_target = fid
            self._glow_timer.start()

    def drag_off(self):
        self._set_drop_target(None)
        self.edge_pan(None)
        if self._sys_box is not None:
            self._sys_box.drag_off()
            self._sys_box = None

    def _over_box(self, pos):
        """Files from another app go to the map itself: pass them on to the box under the pointer."""
        col = self.box_at(QPointF(pos))
        col = col if col is not None and self.live(col.board.fid) else None
        if col is not self._sys_box and self._sys_box is not None:
            self._sys_box.drag_off()
        self._sys_box = col
        return col

    def drag_over(self, payload, pos) -> bool:
        """Drags over the map: light up the star a file would land in (False: nothing lands here)."""
        col = self._over_box(pos)
        if col is not None:
            self._set_drop_target(None)
            return col.drag_over(payload, col.mapFrom(self, QPoint(pos)))
        if payload is None or payload["kind"] not in ("file", "files"):
            self.drag_off()
            return False
        self.edge_pan(QPointF(pos))
        fid = self.star_at(QPointF(pos))
        self._set_drop_target(fid)
        return fid is not None

    def drop_action(self, payload, pos):
        """What a drop at pos does, as a callable to run once the drag is over (None: nothing lands)."""
        col = self._over_box(pos)
        if col is not None:
            self._sys_box = None
            return col.drop_action(payload, col.mapFrom(self, QPoint(pos)))
        self.drag_off()
        if payload is None or payload["kind"] not in ("file", "files"):
            return None
        fid = self.star_at(QPointF(pos))
        if fid is None:
            return None
        paths = payload["paths"] if payload["kind"] == "files" else [payload["path"]]
        return lambda: self.store.place_files(fid, paths)

    def edge_pan(self, pos):
        """A drag held near the map's edge (pos, in the map; None: it went away): the map moves that way,
        slowly at first, faster the closer to the edge, so aiming near it doesn't race the map away."""
        if pos is None:
            self._edge_v = QPointF()
            self._edge_timer.stop()
            return

        def speed(inside):
            return 0.0 if inside >= EDGE else min(1.0, (EDGE - inside) / EDGE) ** 2 * EDGE_SPEED

        self._edge_v = QPointF(speed(self.width() - pos.x()) - speed(pos.x()),
                               speed(self.height() - pos.y()) - speed(pos.y()))
        if self._edge_v.isNull():
            self._edge_timer.stop()
        elif not self._edge_timer.isActive():
            self._edge_timer.start()

    def _edge_step(self):
        if self._edge_v.isNull():
            self._edge_timer.stop()
            return
        self.pan -= self._edge_v
        self._place_live()
        self.update()
        self._save_view_timer.start()
        drag = InAppDrag.current
        if drag is not None:                    # what's under the pointer now
            drag._move(drag.local)

    # system drags: files from a file manager, or our own items brought back from outside the window

    def dragEnterEvent(self, event):
        payload = read_mime(event.mimeData())
        if payload and payload["kind"] in ("file", "files", "group"):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        payload = read_mime(event.mimeData())
        if not self.drag_over(payload, event.position().toPoint()):
            event.ignore()
            return
        event.setDropAction(Qt.MoveAction if payload.get("folder") else Qt.CopyAction)
        event.accept()

    def dragLeaveEvent(self, event):
        self.drag_off()

    def dropEvent(self, event):
        payload = read_mime(event.mimeData())
        action = self.drop_action(payload, event.position().toPoint())
        if action is None:
            event.ignore()
            return
        event.setDropAction(Qt.MoveAction if payload.get("folder") else Qt.CopyAction)
        event.accept()
        host = next((b for b in self.boards.values() if b._dragging), None)
        if host is not None:
            host._deferred = action           # one of our own drags: its box must stay until the drag is over
        else:
            QTimer.singleShot(0, action)      # after the drop: the store change refreshes the library
